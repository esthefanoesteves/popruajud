"""Permissões de cada perfil de operador (RF-01).

Os grupos foram criados em mutirao/0002_perfis. Aqui cada um recebe o que
precisa para usar as telas do celular e os cadastros do painel. Contas da
equipe e perfis ficam com o administrador (superusuário): quem pode alterar
usuários no painel consegue se dar qualquer permissão.
"""

from django.contrib.auth.management import create_permissions
from django.db import migrations

PERMISSOES = {
    "Coordenação": [
        "mutirao.add_mutirao", "mutirao.change_mutirao", "mutirao.view_mutirao",
        "mutirao.add_posto", "mutirao.change_posto", "mutirao.delete_posto", "mutirao.view_posto",
        "credenciamento.add_pessoa", "credenciamento.change_pessoa", "credenciamento.view_pessoa",
        # Revogação do consentimento: apagar a foto e o modelo facial de uma pessoa.
        "credenciamento.view_dadosfaciais", "credenciamento.delete_dadosfaciais",
        "acesso.add_instituicao", "acesso.change_instituicao", "acesso.view_instituicao",
        "acesso.add_tiposervico", "acesso.change_tiposervico", "acesso.view_tiposervico",
        "acesso.add_registroacesso", "acesso.change_registroacesso", "acesso.view_registroacesso",
        "acesso.add_atendimento", "acesso.view_atendimento",
        "entregas.add_recebimentorefeicao", "entregas.change_recebimentorefeicao",
        "entregas.view_recebimentorefeicao",
        "entregas.add_doacaoroupa", "entregas.change_doacaoroupa", "entregas.view_doacaoroupa",
        "entregas.add_entregarefeicao", "entregas.view_entregarefeicao",
        "entregas.add_entregaroupa", "entregas.view_entregaroupa",
        "auditoria.view_registroauditoria",
        "sincronizacao.view_envio",
    ],
    "Credenciador": [
        "credenciamento.add_pessoa", "credenciamento.change_pessoa", "credenciamento.view_pessoa",
        "acesso.view_tiposervico",
    ],
    "Operador de posto": [
        # Identificar a pessoa e decidir a conferência (RF-08, RF-14).
        "acesso.add_registroacesso", "acesso.change_registroacesso", "acesso.view_registroacesso",
        # Serviços (RF-09).
        "acesso.add_atendimento", "acesso.view_atendimento",
        "acesso.view_instituicao", "acesso.view_tiposervico",
        # Alimentos (RF-10, RF-11) e roupas (RF-12, RF-13).
        "entregas.add_entregarefeicao", "entregas.view_entregarefeicao",
        "entregas.add_recebimentorefeicao", "entregas.view_recebimentorefeicao",
        "entregas.add_entregaroupa", "entregas.view_entregaroupa",
        "entregas.add_doacaoroupa", "entregas.view_doacaoroupa",
    ],
}


def _permissoes(apps, codigos):
    Permission = apps.get_model("auth", "Permission")
    for codigo in codigos:
        app_label, codename = codigo.split(".")
        yield Permission.objects.get(content_type__app_label=app_label, codename=codename)


def dar_permissoes(apps, schema_editor):
    # Num banco novo, as permissões só seriam criadas depois do migrate. Cria antes.
    for config in apps.get_app_configs():
        config.models_module = True
        create_permissions(config, apps=apps, verbosity=0)
        config.models_module = None
    Group = apps.get_model("auth", "Group")
    for nome, codigos in PERMISSOES.items():
        grupo, _ = Group.objects.get_or_create(name=nome)
        grupo.permissions.add(*_permissoes(apps, codigos))


def tirar_permissoes(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for nome, codigos in PERMISSOES.items():
        grupo = Group.objects.filter(name=nome).first()
        if grupo:
            grupo.permissions.remove(*_permissoes(apps, codigos))


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("mutirao", "0002_perfis"),
        ("credenciamento", "0001_initial"),
        ("acesso", "0003_metodo_numero"),
        ("entregas", "0001_initial"),
        ("auditoria", "0001_initial"),
        ("sincronizacao", "0001_initial"),
    ]

    operations = [migrations.RunPython(dar_permissoes, tirar_permissoes)]
