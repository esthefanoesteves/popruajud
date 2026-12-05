from django import template
from django.utils import timezone

from acesso import lotacao
from mutirao.models import Mutirao
from portal.acessos import areas_liberadas

register = template.Library()


@register.simple_tag(takes_context=True)
def areas_de_acesso(context):
    """Uso: {% areas_de_acesso as areas %} — as áreas liberadas para o usuário da página."""
    return areas_liberadas(context["request"].user)


@register.simple_tag(takes_context=True)
def evento_agora(context):
    """Uso: {% evento_agora as agora %} — a lotação do mutirão em andamento, para
    quem vê as entradas e saídas. Sem mutirão em andamento hoje, nada."""
    usuario = context["request"].user
    if not usuario.has_perm("acesso.view_movimento"):
        return None
    mutirao = Mutirao.objects.atual()
    if mutirao is None or mutirao.data_inicio > timezone.localdate():
        return None
    return {
        "mutirao": mutirao,
        "lotacao": lotacao.lotacao(mutirao),
        "abre_painel": usuario.has_perm("mutirao.view_mutirao"),
    }
