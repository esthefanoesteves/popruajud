"""Regras do credenciamento pelo celular (UC-06 e UC-07) e a comparação de rostos (RF-08).

RF-03 a RF-07; RD-02 (foto só com consentimento), RD-03 (compara só com quem consentiu),
RD-04 (o credenciador decide a duplicidade); RNF-08 (dados faciais cifrados); RF-17 (auditoria).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from auditoria.models import RegistroAuditoria, registrar
from core.cripto import decifrar
from mutirao.models import Mutirao

from .models import DadosFaciais, Pessoa

MAXIMO_PARECIDOS = 3


@dataclass(frozen=True)
class Parecido:
    pessoa_id: int
    similaridade: float


def comparar(modelo: np.ndarray, mutirao) -> list[Parecido]:
    """Similaridade do rosto com todos os credenciados do mutirão que têm dados faciais.

    RD-03: lê só a coluna do modelo cifrado de quem consentiu, nunca as fotos. Decifra e compara
    tudo de uma vez com numpy; devolve do mais parecido para o menos.
    """
    linhas = DadosFaciais.objects.filter(
        pessoa__mutirao=mutirao, pessoa__consentiu_foto=True
    ).values_list("pessoa_id", "modelo_cifrado")
    ids, vetores = [], []
    for pessoa_id, cifrado in linhas:
        ids.append(pessoa_id)
        vetores.append(np.frombuffer(decifrar(bytes(cifrado)), dtype=np.float32))
    if not vetores:
        return []
    matriz = np.vstack(vetores)
    matriz /= np.maximum(np.linalg.norm(matriz, axis=1, keepdims=True), 1e-12)
    alvo = np.asarray(modelo, dtype=np.float32).ravel()
    alvo = alvo / max(float(np.linalg.norm(alvo)), 1e-12)
    similaridades = matriz @ alvo
    ordem = np.argsort(-similaridades)
    return [Parecido(int(ids[i]), float(similaridades[i])) for i in ordem]


def parecidos(modelo: np.ndarray, mutirao, limiar: float | None = None, maximo: int = MAXIMO_PARECIDOS) -> list[Parecido]:
    """Até 3 credenciados acima do limiar (RNF-09), para o credenciador conferir a duplicidade."""
    limiar = settings.FACE_LIMIAR if limiar is None else limiar
    return [p for p in comparar(modelo, mutirao) if p.similaridade >= limiar][:maximo]


def credenciar(
    *,
    posto,
    operador,
    codigo_envio: str,
    consentiu: bool,
    nome: str,
    nome_social: str = "",
    data_nascimento=None,
    documento: str = "",
    prioridade: str = "",
    servicos: Iterable = (),
    foto: bytes | None = None,
    modelo: np.ndarray | None = None,
    parecidos_descartados: Iterable[Pessoa] = (),
) -> Pessoa:
    """Grava o credenciamento numa transação só: pessoa, triagem, dados faciais e auditoria.

    O mesmo código de envio repetido (toque duplo, Wi-Fi instável) devolve a pessoa já criada.
    """
    if foto is not None and not consentiu:
        raise ValueError("RD-02: a foto só pode ser guardada com o aceite do termo.")
    if (foto is None) != (modelo is None):
        raise ValueError("Foto e modelo facial vão juntos.")
    servicos = list(servicos)
    descartados = list(parecidos_descartados)
    with transaction.atomic():
        # Trava o mutirão: envios repetidos ao mesmo tempo esperam um pelo outro.
        Mutirao.objects.select_for_update().get(pk=posto.mutirao_id)
        anterior = RegistroAuditoria.objects.filter(
            acao="credenciamento", detalhes__codigo_envio=codigo_envio
        ).first()
        if anterior is not None:
            return Pessoa.objects.get(pk=anterior.detalhes["pessoa_id"])

        pessoa = Pessoa.objects.create(
            mutirao=posto.mutirao,
            nome=nome,
            nome_social=nome_social,
            data_nascimento=data_nascimento,
            documento=documento,
            prioridade=prioridade,
            consentiu_foto=consentiu,
            consentimento_em=timezone.now(),
            credenciado_por=operador,
        )
        pessoa.servicos_desejados.set(servicos)
        if foto is not None:
            dados = DadosFaciais(pessoa=pessoa)
            dados.definir_foto(foto)
            dados.definir_modelo(modelo)
            dados.save()
        registrar(
            operador,
            "credenciamento",
            pessoa,
            posto=posto,
            pessoa_id=pessoa.pk,
            codigo_envio=codigo_envio,
            consentiu_foto=consentiu,
            com_foto=foto is not None,
            prioridade=prioridade,
            servicos=sorted(s.nome for s in servicos),
            parecidos_descartados=[p.credencial for p in descartados],
        )
    return pessoa


def confirmar_duplicidade(pessoa: Pessoa, posto, operador, similaridade: float | None) -> None:
    """UC-06 A2: o credenciador confirmou que é a mesma pessoa; nada é criado."""
    registrar(
        operador,
        "duplicidade_confirmada",
        pessoa,
        posto=posto,
        similaridade=None if similaridade is None else round(similaridade, 4),
    )
