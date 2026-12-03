"""Telas do posto no celular: identificar (RF-08, RF-14) e registrar o que a pessoa recebe."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from acesso.models import Atendimento, Decisao, Instituicao, Metodo, RegistroAcesso, Resultado, TipoServico
from auditoria.models import RegistroAuditoria
from credenciamento.models import Pessoa
from entregas.models import DoacaoRoupa, EntregaRefeicao, EntregaRoupa
from mutirao import perfis
from mutirao.models import Posto, Setor
from mutirao.servicos import encerrar
from tests.conftest import com_rosto
from tests.test_qr import foto_do_qr


@pytest.fixture
def operador_posto(client, equipe):
    usuario = equipe(perfis.OPERADOR_POSTO, "operador_posto")
    client.force_login(usuario)
    return usuario


@pytest.fixture
def posto_servicos(mutirao):
    return Posto.objects.create(mutirao=mutirao, nome="Serviços 1", setor=Setor.SERVICOS)


def _identificar(client, posto, **dados):
    if "foto" in dados:
        dados["foto"] = SimpleUploadedFile("foto.jpg", dados["foto"], content_type="image/jpeg")
    return client.post(reverse("posto:identificar", args=[posto.pk]), dados)


def _liberado(posto, pessoa, operador):
    return RegistroAcesso.objects.create(
        pessoa=pessoa, posto=posto, metodo=Metodo.QR, resultado=Resultado.CONFIRMADO, operador=operador
    )


def test_escolher_vai_direto_quando_o_setor_tem_um_posto(client, operador_posto, posto_alimentos, posto_roupas):
    resposta = client.get(reverse("posto:escolher"), {"setor": "ALIMENTOS"})

    assert resposta.status_code == 302
    assert resposta.url == reverse("posto:posto", args=[posto_alimentos.pk])
    assert "Roupas 1" in client.get(reverse("posto:escolher")).content.decode()


def test_conferencia_mostra_a_filiacao_para_perguntar(client, operador_posto, posto_alimentos, pessoa):
    pessoa.apelido, pessoa.nome_mae, pessoa.cidade_nascimento, pessoa.uf_nascimento = "Tia", "Rosa Lima", "Natal", "RN"
    pessoa.save()

    resposta = _identificar(client, posto_alimentos, modo="numero", numero="1")

    html = client.get(resposta.url).content.decode()
    assert "Rosa Lima" in html and "Natal/RN" in html and "Tia" in html


def test_numero_sempre_passa_pela_conferencia(client, operador_posto, posto_alimentos, pessoa):
    resposta = _identificar(client, posto_alimentos, modo="numero", numero="1")

    registro = RegistroAcesso.objects.get()
    assert resposta.url == reverse("posto:registro", args=[posto_alimentos.pk, registro.pk])
    assert (registro.metodo, registro.resultado) == (Metodo.NUMERO, Resultado.CONFERENCIA)
    assert "Esta é a pessoa?" in client.get(resposta.url).content.decode()

    client.post(reverse("posto:decidir", args=[posto_alimentos.pk, registro.pk]), {"decisao": "liberar"})

    registro.refresh_from_db()
    assert registro.decisao_operador == Decisao.LIBERADO and registro.liberado
    assert RegistroAuditoria.objects.filter(acao="conferencia").count() == 1


def test_operador_pode_nao_liberar(client, operador_posto, posto_alimentos, pessoa):
    _identificar(client, posto_alimentos, modo="numero", numero="1")
    registro = RegistroAcesso.objects.get()

    resposta = client.post(reverse("posto:decidir", args=[posto_alimentos.pk, registro.pk]), {"decisao": "nao"})

    registro.refresh_from_db()
    assert registro.decisao_operador == Decisao.NAO_LIBERADO and not registro.liberado
    assert resposta.url == reverse("posto:posto", args=[posto_alimentos.pk])


def test_numero_que_nao_existe_avisa(client, operador_posto, posto_alimentos, pessoa):
    resposta = _identificar(client, posto_alimentos, modo="numero", numero="77")

    assert resposta.url == reverse("posto:posto", args=[posto_alimentos.pk])
    assert "Não há credencial 0077" in client.get(resposta.url).content.decode()
    assert not RegistroAcesso.objects.exists()


def test_qr_da_credencial_libera_direto(client, operador_posto, posto_alimentos, pessoa):
    _identificar(client, posto_alimentos, modo="qr", foto=foto_do_qr(str(pessoa.token_qr)))

    registro = RegistroAcesso.objects.get()
    assert (registro.pessoa, registro.metodo, registro.resultado) == (pessoa, Metodo.QR, Resultado.CONFIRMADO)


def test_qr_de_outro_mutirao_nao_libera(client, operador_posto, posto_alimentos, mutirao_hoje):
    de_fora = Pessoa.objects.create(mutirao=mutirao_hoje, nome="De outro mutirão")

    resposta = _identificar(client, posto_alimentos, modo="qr", foto=foto_do_qr(str(de_fora.token_qr)))

    assert "não é de uma credencial deste mutirão" in client.get(resposta.url).content.decode()
    assert not RegistroAcesso.objects.exists()


def test_rosto_parecido_libera_e_pouco_parecido_vai_para_conferencia(
    client, operador_posto, posto_alimentos, pessoa, reconhecedor
):
    com_rosto(pessoa, 1, 0, 0)

    _identificar(client, posto_alimentos, modo="rosto", foto=b"rosto:1,0.2,0")
    _identificar(client, posto_alimentos, modo="rosto", foto=b"rosto:0.3,1,0")

    confirmado, conferir = RegistroAcesso.objects.order_by("pk")
    assert confirmado.resultado == Resultado.CONFIRMADO and confirmado.similaridade > 0.9
    assert conferir.resultado == Resultado.CONFERENCIA and conferir.pessoa == pessoa
    assert conferir.similaridade < reconhecedor.limiar


def test_foto_de_referencia_so_para_conferir(client, operador_posto, posto_alimentos, pessoa, reconhecedor):
    com_rosto(pessoa, 1, 0, 0)
    _identificar(client, posto_alimentos, modo="numero", numero="1")
    registro = RegistroAcesso.objects.get()

    resposta = client.get(reverse("posto:foto", args=[posto_alimentos.pk, registro.pk]))

    assert resposta.content == b"jpeg-de-referencia"
    assert "no-store" in resposta["Cache-Control"]


def test_ninguem_com_foto_pede_outro_metodo(client, operador_posto, posto_alimentos, pessoa, reconhecedor):
    resposta = _identificar(client, posto_alimentos, modo="rosto", foto=b"rosto:1,0,0")

    assert "Use o QR ou o número" in client.get(resposta.url).content.decode()


def test_refeicao_respeita_a_cota_do_dia(client, operador_posto, posto_alimentos, pessoa):
    registro = _liberado(posto_alimentos, pessoa, operador_posto)
    url = reverse("posto:refeicao", args=[posto_alimentos.pk, registro.pk])

    client.post(url, {"tipo": "CAFE"})
    resposta = client.post(url, {"tipo": "CAFE"}, follow=True)

    assert EntregaRefeicao.objects.filter(pessoa=pessoa, tipo="CAFE", data=timezone.localdate()).count() == 1
    assert "já retirado hoje" in resposta.content.decode()


def test_sem_conferencia_nao_entrega(client, operador_posto, posto_alimentos, pessoa):
    _identificar(client, posto_alimentos, modo="numero", numero="1")
    registro = RegistroAcesso.objects.get()

    client.post(reverse("posto:refeicao", args=[posto_alimentos.pk, registro.pk]), {"tipo": "ALMOCO"})

    assert not EntregaRefeicao.objects.exists()


def test_roupa_sai_do_estoque_ate_a_cota(client, operador_posto, posto_roupas, pessoa):
    DoacaoRoupa.objects.create(
        mutirao=pessoa.mutirao, doador="Paróquia", tipo_peca="Camiseta", tamanho="M",
        quantidade=10, registrado_por=operador_posto,
    )
    registro = _liberado(posto_roupas, pessoa, operador_posto)
    url = reverse("posto:roupa", args=[posto_roupas.pk, registro.pk])
    pagina = client.get(reverse("posto:registro", args=[posto_roupas.pk, registro.pk])).content.decode()
    assert "Camiseta · M (10 no estoque)" in pagina

    client.post(url, {"peca": "Camiseta||M", "quantidade": 2})
    resposta = client.post(url, {"tipo_peca": "Calça", "tamanho": "40", "quantidade": 1}, follow=True)

    assert EntregaRoupa.objects.get().quantidade == 2
    assert "Cota de roupas usada" in resposta.content.decode()


def test_atendimento_em_servicos(client, operador_posto, posto_servicos, pessoa):
    instituicao = Instituicao.objects.create(nome="Defensoria Pública da União")
    servico = TipoServico.objects.create(nome="Orientação jurídica")
    registro = _liberado(posto_servicos, pessoa, operador_posto)

    client.post(
        reverse("posto:atendimento", args=[posto_servicos.pk, registro.pk]),
        {"instituicao": instituicao.pk, "tipo_servico": servico.pk},
    )

    atendimento = Atendimento.objects.get()
    assert (atendimento.pessoa, atendimento.operador) == (pessoa, operador_posto)
    assert RegistroAuditoria.objects.filter(acao="atendimento").count() == 1


def test_acao_de_outro_setor_e_recusada(client, operador_posto, posto_servicos, pessoa):
    registro = _liberado(posto_servicos, pessoa, operador_posto)

    client.post(reverse("posto:refeicao", args=[posto_servicos.pk, registro.pk]), {"tipo": "CAFE"})

    assert not EntregaRefeicao.objects.exists()


def test_posto_de_mutirao_encerrado_nao_abre(client, operador_posto, posto_alimentos, admin_user):
    encerrar(posto_alimentos.mutirao, admin_user)

    assert client.get(reverse("posto:posto", args=[posto_alimentos.pk])).status_code == 404
    assert _identificar(client, posto_alimentos, modo="numero", numero="1").status_code == 404


def test_quem_nao_e_do_posto_recebe_403(client, operador, posto_alimentos):
    client.force_login(operador)

    assert client.get(reverse("posto:posto", args=[posto_alimentos.pk])).status_code == 403


def test_volta_do_login_leva_de_volta_ao_posto(client, operador_posto, posto_alimentos, pessoa):
    """Sessão expirada: depois do login o navegador volta com GET para a ação."""
    _identificar(client, posto_alimentos, modo="numero", numero="1")
    registro = RegistroAcesso.objects.get()

    identificar = client.get(reverse("posto:identificar", args=[posto_alimentos.pk]))
    refeicao = client.get(reverse("posto:refeicao", args=[posto_alimentos.pk, registro.pk]))

    assert identificar.url == reverse("posto:posto", args=[posto_alimentos.pk])
    assert refeicao.url == reverse("posto:registro", args=[posto_alimentos.pk, registro.pk])
    client.logout()
    anonimo = client.post(reverse("posto:identificar", args=[posto_alimentos.pk]), {"modo": "numero", "numero": "1"})
    assert anonimo.url.startswith(reverse("admin:login"))
