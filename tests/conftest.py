import hashlib
from datetime import date, time, timedelta

import numpy as np
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone

from acesso import face
from credenciamento.models import Pessoa
from mutirao import perfis
from mutirao.models import Mutirao, Posto, Setor
from mutirao.postos import CHAVE_POSTO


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


# ---------- Telas do celular: mutirão em andamento, postos e perfis ----------


@pytest.fixture
def mutirao_hoje(db):
    hoje = timezone.localdate()
    return Mutirao.objects.create(
        nome="Pop Rua Jud em andamento",
        local="Praça da Sé",
        data_inicio=hoje - timedelta(days=1),
        data_fim=hoje + timedelta(days=3),
        hora_abertura=time(10),
        hora_encerramento=time(16),
        cota_roupas_pessoa=3,
    )


@pytest.fixture
def postos(mutirao_hoje):
    """Um posto de cada setor no mutirão em andamento."""
    return {
        setor: Posto.objects.create(mutirao=mutirao_hoje, nome=f"{rotulo} 1", setor=setor)
        for setor, rotulo in Setor.choices
    }


def criar_usuario(nome, perfil, staff=False):
    usuario = get_user_model().objects.create_user(nome, password="senha-de-teste-123", is_staff=staff)
    usuario.groups.add(Group.objects.get(name=perfil))
    return usuario


@pytest.fixture
def credenciador(db):
    return criar_usuario("credenciador", perfis.CREDENCIADOR)


@pytest.fixture
def operador_de_posto(db):
    return criar_usuario("operador-posto", perfis.OPERADOR_POSTO)


@pytest.fixture
def coordenador(db):
    return criar_usuario("coordenador", perfis.COORDENACAO, staff=True)


def entrar_no_posto(client, usuario, posto):
    """Login e posto escolhido na sessão, como depois da tela /posto/."""
    client.force_login(usuario)
    sessao = client.session
    sessao[CHAVE_POSTO] = posto.pk
    sessao.save()
    return client


FETCH = {"HTTP_X_REQUESTED_WITH": "fetch", "HTTP_ACCEPT": "application/json"}


# ---------- Reconhecedor facial falso: testa tudo sem os modelos .onnx ----------


def foto(nome: str, ruido: float = 0.05, extra: str = "") -> bytes:
    """Imagem falsa de um rosto. A mesma pessoa com ruído pequeno dá similaridade perto de 1;
    ruído 3 dá cerca de 0,32 (abaixo do limiar, na faixa de conferência); pessoas diferentes, perto de 0."""
    return f"ROSTO:{nome}:{ruido}:{extra}".encode()


SEM_ROSTO = b"SEM-ROSTO"


def _vetor(semente: str) -> np.ndarray:
    numero = int.from_bytes(hashlib.sha256(semente.encode()).digest()[:8], "little")
    return np.random.default_rng(numero).standard_normal(128).astype(np.float32)


class ReconhecedorFalso:
    limiar = 0.363

    def extrair_modelo(self, imagem: bytes) -> np.ndarray:
        if imagem.startswith(SEM_ROSTO):
            raise face.FaceNaoEncontrada("Nenhum rosto encontrado. Peça para olhar para a câmera.")
        if not imagem.startswith(b"ROSTO:"):
            raise face.FaceNaoEncontrada("Imagem inválida.")
        _, nome, ruido, extra = imagem.decode().split(":", 3)
        vetor = _vetor(nome) + float(ruido) * _vetor(f"{nome}|{ruido}|{extra}|ruido")
        return vetor.reshape(1, -1)


@pytest.fixture
def reconhecedor(monkeypatch):
    falso = ReconhecedorFalso()
    monkeypatch.setattr(face, "obter_reconhecedor", lambda: falso)
    return falso


@pytest.fixture
def sem_modelos(monkeypatch):
    def falhar():
        raise face.ModelosAusentes("Modelo não encontrado")

    monkeypatch.setattr(face, "obter_reconhecedor", falhar)
