"""Quem está sendo atendido no posto agora (UC-08), guardado na sessão do operador.

Toda entrega de bem ou serviço exige uma identificação recente pela face ou pelo QR neste posto
(decisão de 21/10/2026). A sessão guarda só ids, nunca a foto.
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from credenciamento.models import Pessoa

CHAVE = "atender"
# Depois disso, o operador identifica a pessoa de novo.
VALIDADE = timedelta(minutes=10)


def estado(request) -> dict:
    return request.session.get(CHAVE) or {}


def guardar(request, **valores) -> None:
    atual = estado(request)
    atual.update(valores)
    request.session[CHAVE] = atual


def limpar(request) -> None:
    request.session.pop(CHAVE, None)


def identificar(request, pessoa: Pessoa, acesso) -> None:
    request.session[CHAVE] = {
        "posto_id": request.posto.pk,
        "pessoa_id": pessoa.pk,
        "acesso_id": acesso.pk,
        "metodo": "pela credencial QR" if acesso.metodo == "QR" else "pelo rosto",
        "conferido": acesso.resultado == "CONFERENCIA",
        "em": timezone.now().isoformat(),
    }


def pessoa_identificada(request) -> Pessoa | None:
    """A pessoa identificada neste posto há menos de 10 minutos."""
    dados = estado(request)
    if not dados.get("pessoa_id") or dados.get("posto_id") != request.posto.pk:
        return None
    momento = parse_datetime(dados.get("em", ""))
    if momento is None or timezone.now() - momento > VALIDADE:
        limpar(request)
        return None
    return Pessoa.objects.filter(pk=dados["pessoa_id"], mutirao=request.posto.mutirao).first()


def fotos_permitidas(request) -> set[int]:
    """Fotos de referência que este operador pode ver agora: a pessoa identificada e os candidatos."""
    dados = estado(request)
    ids = {c["id"] for c in dados.get("candidatos", [])}
    if dados.get("pessoa_id"):
        ids.add(dados["pessoa_id"])
    return ids
