from datetime import date, time

import pytest
from django.contrib.auth import get_user_model

from credenciamento.models import Pessoa
from mutirao.models import Mutirao, Posto, Setor


@pytest.fixture
def operador(db):
    return get_user_model().objects.create_user("operador", password="senha-de-teste-123")


@pytest.fixture
def mutirao(db):
    return Mutirao.objects.create(
        nome="Pop Rua Jud Teste",
        local="Praça da Sé",
        data_inicio=date(2026, 11, 23),
        data_fim=date(2026, 11, 27),
        hora_abertura=time(10),
        hora_encerramento=time(16),
        cota_roupas_pessoa=2,
    )


@pytest.fixture
def posto_alimentos(mutirao):
    return Posto.objects.create(mutirao=mutirao, nome="Almoço 1", setor=Setor.ALIMENTOS)


@pytest.fixture
def posto_roupas(mutirao):
    return Posto.objects.create(mutirao=mutirao, nome="Roupas 1", setor=Setor.ROUPAS)


@pytest.fixture
def pessoa(mutirao):
    return Pessoa.objects.create(mutirao=mutirao, nome="Maria")


# ===== Telas do celular =====

import numpy as np  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402
from django.utils import timezone  # noqa: E402

from acesso.face import FaceNaoEncontrada  # noqa: E402
from mutirao import perfis  # noqa: E402


@pytest.fixture
def equipe(db):
    """Cria um membro da equipe num perfil: equipe(perfis.OPERADOR_POSTO)."""

    def criar(perfil, usuario="membro"):
        membro = get_user_model().objects.create_user(usuario, password="senha-de-teste-123", is_staff=True)
        membro.groups.add(Group.objects.get(name=perfil))
        return membro

    return criar


@pytest.fixture
def mutirao_hoje(db):
    hoje = timezone.localdate()
    return Mutirao.objects.create(
        nome="Pop Rua Jud Hoje",
        local="Praça da Sé",
        data_inicio=hoje,
        data_fim=hoje,
        hora_abertura=time(8),
        hora_encerramento=time(17),
        cota_roupas_pessoa=2,
    )


class ReconhecedorFalso:
    """Sem os modelos ONNX: a "foto" já traz o vetor do rosto, ex.: b"rosto:1,0,0"."""

    limiar = 0.363

    def extrair_modelo(self, foto: bytes) -> np.ndarray:
        if not foto.startswith(b"rosto:"):
            raise FaceNaoEncontrada("Nenhum rosto encontrado. Tire outra foto, de frente e com boa luz.")
        return np.array([[float(x) for x in foto[6:].split(b",")]], dtype=np.float32)

    def foto_de_referencia(self, foto: bytes) -> bytes:
        return b"jpeg:" + foto


@pytest.fixture
def reconhecedor(monkeypatch):
    falso = ReconhecedorFalso()
    monkeypatch.setattr("acesso.servicos.obter_reconhecedor", lambda: falso)
    monkeypatch.setattr("credenciamento.servicos.obter_reconhecedor", lambda: falso)
    return falso


def com_rosto(pessoa, *vetor):
    """Guarda dados faciais de quem consentiu, com o vetor dado."""
    from credenciamento.models import DadosFaciais

    pessoa.consentiu_foto = True
    pessoa.save()
    dados = DadosFaciais(pessoa=pessoa)
    dados.definir_foto(b"jpeg-de-referencia")
    dados.definir_modelo(np.array([vetor], dtype=np.float32))
    dados.save()
    return dados
