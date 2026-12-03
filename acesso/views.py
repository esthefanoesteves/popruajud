"""Telas do posto no celular: identificar a pessoa (RF-08, RF-14), registrar a
entrada e a saída do evento dentro da lotação e o que ela recebe em Serviços
(RF-09), Alimentos (RF-10) e Roupas (RF-12)."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from auditoria.models import registrar
from credenciamento.models import DadosFaciais
from entregas.models import EntregaRefeicao, EntregaRoupa, TipoRefeicao
from entregas.regras import (
    CotaExcedida,
    entregar_refeicao,
    entregar_roupa,
    saldo_cota_roupas,
    saldo_refeicoes,
    saldo_roupas,
)
from mutirao.models import Posto, Setor

from . import lotacao, servicos
from .face import FaceNaoEncontrada, ModelosAusentes
from .forms import AtendimentoForm, RoupaForm
from .models import Atendimento, RegistroAcesso, Resultado, Sentido

TAMANHO_MAXIMO_FOTO = 12 * 1024 * 1024


def _posto_aberto(pk) -> Posto:
    posto = get_object_or_404(Posto.objects.select_related("mutirao"), pk=pk, ativo=True)
    if not posto.mutirao.aberto:
        raise Http404("Este mutirão já foi encerrado.")
    return posto


def _registro(posto, rid) -> RegistroAcesso:
    return get_object_or_404(
        RegistroAcesso.objects.select_related("pessoa", "pessoa__mutirao"), pk=rid, posto=posto
    )


def _hora(momento) -> str:
    return f"{timezone.localtime(momento):%H:%M}"


def _so_post(view):
    """Ações do posto só por POST. Um GET (por exemplo, a volta do login depois
    que a sessão expirou) leva de volta à tela do posto em vez de dar erro."""

    @wraps(view)
    def interna(request, **kwargs):
        if request.method != "POST":
            if "rid" in kwargs:
                return redirect("posto:registro", **kwargs)
            return redirect("posto:posto", pk=kwargs["pk"])
        return view(request, **kwargs)

    return interna


@login_required
@permission_required("acesso.add_registroacesso", raise_exception=True)
def escolher(request):
    postos = Posto.objects.filter(ativo=True, mutirao__encerrado_em__isnull=True).select_related("mutirao")
    setor = request.GET.get("setor")
    if setor in Setor.values:
        postos = postos.filter(setor=setor)
    postos = list(postos.order_by("mutirao__data_inicio", "setor", "nome"))
    if setor and len(postos) == 1:
        return redirect("posto:posto", pk=postos[0].pk)
    return render(
        request, "acesso/escolher.html",
        {"postos": postos, "setor": Setor(setor).label if setor in Setor.values else None},
    )


@never_cache
@login_required
@permission_required("acesso.add_registroacesso", raise_exception=True)
def posto(request, pk):
    posto = _posto_aberto(pk)
    contexto = {
        "posto": posto,
        "recentes": RegistroAcesso.objects.filter(posto=posto).select_related("pessoa")[:6],
    }
    hoje = timezone.localdate()
    if posto.setor == Setor.ENTRADA:
        contexto["lotacao"] = lotacao.lotacao(posto.mutirao)
    elif posto.setor == Setor.ALIMENTOS:
        contexto["estoque"] = [
            (tipo.label, saldo_refeicoes(posto.mutirao, tipo, hoje)) for tipo in TipoRefeicao
        ]
    elif posto.setor == Setor.ROUPAS:
        pecas = sum(q for q in saldo_roupas(posto.mutirao).values() if q > 0)
        contexto["estoque"] = [("Peças no estoque", pecas)]
    return render(request, "acesso/posto.html", contexto)


@_so_post
@login_required
@permission_required("acesso.add_registroacesso", raise_exception=True)
def identificar(request, pk):
    posto = _posto_aberto(pk)
    modo = request.POST.get("modo")
    try:
        if modo == "numero":
            try:
                numero = int(request.POST.get("numero", ""))
            except ValueError:
                raise servicos.IdentificacaoFalhou("Digite o número que está na credencial.") from None
            registro = servicos.pelo_numero(posto, request.user, numero)
        elif modo in ("rosto", "qr"):
            foto = request.FILES.get("foto")
            if foto is None:
                raise servicos.IdentificacaoFalhou("Tire a foto antes de enviar.")
            if foto.size > TAMANHO_MAXIMO_FOTO:
                raise servicos.IdentificacaoFalhou("A foto passou de 12 MB. Tire outra.")
            identificar_por = servicos.pelo_rosto if modo == "rosto" else servicos.pelo_qr
            registro = identificar_por(posto, request.user, foto.read())
        else:
            raise servicos.IdentificacaoFalhou("Escolha como identificar a pessoa.")
    except (servicos.IdentificacaoFalhou, FaceNaoEncontrada) as erro:
        messages.error(request, str(erro))
        return redirect("posto:posto", pk=posto.pk)
    except ModelosAusentes:
        messages.error(
            request, "O reconhecimento facial não está instalado neste servidor. "
            "Use o QR ou o número da credencial e avise a coordenação."
        )
        return redirect("posto:posto", pk=posto.pk)
    return redirect("posto:registro", pk=posto.pk, rid=registro.pk)


@never_cache
@login_required
@permission_required("acesso.add_registroacesso", raise_exception=True)
def registro(request, pk, rid):
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    pessoa = registro.pessoa
    contexto = {
        "posto": posto,
        "registro": registro,
        "pessoa": pessoa,
        "tem_foto": pessoa.tem_dados_faciais,
        "conferir": registro.resultado == Resultado.CONFERENCIA and not registro.decisao_operador,
    }
    if registro.liberado:
        contexto.update(_painel_do_setor(posto, pessoa))
    return render(request, "acesso/registro.html", contexto)


def _painel_do_setor(posto, pessoa) -> dict:
    hoje = timezone.localdate()
    mutirao = pessoa.mutirao
    if posto.setor == Setor.ENTRADA:
        desde = lotacao.entrou_as(pessoa)
        return {"portaria": {
            "dentro": desde is not None,
            "desde": _hora(desde) if desde else None,
            "lotacao": lotacao.lotacao(mutirao),
        }}
    if posto.setor == Setor.ALIMENTOS:
        refeicoes = []
        for tipo in TipoRefeicao:
            feitas = list(
                EntregaRefeicao.objects.filter(pessoa=pessoa, tipo=tipo, data=hoje).order_by("registrado_em")
            )
            cota = mutirao.cota_cafe_dia if tipo == TipoRefeicao.CAFE else mutirao.cota_almoco_dia
            refeicoes.append({
                "tipo": tipo.value,
                "rotulo": tipo.label,
                "horarios": [_hora(e.registrado_em) for e in feitas],
                "pode": len(feitas) < cota,
                "estoque": saldo_refeicoes(mutirao, tipo, hoje),
            })
        return {"refeicoes": refeicoes}
    if posto.setor == Setor.ROUPAS:
        return {
            "saldo_cota": saldo_cota_roupas(pessoa),
            "cota": mutirao.cota_roupas_pessoa,
            "roupas": EntregaRoupa.objects.filter(pessoa=pessoa).order_by("-registrado_em"),
            "form_roupa": RoupaForm(mutirao=mutirao),
        }
    if posto.setor == Setor.SERVICOS:
        return {
            "desejados": pessoa.servicos_desejados.all(),
            "atendimentos": Atendimento.objects.filter(pessoa=pessoa)
            .select_related("instituicao", "tipo_servico").order_by("-registrado_em"),
            "form_atendimento": AtendimentoForm(),
        }
    return {}


@_so_post
@login_required
@permission_required("acesso.change_registroacesso", raise_exception=True)
def decidir(request, pk, rid):
    posto = _posto_aberto(pk)
    registro = servicos.decidir(_registro(posto, rid), request.user, request.POST.get("decisao") == "liberar")
    if registro.liberado:
        messages.success(request, f"{registro.pessoa.nome_exibicao} liberada pelo operador.")
        return redirect("posto:registro", pk=posto.pk, rid=registro.pk)
    messages.warning(
        request, "Não liberado. Se a pessoa tiver a credencial, tente pelo QR ou pelo número."
    )
    return redirect("posto:posto", pk=posto.pk)


@never_cache
@login_required
@permission_required("acesso.add_registroacesso", raise_exception=True)
def foto(request, pk, rid):
    """Foto de referência para o operador conferir."""
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    dados = DadosFaciais.objects.filter(pessoa=registro.pessoa).first()
    if dados is None:
        raise Http404("Sem foto.")
    conteudo = dados.obter_foto()
    tipo = "image/png" if conteudo[:4] == b"\x89PNG" else "image/jpeg"
    resposta = HttpResponse(conteudo, content_type=tipo)
    resposta["Cache-Control"] = "no-store, private"
    return resposta


def _liberado_no_setor(request, posto, registro, setor) -> bool:
    if posto.setor != setor:
        messages.error(request, "Esta ação não é deste posto.")
        return False
    if not registro.liberado:
        messages.error(request, "Confira a pessoa antes de registrar.")
        return False
    return True


@_so_post
@login_required
@permission_required("acesso.add_movimento", raise_exception=True)
def movimento(request, pk, rid):
    """Entrada ou saída do evento. Com a lotação atingida, a entrada é recusada."""
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    sentido = request.POST.get("sentido")
    if not (_liberado_no_setor(request, posto, registro, Setor.ENTRADA) and sentido in Sentido.values):
        return redirect("posto:registro", pk=posto.pk, rid=registro.pk)
    registrar_movimento = lotacao.registrar_entrada if sentido == Sentido.ENTRADA else lotacao.registrar_saida
    try:
        registrar_movimento(registro.pessoa, posto, request.user)
    except (lotacao.EventoLotado, lotacao.MovimentoInvalido) as erro:
        messages.error(request, str(erro))
        return redirect("posto:registro", pk=posto.pk, rid=registro.pk)
    agora = lotacao.lotacao(posto.mutirao)
    no_evento = f"{agora.dentro} de {agora.limite}" if agora.limite else str(agora.dentro)
    messages.success(
        request, f"{Sentido(sentido).label} registrada: {registro.pessoa.nome_exibicao}. No evento agora: {no_evento}."
    )
    return redirect("posto:posto", pk=posto.pk)


@_so_post
@login_required
@permission_required("entregas.add_entregarefeicao", raise_exception=True)
def refeicao(request, pk, rid):
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    tipo = request.POST.get("tipo")
    if _liberado_no_setor(request, posto, registro, Setor.ALIMENTOS) and tipo in TipoRefeicao.values:
        try:
            entregar_refeicao(registro.pessoa, tipo, posto, request.user)
        except CotaExcedida as erro:
            quando = f" Entregue às {_hora(erro.ultima_entrega.registrado_em)}." if erro.ultima_entrega else ""
            messages.error(request, f"{erro}{quando}")
        else:
            messages.success(request, f"{TipoRefeicao(tipo).label} entregue para {registro.pessoa.nome_exibicao}.")
    return redirect("posto:registro", pk=posto.pk, rid=registro.pk)


@_so_post
@login_required
@permission_required("entregas.add_entregaroupa", raise_exception=True)
def roupa(request, pk, rid):
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    if _liberado_no_setor(request, posto, registro, Setor.ROUPAS):
        form = RoupaForm(request.POST, mutirao=posto.mutirao)
        if not form.is_valid():
            for erro in form.errors.values():
                messages.error(request, erro[0])
        else:
            dados = form.cleaned_data
            try:
                entregar_roupa(
                    registro.pessoa, dados["tipo_peca"], dados["tamanho"], posto, request.user,
                    quantidade=dados["quantidade"],
                )
            except CotaExcedida as erro:
                messages.error(request, str(erro))
            else:
                messages.success(
                    request, f"{dados['quantidade']} × {dados['tipo_peca']} {dados['tamanho']} entregue."
                )
    return redirect("posto:registro", pk=posto.pk, rid=registro.pk)


@_so_post
@login_required
@permission_required("acesso.add_atendimento", raise_exception=True)
def atendimento(request, pk, rid):
    posto = _posto_aberto(pk)
    registro = _registro(posto, rid)
    if _liberado_no_setor(request, posto, registro, Setor.SERVICOS):
        form = AtendimentoForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Escolha a instituição e o serviço.")
        else:
            feito = Atendimento.objects.create(
                pessoa=registro.pessoa, posto=posto, operador=request.user, **form.cleaned_data
            )
            registrar(
                request.user, "atendimento", registro.pessoa, posto=posto,
                instituicao=str(feito.instituicao), tipo_servico=str(feito.tipo_servico),
            )
            messages.success(request, f"Atendimento registrado: {feito.tipo_servico} ({feito.instituicao}).")
    return redirect("posto:registro", pk=posto.pk, rid=registro.pk)
