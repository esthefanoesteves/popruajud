"""Telas do credenciamento pelo celular (UC-06) e a credencial QR para impressão (UC-07)."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from acesso.captura import extrair_modelo, resposta_de_foto
from acesso.models import Servico
from mutirao.models import Setor
from mutirao.postos import posto_requerido

from .credencial import svg_do_qr
from .forms import CredenciamentoForm
from .models import DadosFaciais, Pessoa, Prioridade
from .regras import confirmar_duplicidade, credenciar, parecidos

SESSAO_PARECIDOS = "credenciamento_parecidos"
SESSAO_PRONTO = "credenciamento_pronto"


@posto_requerido(Setor.CREDENCIAMENTO)
def pagina(request):
    """As cinco etapas numa página só (GET) e a gravação final (POST, por fetch)."""
    if request.method == "POST":
        return _gravar(request)
    request.session.pop(SESSAO_PARECIDOS, None)
    contexto = {
        "servicos": Servico.objects.oferecidos_em(request.posto.mutirao),
        "prioridades": Prioridade.choices,
        "codigo_envio": uuid.uuid4().hex,
        "tamanho_maximo": settings.FOTO_TAMANHO_MAXIMO,
    }
    return render(request, "credenciamento/pagina.html", contexto)


def _erros(form, status=400):
    return JsonResponse(
        {"ok": False, "etapa": form.etapa_do_primeiro_erro(), "erros": form.errors.get_json_data()},
        status=status,
    )


def _gravar(request):
    posto = request.posto
    form = CredenciamentoForm(request.POST, request.FILES, mutirao=posto.mutirao)
    if not form.is_valid():
        return _erros(form)
    dados = form.cleaned_data

    foto = modelo = None
    if dados["foto"]:
        foto = dados["foto"].read()
        # O sistema nunca aceita um modelo facial vindo do navegador: extrai de novo aqui.
        modelo, erro, status = extrair_modelo(foto)
        if modelo is None:
            form.add_error("foto", erro)
            return _erros(form, status=status)

    checados = request.session.get(SESSAO_PARECIDOS, {})
    ids_descartados = [i for i in request.POST.getlist("parecidos_descartados") if i in checados]
    descartados = Pessoa.objects.filter(pk__in=ids_descartados, mutirao=posto.mutirao)

    pessoa = credenciar(
        posto=posto,
        operador=request.user,
        codigo_envio=dados["codigo_envio"],
        consentiu=dados["consentiu"],
        nome=dados["nome"],
        nome_social=dados["nome_social"],
        data_nascimento=dados["data_nascimento"],
        documento=dados["documento"],
        prioridade=dados["prioridade"],
        servicos=dados["servicos"],
        foto=foto,
        modelo=modelo,
        parecidos_descartados=descartados,
    )
    request.session.pop(SESSAO_PARECIDOS, None)
    request.session[SESSAO_PRONTO] = {"pessoa_id": pessoa.pk, "existente": False}
    return JsonResponse({"ok": True, "pronto_url": reverse("credenciamento:pronto")})


@require_POST
@posto_requerido(Setor.CREDENCIAMENTO)
def checar_foto(request):
    """Etapa 2: acha o rosto e procura credenciados parecidos no mesmo mutirão. Não grava nada."""
    arquivo = request.FILES.get("foto")
    if arquivo is None:
        return JsonResponse({"erro": "Tire a foto antes de continuar."}, status=400)
    if arquivo.size > settings.FOTO_TAMANHO_MAXIMO:
        return JsonResponse({"erro": "A foto passou de 5 MB. Tire outra."}, status=413)
    modelo, erro, status = extrair_modelo(arquivo.read())
    if modelo is None:
        return JsonResponse({"erro": erro}, status=status)

    achados = parecidos(modelo, request.posto.mutirao)
    # A sessão guarda só os ids e a similaridade, nunca a foto.
    request.session[SESSAO_PARECIDOS] = {str(p.pessoa_id): p.similaridade for p in achados}
    pessoas = Pessoa.objects.in_bulk([p.pessoa_id for p in achados])
    return JsonResponse({
        "rosto": True,
        "parecidos": [
            {
                "id": p.pessoa_id,
                "credencial": pessoas[p.pessoa_id].credencial,
                "nome": pessoas[p.pessoa_id].nome_exibicao,
                "prioridade": pessoas[p.pessoa_id].get_prioridade_display(),
                "foto_url": reverse("credenciamento:foto", args=[p.pessoa_id]),
            }
            for p in achados
        ],
    })


@posto_requerido(Setor.CREDENCIAMENTO)
def foto_parecido(request, pk):
    """Foto de referência, só de quem apareceu como parecido na última checagem desta sessão."""
    if str(pk) not in request.session.get(SESSAO_PARECIDOS, {}):
        return HttpResponse(status=404)
    dados = get_object_or_404(DadosFaciais, pessoa_id=pk, pessoa__mutirao=request.posto.mutirao)
    return resposta_de_foto(dados.obter_foto())


@require_POST
@posto_requerido(Setor.CREDENCIAMENTO)
def mesma_pessoa(request, pk):
    """UC-06 A2: "É a mesma pessoa". Nada é criado; a tela Pronto mostra a credencial que já existe."""
    checados = request.session.get(SESSAO_PARECIDOS, {})
    if str(pk) not in checados:
        return JsonResponse({"erro": "Tire a foto de novo."}, status=404)
    pessoa = get_object_or_404(Pessoa, pk=pk, mutirao=request.posto.mutirao)
    confirmar_duplicidade(pessoa, request.posto, request.user, checados[str(pk)])
    request.session.pop(SESSAO_PARECIDOS, None)
    request.session[SESSAO_PRONTO] = {"pessoa_id": pessoa.pk, "existente": True}
    return JsonResponse({"ok": True, "pronto_url": reverse("credenciamento:pronto")})


def _pessoa_pronta(request) -> Pessoa | None:
    """A última pessoa credenciada (ou confirmada como duplicada) nesta sessão. Sem número no endereço."""
    dados = request.session.get(SESSAO_PRONTO)
    if not dados:
        return None
    return Pessoa.objects.filter(pk=dados["pessoa_id"], mutirao=request.posto.mutirao).first()


@posto_requerido(Setor.CREDENCIAMENTO)
def pronto(request):
    pessoa = _pessoa_pronta(request)
    if pessoa is None:
        return redirect("credenciamento:pagina")
    return render(request, "credenciamento/pronto.html", {
        "pessoa": pessoa,
        "existente": request.session[SESSAO_PRONTO].get("existente", False),
        "tem_foto": DadosFaciais.objects.filter(pessoa=pessoa).exists(),
    })


def _render_credencial(request, pessoa, voltar_url):
    formato = request.GET.get("formato")
    return render(request, "credenciamento/credencial.html", {
        "pessoa": pessoa,
        "qr": mark_safe(svg_do_qr(pessoa)),  # SVG gerado pelo segno a partir do token, sem texto do usuário
        "formato": formato if formato in ("cracha", "pulseira") else "cracha",
        "voltar_url": voltar_url,
    })


@posto_requerido(Setor.CREDENCIAMENTO)
def credencial(request):
    """UC-07: credencial QR da última pessoa, para imprimir (crachá ou pulseira)."""
    pessoa = _pessoa_pronta(request)
    if pessoa is None:
        return redirect("credenciamento:pagina")
    return _render_credencial(request, pessoa, reverse("credenciamento:pronto"))


@login_required
@permission_required("credenciamento.view_pessoa", raise_exception=True)
def credencial_por_token(request, token):
    """Segunda via pelo painel administrativo. O token é aleatório: não dá para listar trocando o número."""
    pessoa = get_object_or_404(Pessoa, token_qr=token)
    return _render_credencial(request, pessoa, reverse("admin:credenciamento_pessoa_change", args=[pessoa.pk]))
