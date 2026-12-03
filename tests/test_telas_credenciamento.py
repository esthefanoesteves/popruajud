"""Credenciamento no celular (RF-03 a RF-07) e credencial com QR (RF-06)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from acesso.models import TipoServico
from auditoria.models import RegistroAuditoria
from credenciamento.models import DadosFaciais, Pessoa
from mutirao import perfis
from tests.conftest import com_rosto


@pytest.fixture
def credenciador(client, equipe):
    usuario = equipe(perfis.CREDENCIADOR, "credenciador")
    client.force_login(usuario)
    return usuario


def _foto(conteudo: bytes):
    return SimpleUploadedFile("foto.jpg", conteudo, content_type="image/jpeg")


def test_sem_foto_nao_credencia(client, credenciador, mutirao):
    resposta = client.post(reverse("credenciamento:novo"), {"mutirao": mutirao.pk, "nome": "Ana"})

    assert resposta.status_code == 200
    assert "Tire a foto do rosto da pessoa." in resposta.content.decode()
    assert not Pessoa.objects.exists()


def test_credencia_com_a_foto_cifrada(client, credenciador, mutirao, reconhecedor):
    triagem = TipoServico.objects.create(nome="Segunda via de documento")

    resposta = client.post(reverse("credenciamento:novo"), {
        "mutirao": mutirao.pk, "nome": "Ana", "foto": _foto(b"rosto:1,0,0"), "servicos_desejados": [triagem.pk],
    })

    pessoa = Pessoa.objects.get()
    assert resposta.status_code == 302 and resposta.url == reverse("credenciamento:ficha", args=[pessoa.pk])
    assert pessoa.credenciado_por == credenciador
    assert list(pessoa.servicos_desejados.all()) == [triagem]
    dados = DadosFaciais.objects.get(pessoa=pessoa)
    assert dados.obter_foto() == b"jpeg:rosto:1,0,0"
    assert b"rosto" not in bytes(dados.foto_cifrada)
    assert dados.obter_modelo().tolist() == [[1.0, 0.0, 0.0]]
    assert RegistroAuditoria.objects.filter(acao="credenciamento").count() == 1


def test_quem_nao_tem_documento_e_identificado_pela_filiacao(client, credenciador, mutirao, reconhecedor):
    client.post(reverse("credenciamento:novo"), {
        "mutirao": mutirao.pk, "nome": "Ana Souza", "apelido": "Baiana", "nome_mae": "Maria de Souza",
        "nome_pai": "João Souza", "cidade_nascimento": "Feira de Santana", "uf_nascimento": "BA",
        "foto": _foto(b"rosto:1,0,0"),
    })

    pessoa = Pessoa.objects.get()
    assert (pessoa.apelido, pessoa.nome_mae, pessoa.nome_pai) == ("Baiana", "Maria de Souza", "João Souza")
    assert pessoa.naturalidade == "Feira de Santana/BA" and pessoa.documento == ""
    ficha = client.get(reverse("credenciamento:ficha", args=[pessoa.pk])).content.decode()
    assert "Maria de Souza" in ficha and "Feira de Santana/BA" in ficha and "Baiana" in ficha


def test_onde_nasceu():
    assert Pessoa(cidade_nascimento="Recife", uf_nascimento="PE").naturalidade == "Recife/PE"
    assert Pessoa(uf_nascimento="SP").naturalidade == "SP"
    assert Pessoa(cidade_nascimento="Caracas, Venezuela", uf_nascimento="EX").naturalidade == "Caracas, Venezuela"
    assert Pessoa(uf_nascimento="EX").naturalidade == "Outro país"
    assert Pessoa().naturalidade == ""


def test_foto_sem_rosto_pede_outra(client, credenciador, mutirao, reconhecedor):
    resposta = client.post(reverse("credenciamento:novo"), {
        "mutirao": mutirao.pk, "nome": "Ana", "foto": _foto(b"paisagem"),
    })

    assert "Nenhum rosto encontrado" in resposta.content.decode()
    assert not Pessoa.objects.exists()


def test_rosto_ja_credenciado_pede_conferencia(client, credenciador, mutirao, pessoa, reconhecedor):
    com_rosto(pessoa, 1, 0, 0)
    dados = {"mutirao": mutirao.pk, "nome": "Maria"}

    resposta = client.post(reverse("credenciamento:novo"), {**dados, "foto": _foto(b"rosto:1,0.1,0")})

    html = resposta.content.decode()
    assert "Parece ser a credencial 0001" in html
    assert Pessoa.objects.count() == 1

    client.post(reverse("credenciamento:novo"), {**dados, "foto": _foto(b"rosto:1,0.1,0"), "aceitar_parecida": "on"})

    assert Pessoa.objects.count() == 2


def test_sem_mutirao_aberto_avisa(client, credenciador):
    resposta = client.get(reverse("credenciamento:novo"))

    assert "Nenhum mutirão aberto" in resposta.content.decode()


def test_ficha_e_credencial_trazem_o_qr(client, credenciador, pessoa):
    ficha = client.get(reverse("credenciamento:ficha", args=[pessoa.pk])).content.decode()
    credencial = client.get(reverse("credenciamento:credencial", args=[pessoa.pk])).content.decode()

    assert 'aria-label="QR da credencial"' in ficha
    assert "0001" in credencial and "pj-credencial-qr" in credencial
    assert str(pessoa.token_qr) not in credencial


def test_impressao_em_lote_por_faixa(client, credenciador, mutirao):
    for nome in ("A", "B", "C"):
        Pessoa.objects.create(mutirao=mutirao, nome=nome)

    html = client.get(reverse("credenciamento:credenciais"), {"mutirao": mutirao.pk, "de": 2, "ate": 3}).content.decode()

    assert html.count('class="pj-credencial"') == 2
    assert "2 credenciais na faixa" in html


def test_credenciador_nao_abre_o_posto_nem_o_painel(client, credenciador):
    assert client.get(reverse("posto:escolher")).status_code == 403
    assert client.get(reverse("mutirao:lista")).status_code == 403


def test_sem_login_vai_para_a_tela_de_entrada(client, db):
    resposta = client.get(reverse("credenciamento:novo"))

    assert resposta.status_code == 302
    assert resposta.url == f"{reverse('admin:login')}?next={reverse('credenciamento:novo')}"
