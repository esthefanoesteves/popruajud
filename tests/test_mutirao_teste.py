"""O mutirão de teste (manage.py criar_mutirao_teste) segue as regras do sistema."""

import io
from datetime import datetime, time

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Count, Sum
from django.urls import reverse
from django.utils import timezone

from acesso import lotacao
from acesso.models import Atendimento, Movimento, RegistroAcesso
from auditoria.models import RegistroAuditoria
from credenciamento.models import DadosFaciais, Pessoa
from entregas.models import EntregaRefeicao, EntregaRoupa
from mutirao import perfis
from mutirao.exemplo import criar_mutirao_de_teste
from mutirao.models import Mutirao


@pytest.fixture
def meio_dia():
    return timezone.make_aware(datetime.combine(timezone.localdate(), time(12)))


def test_evento_deste_ano_em_andamento(db, meio_dia):
    resumo = criar_mutirao_de_teste(pessoas=24, senha="senha-de-teste-123", agora=meio_dia)

    m, hoje = resumo.mutirao, meio_dia.date()
    assert m.data_inicio.year == m.data_fim.year == hoje.year
    assert m.data_inicio <= hoje <= m.data_fim and m.aberto
    assert Mutirao.objects.atual() == m
    assert (m.postos.count(), m.pessoas.count()) == (5, 24)
    assert RegistroAcesso.objects.filter(registrado_em__date=hoje).exists()
    assert not RegistroAcesso.objects.filter(registrado_em__gt=meio_dia).exists()
    assert resumo.passagens == RegistroAcesso.objects.count()


def test_movimento_respeita_as_regras(db, meio_dia):
    criar_mutirao_de_teste(pessoas=40, agora=meio_dia)

    # Todo mundo credenciado com foto.
    assert DadosFaciais.objects.count() == Pessoa.objects.count()
    # RF-10: uma refeição de cada tipo por dia.
    repetidas = EntregaRefeicao.objects.values("pessoa", "tipo", "data").annotate(n=Count("id")).filter(n__gt=1)
    assert not repetidas.exists()
    # RF-12: cota de roupas do mutirão.
    assert max(EntregaRoupa.objects.values("pessoa").annotate(t=Sum("quantidade")).values_list("t", flat=True)) <= 3
    # Entrega e atendimento só depois de uma passagem liberada no mesmo posto.
    for item in [*EntregaRefeicao.objects.all(), *EntregaRoupa.objects.all(), *Atendimento.objects.all()]:
        passagens = RegistroAcesso.objects.filter(
            pessoa=item.pessoa, posto=item.posto, registrado_em__lte=item.registrado_em
        )
        assert any(p.liberado for p in passagens)
    # Duas conferências esperando o operador e uma pessoa não liberada.
    assert RegistroAcesso.objects.filter(resultado="CONFERENCIA", decisao_operador="").count() == 2
    assert RegistroAcesso.objects.filter(decisao_operador="NAO_LIBERADO").count() == 1
    # Entrada e saída pelo portão: entrada depois da passagem liberada, saída só de quem entrou,
    # e nunca mais gente dentro do que a lotação.
    mutirao = Mutirao.objects.get()
    movimentos = Movimento.objects.order_by("registrado_em", "pk")
    assert movimentos.filter(sentido="ENTRADA").exists() and movimentos.filter(sentido="SAIDA").exists()
    dentro = {}
    for item in movimentos:
        dia = timezone.localtime(item.registrado_em).date()
        if item.sentido == "ENTRADA":
            assert not dentro.get((item.pessoa_id, dia))
            assert RegistroAcesso.objects.filter(
                pessoa=item.pessoa, posto=item.posto, registrado_em__lte=item.registrado_em
            ).exists()
        else:
            assert dentro.get((item.pessoa_id, dia))
        dentro[(item.pessoa_id, dia)] = item.sentido == "ENTRADA"
    assert 0 < lotacao.pico(mutirao)[0] <= mutirao.lotacao
    assert 0 < lotacao.presentes(mutirao) <= mutirao.lotacao  # ao meio-dia ainda tem gente no evento
    # Cada ação na auditoria (RF-17).
    assert RegistroAuditoria.objects.filter(acao="acesso").count() == RegistroAcesso.objects.count()
    assert RegistroAuditoria.objects.filter(acao__in=("entrada", "saida")).count() == movimentos.count()


def test_telas_abrem_com_o_mutirao_de_teste(client, admin_user, meio_dia):
    m = criar_mutirao_de_teste(pessoas=12, agora=meio_dia).mutirao
    client.force_login(admin_user)

    for url in (reverse("mutirao:painel", args=[m.pk]), reverse("mutirao:relatorio", args=[m.pk]),
                reverse("credenciamento:credenciais"), reverse("posto:escolher")):
        assert client.get(url).status_code == 200


def test_comando_cria_a_equipe_e_nao_repete(db):
    saida = io.StringIO()

    call_command("criar_mutirao_teste", pessoas=5, senha="senha-de-teste-123", stdout=saida)

    operador = get_user_model().objects.get(username="operador.teste")
    assert operador.is_staff and operador.check_password("senha-de-teste-123")
    assert operador.groups.filter(name=perfis.OPERADOR_POSTO).exists()
    assert "Senha: senha-de-teste-123" in saida.getvalue()
    with pytest.raises(CommandError, match="Já existe"):
        call_command("criar_mutirao_teste", pessoas=5, stdout=io.StringIO())
