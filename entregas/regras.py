"""Regras de entrega: cotas, bloqueio da segunda retirada e baixa no estoque.

RF-10 a RF-13 e RF-17 (cada entrega vai para a auditoria).
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from auditoria.models import registrar
from credenciamento.models import Pessoa

from .models import (
    DoacaoRoupa,
    EntregaRefeicao,
    EntregaRoupa,
    RecebimentoRefeicao,
    TipoRefeicao,
)


class CotaExcedida(Exception):
    """A pessoa já usou a cota. Leva a última entrega para o operador ver."""

    def __init__(self, mensagem: str, ultima_entrega=None):
        super().__init__(mensagem)
        self.ultima_entrega = ultima_entrega


def _cota_refeicao(pessoa: Pessoa, tipo: str) -> int:
    m = pessoa.mutirao
    return m.cota_cafe_dia if tipo == TipoRefeicao.CAFE else m.cota_almoco_dia


def entregar_refeicao(pessoa: Pessoa, tipo: str, posto, operador, dia: date | None = None) -> EntregaRefeicao:
    """RF-10: libera dentro da cota do dia e bloqueia a retirada além dela."""
    dia = dia or timezone.localdate()
    with transaction.atomic():
        # Trava a pessoa: dois postos não conseguem entregar a mesma cota ao mesmo tempo.
        Pessoa.objects.select_for_update().get(pk=pessoa.pk)
        do_dia = EntregaRefeicao.objects.filter(pessoa=pessoa, tipo=tipo, data=dia)
        if do_dia.count() >= _cota_refeicao(pessoa, tipo):
            ultima = do_dia.order_by("-registrado_em").first()
            nome = TipoRefeicao(tipo).label
            raise CotaExcedida(f"{nome} já retirado hoje.", ultima_entrega=ultima)
        entrega = EntregaRefeicao.objects.create(
            pessoa=pessoa, posto=posto, tipo=tipo, data=dia, operador=operador
        )
        registrar(operador, "entrega_refeicao", pessoa, posto=posto, tipo=tipo, data=dia.isoformat())
    return entrega


def entregar_roupa(pessoa: Pessoa, tipo_peca: str, tamanho: str, posto, operador, quantidade: int = 1) -> EntregaRoupa:
    """RF-12: libera dentro da cota de peças por pessoa no mutirão."""
    with transaction.atomic():
        Pessoa.objects.select_for_update().get(pk=pessoa.pk)
        ja_retirou = EntregaRoupa.objects.filter(pessoa=pessoa).aggregate(t=Sum("quantidade"))["t"] or 0
        cota = pessoa.mutirao.cota_roupas_pessoa
        if ja_retirou + quantidade > cota:
            ultima = EntregaRoupa.objects.filter(pessoa=pessoa).order_by("-registrado_em").first()
            raise CotaExcedida(f"Cota de roupas usada: {ja_retirou} de {cota} peças.", ultima_entrega=ultima)
        entrega = EntregaRoupa.objects.create(
            pessoa=pessoa, posto=posto, tipo_peca=tipo_peca, tamanho=tamanho,
            quantidade=quantidade, operador=operador,
        )
        registrar(
            operador, "entrega_roupa", pessoa, posto=posto,
            tipo_peca=tipo_peca, tamanho=tamanho, quantidade=quantidade,
        )
    return entrega


def saldo_cota_roupas(pessoa: Pessoa) -> int:
    ja_retirou = EntregaRoupa.objects.filter(pessoa=pessoa).aggregate(t=Sum("quantidade"))["t"] or 0
    return pessoa.mutirao.cota_roupas_pessoa - ja_retirou


def saldo_refeicoes(mutirao, tipo: str, dia: date) -> int:
    """RF-11: recebido no dia menos entregue no dia."""
    recebido = (
        RecebimentoRefeicao.objects.filter(mutirao=mutirao, tipo=tipo, data=dia)
        .aggregate(t=Sum("quantidade"))["t"] or 0
    )
    entregue = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao, tipo=tipo, data=dia).count()
    return recebido - entregue


def saldo_roupas(mutirao) -> dict[tuple[str, str], int]:
    """RF-13: saldo de peças por (tipo, tamanho)."""
    saldo: dict[tuple[str, str], int] = {}
    for d in DoacaoRoupa.objects.filter(mutirao=mutirao).values("tipo_peca", "tamanho").annotate(t=Sum("quantidade")):
        saldo[(d["tipo_peca"], d["tamanho"])] = d["t"]
    for e in (
        EntregaRoupa.objects.filter(pessoa__mutirao=mutirao)
        .values("tipo_peca", "tamanho").annotate(t=Sum("quantidade"))
    ):
        chave = (e["tipo_peca"], e["tamanho"])
        saldo[chave] = saldo.get(chave, 0) - e["t"]
    return saldo


# ---------- Telas dos postos de Alimentos e Roupas (UC-11 a UC-14) ----------


class SemEstoque(Exception):
    pass


def normalizar_peca(texto: str) -> str:
    """"camiseta " e "Camiseta" contam como a mesma peça no estoque."""
    texto = " ".join((texto or "").split())
    return texto[:1].upper() + texto[1:].lower()


def normalizar_tamanho(texto: str) -> str:
    return " ".join((texto or "").split()).upper()


def entregar_roupa_do_estoque(pessoa: Pessoa, tipo_peca: str, tamanho: str, posto, operador, quantidade: int = 1) -> EntregaRoupa:
    """RF-12 e RF-13: só entrega peça que tem no estoque do mutirão, dentro da cota da pessoa."""
    from mutirao.models import Mutirao

    if quantidade < 1:
        raise ValueError("A quantidade mínima é 1.")
    with transaction.atomic():
        # Trava o mutirão: dois postos de Roupas não entregam a última peça ao mesmo tempo.
        Mutirao.objects.select_for_update().get(pk=pessoa.mutirao_id)
        saldo = saldo_roupas(pessoa.mutirao).get((tipo_peca, tamanho), 0)
        if quantidade > saldo:
            raise SemEstoque(f"Sem estoque suficiente de {tipo_peca} {tamanho}: restam {max(saldo, 0)}.")
        return entregar_roupa(pessoa, tipo_peca, tamanho, posto, operador, quantidade)


def refeicoes_do_dia(pessoa: Pessoa, dia: date | None = None) -> list[dict]:
    """Café e almoço da pessoa hoje: o que já retirou e se ainda pode retirar (RF-10)."""
    dia = dia or timezone.localdate()
    situacao = []
    for tipo in TipoRefeicao:
        entregas = list(
            EntregaRefeicao.objects.filter(pessoa=pessoa, tipo=tipo, data=dia)
            .select_related("posto").order_by("registrado_em")
        )
        cota = _cota_refeicao(pessoa, tipo)
        situacao.append({
            "tipo": tipo.value, "rotulo": tipo.label, "cota": cota,
            "entregas": entregas, "pode": len(entregas) < cota,
        })
    return situacao


def estoque_de_refeicoes(mutirao, dia: date | None = None) -> list[dict]:
    """RF-11: recebido, entregue e saldo de cada refeição no dia."""
    dia = dia or timezone.localdate()
    linhas = []
    for tipo in TipoRefeicao:
        recebido = (
            RecebimentoRefeicao.objects.filter(mutirao=mutirao, tipo=tipo, data=dia)
            .aggregate(t=Sum("quantidade"))["t"] or 0
        )
        entregue = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao, tipo=tipo, data=dia).count()
        linhas.append({"tipo": tipo.value, "rotulo": tipo.label, "recebido": recebido,
                       "entregue": entregue, "saldo": recebido - entregue})
    return linhas


def estoque_de_roupas(mutirao) -> list[dict]:
    """RF-13: peças com saldo, por tipo e tamanho, para escolher na entrega."""
    return [
        {"tipo_peca": tipo, "tamanho": tamanho, "saldo": saldo}
        for (tipo, tamanho), saldo in sorted(saldo_roupas(mutirao).items())
        if saldo > 0
    ]


def registrar_recebimento(*, mutirao, fornecedor, tipo, quantidade, data, operador, posto=None) -> RecebimentoRefeicao:
    """UC-13: refeições recebidas do fornecedor (RF-11)."""
    with transaction.atomic():
        recebimento = RecebimentoRefeicao.objects.create(
            mutirao=mutirao, fornecedor=" ".join(fornecedor.split()), tipo=tipo,
            quantidade=quantidade, data=data, registrado_por=operador,
        )
        registrar(
            operador, "recebimento_refeicao", recebimento, posto=posto,
            fornecedor=recebimento.fornecedor, tipo=tipo, quantidade=quantidade, data=data.isoformat(),
        )
    return recebimento


def registrar_doacao(*, mutirao, doador, tipo_peca, tamanho, quantidade, operador, posto=None) -> DoacaoRoupa:
    """UC-14: peças doadas, por doador, tipo e tamanho (RF-13)."""
    with transaction.atomic():
        doacao = DoacaoRoupa.objects.create(
            mutirao=mutirao, doador=" ".join(doador.split()), tipo_peca=normalizar_peca(tipo_peca),
            tamanho=normalizar_tamanho(tamanho), quantidade=quantidade, registrado_por=operador,
        )
        registrar(
            operador, "doacao_roupa", doacao, posto=posto, doador=doacao.doador,
            tipo_peca=doacao.tipo_peca, tamanho=doacao.tamanho, quantidade=quantidade,
        )
    return doacao
