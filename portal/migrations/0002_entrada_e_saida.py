"""Permissões do posto de Entrada e saída (controle de lotação).

A Coordenação e os operadores de posto registram quem entra e quem sai do
evento. A Coordenação deixa de apagar a foto e o modelo facial de uma pessoa:
a foto é obrigatória e fica guardada de um ano para o outro.
"""

from django.contrib.auth.management import create_permissions
from django.db import migrations

DAR = {
    "Coordenação": ["acesso.add_movimento", "acesso.view_movimento"],
    "Operador de posto": ["acesso.add_movimento", "acesso.view_movimento"],
}
TIRAR = {
    "Coordenação": ["credenciamento.delete_dadosfaciais"],
}


def _permissoes(apps, codigos):
    Permission = apps.get_model("auth", "Permission")
    for codigo in codigos:
        app_label, codename = codigo.split(".")
        yield Permission.objects.get(content_type__app_label=app_label, codename=codename)


def _criar_permissoes(apps):
    # As permissões de um modelo novo só seriam criadas depois do migrate. Cria antes.
    for config in apps.get_app_configs():
        config.models_module = True
        create_permissions(config, apps=apps, verbosity=0)
        config.models_module = None


def _aplicar(apps, dar, tirar):
    Group = apps.get_model("auth", "Group")
    for nome, codigos in dar.items():
        grupo, _ = Group.objects.get_or_create(name=nome)
        grupo.permissions.add(*_permissoes(apps, codigos))
    for nome, codigos in tirar.items():
        grupo = Group.objects.filter(name=nome).first()
        if grupo:
            grupo.permissions.remove(*_permissoes(apps, codigos))


def avancar(apps, schema_editor):
    _criar_permissoes(apps)
    _aplicar(apps, DAR, TIRAR)


def voltar(apps, schema_editor):
    _aplicar(apps, TIRAR, DAR)


class Migration(migrations.Migration):
    dependencies = [
        ("portal", "0001_permissoes_dos_perfis"),
        ("acesso", "0004_movimento"),
    ]

    operations = [migrations.RunPython(avancar, voltar)]
