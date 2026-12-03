"""O que vai do servidor do mutirão para a nuvem, e como a nuvem aplica (RNF-04).

Cada servidor de mutirão é dono dos dados do seu mutirão e os envia em lotes,
na ordem abaixo (quem é referenciado vai antes). A nuvem guarda um Vínculo de
cada registro recebido com o registro dela, então reenviar não duplica nada:
o que já chegou é atualizado; a auditoria e os cadastros de apoio só entram uma vez.

Fotos e modelos faciais não vão no pacote: ficam guardados no servidor do mutirão.
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field

from django.apps import apps
from django.db import transaction

from .models import Vinculo


@dataclass(frozen=True)
class Especie:
    rotulo: str
    campos: tuple[str, ...]
    chaves: dict[str, str] = field(default_factory=dict)  # campo -> rótulo do modelo referenciado
    muitos: dict[str, str] = field(default_factory=dict)  # muitos-para-muitos
    so_inclusao: bool = False  # existe na nuvem? só vincula, nunca altera
    chave_natural: str | None = None  # acha o registro que a nuvem já tinha


USUARIO = "auth.user"

ESPECIES = (
    Especie(USUARIO, ("username", "first_name", "last_name"), so_inclusao=True, chave_natural="username"),
    Especie("acesso.instituicao", ("nome",), so_inclusao=True, chave_natural="nome"),
    Especie("acesso.tiposervico", ("nome",), so_inclusao=True, chave_natural="nome"),
    Especie(
        "mutirao.mutirao",
        ("nome", "local", "data_inicio", "data_fim", "hora_abertura", "hora_encerramento",
         "cota_cafe_dia", "cota_almoco_dia", "cota_roupas_pessoa", "lotacao", "encerrado_em"),
    ),
    Especie("mutirao.posto", ("nome", "setor", "ativo"), {"mutirao": "mutirao.mutirao"}),
    Especie(
        "credenciamento.pessoa",
        ("numero_credencial", "nome", "nome_social", "apelido", "data_nascimento", "documento", "nome_mae",
         "nome_pai", "cidade_nascimento", "uf_nascimento", "prioridade", "token_qr", "credenciado_em"),
        {"mutirao": "mutirao.mutirao", "credenciado_por": USUARIO},
        {"servicos_desejados": "acesso.tiposervico"},
    ),
    Especie(
        "acesso.registroacesso",
        ("metodo", "resultado", "similaridade", "decisao_operador", "registrado_em"),
        {"pessoa": "credenciamento.pessoa", "posto": "mutirao.posto", "operador": USUARIO},
    ),
    Especie(
        "acesso.movimento",
        ("sentido", "registrado_em"),
        {"pessoa": "credenciamento.pessoa", "posto": "mutirao.posto", "operador": USUARIO},
    ),
    Especie(
        "acesso.atendimento",
        ("registrado_em",),
        {"pessoa": "credenciamento.pessoa", "posto": "mutirao.posto", "instituicao": "acesso.instituicao",
         "tipo_servico": "acesso.tiposervico", "operador": USUARIO},
    ),
    Especie(
        "entregas.recebimentorefeicao",
        ("fornecedor", "tipo", "quantidade", "data", "registrado_em"),
        {"mutirao": "mutirao.mutirao", "registrado_por": USUARIO},
    ),
    Especie(
        "entregas.entregarefeicao",
        ("tipo", "data", "registrado_em"),
        {"pessoa": "credenciamento.pessoa", "posto": "mutirao.posto", "operador": USUARIO},
    ),
    Especie(
        "entregas.doacaoroupa",
        ("doador", "tipo_peca", "tamanho", "quantidade", "registrado_em"),
        {"mutirao": "mutirao.mutirao", "registrado_por": USUARIO},
    ),
    Especie(
        "entregas.entregaroupa",
        ("tipo_peca", "tamanho", "quantidade", "registrado_em"),
        {"pessoa": "credenciamento.pessoa", "posto": "mutirao.posto", "operador": USUARIO},
    ),
    Especie(
        "auditoria.registroauditoria",
        ("acao", "objeto", "detalhes", "registrado_em"),
        {"usuario": USUARIO, "posto": "mutirao.posto"},
        so_inclusao=True,
    ),
)

POR_ROTULO = {especie.rotulo: especie for especie in ESPECIES}


class ErroSincronizacao(Exception):
    pass


def _para_json(valor):
    if isinstance(valor, (datetime.date, datetime.time)):  # datetime também é date
        return valor.isoformat()
    if isinstance(valor, uuid.UUID):
        return str(valor)
    return valor


def serializar(especie: Especie, obj) -> dict:
    dados = {"id": obj.pk}
    for campo in especie.campos:
        dados[campo] = _para_json(getattr(obj, campo))
    for campo in especie.chaves:
        dados[campo] = getattr(obj, f"{campo}_id")
    for campo in especie.muitos:
        dados[campo] = sorted(item.pk for item in getattr(obj, campo).all())
    return dados


def registros(especie: Especie) -> Iterator[dict]:
    """Os registros deste servidor de uma espécie, prontos para enviar."""
    consulta = apps.get_model(especie.rotulo)._base_manager.order_by("pk")
    if especie.muitos:
        consulta = consulta.prefetch_related(*especie.muitos)
    for obj in consulta.iterator(chunk_size=500):
        yield serializar(especie, obj)


def _local(origem: str, rotulo: str, id_origem) -> int | None:
    vinculo = Vinculo.objects.filter(origem=origem, modelo=rotulo, id_origem=id_origem).first()
    return vinculo.id_local if vinculo else None


def aplicar(origem: str, rotulo: str, lote: list[dict]) -> dict:
    """Aplica um lote recebido. Tudo ou nada: um erro desfaz o lote inteiro."""
    especie = POR_ROTULO.get(rotulo)
    if especie is None:
        raise ErroSincronizacao(f"Modelo desconhecido: {rotulo}")
    modelo = apps.get_model(rotulo)
    contagem = {"criados": 0, "atualizados": 0, "ignorados": 0}
    with transaction.atomic():
        for dados in lote:
            id_origem = dados.get("id")
            if not isinstance(id_origem, int):
                raise ErroSincronizacao(f"{rotulo}: registro sem id.")
            id_local = _local(origem, rotulo, id_origem)
            obj = modelo._base_manager.filter(pk=id_local).first() if id_local else None
            if obj is None and especie.chave_natural:
                obj = modelo._base_manager.filter(**{especie.chave_natural: dados.get(especie.chave_natural)}).first()
            if obj is not None and especie.so_inclusao:
                contagem["ignorados"] += 1
            else:
                novo = obj is None
                obj = obj or modelo()
                for campo in especie.campos:
                    if campo not in dados:  # servidor de versão anterior, sem o campo: fica o padrão
                        continue
                    setattr(obj, campo, modelo._meta.get_field(campo).to_python(dados[campo]))
                for campo, alvo in especie.chaves.items():
                    referencia = dados.get(campo)
                    resolvido = _local(origem, alvo, referencia) if referencia is not None else None
                    if referencia is not None and resolvido is None:
                        raise ErroSincronizacao(f"{rotulo} {id_origem}: {campo} {referencia} ainda não chegou.")
                    setattr(obj, f"{campo}_id", resolvido)
                if rotulo == USUARIO and novo:
                    # Só uma referência para a autoria dos registros: não entra na nuvem.
                    obj.set_unusable_password()
                    obj.is_active = False
                # raw: mantém as datas de origem (auto_now_add) e passa direto pela
                # trava de alteração da auditoria, que aqui só recebe inclusões.
                obj.save_base(raw=True)
                for campo, alvo in especie.muitos.items():
                    ids = [_local(origem, alvo, item) for item in dados.get(campo, [])]
                    getattr(obj, campo).set([i for i in ids if i is not None])
                contagem["criados" if novo else "atualizados"] += 1
            Vinculo.objects.update_or_create(
                origem=origem, modelo=rotulo, id_origem=id_origem, defaults={"id_local": obj.pk}
            )
    return contagem
