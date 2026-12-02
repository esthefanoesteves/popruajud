"""Regras do acesso aos setores (RF-08, RF-09, RF-14) e do catálogo de serviços (RF-19)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from auditoria.models import registrar
from credenciamento.credencial import token_do_qr
from credenciamento.models import Pessoa
from credenciamento.regras import MAXIMO_PARECIDOS, Parecido, comparar

from .models import MUTIRAO_ENCERRADO, Atendimento, Decisao, OfertaServico, RegistroAcesso, Resultado

# Toque duplo ou Wi-Fi instável: o mesmo serviço para a mesma pessoa neste intervalo não conta de novo.
INTERVALO_ATENDIMENTO_REPETIDO = timedelta(minutes=10)


def copiar_ofertas(origem, destino, usuario) -> list[OfertaServico]:
    """UC-05 A1: traz para o destino as ofertas válidas da origem que ainda faltam nele.

    RN-06: só copia oferta válida. RN-07: destino encerrado não muda. RN-08: cada cópia vai para a auditoria.
    """
    if destino.encerrado_em:
        raise ValidationError(MUTIRAO_ENCERRADO)
    existentes = set(destino.ofertas.values_list("servico_id", "instituicao_id"))
    copiadas = []
    with transaction.atomic():
        for oferta in OfertaServico.objects.validas().filter(mutirao=origem).select_related("servico", "instituicao"):
            if (oferta.servico_id, oferta.instituicao_id) in existentes:
                continue
            nova = OfertaServico.objects.create(
                mutirao=destino, servico=oferta.servico, instituicao=oferta.instituicao
            )
            registrar(usuario, "inclusao_oferta", nova, mutirao=str(destino), copiada_de=str(origem))
            copiadas.append(nova)
    return copiadas


# ---------- Identificação no posto (UC-08) ----------


@dataclass
class Identificacao:
    """Resultado da face: a pessoa confirmada acima do limiar, ou candidatos para o operador conferir."""

    pessoa: Pessoa | None
    similaridade: float | None
    candidatos: list[Parecido] = field(default_factory=list)


def identificar_por_face(modelo, mutirao) -> Identificacao:
    """RF-08 com RD-04: acima do FACE_LIMIAR confirma; abaixo, nunca nega sozinho.

    Os mais parecidos acima do FACE_LIMIAR_CONFERENCIA vão para a conferência do operador (RF-14).
    Sem ninguém nessa faixa, o operador pede a credencial QR (RF-06).
    """
    todos = comparar(modelo, mutirao)
    if not todos:
        return Identificacao(None, None)
    melhor = todos[0]
    if melhor.similaridade >= settings.FACE_LIMIAR:
        return Identificacao(Pessoa.objects.get(pk=melhor.pessoa_id), melhor.similaridade)
    candidatos = [p for p in todos if p.similaridade >= settings.FACE_LIMIAR_CONFERENCIA][:MAXIMO_PARECIDOS]
    return Identificacao(None, melhor.similaridade, candidatos)


def pessoa_do_qr(texto: str, mutirao) -> Pessoa | None:
    token = token_do_qr(texto)
    if token is None:
        return None
    return Pessoa.objects.filter(token_qr=token, mutirao=mutirao).first()


def registrar_acesso(
    *, pessoa, posto, operador, metodo, resultado, similaridade=None, decisao=""
) -> RegistroAcesso:
    """Cada passagem por um posto (RF-08), com a decisão do operador quando houve conferência (RF-14)."""
    with transaction.atomic():
        acesso = RegistroAcesso.objects.create(
            pessoa=pessoa,
            posto=posto,
            metodo=metodo,
            resultado=resultado,
            similaridade=similaridade,
            decisao_operador=decisao,
            operador=operador,
        )
        registrar(
            operador,
            "acesso" if acesso.liberado else "acesso_nao_liberado",
            pessoa,
            posto=posto,
            metodo=metodo,
            resultado=resultado,
            decisao=decisao,
            similaridade=None if similaridade is None else round(similaridade, 4),
        )
    return acesso


def conferir(*, pessoa, posto, operador, similaridade, liberado: bool) -> RegistroAcesso:
    """RF-14: o operador viu a foto de referência e decidiu."""
    return registrar_acesso(
        pessoa=pessoa,
        posto=posto,
        operador=operador,
        metodo="FACE",
        resultado=Resultado.CONFERENCIA,
        similaridade=similaridade,
        decisao=Decisao.LIBERADO if liberado else Decisao.NAO_LIBERADO,
    )


# ---------- Atendimento em Serviços (UC-10) ----------


@dataclass
class AtendimentoRegistrado:
    atendimento: Atendimento
    repetido: bool


def registrar_atendimento(*, pessoa, oferta, posto, operador) -> AtendimentoRegistrado:
    """RF-09: atendimento por instituição e tipo de serviço, só de oferta válida do mutirão (RN-06)."""
    if oferta.mutirao_id != posto.mutirao_id or not OfertaServico.objects.validas().filter(pk=oferta.pk).exists():
        raise ValidationError("Esse serviço não é oferecido neste mutirão.")
    with transaction.atomic():
        # Trava a pessoa: dois toques seguidos não contam o mesmo atendimento duas vezes.
        Pessoa.objects.select_for_update().get(pk=pessoa.pk)
        recente = Atendimento.objects.filter(
            pessoa=pessoa, oferta=oferta, registrado_em__gte=timezone.now() - INTERVALO_ATENDIMENTO_REPETIDO
        ).first()
        if recente is not None:
            return AtendimentoRegistrado(recente, repetido=True)
        atendimento = Atendimento.objects.create(pessoa=pessoa, posto=posto, oferta=oferta, operador=operador)
        registrar(
            operador,
            "atendimento",
            pessoa,
            posto=posto,
            servico=oferta.servico.nome,
            instituicao=str(oferta.instituicao),
            indicador_cnj=oferta.servico.indicador_cnj,
        )
    return AtendimentoRegistrado(atendimento, repetido=False)
