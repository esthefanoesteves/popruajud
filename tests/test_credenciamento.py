import numpy as np
from django.contrib.auth.models import Group

from credenciamento.models import DadosFaciais, Pessoa
from mutirao import perfis


def test_perfis_existem_apos_migracao(db):
    """RF-01: coordenação, credenciador e operador de posto."""
    assert set(Group.objects.values_list("name", flat=True)) >= set(perfis.TODOS)


def test_documento_e_nascimento_nao_sao_obrigatorios(mutirao):
    """RD-01: sem documento e sem data de nascimento, sem barreira."""
    p = Pessoa(mutirao=mutirao, nome="João")
    p.full_clean(exclude=["numero_credencial"])
    p.save()
    assert p.documento == "" and p.data_nascimento is None


def test_credencial_sequencial_por_mutirao(mutirao):
    a = Pessoa.objects.create(mutirao=mutirao, nome="A")
    b = Pessoa.objects.create(mutirao=mutirao, nome="B")
    assert (a.credencial, b.credencial) == ("0001", "0002")


def test_nome_social_prevalece(mutirao):
    """RD-05."""
    p = Pessoa.objects.create(mutirao=mutirao, nome="Registro Civil", nome_social="Nome Social")
    assert p.nome_exibicao == "Nome Social"
    assert "Nome Social" in str(p)


def test_dados_faciais_cifrados_em_repouso(pessoa):
    """RNF-08: o banco guarda só o cifrado; a leitura devolve o original."""
    foto = b"\xff\xd8 foto de referencia"
    vetor = np.arange(128, dtype=np.float32)
    dados = DadosFaciais(pessoa=pessoa)
    dados.definir_foto(foto)
    dados.definir_modelo(vetor)
    dados.save()

    salvo = DadosFaciais.objects.get(pk=dados.pk)
    assert foto not in bytes(salvo.foto_cifrada)
    assert salvo.obter_foto() == foto
    assert np.array_equal(salvo.obter_modelo().ravel(), vetor)
