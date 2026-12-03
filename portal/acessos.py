"""Áreas de acesso da equipe (RF-01): os atalhos do portal e do painel.

Cada área junta as telas de um perfil: primeiro as telas do celular, depois os
cadastros do painel administrativo. Quem entrou vê só os atalhos que as
permissões dele liberam; quem ainda não entrou vê todos e faz login ao abrir.
"""

from dataclasses import dataclass

from django.urls import reverse

from mutirao import perfis


@dataclass(frozen=True)
class Atalho:
    rotulo: str
    rota: str
    permissoes: tuple[str, ...]  # basta uma delas
    consulta: str = ""  # ex.: "?setor=ALIMENTOS"


@dataclass(frozen=True)
class Area:
    chave: str  # também é o nome do ícone
    titulo: str
    descricao: str
    perfil: str
    atalhos: tuple[Atalho, ...]


@dataclass(frozen=True)
class Link:
    rotulo: str
    url: str


@dataclass(frozen=True)
class AreaLiberada:
    area: Area
    links: tuple[Link, ...]

    @property
    def principal(self) -> Link:
        return self.links[0]

    @property
    def outros(self) -> tuple[Link, ...]:
        return self.links[1:]


def _lista(rotulo: str, app: str, modelo: str) -> Atalho:
    # O admin abre a lista para quem pode ver ou alterar.
    return Atalho(
        rotulo, f"admin:{app}_{modelo}_changelist", (f"{app}.view_{modelo}", f"{app}.change_{modelo}")
    )


def _inclusao(rotulo: str, app: str, modelo: str) -> Atalho:
    return Atalho(rotulo, f"admin:{app}_{modelo}_add", (f"{app}.add_{modelo}",))


def _posto(setor: str) -> Atalho:
    return Atalho("Abrir o posto", "posto:escolher", ("acesso.add_registroacesso",), f"?setor={setor}")


AREAS = (
    Area(
        chave="coordenacao",
        titulo="Coordenação",
        descricao="Acompanhe o mutirão em tempo real, monte os postos e as cotas e encerre no fim.",
        perfil=perfis.COORDENACAO,
        atalhos=(
            Atalho("Painel em tempo real", "mutirao:painel_atual", ("mutirao.view_mutirao",)),
            Atalho("Mutirões e encerramento", "mutirao:lista", ("mutirao.view_mutirao",)),
            _lista("Cadastro de mutirões e postos", "mutirao", "mutirao"),
            _lista("Instituições", "acesso", "instituicao"),
            _lista("Tipos de serviço", "acesso", "tiposervico"),
            _lista("Equipe e perfis", "auth", "user"),
        ),
    ),
    Area(
        chave="credenciamento",
        titulo="Credenciamento",
        descricao="Cadastre a pessoa com os dados, a foto do rosto e a triagem, e imprima a credencial.",
        perfil=perfis.CREDENCIADOR,
        atalhos=(
            Atalho("Credenciar pessoa", "credenciamento:novo", ("credenciamento.add_pessoa",)),
            Atalho("Imprimir credenciais", "credenciamento:credenciais", ("credenciamento.view_pessoa",)),
            _lista("Pessoas credenciadas", "credenciamento", "pessoa"),
        ),
    ),
    Area(
        chave="portaria",
        titulo="Entrada e saída",
        descricao="Registre quem entra e quem sai do evento. Com a lotação cheia, a entrada espera alguém sair.",
        perfil=perfis.OPERADOR_POSTO,
        atalhos=(
            _posto("ENTRADA"),
            _lista("Entradas e saídas", "acesso", "movimento"),
        ),
    ),
    Area(
        chave="entrada",
        titulo="Serviços",
        descricao="Identifique a pessoa pelo rosto, pelo QR ou pelo número e registre cada atendimento.",
        perfil=perfis.OPERADOR_POSTO,
        atalhos=(
            _posto("SERVICOS"),
            _lista("Atendimentos", "acesso", "atendimento"),
            _lista("Registros de acesso", "acesso", "registroacesso"),
        ),
    ),
    Area(
        chave="alimentos",
        titulo="Alimentos",
        descricao="Entregue café e almoço dentro da cota do dia e registre as refeições que chegam.",
        perfil=perfis.OPERADOR_POSTO,
        atalhos=(
            _posto("ALIMENTOS"),
            _inclusao("Registrar refeições recebidas", "entregas", "recebimentorefeicao"),
            _lista("Entregas de refeição", "entregas", "entregarefeicao"),
        ),
    ),
    Area(
        chave="roupas",
        titulo="Roupas",
        descricao="Entregue as peças dentro da cota de cada pessoa e registre as doações por tipo e tamanho.",
        perfil=perfis.OPERADOR_POSTO,
        atalhos=(
            _posto("ROUPAS"),
            _inclusao("Registrar doação", "entregas", "doacaoroupa"),
            _lista("Entregas de roupa", "entregas", "entregaroupa"),
        ),
    ),
    Area(
        chave="auditoria",
        titulo="Relatório e auditoria",
        descricao="O relatório final do mutirão e quem fez o quê, quando e em qual posto, sem poder alterar.",
        perfil=perfis.COORDENACAO,
        atalhos=(
            Atalho("Relatório final", "mutirao:relatorio_atual", ("mutirao.view_mutirao",)),
            _lista("Trilha de auditoria", "auditoria", "registroauditoria"),
            _lista("Envios para a nuvem", "sincronizacao", "envio"),
        ),
    ),
)


def areas_liberadas(usuario) -> list[AreaLiberada]:
    """Áreas que o usuário pode abrir, cada uma só com os atalhos liberados para ele."""
    visitante = not usuario.is_authenticated
    if not visitante and not (usuario.is_active and usuario.is_staff):
        return []
    liberadas = []
    for area in AREAS:
        links = tuple(
            Link(atalho.rotulo, reverse(atalho.rota) + atalho.consulta)
            for atalho in area.atalhos
            if visitante or any(usuario.has_perm(p) for p in atalho.permissoes)
        )
        if links:
            liberadas.append(AreaLiberada(area, links))
    return liberadas
