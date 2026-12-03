"""Perfis da equipe (RF-01): o que cada um abre, no portal e no painel."""

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.messages.storage.cookie import CookieStorage
from django.urls import reverse

from mutirao import perfis


@pytest.mark.parametrize(
    ("perfil", "pode", "nao_pode"),
    [
        (perfis.COORDENACAO, ["mutirao.change_mutirao", "auditoria.view_registroauditoria"], ["auth.change_user"]),
        (perfis.CREDENCIADOR, ["credenciamento.add_pessoa"], ["acesso.add_registroacesso", "mutirao.view_mutirao"]),
        (perfis.OPERADOR_POSTO, ["acesso.add_registroacesso", "entregas.add_entregaroupa"],
         ["credenciamento.view_pessoa", "mutirao.view_mutirao"]),
    ],
)
def test_cada_perfil_tem_so_o_que_precisa(equipe, perfil, pode, nao_pode):
    membro = equipe(perfil)

    assert all(membro.has_perm(p) for p in pode)
    assert not any(membro.has_perm(p) for p in nao_pode)


@pytest.mark.parametrize(
    ("perfil", "principal"),
    [
        (perfis.COORDENACAO, "/mutirao/painel/"),
        (perfis.CREDENCIADOR, "/credenciamento/novo/"),
        (perfis.OPERADOR_POSTO, "/posto/?setor=ROUPAS"),
    ],
)
def test_portal_leva_cada_perfil_para_a_sua_tela(client, equipe, perfil, principal):
    client.force_login(equipe(perfil))

    html = client.get(reverse("inicio")).content.decode()

    assert f'class="pj-area-principal" href="{principal}"' in html


def test_entrar_num_perfil_libera_o_login_no_painel(rf, admin_user):
    membro = get_user_model().objects.create_user("nova", password="senha-de-teste-123")
    membro.groups.add(Group.objects.get(name=perfis.CREDENCIADOR))
    pedido = rf.post("/")
    pedido.user = admin_user
    pedido._messages = CookieStorage(pedido)

    class Formulario:
        instance = membro

        def save_m2m(self):
            pass

    admin.site._registry[get_user_model()].save_related(pedido, Formulario(), [], True)

    membro.refresh_from_db()
    assert membro.is_staff


def test_passagens_e_atendimentos_nao_sao_criados_pelo_painel(admin_client):
    assert admin_client.get(reverse("admin:acesso_registroacesso_add")).status_code == 403
    assert admin_client.get(reverse("admin:acesso_atendimento_add")).status_code == 403


def test_credenciar_so_pela_tela_que_exige_a_foto(admin_client):
    assert admin_client.get(reverse("admin:credenciamento_pessoa_add")).status_code == 403


def test_painel_liga_o_mutirao_as_telas(admin_client, mutirao, pessoa):
    mutiroes = admin_client.get(reverse("admin:mutirao_mutirao_changelist")).content.decode()
    pessoas = admin_client.get(reverse("admin:credenciamento_pessoa_changelist")).content.decode()

    assert reverse("mutirao:painel", args=[mutirao.pk]) in mutiroes
    assert reverse("mutirao:encerrar", args=[mutirao.pk]) in mutiroes
    assert reverse("credenciamento:ficha", args=[pessoa.pk]) in pessoas


def test_tela_de_outro_perfil_explica_o_motivo(client, equipe):
    client.force_login(equipe(perfis.CREDENCIADOR))

    resposta = client.get(reverse("mutirao:lista"))

    assert resposta.status_code == 403
    assert "Esta tela não é do seu perfil" in resposta.content.decode()
