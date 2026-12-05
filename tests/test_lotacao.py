"""Controle de lotação: quem entra e quem sai do evento, no posto de Entrada e saída."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from acesso import lotacao
from acesso.lotacao import EventoLotado, Lotacao, MovimentoInvalido
from acesso.models import Metodo, Movimento, RegistroAcesso, Resultado, Sentido
from auditoria.models import RegistroAuditoria
from credenciamento.models import Pessoa
from mutirao import perfis
from mutirao.models import Posto, Setor


@pytest.fixture
def portao(mutirao_hoje):
    return Posto.objects.create(mutirao=mutirao_hoje, nome="Portão 1", setor=Setor.ENTRADA)


@pytest.fixture
def pessoas(mutirao_hoje):
    return [Pessoa.objects.create(mutirao=mutirao_hoje, nome=nome) for nome in ("Ana", "Bia", "Caio")]


def _lotacao(mutirao, limite):
    mutirao.lotacao = limite
    mutirao.save()
    return mutirao


# ===== Regras =====


def test_entra_sai_e_pode_voltar(portao, pessoas, operador):
    ana = pessoas[0]
    lotacao.registrar_entrada(ana, portao, operador)

    assert lotacao.presentes(portao.mutirao) == 1
    with pytest.raises(MovimentoInvalido, match="já está no evento"):
        lotacao.registrar_entrada(ana, portao, operador)

    lotacao.registrar_saida(ana, portao, operador)

    assert lotacao.presentes(portao.mutirao) == 0
    with pytest.raises(MovimentoInvalido, match="Não há entrada de Ana hoje"):
        lotacao.registrar_saida(ana, portao, operador)

    lotacao.registrar_entrada(ana, portao, operador)
    assert lotacao.lotacao(portao.mutirao) == Lotacao(dentro=1, limite=None, entradas=2, saidas=1)
    acoes = RegistroAuditoria.objects.order_by("pk").values_list("acao", flat=True)
    assert list(acoes) == ["entrada", "saida", "entrada"]


def test_lotado_so_libera_quando_alguem_sai(portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 2)
    ana, bia, caio = pessoas
    lotacao.registrar_entrada(ana, portao, operador)
    lotacao.registrar_entrada(bia, portao, operador)

    assert lotacao.lotacao(mutirao).lotado
    with pytest.raises(EventoLotado, match="2 de 2 pessoas"):
        lotacao.registrar_entrada(caio, portao, operador)
    assert not Movimento.objects.filter(pessoa=caio).exists()

    lotacao.registrar_saida(ana, portao, operador)
    lotacao.registrar_entrada(caio, portao, operador)

    assert lotacao.presentes(mutirao) == 2


def test_cada_dia_comeca_com_o_evento_vazio(portao, pessoas, operador):
    ana = pessoas[0]
    entrada = lotacao.registrar_entrada(ana, portao, operador)
    Movimento.objects.filter(pk=entrada.pk).update(registrado_em=timezone.now() - timedelta(days=1))

    assert lotacao.presentes(portao.mutirao) == 0
    lotacao.registrar_entrada(ana, portao, operador)  # não ficou "dentro" desde ontem
    assert lotacao.presentes(portao.mutirao) == 1


def test_estado_da_lotacao():
    assert (Lotacao(5, 10, 6, 1).estado, Lotacao(5, 10, 6, 1).vagas) == ("ok", 5)
    assert Lotacao(9, 10, 9, 0).estado == "quase"
    assert (Lotacao(10, 10, 10, 0).estado, Lotacao(10, 10, 10, 0).vagas) == ("lotado", 0)
    assert (Lotacao(80, None, 80, 0).estado, Lotacao(80, None, 80, 0).vagas) == ("ok", None)


def test_maior_numero_de_pessoas_ao_mesmo_tempo(portao, pessoas, operador):
    ana, bia, caio = pessoas
    lotacao.registrar_entrada(ana, portao, operador)
    lotacao.registrar_entrada(bia, portao, operador)
    lotacao.registrar_saida(ana, portao, operador)
    lotacao.registrar_entrada(caio, portao, operador)
    ultima = lotacao.registrar_entrada(ana, portao, operador)

    assert lotacao.pico(portao.mutirao) == (3, ultima.registrado_em)


def test_maior_numero_de_um_dia(portao, pessoas, operador):
    for pessoa in pessoas:
        lotacao.registrar_entrada(pessoa, portao, operador)
    Movimento.objects.update(registrado_em=timezone.now() - timedelta(days=1))  # as três entraram ontem
    lotacao.registrar_entrada(pessoas[0], portao, operador)  # hoje, só a Ana

    assert lotacao.pico(portao.mutirao)[0] == 3
    assert lotacao.pico(portao.mutirao, timezone.localdate())[0] == 1


def test_lotacao_zero_nao_vale(mutirao):
    mutirao.lotacao = 0

    with pytest.raises(ValidationError) as erro:
        mutirao.full_clean()

    assert "deixe em branco" in erro.value.message_dict["lotacao"][0]


def test_perfis_registram_entrada_e_saida(db):
    for perfil in (perfis.OPERADOR_POSTO, perfis.COORDENACAO):
        grupo = Group.objects.get(name=perfil)
        assert grupo.permissions.filter(content_type__app_label="acesso", codename="add_movimento").exists()
    # A foto é obrigatória e fica guardada: a Coordenação não apaga os dados faciais.
    coordenacao = Group.objects.get(name=perfis.COORDENACAO)
    assert not coordenacao.permissions.filter(codename="delete_dadosfaciais").exists()


# ===== Posto de Entrada e saída no celular =====


@pytest.fixture
def porteiro(client, equipe):
    usuario = equipe(perfis.OPERADOR_POSTO, "porteiro")
    client.force_login(usuario)
    return usuario


def _liberado(posto, pessoa, operador):
    return RegistroAcesso.objects.create(
        pessoa=pessoa, posto=posto, metodo=Metodo.QR, resultado=Resultado.CONFIRMADO, operador=operador
    )


def _movimento(client, posto, registro, sentido):
    url = reverse("posto:movimento", args=[posto.pk, registro.pk])
    return client.post(url, {"sentido": sentido}, follow=True)


def test_posto_registra_a_entrada_e_a_saida(client, porteiro, portao, pessoas):
    _lotacao(portao.mutirao, 50)
    ana = pessoas[0]
    registro = _liberado(portao, ana, porteiro)
    tela = reverse("posto:registro", args=[portao.pk, registro.pk])
    assert "Registrar entrada" in client.get(tela).content.decode()

    resposta = _movimento(client, portao, registro, Sentido.ENTRADA)

    assert resposta.redirect_chain[-1][0] == reverse("posto:posto", args=[portao.pk])
    html = resposta.content.decode()
    assert "Entrada registrada: Ana. No evento agora: 1 de 50." in html
    assert "No evento agora" in html and "49 vagas" in html
    assert "Registrar saída" in client.get(tela).content.decode()

    resposta = _movimento(client, portao, _liberado(portao, ana, porteiro), Sentido.SAIDA)

    assert "Saída registrada: Ana. No evento agora: 0 de 50." in resposta.content.decode()
    assert list(Movimento.objects.order_by("pk").values_list("sentido", flat=True)) == ["ENTRADA", "SAIDA"]


def test_posto_recusa_a_entrada_com_o_evento_lotado(client, porteiro, portao, pessoas):
    _lotacao(portao.mutirao, 1)
    ana, bia, _ = pessoas
    lotacao.registrar_entrada(ana, portao, porteiro)
    registro = _liberado(portao, bia, porteiro)

    html = client.get(reverse("posto:registro", args=[portao.pk, registro.pk])).content.decode()
    assert "Evento lotado: 1 de 1 pessoa." in html and "Registrar entrada" not in html

    html = _movimento(client, portao, registro, Sentido.ENTRADA).content.decode()

    assert "Evento lotado: 1 de 1 pessoa." in html
    assert not Movimento.objects.filter(pessoa=bia).exists()


def test_entrada_so_depois_de_conferir_a_pessoa(client, porteiro, portao, pessoas):
    registro = RegistroAcesso.objects.create(
        pessoa=pessoas[0], posto=portao, metodo=Metodo.NUMERO, resultado=Resultado.CONFERENCIA, operador=porteiro
    )

    html = _movimento(client, portao, registro, Sentido.ENTRADA).content.decode()

    assert "Confira a pessoa antes de registrar." in html
    assert not Movimento.objects.exists()


def test_entrada_e_saida_so_no_posto_de_entrada(client, porteiro, mutirao_hoje, pessoas):
    almoco = Posto.objects.create(mutirao=mutirao_hoje, nome="Almoço 1", setor=Setor.ALIMENTOS)
    registro = _liberado(almoco, pessoas[0], porteiro)

    html = _movimento(client, almoco, registro, Sentido.ENTRADA).content.decode()

    assert "Esta ação não é deste posto." in html
    assert not Movimento.objects.exists()


def test_credenciador_nao_registra_entrada(client, equipe, portao, pessoas, operador):
    client.force_login(equipe(perfis.CREDENCIADOR, "credenciador"))
    registro = _liberado(portao, pessoas[0], operador)

    resposta = client.post(reverse("posto:movimento", args=[portao.pk, registro.pk]), {"sentido": "ENTRADA"})

    assert resposta.status_code == 403


# ===== Painel e relatório da Coordenação =====


@pytest.fixture
def coordenacao(client, equipe):
    client.force_login(equipe(perfis.COORDENACAO, "coordenadora"))


def test_painel_mostra_quantas_pessoas_estao_no_evento(client, coordenacao, portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 4)
    for pessoa in pessoas:
        lotacao.registrar_entrada(pessoa, portao, operador)
    lotacao.registrar_saida(pessoas[0], portao, operador)

    html = client.get(reverse("mutirao:painel", args=[mutirao.pk])).content.decode()

    assert "No evento agora" in html
    assert 'aria-valuenow="2"' in html and "de 4 pessoas de lotação · 2 vagas" in html
    assert "3 entradas e 1 saída hoje" in html


def test_painel_avisa_quando_lota(client, coordenacao, portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 2)
    for pessoa in pessoas[:2]:
        lotacao.registrar_entrada(pessoa, portao, operador)

    html = client.get(reverse("mutirao:painel", args=[mutirao.pk])).content.decode()

    assert "Evento lotado: a entrada só libera quando alguém sair" in html


def test_painel_mostra_quem_esta_no_evento_em_qualquer_dia_escolhido(client, coordenacao, portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 4)
    lotacao.registrar_entrada(pessoas[0], portao, operador)
    lotacao.registrar_entrada(pessoas[1], portao, operador)

    html = client.get(reverse("mutirao:painel", args=[mutirao.pk]), {"dia": "todos"}).content.decode()

    assert "No evento agora" in html and 'aria-valuenow="2"' in html
    assert "Entradas no evento" in html  # as de todos os dias, num cartão à parte


def test_fora_do_mutirao_o_painel_mostra_o_maior_numero_e_a_lotacao(client, coordenacao, portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 4)
    ana, bia, caio = pessoas
    lotacao.registrar_entrada(ana, portao, operador)
    segunda = lotacao.registrar_entrada(bia, portao, operador)
    lotacao.registrar_saida(ana, portao, operador)
    lotacao.registrar_entrada(caio, portao, operador)
    mutirao.encerrado_em = timezone.now()
    mutirao.save()
    momento = timezone.localtime(segunda.registrado_em)
    url = reverse("mutirao:painel", args=[mutirao.pk])

    html = client.get(url).content.decode()

    assert "No evento agora" not in html
    assert "Maior número no evento" in html and 'aria-valuenow="2"' in html
    assert f"de 4 pessoas de lotação · às {momento:%H:%M}" in html
    assert "Durante o mutirão, este cartão mostra quantas pessoas estão no evento agora." in html
    assert f"de 4 pessoas de lotação · em {momento:%d/%m} às {momento:%H:%M}" in client.get(
        url, {"dia": "todos"}
    ).content.decode()


def test_coordenacao_cadastra_a_lotacao_pelo_painel(client, coordenacao, mutirao_hoje):
    url = reverse("mutirao:painel", args=[mutirao_hoje.pk])
    cadastro = reverse("admin:mutirao_mutirao_change", args=[mutirao_hoje.pk]) + "#id_lotacao"

    html = client.get(url).content.decode()

    assert "sem limite de lotação" in html
    assert f'<a href="{cadastro}">Cadastrar a lotação</a>' in html
    _lotacao(mutirao_hoje, 30)
    assert f'<a href="{cadastro}">Alterar a lotação</a>' in client.get(url).content.decode()


def test_quem_so_ve_o_painel_nao_altera_a_lotacao(client, mutirao_hoje):
    leitor = get_user_model().objects.create_user("leitor", is_staff=True)
    leitor.user_permissions.add(Permission.objects.get(codename="view_mutirao", content_type__app_label="mutirao"))
    client.force_login(leitor)

    html = client.get(reverse("mutirao:painel", args=[mutirao_hoje.pk])).content.decode()

    assert "No evento agora" in html and "a lotação</a>" not in html


def test_lista_de_mutiroes_mostra_a_lotacao(admin_client, mutirao):
    html = admin_client.get(reverse("admin:mutirao_mutirao_changelist")).content.decode()

    assert "Lotação máxima" in html and "sem limite" in html


def test_relatorio_conta_entradas_saidas_e_o_maior_numero(client, coordenacao, portao, pessoas, operador):
    mutirao = _lotacao(portao.mutirao, 4)
    ana, bia, caio = pessoas
    lotacao.registrar_entrada(ana, portao, operador)
    lotacao.registrar_entrada(bia, portao, operador)
    lotacao.registrar_saida(ana, portao, operador)
    lotacao.registrar_entrada(caio, portao, operador)

    html = client.get(reverse("mutirao:relatorio", args=[mutirao.pk])).content.decode()
    planilha = client.get(reverse("mutirao:relatorio_csv", args=[mutirao.pk]))
    linhas = planilha.content.decode("utf-8-sig").splitlines()

    assert "Maior número de pessoas ao mesmo tempo" in html
    assert "Entrada e saída;Lotação máxima;4" in linhas
    assert "Entrada e saída;Entradas no evento;3" in linhas
    assert "Entrada e saída;Saídas do evento;1" in linhas
    assert "Entrada e saída;Maior número de pessoas ao mesmo tempo;2" in linhas
