import uuid

import cv2
import numpy as np

from credenciamento import qr


def foto_do_qr(texto: str, modulo: int = 8) -> bytes:
    """O QR como uma foto PNG, do jeito que a câmera do posto mandaria."""
    escuro = qr.matriz(texto)
    imagem = np.where(escuro, 0, 255).astype(np.uint8)
    imagem = cv2.resize(imagem, None, fx=modulo, fy=modulo, interpolation=cv2.INTER_NEAREST)
    ok, png = cv2.imencode(".png", imagem)
    assert ok
    return png.tobytes()


def test_o_qr_da_credencial_e_lido_de_volta():
    """RF-06: o QR impresso leva só o token, e o posto lê o mesmo token."""
    token = uuid.uuid4()

    lido = qr.ler(foto_do_qr(str(token)))

    assert qr.token(lido) == token


def test_svg_desenha_o_qr_sem_dados_pessoais():
    token = str(uuid.uuid4())

    desenho = qr.svg(token)

    assert desenho.startswith("<svg") and 'aria-label="QR da credencial"' in desenho
    assert token not in desenho


def test_foto_sem_qr_nao_le_nada():
    branca = cv2.imencode(".png", np.full((200, 200), 255, np.uint8))[1].tobytes()

    assert qr.ler(branca) is None
    assert qr.ler(b"isto nao e uma imagem") is None
    assert qr.token("https://exemplo.com") is None
