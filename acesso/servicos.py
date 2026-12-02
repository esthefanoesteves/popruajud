"""Identificação da pessoa no posto (RF-08, RF-14; RD-03, RD-04)."""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np

from auditoria.models import registrar
from credenciamento import qr
from credenciamento.models import DadosFaciais, Pessoa

from .face import mais_parecido, obter_reconhecedor
from .models import Decisao, Metodo, RegistroAcesso, Resultado


class IdentificacaoFalhou(Exception):
    """Mensagem para o operador tentar de novo ou usar outro método."""


def modelos_do_mutirao(mutirao) -> Iterator[tuple[int, np.ndarray]]:
    """RD-03: só entram na comparação as pessoas do mutirão que consentiram."""
    dados = DadosFaciais.objects.filter(pessoa__mutirao=mutirao, pessoa__consentiu_foto=True)
    for item in dados.only("pessoa_id", "modelo_cifrado"):
        yield item.pessoa_id, item.obter_modelo()


def _registrar_acesso(posto, operador, pessoa, metodo, resultado, similaridade=None) -> RegistroAcesso:
    registro = RegistroAcesso.objects.create(
        pessoa=pessoa, posto=posto, metodo=metodo, resultado=resultado,
        similaridade=similaridade, operador=operador,
    )
    registrar(
        operador, "acesso", pessoa, posto=posto, metodo=metodo, resultado=resultado,
        similaridade=None if similaridade is None else round(similaridade, 4),
    )
    return registro


def pelo_rosto(posto, operador, foto: bytes) -> RegistroAcesso:
    """Acima do limiar, confirma; abaixo, o mais parecido vai para a conferência (RD-04)."""
    reconhecedor = obter_reconhecedor()
    modelo = reconhecedor.extrair_modelo(foto)  # FaceNaoEncontrada sobe com a mensagem
    pessoa_id, similaridade = mais_parecido(modelo, modelos_do_mutirao(posto.mutirao))
    if pessoa_id is None:
        raise IdentificacaoFalhou(
            "Ninguém deste mutirão tem foto cadastrada. Use o QR ou o número da credencial."
        )
    resultado = Resultado.CONFIRMADO if similaridade >= reconhecedor.limiar else Resultado.CONFERENCIA
    pessoa = Pessoa.objects.get(pk=pessoa_id)
    return _registrar_acesso(posto, operador, pessoa, Metodo.FACE, resultado, similaridade)


def pelo_qr(posto, operador, foto: bytes) -> RegistroAcesso:
    texto = qr.ler(foto)
    if texto is None:
        raise IdentificacaoFalhou("Não consegui ler o QR. Aproxime a câmera da credencial e tente de novo.")
    token = qr.token(texto)
    pessoa = Pessoa.objects.filter(mutirao=posto.mutirao, token_qr=token).first() if token else None
    if pessoa is None:
        raise IdentificacaoFalhou("Este QR não é de uma credencial deste mutirão.")
    return _registrar_acesso(posto, operador, pessoa, Metodo.QR, Resultado.CONFIRMADO)


def pelo_numero(posto, operador, numero: int) -> RegistroAcesso:
    """Qualquer um pode dizer um número: o operador confere a pessoa antes de liberar."""
    pessoa = Pessoa.objects.filter(mutirao=posto.mutirao, numero_credencial=numero).first()
    if pessoa is None:
        raise IdentificacaoFalhou(f"Não há credencial {numero:04d} neste mutirão.")
    return _registrar_acesso(posto, operador, pessoa, Metodo.NUMERO, Resultado.CONFERENCIA)


def decidir(registro: RegistroAcesso, operador, liberar: bool) -> RegistroAcesso:
    """RF-14: a conferência humana. Só vale uma vez por registro."""
    if registro.resultado != Resultado.CONFERENCIA or registro.decisao_operador:
        return registro
    registro.decisao_operador = Decisao.LIBERADO if liberar else Decisao.NAO_LIBERADO
    registro.save(update_fields=["decisao_operador"])
    registrar(
        operador, "conferencia", registro.pessoa, posto=registro.posto,
        registro=registro.pk, decisao=registro.decisao_operador,
    )
    return registro
