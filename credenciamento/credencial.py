"""Credencial com QR (RF-06, UC-07).

O QR carrega só o token aleatório da pessoa, nunca dados pessoais: "popruajud:<token>".
"""

from __future__ import annotations

import uuid

import segno

PREFIXO = "popruajud:"


def conteudo_do_qr(pessoa) -> str:
    return f"{PREFIXO}{pessoa.token_qr}"


def token_do_qr(texto: str) -> uuid.UUID | None:
    """Token lido de um QR. Devolve None se o QR não for uma credencial do PopRuaJud."""
    texto = (texto or "").strip()
    if not texto.lower().startswith(PREFIXO):
        return None
    try:
        return uuid.UUID(texto[len(PREFIXO):])
    except ValueError:
        return None


def svg_do_qr(pessoa, escala: int = 8) -> str:
    """QR em SVG para a credencial impressa. Correção de erro M: aguenta crachá amassado."""
    qr = segno.make(conteudo_do_qr(pessoa), error="m", micro=False)
    return qr.svg_inline(scale=escala, border=2, dark="#000", light="#fff", omitsize=True)
