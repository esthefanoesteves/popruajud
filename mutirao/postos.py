"""Postos nas telas do celular (UC-01, RF-01): quem vê qual posto e o posto escolhido na sessão.

Cada setor exige uma permissão do Django; os grupos recebem as permissões em mutirao/perfis.py.
"""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .models import Posto, Setor

PERMISSAO_DO_SETOR = {
    Setor.CREDENCIAMENTO: "credenciamento.add_pessoa",
    Setor.SERVICOS: "acesso.add_atendimento",
    Setor.ALIMENTOS: "entregas.add_entregarefeicao",
    Setor.ROUPAS: "entregas.add_entregaroupa",
}

CHAVE_POSTO = "posto_id"
# Estado de trabalho de um posto, apagado ao trocar de posto.
CHAVES_DE_TRABALHO = ("credenciamento_parecidos", "credenciamento_pronto", "atender")

SESSAO_EXPIRADA = "Sua sessão expirou. Entre de novo."
ESCOLHA_O_POSTO = "Escolha o posto de novo."


def postos_em_andamento():
    """Postos ativos dos mutirões em andamento: hoje entre o início e o fim, sem encerramento."""
    hoje = timezone.localdate()
    return Posto.objects.filter(
        ativo=True,
        mutirao__encerrado_em__isnull=True,
        mutirao__data_inicio__lte=hoje,
        mutirao__data_fim__gte=hoje,
    ).select_related("mutirao")


def pode_usar(usuario, posto) -> bool:
    return usuario.has_perm(PERMISSAO_DO_SETOR[posto.setor])


def postos_disponiveis(usuario) -> list[Posto]:
    """Só os setores para os quais o operador tem a permissão. O superusuário vê todos."""
    return [posto for posto in postos_em_andamento() if pode_usar(usuario, posto)]


def posto_da_sessao(request) -> Posto | None:
    """O posto escolhido, se ainda vale. Posto desativado ou mutirão encerrado saem da sessão."""
    pk = request.session.get(CHAVE_POSTO)
    if not pk:
        return None
    posto = postos_em_andamento().filter(pk=pk).first()
    if posto is None or not pode_usar(request.user, posto):
        trocar_posto(request, None)
        return None
    return posto


def trocar_posto(request, posto: Posto | None) -> None:
    for chave in CHAVES_DE_TRABALHO:
        request.session.pop(chave, None)
    if posto is None:
        request.session.pop(CHAVE_POSTO, None)
    else:
        request.session[CHAVE_POSTO] = posto.pk


def url_do_posto(posto: Posto) -> str:
    if posto.setor == Setor.CREDENCIAMENTO:
        return reverse("credenciamento:pagina")
    return reverse("acesso:atender")


def quer_json(request) -> bool:
    """Pedidos feitos pelo JavaScript das telas (fetch) recebem JSON em vez de redirecionamento."""
    return request.headers.get("X-Requested-With") == "fetch" or "application/json" in request.headers.get(
        "Accept", ""
    )


def posto_requerido(*setores):
    """Exige login e um posto válido na sessão, de um dos setores dados. Põe o posto em request.posto."""

    def decorador(view):
        @wraps(view)
        def envolvida(request, *args, **kwargs):
            if not request.user.is_authenticated:
                if quer_json(request):
                    return JsonResponse({"erro": SESSAO_EXPIRADA, "entrar": reverse("entrar")}, status=401)
                return redirect_to_login(request.get_full_path())
            posto = posto_da_sessao(request)
            if posto is None or (setores and posto.setor not in setores):
                if quer_json(request):
                    return JsonResponse(
                        {"erro": ESCOLHA_O_POSTO, "redirecionar": reverse("escolher_posto")}, status=409
                    )
                return redirect("escolher_posto")
            request.posto = posto
            return view(request, *args, **kwargs)

        return envolvida

    return decorador
