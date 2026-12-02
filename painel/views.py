"""Telas da coordenação no painel administrativo e na nuvem.

UC-15 painel em tempo real (RF-15), UC-16 relatório final do CNJ (RF-16) e o envio do retrato à
nuvem (RNF-04). Na nuvem (MODO_NUVEM=1), as mesmas telas saem do último retrato recebido, sem edição.
"""

from __future__ import annotations

import csv
import hmac
import json
from datetime import date
from functools import wraps

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from auditoria.models import registrar
from mutirao.models import Mutirao

from .grafico import colunas_empilhadas
from .indicadores import SERIES_POR_HORA, dia_padrao, dias_do_mutirao, numeros_do_dia, relatorio_final
from .models import EnvioRetrato, Retrato
from .nuvem import enviar_retrato, nuvem_configurada

INTERVALO_ATUALIZACAO = 30  # segundos


def ver_painel(view):
    """Painel administrativo, com a permissão de ver o painel (perfil Coordenação)."""

    @staff_member_required
    @wraps(view)
    def envolvida(request, *args, **kwargs):
        if not request.user.has_perm("painel.ver_painel"):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return envolvida


def _contexto(request, titulo: str, **extra) -> dict:
    return {**admin.site.each_context(request), "title": titulo, **extra}


def _contexto_numeros(numeros: dict) -> dict:
    return {
        "numeros": numeros,
        "grafico": colunas_empilhadas(numeros["por_hora"], SERIES_POR_HORA),
        "series": [{"numero": i + 1, "rotulo": rotulo} for i, (_, rotulo) in enumerate(SERIES_POR_HORA)],
        "chaves_series": [chave for chave, _ in SERIES_POR_HORA],
    }


def _em_andamento(mutirao, hoje: date) -> bool:
    return mutirao.data_inicio <= hoje <= mutirao.data_fim and not mutirao.encerrado_em


# ---------- Servidor local ----------


@ver_painel
def lista(request):
    hoje = timezone.localdate()
    mutiroes = list(Mutirao.objects.order_by("-data_inicio"))
    andamento = [m for m in mutiroes if _em_andamento(m, hoje)]
    if len(andamento) == 1 and not request.GET.get("todos"):
        return redirect("painel:painel", pk=andamento[0].pk)
    return render(request, "painel/lista.html", _contexto(
        request, "Painel do mutirão", mutiroes=mutiroes, andamento={m.pk for m in andamento},
    ))


@ver_painel
def painel(request, pk):
    """UC-15: números do dia, atualizados a cada 30 segundos sem recarregar a página."""
    mutirao = get_object_or_404(Mutirao, pk=pk)
    dias = dias_do_mutirao(mutirao)
    dia = parse_date(request.GET.get("dia") or "") or dia_padrao(mutirao)
    if dia not in dias:
        dia = dia_padrao(mutirao)
    agora = timezone.now()
    contexto = _contexto(
        request, f"Painel · {mutirao.nome}",
        mutirao=mutirao, dia=dia, dias=dias, agora=agora,
        ao_vivo=dia == timezone.localdate() and not mutirao.encerrado_em,
        intervalo=INTERVALO_ATUALIZACAO,
        envio=EnvioRetrato.objects.filter(mutirao=mutirao).first(),
        nuvem=nuvem_configurada(),
        **_contexto_numeros(numeros_do_dia(mutirao, dia, agora)),
    )
    if request.GET.get("parcial"):
        return render(request, "painel/_numeros.html", contexto)
    return render(request, "painel/painel.html", contexto)


def _resposta_csv(nome: str, relatorio: dict, titulo: str) -> HttpResponse:
    """CSV com ponto e vírgula e BOM, para abrir direto no Excel em português."""
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    resposta.write("﻿")
    saida = csv.writer(resposta, delimiter=";")
    saida.writerow(["Relatório final do mutirão", titulo])
    saida.writerow([])
    saida.writerow(["Indicador do CNJ", "Total"])
    for item in relatorio["cnj"]:
        saida.writerow([item["nome"], item["total"]])
    saida.writerow(["Total dos 15 indicadores", relatorio["total_cnj"]])
    saida.writerow([])
    saida.writerow(["Totais do mutirão", ""])
    for rotulo, chave in [
        ("Pessoas credenciadas", "credenciados"), ("Com foto", "com_foto"), ("Sem foto (credencial QR)", "sem_foto"),
        ("Atendimentos em Serviços", "atendimentos"), ("Atendimentos sem indicador do CNJ", "atendimentos_sem_indicador"),
        ("Cafés da manhã entregues", "cafes"), ("Almoços entregues", "almocos"), ("Peças de roupa entregues", "pecas"),
    ]:
        saida.writerow([rotulo, relatorio[chave]])
    for item in relatorio["prioridades"]:
        saida.writerow([f"Prioridade: {item['nome']}", item["total"]])
    saida.writerow([])
    saida.writerow(["Dia", "Credenciados", "Atendimentos", "Refeições", "Peças de roupa"])
    for linha in relatorio["por_dia"]:
        saida.writerow([linha["dia"], linha["credenciados"], linha["atendimentos"], linha["refeicoes"], linha["pecas"]])
    saida.writerow([])
    saida.writerow(["Instituição", "Atendimentos"])
    for linha in relatorio["por_instituicao"]:
        saida.writerow([linha["instituicao"], linha["total"]])
    return resposta


@ver_painel
def relatorio(request, pk):
    """UC-16: relatório final com os 15 indicadores do CNJ (RD-07), para imprimir ou baixar em CSV."""
    mutirao = get_object_or_404(Mutirao, pk=pk)
    dados = relatorio_final(mutirao)
    if request.GET.get("formato") == "csv":
        registrar(request.user, "relatorio_cnj_csv", mutirao)
        return _resposta_csv(f"relatorio-cnj-{mutirao.pk}.csv", dados, mutirao.nome)
    return render(request, "painel/relatorio.html", _contexto(
        request, f"Relatório final · {mutirao.nome}",
        mutirao=mutirao, relatorio=dados, gerado_em=timezone.now(), fonte="local",
    ))


@require_POST
@ver_painel
def enviar(request, pk):
    """Botão "Enviar agora": força o envio do retrato à nuvem."""
    mutirao = get_object_or_404(Mutirao, pk=pk)
    ok, mensagem = enviar_retrato(mutirao)
    (messages.success if ok else messages.warning)(request, mensagem)
    return redirect("painel:painel", pk=mutirao.pk)


# ---------- Nuvem (MODO_NUVEM=1) ----------


def _retrato_valido(dados) -> bool:
    try:
        return (
            dados["versao"] == 1
            and isinstance(dados["origem"], str) and dados["origem"]
            and isinstance(dados["mutirao"]["id"], int)
            and isinstance(dados["mutirao"]["nome"], str)
            and parse_datetime(dados["gerado_em"]) is not None
            and isinstance(dados["painel"], dict)
            and isinstance(dados["relatorio"], dict)
        )
    except (KeyError, TypeError):
        return False


@csrf_exempt
@require_POST
def receber_retrato(request):
    """Recebe o retrato do servidor local. Autenticado pela chave de acesso (Authorization: Bearer)."""
    esperado = f"Bearer {settings.NUVEM_CHAVE}"
    if not settings.NUVEM_CHAVE or not hmac.compare_digest(request.headers.get("Authorization", ""), esperado):
        return JsonResponse({"erro": "Chave de acesso inválida."}, status=401)
    try:
        dados = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"erro": "JSON inválido."}, status=400)
    if not _retrato_valido(dados):
        return JsonResponse({"erro": "Retrato incompleto."}, status=400)
    gerado_em = parse_datetime(dados["gerado_em"])
    atual = Retrato.objects.filter(origem=dados["origem"], mutirao_origem=dados["mutirao"]["id"]).first()
    if atual is not None and atual.gerado_em >= gerado_em:
        return JsonResponse({"ok": True, "ignorado": "Já existe um retrato mais novo."})
    Retrato.objects.update_or_create(
        origem=dados["origem"][:80],
        mutirao_origem=dados["mutirao"]["id"],
        defaults={"mutirao_nome": dados["mutirao"]["nome"][:120], "gerado_em": gerado_em, "dados": dados},
    )
    return JsonResponse({"ok": True})


@ver_painel
def nuvem_lista(request):
    retratos = Retrato.objects.order_by("-gerado_em")
    return render(request, "painel/nuvem_lista.html", _contexto(request, "Retratos recebidos", retratos=retratos))


@ver_painel
def nuvem_painel(request, pk):
    retrato = get_object_or_404(Retrato, pk=pk)
    contexto = _contexto(
        request, f"Painel · {retrato.mutirao_nome}",
        retrato=retrato, mutirao=retrato.dados["mutirao"], gerado_em=parse_datetime(retrato.dados["gerado_em"]),
        ao_vivo=True, intervalo=INTERVALO_ATUALIZACAO, fonte="nuvem",
        **_contexto_numeros(retrato.dados["painel"]),
    )
    if request.GET.get("parcial"):
        return render(request, "painel/_numeros.html", contexto)
    return render(request, "painel/nuvem_painel.html", contexto)


@ver_painel
def nuvem_relatorio(request, pk):
    retrato = get_object_or_404(Retrato, pk=pk)
    dados = retrato.dados["relatorio"]
    if request.GET.get("formato") == "csv":
        return _resposta_csv(f"relatorio-cnj-{retrato.pk}.csv", dados, retrato.mutirao_nome)
    return render(request, "painel/relatorio.html", _contexto(
        request, f"Relatório final · {retrato.mutirao_nome}",
        mutirao=retrato.dados["mutirao"], relatorio=dados,
        gerado_em=parse_datetime(retrato.dados["gerado_em"]), fonte="nuvem", retrato=retrato,
    ))
