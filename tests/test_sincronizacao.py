"""Servidor do mutirão sem internet e envio para a nuvem (RNF-04)."""

import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from acesso.models import Metodo, Movimento, RegistroAcesso, Resultado, Sentido
from auditoria.models import RegistroAuditoria, registrar
from credenciamento.models import Pessoa
from mutirao.models import Mutirao, Posto, Setor
from sincronizacao.envio import SemConexao, enviar
from sincronizacao.models import Envio, Vinculo
from tests.conftest import com_rosto

DESTINO = "https://nuvem.exemplo/sincronizacao/receber/"
TOKEN = "token-do-servidor-da-se"


# ===== Servidor do mutirão: o que sai =====


class NuvemFalsa:
    """Guarda os lotes como a nuvem receberia; pode simular a internet caindo."""

    def __init__(self, cair_no_lote=None):
        self.lotes = []
        self.cair_no_lote = cair_no_lote

    def __call__(self, destino, token, corpo):
        if self.cair_no_lote is not None and len(self.lotes) == self.cair_no_lote:
            raise SemConexao("Sem conexão com a nuvem: rede inacessível")
        self.lotes.append(json.loads(json.dumps(corpo)))  # só o que vira JSON passa
        return {"ok": True}

    def modelos(self):
        return [lote["modelo"] for lote in self.lotes]

    def registros(self, modelo):
        return [r for lote in self.lotes if lote["modelo"] == modelo for r in lote["registros"]]


@pytest.fixture
def dados_do_mutirao(pessoa, posto_alimentos, operador):
    com_rosto(pessoa, 1, 0, 0)
    RegistroAcesso.objects.create(pessoa=pessoa, posto=posto_alimentos, metodo=Metodo.QR,
                                  resultado=Resultado.CONFIRMADO, operador=operador)
    registrar(operador, "acesso", pessoa, posto=posto_alimentos)
    return pessoa


def test_envia_tudo_na_ordem_e_sem_dados_faciais(dados_do_mutirao):
    nuvem = NuvemFalsa()

    envio = enviar(DESTINO, TOKEN, enviar_lote=nuvem)

    modelos = nuvem.modelos()
    assert modelos.index("mutirao.mutirao") < modelos.index("credenciamento.pessoa") < modelos.index("acesso.registroacesso")
    assert "credenciamento.dadosfaciais" not in modelos
    [pessoa] = nuvem.registros("credenciamento.pessoa")
    assert not {"foto_cifrada", "modelo_cifrado", "dados_faciais"} & set(pessoa)
    [usuario] = nuvem.registros("auth.user")
    assert "password" not in usuario and "email" not in usuario
    assert envio.concluido_em is not None and envio.registros == sum(len(l["registros"]) for l in nuvem.lotes)


def test_reenvia_so_o_que_mudou(dados_do_mutirao):
    enviar(DESTINO, TOKEN, enviar_lote=NuvemFalsa())

    nada = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=nada)
    assert nada.lotes == []
    assert Envio.objects.count() == 1  # rodar sem novidade não enche o histórico

    dados_do_mutirao.nome_social = "Nome social novo"
    dados_do_mutirao.save()
    mudou = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=mudou)
    assert mudou.modelos() == ["credenciamento.pessoa"]

    tudo = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=tudo, tudo=True)
    assert "auth.user" in tudo.modelos() and "auditoria.registroauditoria" in tudo.modelos()


def test_sem_internet_continua_de_onde_parou(dados_do_mutirao):
    with pytest.raises(SemConexao):
        enviar(DESTINO, TOKEN, enviar_lote=NuvemFalsa(cair_no_lote=2))

    falhou = Envio.objects.get()
    assert "Sem conexão" in falhou.erro and falhou.concluido_em is None and falhou.registros > 0

    resto = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=resto)
    assert len(resto.lotes) > 0
    assert "auth.user" not in resto.modelos()  # os dois primeiros lotes já tinham chegado


def test_comando_sem_configuracao_avisa(settings):
    settings.SINCRONIZACAO_DESTINO = ""

    with pytest.raises(CommandError, match="SINCRONIZACAO_DESTINO"):
        call_command("sincronizar")


# ===== Nuvem: o que chega =====


@pytest.fixture
def nuvem(settings, db):
    settings.SINCRONIZACAO_ORIGENS = {"mutirao-se": TOKEN}


def _receber(client, modelo, registros, token=TOKEN):
    return client.post(
        reverse("sincronizacao:receber"),
        data=json.dumps({"modelo": modelo, "registros": registros}),
        content_type="application/json",
        headers={"Authorization": f"Bearer {token}"},
    )


TOKEN_QR = str(uuid.uuid4())
LOTES = [
    ("auth.user", [{"id": 7, "username": "op-se", "first_name": "Op", "last_name": "Sé"}]),
    ("mutirao.mutirao", [{
        "id": 3, "nome": "Pop Rua Jud Sé", "local": "Praça da Sé", "data_inicio": "2026-11-23",
        "data_fim": "2026-11-27", "hora_abertura": "10:00:00", "hora_encerramento": "16:00:00",
        "cota_cafe_dia": 1, "cota_almoco_dia": 1, "cota_roupas_pessoa": 2, "encerrado_em": None,
    }]),
    ("mutirao.posto", [{"id": 5, "nome": "Almoço 1", "setor": "ALIMENTOS", "ativo": True, "mutirao": 3}]),
    ("credenciamento.pessoa", [{
        "id": 11, "numero_credencial": 42, "nome": "Maria", "nome_social": "", "data_nascimento": None,
        "documento": "", "prioridade": "", "token_qr": TOKEN_QR,
        "credenciado_em": "2026-11-23T13:00:00+00:00", "mutirao": 3, "credenciado_por": 7,
        "servicos_desejados": [],
    }]),
    ("acesso.registroacesso", [{
        "id": 21, "metodo": "NUM", "resultado": "CONFERENCIA", "similaridade": None, "decisao_operador": "",
        "registrado_em": "2026-11-23T14:00:00+00:00", "pessoa": 11, "posto": 5, "operador": 7,
    }]),
    ("auditoria.registroauditoria", [{
        "id": 31, "acao": "acesso", "objeto": "0042 · Maria", "detalhes": {"metodo": "NUM"},
        "registrado_em": "2026-11-23T14:00:00+00:00", "usuario": 7, "posto": 5,
    }]),
]


def test_nuvem_recebe_e_religa_tudo(client, nuvem):
    for modelo, registros in LOTES:
        resposta = _receber(client, modelo, registros)
        assert resposta.status_code == 200, resposta.content
        assert resposta.json()["criados"] == 1

    pessoa = Pessoa.objects.get(token_qr=TOKEN_QR)
    registro = RegistroAcesso.objects.get(pessoa=pessoa)
    assert pessoa.numero_credencial == 42 and pessoa.mutirao.nome == "Pop Rua Jud Sé"
    assert pessoa.credenciado_em.isoformat() == "2026-11-23T13:00:00+00:00"  # a data de origem fica
    assert registro.posto.mutirao == pessoa.mutirao and registro.operador.username == "op-se"
    usuario = get_user_model().objects.get(username="op-se")
    assert not usuario.is_active and not usuario.has_usable_password()
    assert RegistroAuditoria.objects.get().detalhes == {"metodo": "NUM"}


def test_reenvio_nao_duplica_e_atualiza(client, nuvem):
    for modelo, registros in LOTES:
        _receber(client, modelo, registros)

    for modelo, registros in LOTES:
        _receber(client, modelo, registros)
    decidido = [{**LOTES[4][1][0], "decisao_operador": "LIBERADO"}]
    resposta = _receber(client, "acesso.registroacesso", decidido)

    assert resposta.json()["atualizados"] == 1
    assert (Mutirao.objects.count(), Pessoa.objects.count(), RegistroAuditoria.objects.count()) == (1, 1, 1)
    assert RegistroAcesso.objects.get().decisao_operador == "LIBERADO"
    assert Vinculo.objects.filter(origem="mutirao-se").count() == 6


def test_usuario_que_ja_existe_na_nuvem_e_reaproveitado(client, nuvem, admin_user):
    resposta = _receber(client, "auth.user", [{"id": 1, "username": "admin", "first_name": "", "last_name": ""}])

    assert resposta.json()["ignorados"] == 1
    admin_user.refresh_from_db()
    assert admin_user.is_active and admin_user.has_usable_password()


def test_referencia_que_nao_chegou_desfaz_o_lote(client, nuvem):
    resposta = _receber(client, "mutirao.posto", [
        {"id": 5, "nome": "Almoço 1", "setor": "ALIMENTOS", "ativo": True, "mutirao": 3},
    ])

    assert resposta.status_code == 400 and "ainda não chegou" in resposta.json()["erro"]
    assert not Posto.objects.exists() and not Vinculo.objects.exists()


def test_token_errado_ou_modelo_proibido(client, nuvem):
    assert _receber(client, "mutirao.mutirao", LOTES[1][1], token="outro").status_code == 403
    assert _receber(client, "credenciamento.dadosfaciais", [{"id": 1}]).status_code == 400
    assert client.get(reverse("sincronizacao:receber")).status_code == 405


def test_sem_origens_configuradas_nao_recebe(client, settings, db):
    settings.SINCRONIZACAO_ORIGENS = {}

    assert _receber(client, "mutirao.mutirao", LOTES[1][1]).status_code == 404


def test_ida_e_volta_entre_dois_servidores(client, nuvem, dados_do_mutirao):
    """O que o servidor do mutirão envia, a nuvem aceita (aqui, a mesma base faz os dois papéis)."""
    lotes = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=lotes)

    # A mesma base não pode ter dois QR iguais: a "nuvem" recebe a pessoa com outro token.
    for lote in lotes.lotes:
        for registro in lote["registros"]:
            if lote["modelo"] == "credenciamento.pessoa":
                registro["token_qr"] = str(uuid.uuid4())
        resposta = _receber(client, lote["modelo"], lote["registros"])
        assert resposta.status_code == 200, resposta.content

    assert Pessoa.objects.count() == 2 and Mutirao.objects.count() == 2
    assert RegistroAcesso.objects.count() == 2


def test_entradas_e_saidas_vao_para_a_nuvem(client, nuvem, dados_do_mutirao, operador):
    portao = Posto.objects.create(mutirao=dados_do_mutirao.mutirao, nome="Portão", setor=Setor.ENTRADA)
    Movimento.objects.create(pessoa=dados_do_mutirao, posto=portao, sentido=Sentido.ENTRADA, operador=operador)
    lotes = NuvemFalsa()
    enviar(DESTINO, TOKEN, enviar_lote=lotes)

    modelos = lotes.modelos()
    assert modelos.index("mutirao.posto") < modelos.index("acesso.movimento")
    for lote in lotes.lotes:
        for registro in lote["registros"]:
            if lote["modelo"] == "credenciamento.pessoa":
                registro["token_qr"] = str(uuid.uuid4())
        assert _receber(client, lote["modelo"], lote["registros"]).status_code == 200

    copia = Movimento.objects.exclude(pessoa=dados_do_mutirao).get()
    assert (copia.sentido, copia.posto.nome, copia.pessoa.nome) == (Sentido.ENTRADA, "Portão", "Maria")
    assert copia.posto.mutirao != portao.mutirao
