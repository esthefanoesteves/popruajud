"""Postos de Alimentos e Roupas no celular (UC-11 a UC-14).

Entregar refeição e roupa exige a pessoa identificada pela face ou pelo QR neste posto
(acesso/sessao.py). Recebimentos e doações não passam por face nem QR: quem entrega é
fornecedor ou doador, não pessoa credenciada.
"""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from acesso import sessao
from mutirao.models import Setor
from mutirao.postos import posto_requerido

from .forms import PECAS_COMUNS, TAMANHOS_COMUNS, DoacaoForm, RecebimentoForm
from .models import DoacaoRoupa, RecebimentoRefeicao, TipoRefeicao
from .regras import (
    CotaExcedida,
    SemEstoque,
    entregar_refeicao,
    entregar_roupa_do_estoque,
    registrar_doacao,
    registrar_recebimento,
)


def _identificada_ou_volta(request):
    pessoa = sessao.pessoa_identificada(request)
    if pessoa is None:
        messages.error(request, "Identifique a pessoa de novo pelo rosto ou pela credencial QR.")
    return pessoa


@require_POST
@posto_requerido(Setor.ALIMENTOS)
def refeicao(request):
    """UC-11 (RF-10): um toque entrega café ou almoço; a segunda retirada no dia é bloqueada."""
    pessoa = _identificada_ou_volta(request)
    if pessoa is None:
        return redirect("acesso:atender")
    tipo = request.POST.get("tipo")
    if tipo not in TipoRefeicao.values:
        messages.error(request, "Escolha café da manhã ou almoço.")
        return redirect("acesso:pessoa")
    try:
        entregar_refeicao(pessoa, tipo, request.posto, request.user)
    except CotaExcedida as bloqueio:
        ultima = bloqueio.ultima_entrega
        detalhe = ""
        if ultima is not None:
            detalhe = f" Retirou às {timezone.localtime(ultima.registrado_em):%H:%M} no posto {ultima.posto.nome}."
        messages.error(request, f"{bloqueio}{detalhe} Segunda retirada bloqueada.", extra_tags="resultado")
        return redirect("acesso:pessoa")
    messages.success(request, f"{TipoRefeicao(tipo).label} entregue para {pessoa.nome_exibicao}.", extra_tags="resultado")
    return redirect("acesso:pessoa")


@require_POST
@posto_requerido(Setor.ROUPAS)
def roupa(request):
    """UC-12 (RF-12): entrega a peça escolhida, dentro da cota da pessoa e do estoque."""
    pessoa = _identificada_ou_volta(request)
    if pessoa is None:
        return redirect("acesso:atender")
    tipo_peca = request.POST.get("tipo_peca", "")
    tamanho = request.POST.get("tamanho", "")
    try:
        quantidade = int(request.POST.get("quantidade", "1"))
    except ValueError:
        quantidade = 1
    try:
        entregar_roupa_do_estoque(pessoa, tipo_peca, tamanho, request.posto, request.user, quantidade)
    except CotaExcedida as bloqueio:
        messages.error(request, str(bloqueio), extra_tags="resultado")
        return redirect("acesso:pessoa")
    except (SemEstoque, ValueError) as erro:
        messages.error(request, str(erro))
        return redirect("acesso:pessoa")
    pecas = "peça" if quantidade == 1 else "peças"
    messages.success(request, f"Entregue: {quantidade} {pecas} de {tipo_peca} {tamanho}.", extra_tags="resultado")
    return redirect("acesso:pessoa")


@posto_requerido(Setor.ALIMENTOS)
def recebimento(request):
    """UC-13 (RF-11): refeições recebidas do fornecedor."""
    form = RecebimentoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        dados = form.cleaned_data
        registrar_recebimento(mutirao=request.posto.mutirao, operador=request.user, posto=request.posto, **dados)
        messages.success(
            request, f"Recebimento registrado: {dados['quantidade']} {TipoRefeicao(dados['tipo']).label.lower()} "
            f"de {dados['fornecedor']}."
        )
        return redirect("acesso:atender")
    fornecedores = (
        RecebimentoRefeicao.objects.filter(mutirao=request.posto.mutirao)
        .values_list("fornecedor", flat=True).distinct().order_by("fornecedor")
    )
    return render(request, "entregas/recebimento.html", {"form": form, "fornecedores": fornecedores})


@posto_requerido(Setor.ROUPAS)
def doacao(request):
    """UC-14 (RF-13): peças doadas por doador, tipo e tamanho."""
    form = DoacaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        doacao = registrar_doacao(
            mutirao=request.posto.mutirao, operador=request.user, posto=request.posto, **form.cleaned_data
        )
        messages.success(
            request, f"Doação registrada: {doacao.quantidade} {doacao.tipo_peca} {doacao.tamanho} de {doacao.doador}."
        )
        return redirect("acesso:atender")
    anteriores = DoacaoRoupa.objects.filter(mutirao=request.posto.mutirao)
    return render(request, "entregas/doacao.html", {
        "form": form,
        "doadores": anteriores.values_list("doador", flat=True).distinct().order_by("doador"),
        "pecas": sorted(set(PECAS_COMUNS) | set(anteriores.values_list("tipo_peca", flat=True))),
        "tamanhos": TAMANHOS_COMUNS,
    })
