"""Variáveis comuns aos templates das telas do celular."""


def posto_atual(request):
    """O posto validado pelo decorador posto_requerido (mutirao/postos.py), para o topo das telas."""
    return {"posto_atual": getattr(request, "posto", None)}
