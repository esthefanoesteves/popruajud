from datetime import time, timedelta

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone

from mutirao.models import Mutirao


def _permissao(app, codename):
    return Permission.objects.get(content_type__app_label=app, codename=codename)


@pytest.mark.django_db
def test_visitante_ve_todas_as_areas_e_o_botao_entrar(client):
    resposta = client.get("/")

    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Credenciar pessoa" in html
    assert "Trilha de auditoria" in html
    assert f'href="{reverse("admin:login")}?next=/"' in html


def test_usuario_sem_perfil_recebe_aviso(client, operador):
    operador.is_staff = True
    operador.save()
    client.force_login(operador)

    html = client.get("/").content.decode()

    assert "ainda não tem áreas liberadas" in html
    assert "Credenciar pessoa" not in html


def test_usuario_fora_da_equipe_nao_ve_areas(client, operador):
    operador.user_permissions.add(_permissao("credenciamento", "add_pessoa"))
    client.force_login(operador)  # sem is_staff, o painel não abre

    html = client.get("/").content.decode()

    assert "ainda não tem áreas liberadas" in html


def test_credenciador_ve_so_o_que_a_permissao_libera(client, operador):
    operador.is_staff = True
    operador.save()
    operador.user_permissions.add(_permissao("credenciamento", "add_pessoa"))
    client.force_login(operador)

    html = client.get("/").content.decode()

    assert reverse("credenciamento:novo") in html
    assert "Imprimir credenciais" not in html
    assert "Pessoas credenciadas" not in html
    assert "Trilha de auditoria" not in html


def test_permissao_de_alterar_tambem_libera_a_lista(client, operador):
    operador.is_staff = True
    operador.save()
    operador.user_permissions.add(_permissao("credenciamento", "change_pessoa"))
    client.force_login(operador)

    html = client.get("/").content.decode()

    assert reverse("admin:credenciamento_pessoa_changelist") in html


@pytest.mark.django_db
def test_mostra_o_mutirao_em_andamento(client):
    hoje = timezone.localdate()
    Mutirao.objects.create(
        nome="Pop Rua Jud Centro",
        local="Praça da Sé",
        data_inicio=hoje - timedelta(days=1),
        data_fim=hoje + timedelta(days=2),
        hora_abertura=time(10),
        hora_encerramento=time(16),
        cota_roupas_pessoa=2,
    )

    html = client.get("/").content.decode()

    assert "Em andamento" in html
    assert "Pop Rua Jud Centro" in html


def test_painel_mostra_as_areas(admin_client):
    html = admin_client.get(reverse("admin:index")).content.decode()

    assert "Suas áreas" in html
    assert reverse("credenciamento:novo") in html
    assert reverse("mutirao:painel_atual") in html
    assert f'{reverse("posto:escolher")}?setor=ALIMENTOS' in html
    assert "portal/tema.css" in html


@pytest.mark.django_db
def test_login_usa_o_tema(client):
    html = client.get(reverse("admin:login")).content.decode()

    assert "portal/tema.css" in html
    assert 'id="login-form"' in html


def test_sair_volta_para_o_portal(admin_client):
    resposta = admin_client.post(reverse("admin:logout"))

    assert resposta.status_code == 302
    assert resposta.url == reverse("inicio")


def test_troca_de_senha_mantem_o_menu_do_painel(admin_client):
    html = admin_client.get(reverse("admin:password_change")).content.decode()

    assert "Áreas de acesso" in html
    assert f'href="{reverse("admin:password_change")}"' not in html
