"""Partes 2 e 3 das telas do celular: identificação por face ou QR (UC-08), Serviços (UC-09, UC-10),
Alimentos e Roupas (UC-11 a UC-14)."""

import io
from datetime import timedelta

import pytest
import segno
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from acesso import sessao
from acesso.models import Atendimento, IndicadorCNJ, Instituicao, OfertaServico, RegistroAcesso, Servico
from acesso.qr import ler_qr
from auditoria.models import RegistroAuditoria
from credenciamento.credencial import conteudo_do_qr
from credenciamento.models import Pessoa
from credenciamento.regras import credenciar
from entregas.models import DoacaoRoupa, EntregaRefeicao, EntregaRoupa, RecebimentoRefeicao
from entregas.regras import registrar_doacao
from mutirao.models import Mutirao, Posto, Setor

from .conftest import FETCH, SEM_ROSTO, ReconhecedorFalso, entrar_no_posto, foto


def arquivo(conteudo: bytes):
    return SimpleUploadedFile("captura.jpg", conteudo, content_type="image/jpeg")


def png_do_qr(texto: str) -> bytes:
    saida = io.BytesIO()
    segno.make(texto, error="m").save(saida, kind="png", scale=8, border=4)
    return saida.getvalue()


def com_foto(posto, operador, nome, imagem):
    return credenciar(
        posto=posto, operador=operador, codigo_envio=f"c-{nome}", consentiu=True, nome=nome,
        foto=imagem, modelo=ReconhecedorFalso().extrair_modelo(imagem),
    )


def sem_foto(posto, operador, nome):
    return credenciar(posto=posto, operador=operador, codigo_envio=f"s-{nome}", consentiu=False, nome=nome)


@pytest.fixture
def ana(postos, credenciador):
    return com_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Ana", foto("ana"))


@pytest.fixture
def bia(postos, credenciador):
    return sem_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Bia")


def no_posto(client, usuario, posto):
    return entrar_no_posto(client, usuario, posto)


def identificar(client, imagem, modo="face"):
    return client.post("/atender/identificar/", {"foto": arquivo(imagem), "modo": modo}, **FETCH)


@pytest.fixture
def em_servicos(client, operador_de_posto, postos):
    return no_posto(client, operador_de_posto, postos[Setor.SERVICOS])


@pytest.fixture
def em_alimentos(client, operador_de_posto, postos):
    return no_posto(client, operador_de_posto, postos[Setor.ALIMENTOS])


@pytest.fixture
def em_roupas(client, operador_de_posto, postos):
    return no_posto(client, operador_de_posto, postos[Setor.ROUPAS])


@pytest.fixture
def cpf_receita(mutirao_hoje):
    cpf = Servico.objects.get(indicador_cnj=IndicadorCNJ.CPF)
    receita = Instituicao.objects.create(nome="Receita Federal", sigla="RFB")
    return OfertaServico.objects.create(mutirao=mutirao_hoje, servico=cpf, instituicao=receita)


# ---------- Leitura do QR ----------


def test_ler_qr_de_uma_imagem_real(pessoa):
    assert ler_qr(png_do_qr(conteudo_do_qr(pessoa))) == conteudo_do_qr(pessoa)


def test_imagem_sem_qr():
    assert ler_qr(png_do_qr("x")[:50]) is None  # imagem quebrada
    assert ler_qr(b"nao e imagem") is None


# ---------- Identificação (UC-08) ----------


def test_tela_do_posto_abre(em_servicos):
    pagina = em_servicos.get("/atender/").content.decode()
    assert "Quem é a pessoa?" in pagina and "Credencial QR" in pagina


def test_face_confirmada_libera_e_registra_acesso(em_servicos, reconhecedor, ana, postos):
    """RF-08."""
    resposta = identificar(em_servicos, foto("ana", extra="no posto"))
    assert resposta.json() == {"resultado": "identificado", "url": "/atender/pessoa/"}
    acesso = RegistroAcesso.objects.get()
    assert (acesso.pessoa, acesso.posto, acesso.metodo, acesso.resultado) == (
        ana, postos[Setor.SERVICOS], "FACE", "CONFIRMADO")
    assert acesso.similaridade > 0.9
    assert RegistroAuditoria.objects.filter(acao="acesso").exists()

    pagina = em_servicos.get("/atender/pessoa/").content.decode()
    assert "Ana" in pagina and "Entrada liberada em Serviços" in pagina
    assert em_servicos.get(f"/atender/foto/{ana.pk}/").status_code == 200


def test_face_abaixo_do_limiar_vai_para_conferencia(em_servicos, reconhecedor, ana):
    """RF-14 e RD-04: o algoritmo não nega sozinho; o operador vê a foto de referência e decide."""
    resposta = identificar(em_servicos, foto("ana", ruido=3))
    assert resposta.json() == {"resultado": "conferir", "url": "/atender/conferir/"}
    assert not RegistroAcesso.objects.exists()

    pagina = em_servicos.get("/atender/conferir/").content.decode()
    assert "Confira a pessoa" in pagina and "Ana" in pagina
    assert em_servicos.get(f"/atender/foto/{ana.pk}/").status_code == 200

    decisao = em_servicos.post("/atender/conferir/", {"candidato": ana.pk, "decisao": "sim"})
    assert decisao.status_code == 302 and decisao.url == "/atender/pessoa/"
    acesso = RegistroAcesso.objects.get()
    assert (acesso.resultado, acesso.decisao_operador, acesso.liberado) == ("CONFERENCIA", "LIBERADO", True)


def test_conferencia_negada_registra_a_decisao_e_pede_o_qr(em_servicos, reconhecedor, ana):
    identificar(em_servicos, foto("ana", ruido=3))
    resposta = em_servicos.post("/atender/conferir/", {"candidato": ana.pk, "decisao": "nao"})
    assert resposta.status_code == 302 and resposta.url == "/atender/?modo=qr"
    acesso = RegistroAcesso.objects.get()
    assert (acesso.decisao_operador, acesso.liberado) == ("NAO_LIBERADO", False)
    assert RegistroAuditoria.objects.filter(acao="acesso_nao_liberado").exists()
    # A pessoa não ficou identificada: nada de entrega.
    assert em_servicos.get("/atender/pessoa/").status_code == 302


def test_toque_duplo_na_conferencia_nao_registra_duas_vezes(em_servicos, reconhecedor, ana):
    identificar(em_servicos, foto("ana", ruido=3))
    em_servicos.post("/atender/conferir/", {"candidato": ana.pk, "decisao": "nao"})
    em_servicos.post("/atender/conferir/", {"candidato": ana.pk, "decisao": "nao"})
    assert RegistroAcesso.objects.count() == 1


def test_ninguem_parecido(em_servicos, reconhecedor, ana):
    resposta = identificar(em_servicos, foto("zeca"))
    assert resposta.json()["resultado"] == "nao_encontrado"
    assert "credencial QR" in resposta.json()["erro"]


def test_sem_rosto_e_sem_modelos(em_servicos, reconhecedor):
    resposta = identificar(em_servicos, SEM_ROSTO)
    assert resposta.status_code == 422 and resposta.json()["resultado"] == "sem_rosto"


def test_reconhecimento_indisponivel_sugere_o_qr(em_servicos, sem_modelos):
    resposta = identificar(em_servicos, foto("x"))
    assert resposta.status_code == 503
    assert resposta.json()["resultado"] == "indisponivel"


def test_qr_identifica_quem_nao_tem_foto(em_servicos, bia):
    """RF-06 e RD-02: quem recusou a foto usa o QR e não perde nenhum serviço."""
    resposta = identificar(em_servicos, png_do_qr(conteudo_do_qr(bia)), modo="qr")
    assert resposta.json()["resultado"] == "identificado"
    acesso = RegistroAcesso.objects.get()
    assert (acesso.pessoa, acesso.metodo, acesso.resultado) == (bia, "QR", "CONFIRMADO")
    assert "Bia" in em_servicos.get("/atender/pessoa/").content.decode()


def test_qr_sem_codigo_e_de_outro_mutirao(em_servicos, postos, credenciador):
    assert identificar(em_servicos, png_do_qr("qualquer coisa"), modo="qr").json()["resultado"] == "qr_invalido"
    outro = Mutirao.objects.create(
        nome="Outro", local="X", data_inicio=timezone.localdate(), data_fim=timezone.localdate(),
        hora_abertura="10:00", hora_encerramento="16:00", cota_roupas_pessoa=1,
    )
    estranha = sem_foto(Posto.objects.create(mutirao=outro, nome="C", setor=Setor.CREDENCIAMENTO), credenciador, "Ex")
    resposta = identificar(em_servicos, png_do_qr(conteudo_do_qr(estranha)), modo="qr")
    assert resposta.json()["resultado"] == "qr_invalido"
    assert not RegistroAcesso.objects.exists()


def test_imagem_sem_qr_segue_lendo(em_servicos):
    assert identificar(em_servicos, b"\xff\xd8 nada", modo="qr").json() == {"resultado": "sem_qr"}


def test_foto_de_referencia_so_de_quem_foi_identificado(em_servicos, reconhecedor, ana, postos, credenciador):
    outra = com_foto(postos[Setor.CREDENCIAMENTO], credenciador, "Outra", foto("outra"))
    identificar(em_servicos, foto("ana", extra="2"))
    assert em_servicos.get(f"/atender/foto/{outra.pk}/").status_code == 404


def test_credenciador_nao_entra_nos_postos_de_atendimento(client, credenciador, postos):
    no_posto(client, credenciador, postos[Setor.SERVICOS])
    resposta = client.get("/atender/")
    assert resposta.status_code == 302 and resposta.url == "/posto/"


def test_identificacao_vence_em_10_minutos(em_alimentos, reconhecedor, ana):
    identificar(em_alimentos, foto("ana", extra="3"))
    estado = em_alimentos.session[sessao.CHAVE]
    estado["em"] = (timezone.now() - timedelta(minutes=11)).isoformat()
    s = em_alimentos.session
    s[sessao.CHAVE] = estado
    s.save()
    resposta = em_alimentos.post("/atender/refeicao/", {"tipo": "ALMOCO"})
    assert resposta.status_code == 302 and resposta.url == "/atender/"
    assert not EntregaRefeicao.objects.exists()


def test_proxima_pessoa_limpa_a_identificacao(em_servicos, reconhecedor, ana):
    identificar(em_servicos, foto("ana", extra="4"))
    em_servicos.post("/atender/proxima/")
    assert em_servicos.get("/atender/pessoa/").status_code == 302


# ---------- Serviços (UC-09 e UC-10) ----------


def test_registrar_atendimento(em_servicos, reconhecedor, ana, cpf_receita, operador_de_posto):
    """RF-09: por instituição e tipo de serviço, com auditoria."""
    ana.servicos_desejados.add(cpf_receita.servico)
    identificar(em_servicos, foto("ana", extra="5"))
    pagina = em_servicos.get("/atender/pessoa/").content.decode()
    assert "Pediu na triagem" in pagina and "Receita Federal" in pagina

    resposta = em_servicos.post("/atender/atendimento/", {"oferta": cpf_receita.pk}, follow=True)
    assert "Atendimento registrado: CPF" in resposta.content.decode()
    atendimento = Atendimento.objects.get()
    assert (atendimento.pessoa, atendimento.oferta, atendimento.operador) == (ana, cpf_receita, operador_de_posto)
    registro = RegistroAuditoria.objects.get(acao="atendimento")
    assert registro.detalhes["indicador_cnj"] == "CPF"


def test_atendimento_repetido_nao_conta_de_novo(em_servicos, reconhecedor, ana, cpf_receita):
    identificar(em_servicos, foto("ana", extra="6"))
    em_servicos.post("/atender/atendimento/", {"oferta": cpf_receita.pk})
    resposta = em_servicos.post("/atender/atendimento/", {"oferta": cpf_receita.pk}, follow=True)
    assert "Não contou de novo" in resposta.content.decode()
    assert Atendimento.objects.count() == 1


def test_atendimento_de_oferta_desativada_e_recusado(em_servicos, reconhecedor, ana, cpf_receita):
    """RN-06."""
    cpf_receita.ativo = False
    cpf_receita.save()
    identificar(em_servicos, foto("ana", extra="7"))
    resposta = em_servicos.post("/atender/atendimento/", {"oferta": cpf_receita.pk}, follow=True)
    assert "não é oferecido" in resposta.content.decode()
    assert not Atendimento.objects.exists()


def test_atendimento_exige_identificacao(em_servicos, cpf_receita):
    resposta = em_servicos.post("/atender/atendimento/", {"oferta": cpf_receita.pk})
    assert resposta.status_code == 302 and resposta.url == "/atender/"
    assert not Atendimento.objects.exists()


# ---------- Alimentos (UC-11 e UC-13) ----------


def test_entregar_almoco_e_bloquear_a_segunda_retirada(em_alimentos, reconhecedor, ana):
    """RF-10: um toque entrega; a segunda retirada aparece bloqueada com hora e posto."""
    identificar(em_alimentos, foto("ana", extra="8"))
    pagina = em_alimentos.get("/atender/pessoa/").content.decode()
    assert "Entregar almoço" in pagina and "Entregar café da manhã" in pagina

    primeira = em_alimentos.post("/atender/refeicao/", {"tipo": "ALMOCO"}, follow=True).content.decode()
    assert "Almoço entregue" in primeira
    assert "Almoço já retirado hoje" in primeira  # o botão vira bloqueio

    segunda = em_alimentos.post("/atender/refeicao/", {"tipo": "ALMOCO"}, follow=True).content.decode()
    assert "Segunda retirada bloqueada" in segunda
    assert EntregaRefeicao.objects.count() == 1


def test_bloqueio_vale_entre_postos(client, reconhecedor, ana, operador_de_posto, postos, mutirao_hoje):
    """A cota é da pessoa, não do posto: outro posto de Alimentos também bloqueia."""
    segundo = Posto.objects.create(mutirao=mutirao_hoje, nome="Alimentos 2", setor=Setor.ALIMENTOS)
    no_posto(client, operador_de_posto, postos[Setor.ALIMENTOS])
    identificar(client, foto("ana", extra="9"))
    client.post("/atender/refeicao/", {"tipo": "ALMOCO"})
    no_posto(client, operador_de_posto, segundo)
    identificar(client, foto("ana", extra="10"))
    pagina = client.get("/atender/pessoa/").content.decode()
    assert "Almoço já retirado hoje" in pagina and "Alimentos 1" in pagina


def test_recebimento_de_refeicoes(em_alimentos, postos):
    """UC-13 e RF-11."""
    assert em_alimentos.get("/atender/recebimento/").status_code == 200
    resposta = em_alimentos.post("/atender/recebimento/", {
        "fornecedor": "Bom  Prato", "tipo": "ALMOCO", "quantidade": 300, "data": timezone.localdate().isoformat(),
    })
    assert resposta.status_code == 302
    recebimento = RecebimentoRefeicao.objects.get()
    assert recebimento.fornecedor == "Bom Prato" and recebimento.quantidade == 300
    assert RegistroAuditoria.objects.get(acao="recebimento_refeicao").posto == postos[Setor.ALIMENTOS]
    assert "300" in em_alimentos.get("/atender/").content.decode()


def test_recebimento_invalido_mostra_erro(em_alimentos):
    resposta = em_alimentos.post("/atender/recebimento/", {"fornecedor": "", "tipo": "ALMOCO", "quantidade": 0})
    pagina = resposta.content.decode()
    assert resposta.status_code == 200 and "Informe o fornecedor." in pagina
    assert not RecebimentoRefeicao.objects.exists()


# ---------- Roupas (UC-12 e UC-14) ----------


def test_doacao_de_roupas(em_roupas, postos):
    """UC-14 e RF-13: tipo e tamanho padronizados para somar no estoque."""
    assert em_roupas.get("/atender/doacao/").status_code == 200
    em_roupas.post("/atender/doacao/", {"doador": "Paróquia", "tipo_peca": "camiseta ", "tamanho": "m", "quantidade": 5})
    doacao = DoacaoRoupa.objects.get()
    assert (doacao.tipo_peca, doacao.tamanho) == ("Camiseta", "M")
    assert RegistroAuditoria.objects.get(acao="doacao_roupa").posto == postos[Setor.ROUPAS]


def test_entregar_roupa_do_estoque_dentro_da_cota(em_roupas, reconhecedor, ana, operador_de_posto, mutirao_hoje):
    """RF-12: cota de 3 peças no mutirão de teste."""
    registrar_doacao(mutirao=mutirao_hoje, doador="Paróquia", tipo_peca="Camiseta", tamanho="M",
                     quantidade=10, operador=operador_de_posto)
    identificar(em_roupas, foto("ana", extra="11"))
    pagina = em_roupas.get("/atender/pessoa/").content.decode()
    assert "Pode levar mais <strong>3</strong> de 3 peças" in pagina

    resposta = em_roupas.post("/atender/roupa/", {"tipo_peca": "Camiseta", "tamanho": "M", "quantidade": 2}, follow=True)
    assert "Entregue: 2 peças de Camiseta M" in resposta.content.decode()
    assert EntregaRoupa.objects.get().quantidade == 2

    excesso = em_roupas.post("/atender/roupa/", {"tipo_peca": "Camiseta", "tamanho": "M", "quantidade": 2}, follow=True)
    assert "Cota de roupas usada" in excesso.content.decode()
    assert EntregaRoupa.objects.count() == 1


def test_roupa_sem_estoque_nao_e_entregue(em_roupas, reconhecedor, ana):
    identificar(em_roupas, foto("ana", extra="12"))
    resposta = em_roupas.post("/atender/roupa/", {"tipo_peca": "Casaco", "tamanho": "G", "quantidade": 1}, follow=True)
    assert "Sem estoque" in resposta.content.decode()
    assert not EntregaRoupa.objects.exists()


def test_entrega_exige_identificacao_no_mesmo_posto(client, reconhecedor, ana, operador_de_posto, postos):
    """Identificada em Serviços não vale para entregar comida."""
    no_posto(client, operador_de_posto, postos[Setor.SERVICOS])
    identificar(client, foto("ana", extra="13"))
    no_posto(client, operador_de_posto, postos[Setor.ALIMENTOS])
    resposta = client.post("/atender/refeicao/", {"tipo": "ALMOCO"})
    assert resposta.status_code == 302 and resposta.url == "/atender/"
    assert not EntregaRefeicao.objects.exists()


def test_tela_de_roupas_mostra_estoque(em_roupas, mutirao_hoje, operador_de_posto):
    registrar_doacao(mutirao=mutirao_hoje, doador="X", tipo_peca="Calça", tamanho="42",
                     quantidade=4, operador=operador_de_posto)
    pagina = em_roupas.get("/atender/").content.decode()
    assert "Estoque de roupas" in pagina and "Calça" in pagina
    assert Pessoa.objects.count() == 0
