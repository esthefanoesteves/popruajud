"""Postos de Serviços, Alimentos e Roupas no celular: identificar a pessoa (UC-08) e atender.

UC-08 identificação por face ou QR, com a conferência do operador (RF-08, RF-14, RD-04);
UC-09 entrada em Serviços; UC-10 registro de atendimento (RF-09). As entregas de Alimentos e
Roupas ficam em entregas/views.py e usam a mesma identificação.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from credenciamento.models import DadosFaciais, Pessoa
from entregas.models import EntregaRoupa
from entregas.regras import (
    estoque_de_refeicoes,
    estoque_de_roupas,
    refeicoes_do_dia,
    saldo_cota_roupas,
)
from mutirao.models import Setor
from mutirao.postos import posto_requerido

from . import sessao
from .captura import extrair_modelo, resposta_de_foto
from .models import Atendimento, Metodo, OfertaServico, Resultado
from .qr import ler_qr
from .regras import conferir as conferir_face
from .regras import identificar_por_face, pessoa_do_qr, registrar_acesso, registrar_atendimento

logger = logging.getLogger(__name__)

SETORES_DE_ATENDIMENTO = (Setor.SERVICOS, Setor.ALIMENTOS, Setor.ROUPAS)
NINGUEM_PARECIDO = (
    "Ninguém parecido entre os credenciados com foto. Peça a credencial QR "
    "ou encaminhe a pessoa ao Credenciamento."
)
QR_DE_OUTRO_LUGAR = "Esta credencial não é deste mutirão. Encaminhe a pessoa ao Credenciamento."
FACE_INDISPONIVEL = "Reconhecimento facial indisponível. Use a credencial QR."


def contexto_do_setor(posto) -> dict:
    """Estoque mostrado na tela de identificação de Alimentos e Roupas."""
    if posto.setor == Setor.ALIMENTOS:
        return {"refeicoes_estoque": estoque_de_refeicoes(posto.mutirao)}
    if posto.setor == Setor.ROUPAS:
        return {"roupas_estoque": estoque_de_roupas(posto.mutirao)}
    return {}


@posto_requerido(*SETORES_DE_ATENDIMENTO)
def atender(request):
    """Tela inicial do posto: câmera para identificar pelo rosto ou pela credencial QR."""
    modo = request.GET.get("modo")
    contexto = {
        "modo_inicial": modo if modo in ("face", "qr") else "face",
        "identificada": sessao.pessoa_identificada(request),
        **contexto_do_setor(request.posto),
    }
    return render(request, "acesso/atender.html", contexto)


@require_POST
@posto_requerido(*SETORES_DE_ATENDIMENTO)
def identificar(request):
    """Recebe a imagem da câmera e identifica pela face (1 para N) ou pelo QR. Responde em JSON."""
    arquivo = request.FILES.get("foto")
    if arquivo is None:
        return JsonResponse({"resultado": "erro", "erro": "Envie a imagem da câmera."}, status=400)
    if arquivo.size > settings.FOTO_TAMANHO_MAXIMO:
        return JsonResponse({"resultado": "erro", "erro": "A imagem passou de 5 MB."}, status=413)
    imagem = arquivo.read()
    posto, operador = request.posto, request.user

    if request.POST.get("modo") == "qr":
        try:
            texto = ler_qr(imagem)
        except Exception:
            logger.exception("Falha na leitura do QR")
            texto = None
        if not texto:
            return JsonResponse({"resultado": "sem_qr"})
        pessoa = pessoa_do_qr(texto, posto.mutirao)
        if pessoa is None:
            return JsonResponse({"resultado": "qr_invalido", "erro": QR_DE_OUTRO_LUGAR})
        acesso = registrar_acesso(
            pessoa=pessoa, posto=posto, operador=operador, metodo=Metodo.QR, resultado=Resultado.CONFIRMADO
        )
        sessao.identificar(request, pessoa, acesso)
        return JsonResponse({"resultado": "identificado", "url": reverse("acesso:pessoa")})

    modelo, erro, status = extrair_modelo(imagem)
    if modelo is None:
        if status == 503:
            return JsonResponse({"resultado": "indisponivel", "erro": FACE_INDISPONIVEL}, status=503)
        return JsonResponse({"resultado": "sem_rosto", "erro": erro}, status=422)

    resultado = identificar_por_face(modelo, posto.mutirao)
    if resultado.pessoa is not None:
        acesso = registrar_acesso(
            pessoa=resultado.pessoa, posto=posto, operador=operador, metodo=Metodo.FACE,
            resultado=Resultado.CONFIRMADO, similaridade=resultado.similaridade,
        )
        sessao.identificar(request, resultado.pessoa, acesso)
        return JsonResponse({"resultado": "identificado", "url": reverse("acesso:pessoa")})
    if resultado.candidatos:
        # RD-04: abaixo do limiar o algoritmo não decide; o operador confere a foto de referência.
        sessao.limpar(request)
        sessao.guardar(
            request,
            posto_id=posto.pk,
            candidatos=[{"id": c.pessoa_id, "s": c.similaridade} for c in resultado.candidatos],
            indice=0,
        )
        return JsonResponse({"resultado": "conferir", "url": reverse("acesso:conferir")})
    return JsonResponse({"resultado": "nao_encontrado", "erro": NINGUEM_PARECIDO})


@posto_requerido(*SETORES_DE_ATENDIMENTO)
def conferir(request):
    """RF-14: mostra a foto de referência do candidato e registra a decisão do operador."""
    dados = sessao.estado(request)
    candidatos = dados.get("candidatos") or []
    indice = dados.get("indice", 0)
    if dados.get("posto_id") != request.posto.pk or indice >= len(candidatos):
        return redirect("acesso:atender")
    atual = candidatos[indice]
    pessoa = get_object_or_404(Pessoa, pk=atual["id"], mutirao=request.posto.mutirao)

    if request.method == "POST":
        if request.POST.get("candidato") != str(pessoa.pk):
            return redirect("acesso:conferir")  # toque duplo: a decisão já foi registrada
        liberado = request.POST.get("decisao") == "sim"
        acesso = conferir_face(
            pessoa=pessoa, posto=request.posto, operador=request.user,
            similaridade=atual["s"], liberado=liberado,
        )
        if liberado:
            sessao.identificar(request, pessoa, acesso)
            return redirect("acesso:pessoa")
        if indice + 1 < len(candidatos):
            sessao.guardar(request, indice=indice + 1)
            return redirect("acesso:conferir")
        sessao.limpar(request)
        messages.warning(request, "Ninguém confirmado. Peça a credencial QR ou encaminhe ao Credenciamento.")
        return redirect(f"{reverse('acesso:atender')}?modo=qr")

    return render(request, "acesso/conferir.html", {
        "pessoa": pessoa,
        "numero": indice + 1,
        "total": len(candidatos),
    })


@posto_requerido(*SETORES_DE_ATENDIMENTO)
def foto(request, pk):
    """Foto de referência: só da pessoa identificada ou dos candidatos da conferência desta sessão."""
    if pk not in sessao.fotos_permitidas(request):
        return HttpResponse(status=404)
    dados = get_object_or_404(DadosFaciais, pessoa_id=pk, pessoa__mutirao=request.posto.mutirao)
    return resposta_de_foto(dados.obter_foto())


@posto_requerido(*SETORES_DE_ATENDIMENTO)
def pessoa(request):
    """A pessoa identificada e o que o setor do posto oferece a ela."""
    atual = sessao.pessoa_identificada(request)
    if atual is None:
        messages.info(request, "Identifique a pessoa pelo rosto ou pela credencial QR.")
        return redirect("acesso:atender")
    posto = request.posto
    dados = sessao.estado(request)
    contexto = {
        "pessoa": atual,
        "tem_foto": DadosFaciais.objects.filter(pessoa=atual).exists(),
        "metodo": dados.get("metodo", ""),
        "conferido": dados.get("conferido", False),
    }
    if posto.setor == Setor.SERVICOS:
        ofertas = list(
            OfertaServico.objects.validas().filter(mutirao=posto.mutirao)
            .select_related("servico", "instituicao").order_by("servico__nome", "instituicao__nome")
        )
        desejados = set(atual.servicos_desejados.values_list("pk", flat=True))
        contexto.update(
            ofertas_desejadas=[o for o in ofertas if o.servico_id in desejados],
            outras_ofertas=[o for o in ofertas if o.servico_id not in desejados],
            atendimentos_hoje=Atendimento.objects.filter(
                pessoa=atual, registrado_em__date=timezone.localdate()
            ).select_related("oferta__servico", "oferta__instituicao").order_by("registrado_em"),
        )
    elif posto.setor == Setor.ALIMENTOS:
        contexto["refeicoes"] = refeicoes_do_dia(atual)
    elif posto.setor == Setor.ROUPAS:
        restante = saldo_cota_roupas(atual)
        estoque = estoque_de_roupas(posto.mutirao)
        for item in estoque:
            item["opcoes"] = list(range(1, min(restante, item["saldo"]) + 1))
        contexto.update(
            restante=restante,
            cota=atual.mutirao.cota_roupas_pessoa,
            estoque=estoque,
            retiradas=EntregaRoupa.objects.filter(pessoa=atual).order_by("registrado_em"),
        )
    return render(request, "acesso/pessoa.html", contexto)


@require_POST
@posto_requerido(*SETORES_DE_ATENDIMENTO)
def proxima(request):
    sessao.limpar(request)
    return redirect("acesso:atender")


@require_POST
@posto_requerido(Setor.SERVICOS)
def atendimento(request):
    """UC-10: um toque registra o serviço prestado à pessoa identificada."""
    atual = sessao.pessoa_identificada(request)
    if atual is None:
        messages.error(request, "Identifique a pessoa de novo antes de registrar o atendimento.")
        return redirect("acesso:atender")
    oferta = (
        OfertaServico.objects.filter(pk=request.POST.get("oferta") or 0, mutirao=request.posto.mutirao)
        .select_related("servico", "instituicao").first()
    )
    if oferta is None:
        messages.error(request, "Serviço não encontrado neste mutirão.")
        return redirect("acesso:pessoa")
    try:
        registro = registrar_atendimento(pessoa=atual, oferta=oferta, posto=request.posto, operador=request.user)
    except ValidationError as erro:
        messages.error(request, erro.messages[0])
        return redirect("acesso:pessoa")
    if registro.repetido:
        hora = timezone.localtime(registro.atendimento.registrado_em)
        messages.warning(request, f"{oferta.servico} já estava registrado às {hora:%H:%M}. Não contou de novo.")
    else:
        messages.success(
            request, f"Atendimento registrado: {oferta.servico} · {oferta.instituicao}.", extra_tags="resultado"
        )
    return redirect("acesso:pessoa")
