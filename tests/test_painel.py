"""Gestão: painel em tempo real (UC-15), relatório do CNJ (UC-16), operadores (UC-02),
encerramento (UC-18) e retratos para a nuvem (RNF-04)."""

import json
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from acesso.models import IndicadorCNJ, Instituicao, Metodo, OfertaServico, Resultado, Servico
from acesso.regras import conferir, registrar_acesso, registrar_atendimento
from auditoria.models import RegistroAuditoria
from credenciamento.regras import credenciar
from entregas.models import TipoRefeicao
from entregas.regras import entregar_refeicao, entregar_roupa_do_estoque, registrar_doacao, registrar_recebimento
from mutirao import perfis
from mutirao.models import Setor
from mutirao.postos import postos_disponiveis
from painel.grafico import colunas_empilhadas, teto_redondo
from painel.indicadores import SERIES_POR_HORA, indicadores_cnj, montar_retrato, numeros_do_dia, relatorio_final
from painel.models import EnvioRetrato, Retrato
from painel.nuvem import enviar_retrato

from .conftest import criar_usuario


@pytest.fixture
def movimento(postos, credenciador, operador_de_posto, mutirao_hoje):
    """Um dia de mutirão: 3 credenciados, acessos, atendimentos e entregas."""
    cred = postos[Setor.CREDENCIAMENTO]
    ana = credenciar(posto=cred, operador=credenciador, codigo_envio="a", consentiu=False, nome="Ana",
                     prioridade="IDOSA")
    bia = credenciar(posto=cred, operador=credenciador, codigo_envio="b", consentiu=False, nome="Bia")
    caio = credenciar(posto=cred, operador=credenciador, codigo_envio="c", consentiu=False, nome="Caio")
    receita = Instituicao.objects.create(nome="Receita Federal", sigla="RFB")
    poupatempo = Instituicao.objects.create(nome="Poupatempo")
    cpf = OfertaServico.objects.create(mutirao=mutirao_hoje, instituicao=receita,
                                       servico=Servico.objects.get(indicador_cnj=IndicadorCNJ.CPF))
    rg = OfertaServico.objects.create(mutirao=mutirao_hoje, instituicao=poupatempo,
                                      servico=Servico.objects.get(indicador_cnj=IndicadorCNJ.RG))
    segunda_via = Servico.objects.create(nome="RG segunda via", indicador_cnj=IndicadorCNJ.RG)
    rg2 = OfertaServico.objects.create(mutirao=mutirao_hoje, instituicao=poupatempo, servico=segunda_via)
    corte = OfertaServico.objects.create(mutirao=mutirao_hoje, instituicao=receita,
                                         servico=Servico.objects.create(nome="Corte de cabelo"))
    servicos, alimentos, roupas = postos[Setor.SERVICOS], postos[Setor.ALIMENTOS], postos[Setor.ROUPAS]
    op = operador_de_posto
    for pessoa in (ana, bia):
        registrar_acesso(pessoa=pessoa, posto=servicos, operador=op, metodo=Metodo.QR, resultado=Resultado.CONFIRMADO)
    conferir(pessoa=caio, posto=servicos, operador=op, similaridade=0.3, liberado=False)  # não liberado
    registrar_atendimento(pessoa=ana, oferta=cpf, posto=servicos, operador=op)
    registrar_atendimento(pessoa=ana, oferta=rg, posto=servicos, operador=op)
    registrar_atendimento(pessoa=bia, oferta=rg2, posto=servicos, operador=op)
    registrar_atendimento(pessoa=bia, oferta=corte, posto=servicos, operador=op)
    registrar_recebimento(mutirao=mutirao_hoje, fornecedor="Bom Prato", tipo=TipoRefeicao.ALMOCO,
                          quantidade=100, data=timezone.localdate(), operador=op)
    entregar_refeicao(ana, TipoRefeicao.ALMOCO, alimentos, op)
    entregar_refeicao(bia, TipoRefeicao.ALMOCO, alimentos, op)
    entregar_refeicao(bia, TipoRefeicao.CAFE, alimentos, op)
    registrar_doacao(mutirao=mutirao_hoje, doador="Paróquia", tipo_peca="Camiseta", tamanho="M", quantidade=10, operador=op)
    entregar_roupa_do_estoque(ana, "Camiseta", "M", roupas, op, quantidade=2)
    return {"ana": ana, "bia": bia, "caio": caio}


@pytest.fixture
def painel(client, coordenador):
    client.force_login(coordenador)
    return client


# ---------- Números ----------


def test_numeros_do_dia(mutirao_hoje, movimento):
    """RF-15."""
    numeros = numeros_do_dia(mutirao_hoje, timezone.localdate())
    assert numeros["credenciados"] == 3 and numeros["credenciados_no_dia"] == 3
    assert numeros["prioritarios"] == 1 and numeros["com_foto"] == 0
    setores = {s["setor"]: s for s in numeros["setores"]}
    assert setores["SERVICOS"]["no_dia"] == 2  # Caio não foi liberado
    assert setores["SERVICOS"]["ultima_hora"] == 2
    assert numeros["atendimentos_no_dia"] == 4
    assert (numeros["refeicoes_no_dia"], numeros["almocos_no_dia"], numeros["cafes_no_dia"]) == (3, 2, 1)
    assert numeros["pecas_no_dia"] == 2
    hora = timezone.localtime().hour
    linha = next(item for item in numeros["por_hora"] if item["hora"] == hora)
    assert (linha["refeicoes"], linha["pecas"], linha["atendimentos"]) == (3, 2, 4)
    almoco = next(item for item in numeros["estoque_refeicoes"] if item["tipo"] == "ALMOCO")
    assert (almoco["recebido"], almoco["entregue"], almoco["saldo"]) == (100, 2, 98)
    assert numeros["estoque_roupas"] == [{"tipo_peca": "Camiseta", "tamanho": "M", "saldo": 8}]


def test_horas_cobrem_o_horario_do_mutirao(mutirao_hoje):
    horas = [linha["hora"] for linha in numeros_do_dia(mutirao_hoje, timezone.localdate())["por_hora"]]
    assert horas[0] <= 10 and horas[-1] >= 15


def test_indicadores_do_cnj_somam_servicos_do_mesmo_indicador(mutirao_hoje, movimento):
    """RD-07 e RN-04: RG e RG segunda via somam em RG; corte de cabelo fica fora."""
    totais = {item["codigo"]: item["total"] for item in indicadores_cnj(mutirao_hoje)}
    assert len(totais) == 15
    assert totais["CPF"] == 1 and totais["RG"] == 2
    assert sum(totais.values()) == 3


def test_relatorio_final(mutirao_hoje, movimento):
    """RF-16."""
    relatorio = relatorio_final(mutirao_hoje)
    assert relatorio["total_cnj"] == 3 and relatorio["atendimentos_sem_indicador"] == 1
    assert relatorio["credenciados"] == 3 and relatorio["sem_foto"] == 3
    assert (relatorio["cafes"], relatorio["almocos"], relatorio["pecas"]) == (1, 2, 2)
    assert {p["codigo"]: p["total"] for p in relatorio["prioridades"]}["IDOSA"] == 1
    assert relatorio["por_instituicao"][0] == {"instituicao": "Poupatempo", "total": 2}
    assert sum(dia["atendimentos"] for dia in relatorio["por_dia"]) == 4


def test_retrato_leva_so_numeros(mutirao_hoje, movimento):
    """RNF-04: nome, credencial, foto e modelo facial não vão para a nuvem."""
    texto = json.dumps(montar_retrato(mutirao_hoje))
    for pessoa in movimento.values():
        assert pessoa.nome not in texto
        assert str(pessoa.token_qr) not in texto


# ---------- Gráfico ----------


def test_teto_redondo():
    assert teto_redondo(0) == (4, 1)
    assert teto_redondo(7) == (8, 2)
    assert teto_redondo(38) == (40, 10)
    assert teto_redondo(130) == (150, 50)


def test_colunas_empilhadas_tem_folga_e_ponta_arredondada_so_em_cima():
    linhas = [{"hora": 10, "refeicoes": 10, "pecas": 5, "atendimentos": 5}, {"hora": 11, "refeicoes": 0, "pecas": 0, "atendimentos": 0}]
    grafico = colunas_empilhadas(linhas, SERIES_POR_HORA)
    primeira, vazia = grafico["colunas"]
    assert [s["caminho"] is not None for s in primeira["segmentos"]] == [False, False, True]
    baixo, meio = primeira["segmentos"][0], primeira["segmentos"][1]
    assert baixo["y"] - (meio["y"] + meio["altura"]) == pytest.approx(2, abs=0.2)
    assert all(s["largura"] <= 24 for s in primeira["segmentos"])
    assert primeira["total"] == 20 and vazia["segmentos"] == []


# ---------- Telas ----------


def test_painel_abre_para_a_coordenacao(painel, mutirao_hoje, movimento):
    resposta = painel.get(f"/admin/painel/{mutirao_hoje.pk}/")
    pagina = resposta.content.decode()
    assert resposta.status_code == 200
    assert "Pessoas credenciadas" in pagina and "Entregas por hora" in pagina and "<svg" in pagina
    assert "Ver os números em tabela" in pagina
    # Coordenadas do SVG com ponto decimal: a vírgula do pt-BR quebra o desenho no navegador.
    import re

    assert not re.search(r'(x|y|y1|y2|width|height)="\d+,\d', pagina)
    parcial = painel.get(f"/admin/painel/{mutirao_hoje.pk}/?parcial=1").content.decode()
    assert "<html" not in parcial and "Pessoas por setor" in parcial


def test_lista_vai_direto_ao_mutirao_em_andamento(painel, mutirao_hoje):
    resposta = painel.get("/admin/painel/")
    assert resposta.status_code == 302 and resposta.url == f"/admin/painel/{mutirao_hoje.pk}/"
    assert painel.get("/admin/painel/?todos=1").status_code == 200


def test_painel_exige_coordenacao(client, operador_de_posto, mutirao_hoje):
    client.force_login(operador_de_posto)
    assert client.get(f"/admin/painel/{mutirao_hoje.pk}/").status_code == 302  # não é da equipe: vai ao login
    equipe_sem_perfil = get_user_model().objects.create_user("equipe", password="x", is_staff=True)
    client.force_login(equipe_sem_perfil)
    assert client.get(f"/admin/painel/{mutirao_hoje.pk}/").status_code == 403


def test_relatorio_e_csv(painel, mutirao_hoje, movimento):
    pagina = painel.get(f"/admin/painel/{mutirao_hoje.pk}/relatorio/").content.decode()
    assert "Indicadores do CNJ" in pagina and "Total dos 15 indicadores" in pagina
    csv = painel.get(f"/admin/painel/{mutirao_hoje.pk}/relatorio/?formato=csv")
    assert csv["Content-Type"].startswith("text/csv")
    texto = csv.content.decode("utf-8")
    assert texto.startswith("﻿") and "CPF;1" in texto and "RG;2" in texto
    assert RegistroAuditoria.objects.filter(acao="relatorio_cnj_csv").exists()


def test_inicio_do_admin_tem_atalhos(painel):
    pagina = painel.get("/admin/").content.decode()
    assert "Acompanhamento do mutirão" in pagina and "Painel em tempo real" in pagina


# ---------- Encerramento (UC-18) ----------


def test_encerrar_mutirao(painel, mutirao_hoje, postos, credenciador):
    url = f"/admin/mutirao/mutirao/{mutirao_hoje.pk}/encerrar/"
    assert "Sim, encerrar o mutirão" in painel.get(url).content.decode()
    resposta = painel.post(url)
    assert resposta.status_code == 302
    mutirao_hoje.refresh_from_db()
    assert mutirao_hoje.encerrado_em is not None
    assert RegistroAuditoria.objects.filter(acao="encerramento_mutirao").exists()
    assert postos_disponiveis(credenciador) == []
    # Fica só para leitura.
    assert "Encerrar mutirão" not in painel.get(f"/admin/mutirao/mutirao/{mutirao_hoje.pk}/change/").content.decode()
    assert painel.post(url).status_code == 403


# ---------- Operadores (UC-02) ----------


def test_coordenacao_cadastra_operador_com_perfil(painel, coordenador):
    resposta = painel.post("/admin/auth/user/add/", {
        "username": "voluntario1", "password1": "uma-senha-boa-123", "password2": "uma-senha-boa-123",
        "usable_password": "true",
    })
    assert resposta.status_code == 302, resposta.content.decode()[:500]
    usuario = get_user_model().objects.get(username="voluntario1")
    pagina = painel.get(f"/admin/auth/user/{usuario.pk}/change/").content.decode()
    assert "is_superuser" not in pagina and "user_permissions" not in pagina
    credenciador = Group.objects.get(name=perfis.CREDENCIADOR)
    resposta = painel.post(f"/admin/auth/user/{usuario.pk}/change/", {
        "username": "voluntario1", "first_name": "Vera", "last_name": "", "email": "",
        "is_active": "on", "groups": [credenciador.pk],
    })
    assert resposta.status_code == 302
    assert list(usuario.groups.all()) == [credenciador]
    assert RegistroAuditoria.objects.filter(acao="perfis_operador").exists()


def test_coordenacao_nao_ve_nem_altera_superusuario(painel):
    chefe = get_user_model().objects.create_superuser("chefe", password="x")
    assert "chefe" not in painel.get("/admin/auth/user/").content.decode()
    assert painel.get(f"/admin/auth/user/{chefe.pk}/change/").status_code in (302, 403, 404)


def test_coordenacao_tem_as_permissoes_do_painel(coordenador):
    for codigo in ("painel.ver_painel", "auth.add_user", "auditoria.view_registroauditoria"):
        assert coordenador.has_perm(codigo), codigo


# ---------- Nuvem (RNF-04) ----------


class RespostaFalsa:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@override_settings(NUVEM_URL="https://nuvem.exemplo/nuvem/retratos/", NUVEM_CHAVE="chave-secreta")
def test_enviar_retrato_com_sucesso(mutirao_hoje, movimento):
    with mock.patch("urllib.request.urlopen", return_value=RespostaFalsa()) as abrir:
        ok, mensagem = enviar_retrato(mutirao_hoje)
    assert ok and "Retrato enviado" in mensagem
    pedido = abrir.call_args.args[0]
    assert pedido.get_header("Authorization") == "Bearer chave-secreta"
    assert json.loads(pedido.data)["mutirao"]["nome"] == mutirao_hoje.nome
    assert EnvioRetrato.objects.get(mutirao=mutirao_hoje).ok


@override_settings(NUVEM_URL="https://nuvem.exemplo/nuvem/retratos/", NUVEM_CHAVE="chave-secreta")
def test_sem_internet_guarda_o_erro_e_tenta_no_proximo_ciclo(mutirao_hoje):
    import urllib.error

    with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("sem rede")):
        ok, mensagem = enviar_retrato(mutirao_hoje)
    assert not ok and "Sem conexão" in mensagem
    envio = EnvioRetrato.objects.get(mutirao=mutirao_hoje)
    assert envio.erro and not envio.ok


def test_sem_nuvem_configurada(mutirao_hoje):
    ok, mensagem = enviar_retrato(mutirao_hoje)
    assert not ok and "não configurada" in mensagem


@override_settings(NUVEM_URL="https://nuvem.exemplo/nuvem/retratos/", NUVEM_CHAVE="chave-secreta")
def test_comando_envia_os_mutiroes_em_andamento(mutirao_hoje, postos, capsys):
    with mock.patch("urllib.request.urlopen", return_value=RespostaFalsa()):
        call_command("enviar_retratos", "--uma-vez")
    assert "Retrato enviado" in capsys.readouterr().out


@pytest.fixture
def nuvem(client, settings):
    settings.MODO_NUVEM = True
    settings.ROOT_URLCONF = "config.urls_nuvem"
    settings.NUVEM_CHAVE = "chave-secreta"
    return client


def _postar(client, retrato, chave="chave-secreta"):
    return client.post("/nuvem/retratos/", data=json.dumps(retrato), content_type="application/json",
                       HTTP_AUTHORIZATION=f"Bearer {chave}")


def test_nuvem_recebe_e_mostra_o_retrato(nuvem, mutirao_hoje, movimento, coordenador):
    retrato = montar_retrato(mutirao_hoje)
    assert _postar(nuvem, retrato, chave="errada").status_code == 401
    assert _postar(nuvem, retrato).status_code == 200
    salvo = Retrato.objects.get()
    assert salvo.mutirao_nome == mutirao_hoje.nome

    nuvem.force_login(coordenador)
    assert "Retratos recebidos" in nuvem.get("/nuvem/").content.decode()
    pagina = nuvem.get(f"/nuvem/{salvo.pk}/").content.decode()
    assert "Pessoas credenciadas" in pagina and "somente leitura" in pagina
    relatorio = nuvem.get(f"/nuvem/{salvo.pk}/relatorio/").content.decode()
    assert "Total dos 15 indicadores" in relatorio
    # A nuvem não tem as telas dos postos.
    assert nuvem.get("/credenciamento/").status_code == 404


def test_nuvem_ignora_retrato_mais_velho_e_recusa_incompleto(nuvem, mutirao_hoje):
    novo = montar_retrato(mutirao_hoje)
    velho = montar_retrato(mutirao_hoje, agora=timezone.now() - timedelta(minutes=10))
    _postar(nuvem, novo)
    assert "ignorado" in _postar(nuvem, velho).json()
    assert Retrato.objects.get().gerado_em.isoformat() == novo["gerado_em"]
    assert _postar(nuvem, {"versao": 1}).status_code == 400
    resposta = nuvem.post("/nuvem/retratos/", data="isso não é json", content_type="application/json",
                          HTTP_AUTHORIZATION="Bearer chave-secreta")
    assert resposta.status_code == 400


# ---------- Dados de demonstração ----------


def test_dados_de_demonstracao(db, capsys):
    call_command("dados_demo", "--senha", "senha-demo-123", "--movimento", "15")
    call_command("dados_demo", "--senha", "outra-senha-456")  # rodar de novo aproveita o que existe
    from mutirao.models import Mutirao
    from mutirao.postos import postos_disponiveis

    mutirao = Mutirao.objects.get()
    assert mutirao.postos.count() == 6
    assert mutirao.pessoas.count() == 15
    assert OfertaServico.objects.filter(mutirao=mutirao).count() >= 16
    usuarios = get_user_model().objects
    assert usuarios.get(username="coordenacao").check_password("senha-demo-123")  # quem já existe mantém a senha
    assert len(postos_disponiveis(usuarios.get(username="credenciador"))) == 2
    assert len(postos_disponiveis(usuarios.get(username="operador"))) == 4
    relatorio = relatorio_final(mutirao)
    assert relatorio["atendimentos"] >= 15 and relatorio["total_cnj"] > 0
    assert RegistroAuditoria.objects.filter(acao="credenciamento").count() == 15
    assert "Operadores de demonstração" in capsys.readouterr().out


# ---------- Cópia de segurança (RNF-03) ----------


def test_copia_de_seguranca_cifrada_e_restauracao(movimento, tmp_path, settings):
    settings.COPIA_SEGURANCA_PASTA = tmp_path
    call_command("copia_seguranca", "--pasta", str(tmp_path), "--manter", "2")
    call_command("copia_seguranca", "--pasta", str(tmp_path), "--manter", "2")
    call_command("copia_seguranca", "--pasta", str(tmp_path), "--manter", "2")
    copias = sorted(tmp_path.glob("popruajud-*.json.gz.aes"))
    assert 1 <= len(copias) <= 2
    conteudo = copias[-1].read_bytes()
    assert b"Ana" not in conteudo and b"credenciamento" not in conteudo  # cifrada

    ana = movimento["ana"]
    from credenciamento.models import Pessoa

    Pessoa.objects.filter(pk=ana.pk).update(nome="Nome trocado")
    call_command("restaurar_copia", str(copias[-1]))
    ana.refresh_from_db()
    assert ana.nome == "Ana"


def test_copia_nao_copia_banco_sem_mutirao(tmp_path, db, capsys):
    # Banco novo, subido para restaurar: a cópia vazia não pode virar a mais recente da pasta.
    call_command("copia_seguranca", "--pasta", str(tmp_path))
    assert not list(tmp_path.glob("popruajud-*"))
    assert "nada para copiar" in capsys.readouterr().out


def test_restaurar_com_chave_errada(tmp_path, settings, mutirao):
    call_command("copia_seguranca", "--pasta", str(tmp_path))
    copia = next(tmp_path.glob("popruajud-*.json.gz.aes"))
    settings.CHAVE_DADOS_FACIAIS = b"x" * 32
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="CHAVE_DADOS_FACIAIS"):
        call_command("restaurar_copia", str(copia))
