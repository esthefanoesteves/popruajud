"""Perfis de operador (RF-01). Viram grupos do Django na migração inicial."""

COORDENACAO = "Coordenação"
CREDENCIADOR = "Credenciador"
OPERADOR_POSTO = "Operador de posto"

TODOS = [COORDENACAO, CREDENCIADOR, OPERADOR_POSTO]

# Telas do celular: cada setor exige uma permissão (PERMISSAO_DO_SETOR em mutirao/postos.py).
POSTO_DE_CREDENCIAMENTO = ["credenciamento.add_pessoa"]
POSTOS_DE_ATENDIMENTO = [
    # Serviços (UC-08 a UC-10)
    "acesso.add_registroacesso",
    "acesso.add_atendimento",
    # Alimentos (UC-11 e UC-13)
    "entregas.add_entregarefeicao",
    "entregas.add_recebimentorefeicao",
    # Roupas (UC-12 e UC-14)
    "entregas.add_entregaroupa",
    "entregas.add_doacaoroupa",
]

# Permissões por perfil ("app.codename"), aplicadas ao fim de cada migrate.
PERMISSOES = {
    COORDENACAO: [
        # RF-19 (UC-04 e UC-05, RN-05): catálogo de serviços e instituições e a oferta por mutirão.
        *(f"acesso.{acao}_{modelo}"
          for modelo in ("servico", "instituicao", "ofertaservico")
          for acao in ("view", "add", "change", "delete")),
        # UC-03: mutirão, postos e cotas. Os serviços oferecidos ficam na tela do mutirão.
        "mutirao.view_mutirao",
        "mutirao.add_mutirao",
        "mutirao.change_mutirao",
        "mutirao.view_posto",
        "mutirao.add_posto",
        "mutirao.change_posto",
        # Consulta e correção dos credenciados no painel.
        "credenciamento.view_pessoa",
        "credenciamento.change_pessoa",
        "credenciamento.view_dadosfaciais",
        # Consulta do que os postos registraram.
        "acesso.view_registroacesso",
        "acesso.view_atendimento",
        "entregas.view_entregarefeicao",
        "entregas.view_recebimentorefeicao",
        "entregas.view_entregaroupa",
        "entregas.view_doacaoroupa",
        # UC-17: auditoria, só leitura (RNF-12).
        "auditoria.view_registroauditoria",
        # UC-15 e UC-16: painel em tempo real e relatório do CNJ; situação dos retratos da nuvem (RNF-04).
        "painel.ver_painel",
        "painel.view_retrato",
        "painel.view_envioretrato",
        # UC-02: operadores e perfis. O painel não deixa a coordenação mexer em superusuário
        # nem em permissões avulsas (OperadorAdmin em mutirao/admin.py).
        "auth.view_user",
        "auth.add_user",
        "auth.change_user",
        # A coordenação também pode operar qualquer posto.
        *POSTO_DE_CREDENCIAMENTO,
        *POSTOS_DE_ATENDIMENTO,
    ],
    CREDENCIADOR: [*POSTO_DE_CREDENCIAMENTO],
    OPERADOR_POSTO: [*POSTOS_DE_ATENDIMENTO],
}


def aplicar_permissoes(**kwargs):
    """Dá aos grupos as permissões de PERMISSOES. Roda a cada post_migrate; as que ainda não existem
    entram quando o app delas terminar de migrar."""
    from django.contrib.auth.models import Group, Permission

    for perfil, codigos in PERMISSOES.items():
        grupo, _ = Group.objects.get_or_create(name=perfil)
        for codigo in codigos:
            app_label, codename = codigo.split(".")
            permissao = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
            if permissao:
                grupo.permissions.add(permissao)
