"""Variáveis comuns aos templates."""

from django.conf import settings


def modo_nuvem(request):
    """RNF-04: a mesma aplicação roda na nuvem só para receber retratos e mostrar painel e relatório."""
    return {"modo_nuvem": settings.MODO_NUVEM}


def posto_atual(request):
    """O posto validado pelo decorador posto_requerido (mutirao/postos.py), para o topo das telas."""
    return {"posto_atual": getattr(request, "posto", None)}
