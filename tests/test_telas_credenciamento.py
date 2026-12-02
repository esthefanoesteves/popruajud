"""Parte 1 das telas do celular: entrar, escolher o posto e credenciar (UC-01, UC-06, UC-07)."""

import json

import numpy as np
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from acesso.models import IndicadorCNJ, Instituicao, OfertaServico, Servico
from auditoria.models import RegistroAuditoria
from credenciamento.credencial import conteudo_do_qr, token_do_qr
from credenciamento.models import DadosFaciais, Pessoa
from credenciamento.regras import credenciar, parecidos
from mutirao.models import Mutirao, Posto, Setor
from mutirao.postos import CHAVE_POSTO

from .conftest import FETCH, SEM_ROSTO, ReconhecedorFalso, entrar_no_posto, foto


def arquivo(conteudo: bytes, nome="foto.jpg"):
    return SimpleUploadedFile(nome, conteudo, content_type="image/jpeg")


def credenciar_com_foto(posto, operador, nome, imagem):
    modelo = ReconhecedorFalso().extrair_modelo(imagem)
    pessoa = credenciar(
        posto=posto, operador=operador, codigo_envio=f"teste-{nome}", consentiu=True,
        nome=nome, foto=imagem, modelo=modelo,
    )
    return pessoa


@pytest.fixture
def cpf_oferecido(mutirao_hoje):
    cpf = Servico.objects.get(indicador_cnj=IndicadorCNJ.CPF)
    receita = Instituicao.objects.create(nome="Receita Federal", sigla="RFB")
    OfertaServico.objects.create(mutirao=mutirao_hoje, servico=cpf, instituicao=receita)
    return cpf


@pytest.fixture
def no_credenciamento(client, credenciador, postos):
    return entrar_no_posto(client, credenciador, postos[Setor.CREDENCIAMENTO])


def dados_do_envio(**extra):
    dados = {"codigo_envio": "codigo-1", "consentiu": "nao", "nome": "Joana", "prioridade": ""}
    dados.update(extra)
    return dados


# ---------- Regras ----------


def test_parecidos_respeitam_limiar_ordem_e_maximo(postos, credenciador, mutirao_hoje):
    posto = postos[Setor.CREDENCIAMENTO]
    for i in range(4):
        credenciar_com_foto(posto, credenciador, f"Ana {i}", foto("ana", 0.05, extra=str(i)))
    credenciar_com_foto(posto, credenciador, "Bruno", foto("bruno"))
    sem_foto = credenciar(posto=posto, operador=credenciador, codigo_envio="x", consentiu=False, nome="Sem foto")

    modelo = ReconhecedorFalso().extrair_modelo(foto("ana", 0.05, extra="nova"))
    achados = parecidos(modelo, mutirao_hoje)

    assert len(achados) == 3
    assert [a.similaridade for a in achados] == sorted((a.similaridade for a in achados), reverse=True)
    nomes = set(Pessoa.objects.filter(pk__in=[a.pessoa_id for a in achados]).values_list("nome", flat=True))
    assert nomes <= {f"Ana {i}" for i in range(4)}
    assert sem_foto.pk not in {a.pessoa_id for a in achados}


def test_parecidos_so_olham_o_mesmo_mutirao(postos, credenciador, mutirao_hoje):
    outro = Mutirao.objects.create(
        nome="Outro", local="X", data_inicio=mutirao_hoje.data_inicio, data_fim=mutirao_hoje.data_fim,
        hora_abertura=mutirao_hoje.hora_abertura, hora_encerramento=mutirao_hoje.hora_encerramento,
        cota_roupas_pessoa=1,
    )
    posto_outro = Posto.objects.create(mutirao=outro, nome="Cred", setor=Setor.CREDENCIAMENTO)
    credenciar_com_foto(posto_outro, credenciador, "Ana", foto("ana"))
    modelo = ReconhecedorFalso().extrair_modelo(foto("ana"))
    assert parecidos(modelo, mutirao_hoje) == []


def test_credenciar_grava_pessoa_foto_modelo_servicos_e_auditoria(postos, credenciador, cpf_oferecido):
    posto = postos[Setor.CREDENCIAMENTO]
    imagem = foto("carla")
    pessoa = credenciar(
        posto=posto, operador=credenciador, codigo_envio="abc", consentiu=True, nome="Carla",
        nome_social="Carla S.", prioridade="IDOSA", servicos=[cpf_oferecido],
        foto=imagem, modelo=ReconhecedorFalso().extrair_modelo(imagem),
    )
    pessoa.refresh_from_db()
    assert pessoa.consentiu_foto is True and pessoa.consentimento_em is not None
    assert pessoa.credenciado_por == credenciador
    assert list(pessoa.servicos_desejados.all()) == [cpf_oferecido]
    assert pessoa.dados_faciais.obter_foto() == imagem
    registro = RegistroAuditoria.objects.get(acao="credenciamento")
    assert registro.posto == posto
    assert registro.detalhes["com_foto"] is True
    assert registro.detalhes["servicos"] == ["CPF"]


def test_credenciar_sem_foto(postos, credenciador):
    pessoa = credenciar(
        posto=postos[Setor.CREDENCIAMENTO], operador=credenciador, codigo_envio="c",
        consentiu=False, nome="Davi",
    )
    assert pessoa.consentiu_foto is False
    assert not DadosFaciais.objects.filter(pessoa=pessoa).exists()


def test_credenciar_desfaz_tudo_se_algo_falhar(postos, credenciador, monkeypatch):
    def quebrar(*args, **kwargs):
        raise RuntimeError("falha no meio")

    monkeypatch.setattr(DadosFaciais, "save", quebrar)
    imagem = foto("eva")
    with pytest.raises(RuntimeError):
        credenciar(
            posto=postos[Setor.CREDENCIAMENTO], operador=credenciador, codigo_envio="e",
            consentiu=True, nome="Eva", foto=imagem, modelo=ReconhecedorFalso().extrair_modelo(imagem),
        )
    assert not Pessoa.objects.exists()
    assert not RegistroAuditoria.objects.exists()


def test_credenciar_recusa_foto_sem_consentimento(postos, credenciador):
    """RD-02."""
    imagem = foto("fabio")
    with pytest.raises(ValueError):
        credenciar(
            posto=postos[Setor.CREDENCIAMENTO], operador=credenciador, codigo_envio="f",
            consentiu=False, nome="Fábio", foto=imagem, modelo=ReconhecedorFalso().extrair_modelo(imagem),
        )


def test_qr_da_credencial_leva_so_o_token(pessoa):
    """RF-06: sem dados pessoais no QR."""
    conteudo = conteudo_do_qr(pessoa)
    assert pessoa.nome not in conteudo
    assert token_do_qr(conteudo) == pessoa.token_qr
    assert token_do_qr("https://exemplo.com") is None
    assert token_do_qr("popruajud:nao-e-uuid") is None


# ---------- Entrar e escolher o posto ----------


def test_login_obrigatorio(client, postos):
    for url in ["/", "/posto/", "/credenciamento/", "/credenciamento/pronto/"]:
        resposta = client.get(url)
        assert resposta.status_code == 302 and resposta.url.startswith("/entrar/"), url


def test_fetch_sem_sessao_recebe_json(client, postos):
    """E5: a tela avisa "Sua sessão expirou" em vez de receber a página de login."""
    resposta = client.post("/credenciamento/checar-foto/", **FETCH)
    assert resposta.status_code == 401
    assert resposta.json()["erro"] == "Sua sessão expirou. Entre de novo."


def test_tela_de_login_abre(client, db):
    resposta = client.get("/entrar/")
    assert resposta.status_code == 200
    assert "Usuário" in resposta.content.decode()


def test_cada_perfil_ve_so_os_seus_postos(client, credenciador, operador_de_posto, postos):
    client.force_login(operador_de_posto)
    pagina = client.get("/posto/?trocar=1").content.decode()
    assert "Serviços 1" in pagina and "Alimentos 1" in pagina and "Roupas 1" in pagina
    assert "Credenciamento 1" not in pagina


def test_posto_unico_e_escolhido_sozinho(client, credenciador, postos):
    client.force_login(credenciador)
    resposta = client.get("/posto/")
    assert resposta.status_code == 302 and resposta.url == "/credenciamento/"
    assert client.session[CHAVE_POSTO] == postos[Setor.CREDENCIAMENTO].pk


def test_escolher_posto_por_post(client, operador_de_posto, postos):
    client.force_login(operador_de_posto)
    resposta = client.post("/posto/", {"posto": postos[Setor.ALIMENTOS].pk})
    assert resposta.status_code == 302 and resposta.url == "/atender/"
    # Posto de outro setor não aparece nem pode ser escolhido.
    client.post("/posto/", {"posto": postos[Setor.CREDENCIAMENTO].pk})
    assert client.session[CHAVE_POSTO] == postos[Setor.ALIMENTOS].pk


def test_mutirao_fora_das_datas_ou_encerrado_nao_tem_posto(client, credenciador, postos, mutirao_hoje):
    mutirao_hoje.encerrado_em = timezone.now()
    mutirao_hoje.save()
    client.force_login(credenciador)
    assert "Nenhum posto disponível" in client.get("/posto/").content.decode()


def test_posto_que_deixa_de_valer_volta_para_a_escolha(no_credenciamento, postos):
    posto = postos[Setor.CREDENCIAMENTO]
    posto.ativo = False
    posto.save()
    resposta = no_credenciamento.get("/credenciamento/")
    assert resposta.status_code == 302 and resposta.url == "/posto/"


def test_operador_de_posto_nao_entra_no_credenciamento(client, operador_de_posto, postos):
    entrar_no_posto(client, operador_de_posto, postos[Setor.CREDENCIAMENTO])
    resposta = client.get("/credenciamento/")
    assert resposta.status_code == 302 and resposta.url == "/posto/"
    assert Pessoa.objects.count() == 0


# ---------- Credenciamento (UC-06) ----------


def test_pagina_mostra_termo_e_servicos_oferecidos(no_credenciamento, cpf_oferecido):
    pagina = no_credenciamento.get("/credenciamento/").content.decode()
    assert "Termo da foto" in pagina and "Aceitou a foto" in pagina
    assert "Só o nome é obrigatório" in pagina
    rg = Servico.objects.get(indicador_cnj=IndicadorCNJ.RG)
    assert f'name="servicos" value="{cpf_oferecido.pk}"' in pagina
    assert f'name="servicos" value="{rg.pk}"' not in pagina  # não oferecido neste mutirão (RN-06)


def test_checagem_sem_rosto(no_credenciamento, reconhecedor):
    """E1."""
    resposta = no_credenciamento.post("/credenciamento/checar-foto/", {"foto": arquivo(SEM_ROSTO)}, **FETCH)
    assert resposta.status_code == 422
    assert "Nenhum rosto encontrado" in resposta.json()["erro"]


def test_checagem_com_modelos_ausentes_responde_503(no_credenciamento, sem_modelos):
    """E2: o credenciamento não para."""
    resposta = no_credenciamento.post("/credenciamento/checar-foto/", {"foto": arquivo(foto("x"))}, **FETCH)
    assert resposta.status_code == 503
    assert "Siga sem foto" in resposta.json()["erro"]


def test_checagem_acha_parecido_e_serve_a_foto_so_dele(no_credenciamento, reconhecedor, postos, credenciador):
    posto = postos[Setor.CREDENCIAMENTO]
    ana = credenciar_com_foto(posto, credenciador, "Ana", foto("ana"))
    bruno = credenciar_com_foto(posto, credenciador, "Bruno", foto("bruno"))

    resposta = no_credenciamento.post(
        "/credenciamento/checar-foto/", {"foto": arquivo(foto("ana", extra="de novo"))}, **FETCH
    )
    corpo = resposta.json()
    assert resposta.status_code == 200 and corpo["rosto"] is True
    assert [p["credencial"] for p in corpo["parecidos"]] == [ana.credencial]

    foto_ana = no_credenciamento.get(corpo["parecidos"][0]["foto_url"])
    assert foto_ana.status_code == 200
    assert foto_ana.content == foto("ana")
    assert "no-store" in foto_ana["Cache-Control"]
    # Quem não apareceu como parecido nesta sessão não tem a foto servida.
    assert no_credenciamento.get(f"/credenciamento/foto/{bruno.pk}/").status_code == 404


def test_mesma_pessoa_nao_cria_nada_e_audita(no_credenciamento, reconhecedor, postos, credenciador):
    """UC-06 A2."""
    ana = credenciar_com_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Ana", foto("ana"))
    no_credenciamento.post("/credenciamento/checar-foto/", {"foto": arquivo(foto("ana", extra="2"))}, **FETCH)

    resposta = no_credenciamento.post(f"/credenciamento/mesma-pessoa/{ana.pk}/", **FETCH)
    assert resposta.json()["pronto_url"] == "/credenciamento/pronto/"
    assert Pessoa.objects.count() == 1
    assert RegistroAuditoria.objects.filter(acao="duplicidade_confirmada").count() == 1

    pronto = no_credenciamento.get("/credenciamento/pronto/").content.decode()
    assert ana.credencial in pronto and "já tinha credencial" in pronto


def test_mesma_pessoa_exige_ter_aparecido_na_checagem(no_credenciamento, postos, credenciador):
    ana = credenciar_com_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Ana", foto("ana"))
    assert no_credenciamento.post(f"/credenciamento/mesma-pessoa/{ana.pk}/", **FETCH).status_code == 404


def test_envio_com_foto_grava_e_mostra_pronto(no_credenciamento, reconhecedor, cpf_oferecido):
    resposta = no_credenciamento.post("/credenciamento/", dados_do_envio(
        consentiu="sim", foto=arquivo(foto("gil")), nome="Gilberto", nome_social="Gil",
        prioridade="DEFICIENCIA", servicos=[cpf_oferecido.pk],
    ), **FETCH)
    assert resposta.status_code == 200, resposta.content
    assert resposta.json() == {"ok": True, "pronto_url": "/credenciamento/pronto/"}

    pessoa = Pessoa.objects.get()
    assert pessoa.nome_exibicao == "Gil"
    assert pessoa.dados_faciais.obter_foto() == foto("gil")
    # O modelo foi extraído no servidor, não veio do navegador.
    assert np.allclose(pessoa.dados_faciais.obter_modelo(), ReconhecedorFalso().extrair_modelo(foto("gil")))

    pronto = no_credenciamento.get("/credenciamento/pronto/").content.decode()
    assert "0001" in pronto and "Gil" in pronto and "Pessoa com deficiência" in pronto
    assert "Foto registrada" in pronto


def test_envio_sem_foto_pede_a_credencial_qr(no_credenciamento):
    """UC-06 A1 e UC-07."""
    no_credenciamento.post("/credenciamento/", dados_do_envio(nome="Helena"), **FETCH)
    pronto = no_credenciamento.get("/credenciamento/pronto/").content.decode()
    assert "Entregue a credencial QR nº 0001" in pronto

    credencial = no_credenciamento.get("/credenciamento/credencial/")
    assert credencial.status_code == 200
    html = credencial.content.decode()
    assert "<svg" in html and "Helena" in html and "0001" in html
    assert "<svg" in no_credenciamento.get("/credenciamento/credencial/?formato=pulseira").content.decode()


def test_mesmo_envio_repetido_cria_uma_pessoa_so(no_credenciamento):
    dados = dados_do_envio(codigo_envio="repetido", nome="Igor")
    no_credenciamento.post("/credenciamento/", dados, **FETCH)
    segunda = no_credenciamento.post("/credenciamento/", dados, **FETCH)
    assert segunda.json()["ok"] is True
    assert Pessoa.objects.count() == 1


def test_servico_nao_oferecido_e_recusado(no_credenciamento, cpf_oferecido):
    """RN-06."""
    rg = Servico.objects.get(indicador_cnj=IndicadorCNJ.RG)
    resposta = no_credenciamento.post("/credenciamento/", dados_do_envio(servicos=[rg.pk]), **FETCH)
    corpo = resposta.json()
    assert resposta.status_code == 400
    assert corpo["etapa"] == "triagem" and "servicos" in corpo["erros"]
    assert not Pessoa.objects.exists()


def test_foto_sem_consentimento_e_recusada(no_credenciamento, reconhecedor):
    """RD-02."""
    resposta = no_credenciamento.post(
        "/credenciamento/", dados_do_envio(consentiu="nao", foto=arquivo(foto("jose"))), **FETCH
    )
    assert resposta.status_code == 400
    assert resposta.json()["etapa"] == "foto"
    assert not Pessoa.objects.exists()


def test_nome_obrigatorio_volta_para_a_etapa_de_dados(no_credenciamento):
    """RNF-10 e E4."""
    resposta = no_credenciamento.post("/credenciamento/", dados_do_envio(nome=""), **FETCH)
    corpo = resposta.json()
    assert corpo["etapa"] == "dados"
    assert corpo["erros"]["nome"][0]["message"] == "Informe o nome."


def test_nascimento_no_futuro_e_recusado(no_credenciamento):
    resposta = no_credenciamento.post(
        "/credenciamento/", dados_do_envio(data_nascimento="2999-01-01"), **FETCH
    )
    assert "data_nascimento" in resposta.json()["erros"]


def test_foto_sem_rosto_no_envio_final(no_credenciamento, reconhecedor):
    resposta = no_credenciamento.post(
        "/credenciamento/", dados_do_envio(consentiu="sim", foto=arquivo(SEM_ROSTO)), **FETCH
    )
    assert resposta.status_code == 422 and resposta.json()["etapa"] == "foto"
    assert not Pessoa.objects.exists()


def test_parecidos_descartados_vao_para_a_auditoria(no_credenciamento, reconhecedor, postos, credenciador):
    """UC-06 A2: "É outra pessoa"."""
    ana = credenciar_com_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Ana", foto("ana"))
    no_credenciamento.post("/credenciamento/checar-foto/", {"foto": arquivo(foto("ana", extra="g"))}, **FETCH)
    no_credenciamento.post("/credenciamento/", dados_do_envio(
        codigo_envio="gemea", consentiu="sim", foto=arquivo(foto("ana", extra="g")), nome="Ana Gêmea",
        parecidos_descartados=[ana.pk],
    ), **FETCH)
    registro = RegistroAuditoria.objects.filter(acao="credenciamento").latest("pk")
    assert registro.detalhes["parecidos_descartados"] == [ana.credencial]


def test_pronto_mostra_so_a_ultima_pessoa(no_credenciamento):
    no_credenciamento.post("/credenciamento/", dados_do_envio(codigo_envio="1", nome="Primeira"), **FETCH)
    no_credenciamento.post("/credenciamento/", dados_do_envio(codigo_envio="2", nome="Segunda"), **FETCH)
    pronto = no_credenciamento.get("/credenciamento/pronto/").content.decode()
    assert "Segunda" in pronto and "Primeira" not in pronto


def test_pronto_sem_credenciamento_volta_para_o_inicio(no_credenciamento):
    resposta = no_credenciamento.get("/credenciamento/pronto/")
    assert resposta.status_code == 302 and resposta.url == "/credenciamento/"


def test_segunda_via_pelo_painel(client, coordenador, credenciador, postos):
    pessoa = credenciar(
        posto=postos[Setor.CREDENCIAMENTO], operador=credenciador, codigo_envio="v",
        consentiu=False, nome="Lia",
    )
    url = f"/credenciamento/credencial/{pessoa.token_qr}/"
    client.force_login(credenciador)
    assert client.get(url).status_code == 403  # o credenciador não consulta credenciados
    client.force_login(coordenador)
    assert client.get(url).status_code == 200


def test_segunda_via_e_correcao_pelo_painel_vao_para_a_auditoria(client, coordenador, credenciador, postos):
    """RF-06 e RF-17: a tela da pessoa no painel leva à segunda via; a correção fica na auditoria."""
    pessoa = credenciar(
        posto=postos[Setor.CREDENCIAMENTO], operador=credenciador, codigo_envio="painel",
        consentiu=False, nome="Nome Errado",
    )
    client.force_login(coordenador)
    url = f"/admin/credenciamento/pessoa/{pessoa.pk}/change/"
    pagina = client.get(url).content.decode()
    assert f"/credenciamento/credencial/{pessoa.token_qr}/" in pagina
    resposta = client.post(url, {
        "mutirao": pessoa.mutirao_id, "nome": "Nome Certo", "nome_social": "", "data_nascimento": "",
        "documento": "", "prioridade": "", "consentiu_foto": "false", "consentimento_em_0": "", "consentimento_em_1": "",
    })
    assert resposta.status_code == 302, resposta.content.decode()[:800]
    registro = RegistroAuditoria.objects.get(acao="alteracao_pessoa")
    assert registro.detalhes["mudancas"]["nome"] == {"antes": "Nome Errado", "depois": "Nome Certo"}
