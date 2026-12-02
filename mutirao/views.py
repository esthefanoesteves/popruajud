"""Entrada nas telas do celular (UC-01): início e escolha do posto."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .postos import posto_da_sessao, postos_disponiveis, trocar_posto, url_do_posto


@login_required
def inicio(request):
    """Sem posto, vai para a escolha; com posto, para a tela dele. A coordenação usa /admin/."""
    posto = posto_da_sessao(request)
    if posto is not None:
        return redirect(url_do_posto(posto))
    return redirect("escolher_posto")


@login_required
def escolher_posto(request):
    postos = postos_disponiveis(request.user)
    if request.method == "POST":
        escolhido = next((p for p in postos if str(p.pk) == request.POST.get("posto")), None)
        if escolhido is not None:
            trocar_posto(request, escolhido)
            return redirect(url_do_posto(escolhido))
        messages.error(request, "Esse posto não está disponível. Escolha outro.")
    elif len(postos) == 1 and not request.GET.get("trocar"):
        # RNF-06: com um só posto possível, ele é escolhido sozinho.
        trocar_posto(request, postos[0])
        return redirect(url_do_posto(postos[0]))

    grupos: dict = {}
    for posto in postos:
        grupos.setdefault(posto.mutirao, []).append(posto)
    return render(
        request,
        "mutirao/escolher_posto.html",
        {"grupos": grupos, "atual": posto_da_sessao(request)},
    )
