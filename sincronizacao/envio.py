"""No servidor do mutirão: envia para a nuvem o que ainda não foi (RNF-04).

Durante o mutirão o servidor funciona sem internet. Quando a conexão volta,
`manage.py sincronizar` manda em lotes só os registros novos ou alterados
desde o último envio que a nuvem confirmou. Se a conexão cair no meio, o
próximo envio continua de onde parou; reenviar não duplica nada na nuvem.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

from django.utils import timezone

from .models import Enviado, Envio
from .pacote import ESPECIES, registros

TAMANHO_DO_LOTE = 200


class ErroEnvio(Exception):
    """A nuvem respondeu, mas recusou o lote."""


class SemConexao(ErroEnvio):
    """Não deu para falar com a nuvem. Tente de novo mais tarde."""


def resumo(dados: dict) -> str:
    texto = json.dumps(dados, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def pendentes(destino: str, tamanho: int = TAMANHO_DO_LOTE, tudo: bool = False) -> Iterator[tuple[str, list[dict]]]:
    """Lotes do que a nuvem ainda não tem, na ordem em que ela precisa receber."""
    for especie in ESPECIES:
        ja_enviados = {} if tudo else dict(
            Enviado.objects.filter(destino=destino, modelo=especie.rotulo).values_list("id_origem", "resumo")
        )
        lote = []
        for dados in registros(especie):
            if ja_enviados.get(dados["id"]) != resumo(dados):
                lote.append(dados)
            if len(lote) == tamanho:
                yield especie.rotulo, lote
                lote = []
        if lote:
            yield especie.rotulo, lote


def _marcar_enviados(destino: str, rotulo: str, lote: list[dict]) -> None:
    Enviado.objects.bulk_create(
        [Enviado(destino=destino, modelo=rotulo, id_origem=d["id"], resumo=resumo(d)) for d in lote],
        update_conflicts=True,
        unique_fields=["destino", "modelo", "id_origem"],
        update_fields=["resumo"],
    )


def postar(destino: str, token: str, corpo: dict, tempo_limite: float = 30) -> dict:
    pedido = urllib.request.Request(
        destino,
        data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {token}",
            "User-Agent": "PopRuaJud-sincronizacao",
        },
    )
    try:
        with urllib.request.urlopen(pedido, timeout=tempo_limite) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        try:
            detalhe = json.loads(erro.read().decode("utf-8")).get("erro", "")
        except (ValueError, AttributeError):
            detalhe = ""
        raise ErroEnvio(f"A nuvem recusou o lote (HTTP {erro.code}). {detalhe}".strip()) from erro
    except (urllib.error.URLError, OSError) as erro:
        motivo = getattr(erro, "reason", erro)
        raise SemConexao(f"Sem conexão com a nuvem: {motivo}") from erro


def enviar(
    destino: str,
    token: str,
    *,
    tamanho: int = TAMANHO_DO_LOTE,
    tudo: bool = False,
    enviar_lote: Callable[[str, str, dict], dict] = postar,
) -> Envio:
    """Envia os pendentes e devolve o Envio. Em caso de falha, levanta ErroEnvio.

    O histórico só guarda os envios que levaram algo ou falharam: rodar de 5 em
    5 minutos sem novidade não enche a lista.
    """
    envio = Envio(destino=destino)
    try:
        for rotulo, lote in pendentes(destino, tamanho, tudo):
            if envio.pk is None:
                envio.save()
            enviar_lote(destino, token, {"modelo": rotulo, "registros": lote})
            _marcar_enviados(destino, rotulo, lote)
            envio.registros += len(lote)
    except ErroEnvio as erro:
        envio.erro = str(erro)
        envio.save()
        raise
    if envio.pk is not None:
        envio.concluido_em = timezone.now()
        envio.save(update_fields=["registros", "concluido_em"])
    return envio
