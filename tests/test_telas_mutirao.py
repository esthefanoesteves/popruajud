"""Coordenação: painel em tempo real (RF-15), relatório final (RF-16) e encerramento (RF-18)."""

import pytest
from django.urls import reverse
from django.utils import timezone

from acesso.models import Metodo, RegistroAcesso, Resultado
from auditoria.models import RegistroAuditoria
from credenciamento.models import DadosFaciais, Pessoa
from entregas.models import EntregaRefeicao, RecebimentoRefeicao
from mutirao import indicadores, perfis
from mutirao.models import Posto, Setor
from tests.conftest import com_rosto


@pytest.fixture
def coordenacao(client, equipe):
    usuario = equipe(perfis.COORDENACAO, "coordenadora")
    client.force_login(usuario)
    return usuario


@pytest.fixture
def movimento(mutirao_hoje, coordenacao):
    """Um dia de mutirão: 3 pessoas, 2 passagens, 1 conferência pendente e refeições."""
    posto = Posto.objects.create(mutirao=mutirao_hoje, nome="Almoço 1", setor=Setor.ALIMENTOS)
    a, b, _ = (Pessoa.objects.create(mutirao=mutirao_hoje, nome=n, prioridade=p)
               for n, p in (("A", "IDOSA"), ("B", ""), ("C", "GESTANTE")))
    RegistroAcesso.objects.create(pessoa=a, posto=posto, metodo=Metodo.QR,
                                  resultado=Resultado.CONFIRMADO, operador=coordenacao)
    RegistroAcesso.objects.create(pessoa=b, posto=posto, metodo=Metodo.NUMERO,
                                  resultado=Resultado.CONFERENCIA, operador=coordenacao)
    hoje = timezone.localdate()
    RecebimentoRefeicao.objects.create(mutirao=mutirao_hoje, fornecedor="Cozinha Solidária", tipo="ALMOCO",
                                       quantidade=10, data=hoje, registrado_por=coordenacao)
    EntregaRefeicao.objects.create(pessoa=a, posto=posto, tipo="ALMOCO", data=hoje, operador=coordenacao)
    return mutirao_hoje


def test_painel_atual_abre_o_mutirao_de_hoje(client, movimento):
    resposta = client.get(reverse("mutirao:painel_atual"))

    assert resposta.url == reverse("mutirao:painel", args=[movimento.pk])


def test_painel_mostra_os_numeros_do_dia(client, movimento):
    html = client.get(reverse("mutirao:painel", args=[movimento.pk])).content.decode()

    assert '<p class="pj-kpi-valor">3</p>' in html  # credenciadas
    assert '<p class="pj-kpi-valor">2</p>' in html  # passagens
    assert "Aguardando o operador" in html  # a conferência pendente
    assert "1 entregue de 10 recebidas" in html
    assert 'data-atualizar="' in html


def test_painel_parcial_so_traz_os_numeros(client, movimento):
    resposta = client.get(reverse("mutirao:painel", args=[movimento.pk]), {"parcial": 1, "dia": "todos"})

    html = resposta.content.decode()
    assert "<html" not in html and "pj-kpis" in html
    assert "no-cache" in resposta["Cache-Control"]


def test_relatorio_final_e_planilha(client, movimento):
    html = client.get(reverse("mutirao:relatorio", args=[movimento.pk])).content.decode()
    planilha = client.get(reverse("mutirao:relatorio_csv", args=[movimento.pk]))
    linhas = planilha.content.decode("utf-8-sig").splitlines()

    assert "1. Público atendido" in html and "6. Proteção dos dados" in html
    assert planilha["Content-Type"].startswith("text/csv")
    assert "Público;Pessoas credenciadas;3" in linhas
    assert "Fornecedores;Cozinha Solidária · Almoço;10" in linhas


def test_lista_de_mutiroes_conta_as_pessoas(client, movimento):
    html = client.get(reverse("mutirao:lista")).content.decode()

    assert "3 pessoas credenciadas" in html


def test_encerrar_apaga_os_dados_faciais(client, movimento):
    pessoa = Pessoa.objects.get(nome="A")
    com_rosto(pessoa, 1, 0, 0)
    url = reverse("mutirao:encerrar", args=[movimento.pk])

    client.post(url)  # sem marcar a confirmação, nada acontece
    assert DadosFaciais.objects.count() == 1

    resposta = client.post(url, {"confirmo": "sim"})

    movimento.refresh_from_db()
    assert resposta.url == reverse("mutirao:relatorio", args=[movimento.pk])
    assert movimento.encerrado_em is not None
    assert not DadosFaciais.objects.exists()
    assert Pessoa.objects.filter(mutirao=movimento).count() == 3
    auditoria = RegistroAuditoria.objects.get(acao="encerramento")
    assert auditoria.detalhes == {"dados_faciais_eliminados": 1}
    assert "foram apagados no encerramento" in client.get(resposta.url).content.decode()


def test_credenciador_nao_encerra(client, equipe, movimento):
    client.force_login(equipe(perfis.CREDENCIADOR, "credenciador"))

    assert client.post(reverse("mutirao:encerrar", args=[movimento.pk]), {"confirmo": "sim"}).status_code == 403


@pytest.mark.parametrize(
    ("usado", "total", "estado"),
    [(0, 0, "acabou"), (10, 10, "acabou"), (9, 10, "baixo"), (5, 10, "ok")],
)
def test_medidor_de_estoque(usado, total, estado):
    assert indicadores.medidor("Almoço", usado, total)["estado"] == estado


def test_barras_ordenam_do_maior_para_o_menor():
    linhas = indicadores.barras([("Roupas", 2), ("Alimentos", 8), ("Serviços", 0)])

    assert [(l["rotulo"], l["largura"], l["parte"]) for l in linhas] == [("Alimentos", 100.0, 80), ("Roupas", 25.0, 20)]
