"""Envio dos retratos do servidor local para a nuvem (RNF-04, desenho aprovado em 21/10/2026).

A cada 5 minutos o servidor local monta um retrato completo dos números do mutirão e envia por
HTTPS, com uma chave de acesso. Sem internet, tenta de novo no ciclo seguinte; como cada retrato
é completo, vale sempre o mais recente.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from mutirao.postos import postos_em_andamento

from .indicadores import montar_retrato
from .models import EnvioRetrato

TEMPO_LIMITE = 10  # segundos


def nuvem_configurada() -> bool:
    return bool(settings.NUVEM_URL and settings.NUVEM_CHAVE)


def enviar_retrato(mutirao) -> tuple[bool, str]:
    """Envia o retrato de um mutirão. Devolve (deu certo, mensagem) e guarda a situação do envio."""
    estado, _ = EnvioRetrato.objects.get_or_create(mutirao=mutirao)
    agora = timezone.now()
    estado.tentativa_em = agora
    if not nuvem_configurada():
        estado.erro = "Nuvem não configurada (NUVEM_URL e NUVEM_CHAVE)."
        estado.save()
        return False, estado.erro
    corpo = json.dumps(montar_retrato(mutirao, agora), cls=DjangoJSONEncoder).encode("utf-8")
    pedido = urllib.request.Request(
        settings.NUVEM_URL,
        data=corpo,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.NUVEM_CHAVE}"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:
            status = resposta.status
    except urllib.error.HTTPError as erro:
        mensagem = f"A nuvem recusou o retrato (HTTP {erro.code})."
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        motivo = getattr(erro, "reason", erro)
        mensagem = f"Sem conexão com a nuvem ({motivo}). Nova tentativa no próximo ciclo."
    else:
        if 200 <= status < 300:
            estado.sucesso_em = agora
            estado.erro = ""
            estado.save()
            return True, f"Retrato enviado às {timezone.localtime(agora):%H:%M}."
        mensagem = f"A nuvem respondeu HTTP {status}."
    estado.erro = mensagem[:300]
    estado.save()
    return False, estado.erro


def mutiroes_para_enviar():
    """Mutirões em andamento: os que têm postos valendo hoje."""
    from mutirao.models import Mutirao

    ids = postos_em_andamento().values_list("mutirao_id", flat=True).distinct()
    return Mutirao.objects.filter(pk__in=ids)
