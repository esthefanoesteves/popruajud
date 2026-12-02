"""Na nuvem: recebe os lotes enviados pelos servidores dos mutirões (RNF-04)."""

import hmac
import json
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .pacote import ErroSincronizacao, aplicar

log = logging.getLogger(__name__)


def _origem(request) -> str | None:
    """Qual servidor de mutirão enviou, pelo token. A origem nunca vem do corpo."""
    tipo, _, recebido = request.headers.get("Authorization", "").partition(" ")
    if tipo != "Bearer" or not recebido:
        return None
    for origem, token in settings.SINCRONIZACAO_ORIGENS.items():
        if token and hmac.compare_digest(recebido.encode(), token.encode()):
            return origem
    return None


def _erro(mensagem: str, status: int) -> JsonResponse:
    return JsonResponse({"ok": False, "erro": mensagem}, status=status)


@csrf_exempt
@require_POST
def receber(request):
    if not settings.SINCRONIZACAO_ORIGENS:
        raise Http404("Este servidor não recebe sincronização.")
    origem = _origem(request)
    if origem is None:
        return _erro("Token inválido.", 403)
    try:
        corpo = json.loads(request.body)
    except ValueError:
        return _erro("O corpo precisa ser JSON.", 400)
    modelo = corpo.get("modelo") if isinstance(corpo, dict) else None
    lote = corpo.get("registros") if isinstance(corpo, dict) else None
    if not isinstance(modelo, str) or not isinstance(lote, list) or not all(isinstance(r, dict) for r in lote):
        return _erro("Envie {modelo, registros: [...]}.", 400)
    try:
        contagem = aplicar(origem, modelo, lote)
    except (ErroSincronizacao, ValidationError, ValueError, TypeError, DatabaseError) as erro:
        log.warning("Lote recusado de %s (%s): %s", origem, modelo, erro)
        return _erro(str(erro), 400)
    log.info("Lote de %s (%s): %s", origem, modelo, contagem)
    return JsonResponse({"ok": True, **contagem})
