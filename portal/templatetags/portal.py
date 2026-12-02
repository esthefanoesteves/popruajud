from django import template

from portal.acessos import areas_liberadas

register = template.Library()


@register.simple_tag(takes_context=True)
def areas_de_acesso(context):
    """Uso: {% areas_de_acesso as areas %} — as áreas liberadas para o usuário da página."""
    return areas_liberadas(context["request"].user)
