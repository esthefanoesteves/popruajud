"""Telas da coordenação: mutirões, painel em tempo real (RF-15), relatório final
(RF-16) e encerramento com eliminação dos dados faciais (RF-18)."""

import csv
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from credenciamento.models import DadosFaciais

from . import indicadores
from .models import Mutirao
from .servicos import encerrar as encerrar_mutirao


@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def lista(request):
    mutiroes = Mutirao.objects.annotate(total_pessoas=Count("pessoas")).order_by("-data_inicio")
    return render(request, "mutirao/lista.html", {"mutiroes": mutiroes})


@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def painel_atual(request):
    mutirao = Mutirao.objects.atual()
    if mutirao is None:
        messages.info(request, "Nenhum mutirão aberto agora. Escolha um mutirão para ver os números.")
        return redirect("mutirao:lista")
    return redirect("mutirao:painel", pk=mutirao.pk)


@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def relatorio_atual(request):
    mutirao = Mutirao.objects.atual() or Mutirao.objects.order_by("-data_inicio").first()
    if mutirao is None:
        messages.info(request, "Nenhum mutirão cadastrado ainda.")
        return redirect("mutirao:lista")
    return redirect("mutirao:relatorio", pk=mutirao.pk)


def _dia_escolhido(request, mutirao) -> date | None:
    valor = request.GET.get("dia")
    if valor == "todos":
        return None
    dias = indicadores.dias_do_mutirao(mutirao)
    if valor:
        try:
            escolhido = date.fromisoformat(valor)
        except ValueError:
            escolhido = None
        if escolhido in dias:
            return escolhido
    hoje = timezone.localdate()
    if hoje in dias:
        return hoje
    return None if hoje > mutirao.data_fim else mutirao.data_inicio


@never_cache
@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def painel(request, pk):
    mutirao = get_object_or_404(Mutirao, pk=pk)
    dia = _dia_escolhido(request, mutirao)
    contexto = {
        "mutirao": mutirao,
        "dia": dia,
        "dias": indicadores.dias_do_mutirao(mutirao),
        "hoje": timezone.localdate(),
        "atualizado": timezone.localtime(),
        **indicadores.painel(mutirao, dia),
    }
    modelo = "mutirao/_painel.html" if request.GET.get("parcial") else "mutirao/painel.html"
    return render(request, modelo, contexto)


@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def relatorio(request, pk):
    mutirao = get_object_or_404(Mutirao, pk=pk)
    return render(
        request, "mutirao/relatorio.html",
        {"mutirao": mutirao, "gerado": timezone.localtime(), **indicadores.relatorio(mutirao)},
    )


@login_required
@permission_required("mutirao.view_mutirao", raise_exception=True)
def relatorio_csv(request, pk):
    mutirao = get_object_or_404(Mutirao, pk=pk)
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="relatorio-mutirao-{mutirao.pk}.csv"'
    resposta.write("﻿")  # BOM: o Excel abre os acentos certos
    escritor = csv.writer(resposta, delimiter=";")
    escritor.writerow(("Seção", "Indicador", "Valor"))
    escritor.writerows(indicadores.linhas_csv(mutirao, indicadores.relatorio(mutirao)))
    return resposta


@login_required
@permission_required("mutirao.change_mutirao", raise_exception=True)
def encerrar(request, pk):
    mutirao = get_object_or_404(Mutirao, pk=pk)
    if not mutirao.aberto:
        messages.info(request, f"O mutirão {mutirao} já foi encerrado.")
        return redirect("mutirao:relatorio", pk=mutirao.pk)
    if request.method == "POST":
        if request.POST.get("confirmo") != "sim":
            messages.error(request, "Marque a confirmação para encerrar.")
        else:
            eliminados = encerrar_mutirao(mutirao, request.user)
            messages.success(
                request,
                f"Mutirão encerrado. Dados faciais eliminados de {eliminados} pessoa{'s' if eliminados != 1 else ''}.",
            )
            return redirect("mutirao:relatorio", pk=mutirao.pk)
    return render(
        request, "mutirao/encerrar.html",
        {
            "mutirao": mutirao,
            "pessoas": mutirao.pessoas.count(),
            "dados_faciais": DadosFaciais.objects.filter(pessoa__mutirao=mutirao).count(),
        },
    )
