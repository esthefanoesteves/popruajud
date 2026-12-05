"""Números do mutirão: painel em tempo real (RF-15) e relatório final (RF-16).

Tudo aqui é agregado: nenhuma função devolve dados de uma pessoa específica,
exceto a lista dos últimos registros do painel, que a equipe já vê nos postos.
"""

from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Count, Q, Sum

from django.utils import timezone

from acesso import lotacao
from acesso.models import Atendimento, Metodo, Movimento, RegistroAcesso, Resultado, Sentido
from credenciamento.models import DadosFaciais, Pessoa, Prioridade
from entregas.models import DoacaoRoupa, EntregaRefeicao, EntregaRoupa, RecebimentoRefeicao, TipoRefeicao

from .models import Setor


def _soma(consulta, campo="quantidade") -> int:
    return consulta.aggregate(t=Sum(campo))["t"] or 0


def barras(contagem) -> list[dict]:
    """Linhas de barras ranqueadas (maior primeiro): rótulo, valor, largura e parte do total."""
    contagem = sorted(((r, v) for r, v in contagem if v), key=lambda item: -item[1])
    maior = max((v for _, v in contagem), default=0)
    total = sum(v for _, v in contagem)
    return [
        {
            "rotulo": rotulo,
            "valor": valor,
            "largura": round(100 * valor / maior, 1) if maior else 0,
            "parte": round(100 * valor / total) if total else 0,
        }
        for rotulo, valor in contagem
    ]


def medidor(rotulo: str, usado: int, total: int) -> dict:
    """Entregue contra recebido. Estado acompanha o que sobra: acabou, baixo ou ok."""
    sobra = total - usado
    if total <= 0 or sobra <= 0:
        estado = "acabou"
    elif sobra / total < 0.15:
        estado = "baixo"
    else:
        estado = "ok"
    return {
        "rotulo": rotulo,
        "usado": usado,
        "total": total,
        "sobra": sobra,
        "largura": min(100, round(100 * usado / total, 1)) if total > 0 else 0,
        "estado": estado,
    }


def dias_do_mutirao(mutirao) -> list[date]:
    dias, dia = [], mutirao.data_inicio
    while dia <= mutirao.data_fim and len(dias) < 31:
        dias.append(dia)
        dia += timedelta(days=1)
    return dias


def painel(mutirao, dia: date | None) -> dict:
    """Situação do mutirão no dia escolhido (ou em todos os dias, com dia=None)."""
    pessoas = Pessoa.objects.filter(mutirao=mutirao)
    acessos = RegistroAcesso.objects.filter(posto__mutirao=mutirao)
    atendimentos = Atendimento.objects.filter(posto__mutirao=mutirao)
    refeicoes = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao)
    recebidas = RecebimentoRefeicao.objects.filter(mutirao=mutirao)
    roupas = EntregaRoupa.objects.filter(pessoa__mutirao=mutirao)
    movimentos = Movimento.objects.filter(posto__mutirao=mutirao)
    if dia:
        movimentos = movimentos.filter(registrado_em__date=dia)
        acessos = acessos.filter(registrado_em__date=dia)
        atendimentos = atendimentos.filter(registrado_em__date=dia)
        refeicoes = refeicoes.filter(data=dia)
        recebidas = recebidas.filter(data=dia)
        roupas = roupas.filter(registrado_em__date=dia)

    setores = dict(Setor.choices)
    por_setor = acessos.values("posto__setor").annotate(n=Count("id"))
    instituicoes = atendimentos.values("instituicao__nome").annotate(n=Count("id"))
    prioridades = dict(Prioridade.choices)
    por_prioridade = pessoas.exclude(prioridade="").values("prioridade").annotate(n=Count("id"))

    medidores = [
        medidor(
            tipo.label,
            refeicoes.filter(tipo=tipo).count(),
            _soma(recebidas.filter(tipo=tipo)),
        )
        for tipo in TipoRefeicao
    ]
    # O estoque de roupas é do mutirão inteiro: doações não têm dia de uso.
    medidores.append(
        medidor(
            "Roupas",
            _soma(EntregaRoupa.objects.filter(pessoa__mutirao=mutirao)),
            _soma(DoacaoRoupa.objects.filter(mutirao=mutirao)),
        )
    )

    # Com o mutirão aberto e em andamento hoje, o painel mostra quem está no evento
    # agora, qualquer que seja o dia escolhido. Fora disso, mostra o maior número de
    # pessoas ao mesmo tempo no período escolhido, contra a lotação cadastrada.
    hoje = timezone.localdate()
    em_andamento = mutirao.aberto and mutirao.data_inicio <= hoje <= mutirao.data_fim
    pico = pico_em = None
    if not em_andamento:
        maior, quando = lotacao.pico(mutirao, dia)
        pico = lotacao.Lotacao(maior, mutirao.lotacao)  # a lotação no momento de mais gente
        pico_em = timezone.localtime(quando) if quando else None

    return {
        "lotacao": lotacao.lotacao(mutirao) if em_andamento else None,
        "pico": pico,
        "pico_em": pico_em,
        "entradas": movimentos.filter(sentido=Sentido.ENTRADA).count(),
        "saidas": movimentos.filter(sentido=Sentido.SAIDA).count(),
        "credenciadas": pessoas.count(),
        "credenciadas_no_dia": pessoas.filter(credenciado_em__date=dia).count() if dia else None,
        "acessos": acessos.count(),
        "pendentes": acessos.filter(resultado=Resultado.CONFERENCIA, decisao_operador="").count(),
        "refeicoes": refeicoes.count(),
        "pecas": _soma(roupas),
        "atendimentos": atendimentos.count(),
        "medidores": medidores,
        "por_setor": barras((setores.get(i["posto__setor"], i["posto__setor"]), i["n"]) for i in por_setor),
        "por_instituicao": barras((i["instituicao__nome"], i["n"]) for i in instituicoes),
        "por_prioridade": barras((prioridades.get(i["prioridade"]), i["n"]) for i in por_prioridade),
        "ultimos": acessos.select_related("pessoa", "posto").order_by("-registrado_em")[:8],
    }


def relatorio(mutirao) -> dict:
    """Consolidado do mutirão inteiro, para prestar contas (RF-16)."""
    pessoas = Pessoa.objects.filter(mutirao=mutirao)
    acessos = RegistroAcesso.objects.filter(posto__mutirao=mutirao)
    atendimentos = Atendimento.objects.filter(posto__mutirao=mutirao)
    refeicoes = EntregaRefeicao.objects.filter(pessoa__mutirao=mutirao)
    roupas = EntregaRoupa.objects.filter(pessoa__mutirao=mutirao)
    doacoes = DoacaoRoupa.objects.filter(mutirao=mutirao)
    recebimentos = RecebimentoRefeicao.objects.filter(mutirao=mutirao)
    setores = dict(Setor.choices)
    metodos = dict(Metodo.choices)
    prioridades = dict(Prioridade.choices)

    publico = {
        "credenciadas": pessoas.count(),
        "com_nome_social": pessoas.exclude(nome_social="").count(),
        "com_documento": pessoas.exclude(documento="").count(),
        "com_foto": DadosFaciais.objects.filter(pessoa__mutirao=mutirao).count(),
        "por_prioridade": barras(
            (prioridades.get(i["prioridade"]), i["n"])
            for i in pessoas.exclude(prioridade="").values("prioridade").annotate(n=Count("id"))
        ),
        "por_dia": [
            (dia, pessoas.filter(credenciado_em__date=dia).count()) for dia in dias_do_mutirao(mutirao)
        ],
    }

    por_setor = acessos.values("posto__setor").annotate(
        n=Count("id"), pessoas=Count("pessoa", distinct=True)
    )
    movimentos = Movimento.objects.filter(posto__mutirao=mutirao)
    maior, quando = lotacao.pico(mutirao)
    acesso = {
        "entradas": movimentos.filter(sentido=Sentido.ENTRADA).count(),
        "saidas": movimentos.filter(sentido=Sentido.SAIDA).count(),
        "pico": maior,
        "pico_em": timezone.localtime(quando) if quando else None,
        "lotacao": mutirao.lotacao,
        "total": acessos.count(),
        "por_setor": [
            (setores.get(i["posto__setor"]), i["n"], i["pessoas"]) for i in por_setor.order_by("-n")
        ],
        "por_metodo": barras(
            (metodos.get(i["metodo"]), i["n"]) for i in acessos.values("metodo").annotate(n=Count("id"))
        ),
        "conferencias": acessos.filter(resultado=Resultado.CONFERENCIA).aggregate(
            total=Count("id"),
            liberadas=Count("id", filter=Q(decisao_operador="LIBERADO")),
            nao_liberadas=Count("id", filter=Q(decisao_operador="NAO_LIBERADO")),
            pendentes=Count("id", filter=Q(decisao_operador="")),
        ),
    }

    servicos = {
        "total": atendimentos.count(),
        "pessoas": atendimentos.values("pessoa").distinct().count(),
        "tabela": list(
            atendimentos.values("instituicao__nome", "tipo_servico__nome")
            .annotate(n=Count("id"), pessoas=Count("pessoa", distinct=True))
            .order_by("instituicao__nome", "-n")
        ),
        "triagem": list(
            pessoas.filter(servicos_desejados__isnull=False)
            .values("servicos_desejados__nome").annotate(n=Count("id")).order_by("-n")
        ),
    }

    alimentacao = []
    for dia in dias_do_mutirao(mutirao):
        linha = {"dia": dia}
        for tipo in TipoRefeicao:
            recebido = _soma(recebimentos.filter(data=dia, tipo=tipo))
            entregue = refeicoes.filter(data=dia, tipo=tipo).count()
            linha[tipo.value] = {"recebido": recebido, "entregue": entregue, "saldo": recebido - entregue}
        alimentacao.append(linha)
    fornecedores = list(
        recebimentos.values("fornecedor", "tipo").annotate(t=Sum("quantidade")).order_by("fornecedor", "tipo")
    )
    for item in fornecedores:
        item["tipo"] = TipoRefeicao(item["tipo"]).label

    entregue_por_peca = {
        (i["tipo_peca"], i["tamanho"]): i["t"]
        for i in roupas.values("tipo_peca", "tamanho").annotate(t=Sum("quantidade"))
    }
    doado_por_peca = {
        (i["tipo_peca"], i["tamanho"]): i["t"]
        for i in doacoes.values("tipo_peca", "tamanho").annotate(t=Sum("quantidade"))
    }
    vestuario = {
        "doadas": _soma(doacoes),
        "entregues": _soma(roupas),
        "pessoas": roupas.values("pessoa").distinct().count(),
        "doadores": list(doacoes.values("doador").annotate(t=Sum("quantidade")).order_by("-t")),
        "pecas": [
            {
                "tipo": tipo,
                "tamanho": tamanho,
                "doadas": doado_por_peca.get((tipo, tamanho), 0),
                "entregues": entregue_por_peca.get((tipo, tamanho), 0),
                "saldo": doado_por_peca.get((tipo, tamanho), 0) - entregue_por_peca.get((tipo, tamanho), 0),
            }
            for tipo, tamanho in sorted(set(doado_por_peca) | set(entregue_por_peca))
        ],
    }

    operadores = set(acessos.values_list("operador", flat=True))
    operadores |= set(atendimentos.values_list("operador", flat=True))
    operadores |= set(refeicoes.values_list("operador", flat=True))
    operadores |= set(roupas.values_list("operador", flat=True))
    operadores |= set(pessoas.exclude(credenciado_por=None).values_list("credenciado_por", flat=True))

    return {
        "publico": publico,
        "acesso": acesso,
        "servicos": servicos,
        "alimentacao": alimentacao,
        "fornecedores": fornecedores,
        "refeicoes_entregues": refeicoes.count(),
        "refeicoes_recebidas": _soma(recebimentos),
        "vestuario": vestuario,
        "equipe": len(operadores),
    }


def linhas_csv(mutirao, dados: dict):
    """O relatório em linhas (seção; indicador; valor) para abrir na planilha."""
    p, a, s, v = dados["publico"], dados["acesso"], dados["servicos"], dados["vestuario"]
    yield ("Mutirão", "Nome", mutirao.nome)
    yield ("Mutirão", "Local", mutirao.local)
    yield ("Mutirão", "Período", f"{mutirao.data_inicio:%d/%m/%Y} a {mutirao.data_fim:%d/%m/%Y}")
    yield ("Mutirão", "Pessoas da equipe que registraram ações", dados["equipe"])
    yield ("Público", "Pessoas credenciadas", p["credenciadas"])
    yield ("Público", "Com nome social", p["com_nome_social"])
    yield ("Público", "Com documento", p["com_documento"])
    yield ("Público", "Com foto do rosto", p["com_foto"])
    for item in p["por_prioridade"]:
        yield ("Público por prioridade", item["rotulo"], item["valor"])
    for dia, total in p["por_dia"]:
        yield ("Credenciamento por dia", f"{dia:%d/%m/%Y}", total)
    yield ("Entrada e saída", "Lotação máxima", a["lotacao"] if a["lotacao"] is not None else "sem limite")
    yield ("Entrada e saída", "Entradas no evento", a["entradas"])
    yield ("Entrada e saída", "Saídas do evento", a["saidas"])
    yield ("Entrada e saída", "Maior número de pessoas ao mesmo tempo", a["pico"])
    if a["pico_em"]:
        yield ("Entrada e saída", "Quando foi o maior número", f"{a['pico_em']:%d/%m/%Y %H:%M}")
    yield ("Acessos", "Total de passagens pelos postos", a["total"])
    for setor, passagens, pessoas in a["por_setor"]:
        yield ("Acessos por setor", f"{setor}: passagens", passagens)
        yield ("Acessos por setor", f"{setor}: pessoas", pessoas)
    for item in a["por_metodo"]:
        yield ("Acessos por método", item["rotulo"], item["valor"])
    yield ("Conferências", "Total", a["conferencias"]["total"])
    yield ("Conferências", "Liberadas pelo operador", a["conferencias"]["liberadas"])
    yield ("Conferências", "Não liberadas", a["conferencias"]["nao_liberadas"])
    yield ("Serviços", "Atendimentos", s["total"])
    yield ("Serviços", "Pessoas atendidas", s["pessoas"])
    for item in s["tabela"]:
        yield ("Atendimentos", f"{item['instituicao__nome']} · {item['tipo_servico__nome']}", item["n"])
    for item in s["triagem"]:
        yield ("Triagem: serviços procurados", item["servicos_desejados__nome"], item["n"])
    for linha in dados["alimentacao"]:
        for tipo in TipoRefeicao:
            numeros = linha[tipo.value]
            yield (f"Alimentação {linha['dia']:%d/%m/%Y}", f"{tipo.label}: recebido", numeros["recebido"])
            yield (f"Alimentação {linha['dia']:%d/%m/%Y}", f"{tipo.label}: entregue", numeros["entregue"])
    for item in dados["fornecedores"]:
        yield ("Fornecedores", f"{item['fornecedor']} · {item['tipo']}", item["t"])
    yield ("Roupas", "Peças doadas", v["doadas"])
    yield ("Roupas", "Peças entregues", v["entregues"])
    yield ("Roupas", "Pessoas que receberam", v["pessoas"])
    for item in v["doadores"]:
        yield ("Doadores de roupa", item["doador"], item["t"])
    for item in v["pecas"]:
        yield ("Roupas por peça", f"{item['tipo']} {item['tamanho']}: entregues", item["entregues"])
