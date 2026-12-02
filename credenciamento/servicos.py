"""Credenciamento de uma pessoa (RF-03 a RF-07; RD-02)."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from acesso.face import mais_parecido, obter_reconhecedor
from acesso.servicos import modelos_do_mutirao
from auditoria.models import registrar

from .models import DadosFaciais, Pessoa


class PossivelDuplicada(Exception):
    """O rosto parece com o de alguém já credenciado neste mutirão."""

    def __init__(self, pessoa: Pessoa, similaridade: float):
        super().__init__(f"Parece ser a credencial {pessoa.credencial}.")
        self.pessoa = pessoa
        self.similaridade = similaridade


def credenciar(dados: dict, servicos, foto: bytes | None, consentiu: bool, operador,
               aceitar_parecida: bool = False) -> Pessoa:
    """Cria a pessoa e, se ela consentiu, guarda a foto e o modelo facial cifrados.

    RD-02: sem consentimento, a foto é descartada e nada de rosto é guardado.
    Antes de gravar, procura alguém parecido no mesmo mutirão para evitar duas
    credenciais da mesma pessoa (o que furaria as cotas).
    """
    modelo = referencia = None
    if consentiu and foto:
        reconhecedor = obter_reconhecedor()
        modelo = reconhecedor.extrair_modelo(foto)  # FaceNaoEncontrada sobe com a mensagem
        referencia = reconhecedor.foto_de_referencia(foto)
        if not aceitar_parecida:
            pessoa_id, similaridade = mais_parecido(modelo, modelos_do_mutirao(dados["mutirao"]))
            if pessoa_id is not None and similaridade >= reconhecedor.limiar:
                raise PossivelDuplicada(Pessoa.objects.get(pk=pessoa_id), similaridade)

    with transaction.atomic():
        pessoa = Pessoa(
            **dados,
            consentiu_foto=consentiu,
            consentimento_em=timezone.now(),
            credenciado_por=operador,
        )
        pessoa.save()
        pessoa.servicos_desejados.set(servicos)
        if modelo is not None:
            faciais = DadosFaciais(pessoa=pessoa)
            faciais.definir_foto(referencia)
            faciais.definir_modelo(modelo)
            faciais.save()
        registrar(
            operador, "credenciamento", pessoa,
            consentiu_foto=consentiu, com_dados_faciais=modelo is not None,
        )
    return pessoa
