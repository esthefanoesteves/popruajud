"""Controle de lotação: quem entra e quem sai do evento, no posto de Entrada e saída.

Quem está no evento agora é quem entrou hoje e ainda não saiu. Com a lotação
do mutirão atingida, a entrada fica bloqueada até alguém sair.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from auditoria.models import registrar
from mutirao.models import Mutirao

from .models import Movimento, Sentido

# A partir desta parte da lotação, o painel e o posto avisam que está quase cheio.
QUASE_LOTADO = 0.9


class EventoLotado(Exception):
    """A lotação do mutirão foi atingida."""


class MovimentoInvalido(Exception):
    """Entrada de quem já está no evento ou saída de quem não entrou."""


@dataclass(frozen=True)
class Lotacao:
    dentro: int
    limite: int | None
    entradas: int = 0
    saidas: int = 0

    @property
    def lotado(self) -> bool:
        return self.limite is not None and self.dentro >= self.limite

    @property
    def vagas(self) -> int | None:
        return None if self.limite is None else max(0, self.limite - self.dentro)

    @property
    def estado(self) -> str:
        """ok, quase ou lotado."""
        if self.lotado:
            return "lotado"
        if self.limite and self.dentro >= QUASE_LOTADO * self.limite:
            return "quase"
        return "ok"

    @property
    def classe(self) -> str:
        """Classe do medidor, a mesma do estoque: ok, baixo ou acabou."""
        return {"lotado": "acabou", "quase": "baixo"}.get(self.estado, "ok")

    @property
    def largura(self) -> float:
        if not self.limite:
            return 0
        return min(100, round(100 * self.dentro / self.limite, 1))


def _do_dia(mutirao, dia: date | None):
    return Movimento.objects.filter(
        posto__mutirao=mutirao, registrado_em__date=dia or timezone.localdate()
    ).order_by()


def presentes(mutirao, dia: date | None = None) -> int:
    """Pessoas que entraram no dia e ainda não saíram."""
    por_pessoa = _do_dia(mutirao, dia).values("pessoa").annotate(
        entradas=Count("id", filter=Q(sentido=Sentido.ENTRADA)),
        saidas=Count("id", filter=Q(sentido=Sentido.SAIDA)),
    )
    return por_pessoa.filter(entradas__gt=F("saidas")).count()


def lotacao(mutirao, dia: date | None = None) -> Lotacao:
    contagem = _do_dia(mutirao, dia).aggregate(
        entradas=Count("id", filter=Q(sentido=Sentido.ENTRADA)),
        saidas=Count("id", filter=Q(sentido=Sentido.SAIDA)),
    )
    return Lotacao(presentes(mutirao, dia), mutirao.lotacao, contagem["entradas"], contagem["saidas"])


def ultimo_movimento(pessoa, dia: date | None = None) -> Movimento | None:
    return (
        Movimento.objects.filter(pessoa=pessoa, registrado_em__date=dia or timezone.localdate())
        .order_by("-registrado_em", "-pk").first()
    )


def entrou_as(pessoa) -> datetime | None:
    """Hora da entrada de hoje, se a pessoa está no evento agora."""
    ultimo = ultimo_movimento(pessoa)
    return ultimo.registrado_em if ultimo and ultimo.sentido == Sentido.ENTRADA else None


def _hora(momento) -> str:
    return f"{timezone.localtime(momento):%H:%M}"


def registrar_entrada(pessoa, posto, operador) -> Movimento:
    with transaction.atomic():
        # Trava o mutirão: dois portões não ocupam a mesma última vaga.
        mutirao = Mutirao.objects.select_for_update().get(pk=posto.mutirao_id)
        desde = entrou_as(pessoa)
        if desde is not None:
            raise MovimentoInvalido(f"{pessoa.nome_exibicao} já está no evento desde as {_hora(desde)}.")
        dentro = presentes(mutirao)
        if mutirao.lotacao is not None and dentro >= mutirao.lotacao:
            pessoas = "pessoa" if mutirao.lotacao == 1 else "pessoas"
            raise EventoLotado(
                f"Evento lotado: {dentro} de {mutirao.lotacao} {pessoas}. A entrada só libera quando alguém sair."
            )
        movimento = Movimento.objects.create(pessoa=pessoa, posto=posto, sentido=Sentido.ENTRADA, operador=operador)
        registrar(operador, "entrada", pessoa, posto=posto, no_evento=dentro + 1)
    return movimento


def registrar_saida(pessoa, posto, operador) -> Movimento:
    with transaction.atomic():
        mutirao = Mutirao.objects.select_for_update().get(pk=posto.mutirao_id)
        if entrou_as(pessoa) is None:
            raise MovimentoInvalido(f"Não há entrada de {pessoa.nome_exibicao} hoje.")
        movimento = Movimento.objects.create(pessoa=pessoa, posto=posto, sentido=Sentido.SAIDA, operador=operador)
        registrar(operador, "saida", pessoa, posto=posto, no_evento=presentes(mutirao))
    return movimento


def pico(mutirao, dia: date | None = None) -> tuple[int, datetime | None]:
    """O maior número de pessoas ao mesmo tempo no evento, e quando foi: no dia
    escolhido ou, sem dia, no mutirão inteiro."""
    maior, quando, dentro, dia_atual = 0, None, set(), None
    movimentos = Movimento.objects.filter(posto__mutirao=mutirao)
    if dia:
        movimentos = movimentos.filter(registrado_em__date=dia)
    movimentos = movimentos.order_by("registrado_em", "pk")
    for pessoa_id, sentido, momento in movimentos.values_list("pessoa_id", "sentido", "registrado_em"):
        dia_do_movimento = timezone.localtime(momento).date()
        if dia_do_movimento != dia_atual:  # cada dia começa com o evento vazio
            dentro.clear()
            dia_atual = dia_do_movimento
        if sentido == Sentido.ENTRADA:
            dentro.add(pessoa_id)
        else:
            dentro.discard(pessoa_id)
        if len(dentro) > maior:
            maior, quando = len(dentro), momento
    return maior, quando
