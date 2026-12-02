"""Números do painel em tempo real (RF-15) e do relatório final do CNJ (RF-16).

Tudo aqui é agregado e serializável em JSON: o mesmo dicionário alimenta a tela local e o
retrato enviado à nuvem (RNF-04), que nunca leva nome, credencial, foto nem modelo facial.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractHour
from django.utils import timezone

from acesso.models import Atendimento, Decisao, IndicadorCNJ, RegistroAcesso, Resultado
from credenciamento.models import Pessoa, Prioridade
from entregas.models import EntregaRefeicao, EntregaRoupa, TipoRefeicao
from entregas.regras import estoque_de_refeicoes, saldo_roupas
from mutirao.models import Setor

VERSAO_RETRATO = 1
SETORES_COM_ACESSO = [Setor.SERVICOS, Setor.ALIMENTOS, Setor.ROUPAS]
# Séries do gráfico de entregas por hora, na ordem fixa das cores (slots 1 a 3 da paleta validada).
SERIES_POR_HORA = [
    ("refeicoes", "Refeições"),
    ("pecas", "Peças de roupa"),
    ("atendimentos", "Atendimentos"),
]


def dias_do_mutirao(mutirao) -> list[date]:
    total = (mutirao.data_fim - mutirao.data_inicio).days
    return [mutirao.data_inicio + timedelta(days=i) for i in range(total + 1)]


def dia_padrao(mutirao, hoje: date | None = None) -> date:
    """Hoje, se o mutirão está nas datas; senão o dia mais próximo dentro delas."""
    hoje = hoje or timezone.localdate()
    return min(max(hoje, mutirao.data_inicio), mutirao.data_fim)


def _liberados(mutirao):
    """Passagens liberadas: confirmadas pelo sistema ou liberadas pelo operador na conferência."""
    return RegistroAcesso.objects.filter(posto__mutirao=mutirao).filter(
        Q(resultado=Resultado.CONFIRMADO) | Q(decisao_operador=Decisao.LIBERADO)
    )


def _por_hora(consulta, soma: str | None = None) -> dict[int, int]:
    linhas = consulta.annotate(h=ExtractHour("registrado_em")).values("h").annotate(
        n=Sum(soma) if soma else Count("id")
    )
    return {linha["h"]: linha["n"] or 0 for linha in linhas}


def numeros_do_dia(mutirao, dia: date, agora: datetime | None = None) -> dict:
    """RF-15: credenciados, pessoas por setor, entregas por hora e saldo de estoque."""
    agora = agora or timezone.now()
    pessoas = Pessoa.objects.filter(mutirao=mutirao)
    liberados = _liberados(mutirao)
    uma_hora_atras = agora - timedelta(hours=1)
    # "Na última hora" só vale para o dia de hoje; num dia passado fica vazio.
    hoje = dia == timezone.localdate(agora)

    setores = [{
        "setor": Setor.CREDENCIAMENTO.value,
        "rotulo": Setor.CREDENCIAMENTO.label,
        "no_dia": pessoas.filter(credenciado_em__date=dia).count(),
        "ultima_hora": pessoas.filter(credenciado_em__gte=uma_hora_atras).count() if hoje else None,
    }]
    for setor in SETORES_COM_ACESSO:
        do_setor = liberados.filter(posto__setor=setor)
        setores.append({
            "setor": setor.value,
            "rotulo": setor.label,
            "no_dia": do_setor.filter(registrado_em__date=dia).values("pessoa").distinct().count(),
            "ultima_hora": (
                do_setor.filter(registrado_em__gte=uma_hora_atras).values("pessoa").distinct().count() if hoje else None
            ),
        })

    refeicoes = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao, data=dia)
    roupas = EntregaRoupa.objects.filter(pessoa__mutirao=mutirao, registrado_em__date=dia)
    atendimentos = Atendimento.objects.filter(oferta__mutirao=mutirao, registrado_em__date=dia)

    series = {
        "refeicoes": _por_hora(refeicoes),
        "pecas": _por_hora(roupas, soma="quantidade"),
        "atendimentos": _por_hora(atendimentos),
    }
    horas_com_dado = {h for contagem in series.values() for h in contagem}
    inicio = min([mutirao.hora_abertura.hour, *horas_com_dado])
    fim = max([max(mutirao.hora_encerramento.hour - 1, mutirao.hora_abertura.hour), *horas_com_dado])
    por_hora = [
        {"hora": h, **{chave: series[chave].get(h, 0) for chave, _ in SERIES_POR_HORA}}
        for h in range(inicio, fim + 1)
    ]

    refeicoes_por_tipo = dict(refeicoes.values_list("tipo").annotate(n=Count("id")))
    return {
        "dia": dia.isoformat(),
        "dia_texto": dia.strftime("%d/%m/%Y"),
        "credenciados": pessoas.count(),
        "credenciados_no_dia": setores[0]["no_dia"],
        "com_foto": pessoas.filter(dados_faciais__isnull=False).count(),
        "prioritarios": pessoas.exclude(prioridade="").count(),
        "setores": setores,
        "atendimentos_no_dia": atendimentos.count(),
        "refeicoes_no_dia": sum(refeicoes_por_tipo.values()),
        "cafes_no_dia": refeicoes_por_tipo.get(TipoRefeicao.CAFE, 0),
        "almocos_no_dia": refeicoes_por_tipo.get(TipoRefeicao.ALMOCO, 0),
        "pecas_no_dia": roupas.aggregate(t=Sum("quantidade"))["t"] or 0,
        "por_hora": por_hora,
        "estoque_refeicoes": estoque_de_refeicoes(mutirao, dia),
        "estoque_roupas": [
            {"tipo_peca": tipo, "tamanho": tamanho, "saldo": saldo}
            for (tipo, tamanho), saldo in sorted(saldo_roupas(mutirao).items())
        ],
    }


def indicadores_cnj(mutirao) -> list[dict]:
    """RD-07: os 15 números do CNJ, na ordem do Guia do Mutirão. Vários serviços podem somar no
    mesmo indicador (RN-04)."""
    contagem = dict(
        Atendimento.objects.filter(oferta__mutirao=mutirao)
        .exclude(oferta__servico__indicador_cnj="")
        .values_list("oferta__servico__indicador_cnj")
        .annotate(n=Count("id"))
    )
    return [
        {"codigo": codigo, "nome": nome, "total": contagem.get(codigo, 0)}
        for codigo, nome in IndicadorCNJ.choices
    ]


def relatorio_final(mutirao) -> dict:
    """RF-16: os 15 indicadores do CNJ e os totais do mutirão, por dia e por instituição."""
    pessoas = Pessoa.objects.filter(mutirao=mutirao)
    atendimentos = Atendimento.objects.filter(oferta__mutirao=mutirao)
    refeicoes = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao)
    roupas = EntregaRoupa.objects.filter(pessoa__mutirao=mutirao)
    prioridades = dict(pessoas.exclude(prioridade="").values_list("prioridade").annotate(n=Count("id")))
    refeicoes_por_tipo = dict(refeicoes.values_list("tipo").annotate(n=Count("id")))

    por_dia = []
    for dia in dias_do_mutirao(mutirao):
        por_dia.append({
            "dia": dia.isoformat(),
            "dia_texto": dia.strftime("%d/%m/%Y"),
            "credenciados": pessoas.filter(credenciado_em__date=dia).count(),
            "atendimentos": atendimentos.filter(registrado_em__date=dia).count(),
            "refeicoes": refeicoes.filter(data=dia).count(),
            "pecas": roupas.filter(registrado_em__date=dia).aggregate(t=Sum("quantidade"))["t"] or 0,
        })

    por_instituicao = [
        {"instituicao": linha["oferta__instituicao__nome"], "total": linha["n"]}
        for linha in atendimentos.values("oferta__instituicao__nome").annotate(n=Count("id"))
        .order_by("-n", "oferta__instituicao__nome")
    ]
    cnj = indicadores_cnj(mutirao)
    return {
        "cnj": cnj,
        "total_cnj": sum(item["total"] for item in cnj),
        "credenciados": pessoas.count(),
        "com_foto": pessoas.filter(dados_faciais__isnull=False).count(),
        "sem_foto": pessoas.filter(dados_faciais__isnull=True).count(),
        "prioridades": [
            {"codigo": codigo, "nome": nome, "total": prioridades.get(codigo, 0)}
            for codigo, nome in Prioridade.choices
        ],
        "atendimentos": atendimentos.count(),
        "atendimentos_sem_indicador": atendimentos.filter(oferta__servico__indicador_cnj="").count(),
        "por_instituicao": por_instituicao,
        "cafes": refeicoes_por_tipo.get(TipoRefeicao.CAFE, 0),
        "almocos": refeicoes_por_tipo.get(TipoRefeicao.ALMOCO, 0),
        "pecas": roupas.aggregate(t=Sum("quantidade"))["t"] or 0,
        "por_dia": por_dia,
    }


def montar_retrato(mutirao, agora: datetime | None = None) -> dict:
    """Retrato completo dos números do mutirão, para a nuvem (RNF-04). Só agregados."""
    agora = agora or timezone.now()
    return {
        "versao": VERSAO_RETRATO,
        "origem": settings.NUVEM_ORIGEM,
        "gerado_em": agora.isoformat(),
        "mutirao": {
            "id": mutirao.pk,
            "nome": mutirao.nome,
            "local": mutirao.local,
            "data_inicio": mutirao.data_inicio.isoformat(),
            "data_fim": mutirao.data_fim.isoformat(),
            "encerrado_em": mutirao.encerrado_em.isoformat() if mutirao.encerrado_em else None,
        },
        "painel": numeros_do_dia(mutirao, dia_padrao(mutirao, timezone.localdate(agora)), agora),
        "relatorio": relatorio_final(mutirao),
    }
