"""Telas do credenciamento no celular (RF-03 a RF-07) e credencial com QR (RF-06)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.safestring import mark_safe

from acesso.face import FaceNaoEncontrada, ModelosAusentes
from mutirao.models import Mutirao

from . import qr
from .forms import CredenciamentoForm
from .models import Pessoa
from .servicos import PossivelDuplicada, credenciar

LIMITE_POR_PAGINA = 200


@login_required
@permission_required("credenciamento.add_pessoa", raise_exception=True)
def novo(request):
    if not Mutirao.objects.abertos().exists():
        return render(request, "credenciamento/sem_mutirao.html")
    form = CredenciamentoForm(request.POST or None, request.FILES or None)
    parecida = None
    if request.method == "POST" and form.is_valid():
        dados = {
            campo: form.cleaned_data[campo]
            for campo in ("mutirao", "nome", "nome_social", "data_nascimento", "documento", "prioridade")
        }
        arquivo = form.cleaned_data.get("foto")
        try:
            pessoa = credenciar(
                dados,
                form.cleaned_data["servicos_desejados"],
                arquivo.read() if arquivo else None,
                form.cleaned_data["consentimento"],
                request.user,
                aceitar_parecida=form.cleaned_data["aceitar_parecida"],
            )
        except FaceNaoEncontrada as erro:
            form.add_error("foto", str(erro))
        except ModelosAusentes:
            form.add_error(
                "foto", "O reconhecimento facial não está instalado neste servidor. Avise a coordenação."
            )
        except PossivelDuplicada as duplicada:
            parecida = duplicada
            form.add_error("foto", "Esta pessoa parece já ter credencial. Confira antes de continuar.")
        else:
            messages.success(request, f"Credencial {pessoa.credencial} criada para {pessoa.nome_exibicao}.")
            return redirect("credenciamento:ficha", pk=pessoa.pk)
    return render(request, "credenciamento/novo.html", {"form": form, "parecida": parecida})


@login_required
@permission_required("credenciamento.view_pessoa", raise_exception=True)
def ficha(request, pk):
    pessoa = get_object_or_404(Pessoa.objects.select_related("mutirao"), pk=pk)
    pessoa.qr_svg = mark_safe(qr.svg(str(pessoa.token_qr)))
    return render(request, "credenciamento/ficha.html", {"pessoa": pessoa})


@login_required
@permission_required("credenciamento.view_pessoa", raise_exception=True)
def credencial(request, pk):
    pessoa = get_object_or_404(Pessoa.objects.select_related("mutirao"), pk=pk)
    return _imprimir(request, pessoa.mutirao, [pessoa])


@login_required
@permission_required("credenciamento.view_pessoa", raise_exception=True)
def credenciais(request):
    """Impressão em lote, por faixa de números, para reimpressões."""
    mutirao = _mutirao_escolhido(request)
    if mutirao is None:
        return render(request, "credenciamento/sem_mutirao.html")
    pessoas = Pessoa.objects.filter(mutirao=mutirao).order_by("numero_credencial")
    de, ate = _inteiro(request.GET.get("de")), _inteiro(request.GET.get("ate"))
    if de:
        pessoas = pessoas.filter(numero_credencial__gte=de)
    if ate:
        pessoas = pessoas.filter(numero_credencial__lte=ate)
    total = pessoas.count()
    return _imprimir(
        request, mutirao, list(pessoas[:LIMITE_POR_PAGINA]),
        lote={"de": de, "ate": ate, "total": total, "limite": LIMITE_POR_PAGINA,
              "mutiroes": Mutirao.objects.all()},
    )


def _imprimir(request, mutirao, pessoas, lote=None):
    for pessoa in pessoas:
        pessoa.qr_svg = mark_safe(qr.svg(str(pessoa.token_qr)))
    return render(
        request, "credenciamento/credenciais.html", {"mutirao": mutirao, "pessoas": pessoas, "lote": lote}
    )


def _mutirao_escolhido(request):
    pk = _inteiro(request.GET.get("mutirao"))
    if pk:
        return get_object_or_404(Mutirao, pk=pk)
    return Mutirao.objects.atual() or Mutirao.objects.order_by("-data_inicio").first()


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None
