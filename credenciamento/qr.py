"""Credencial QR (RF-06): desenha o QR da credencial e lê a foto dele no posto.

O QR carrega só o token da pessoa (um UUID aleatório), nunca dados pessoais.
Gerar e ler usam o OpenCV, que o projeto já tem para o reconhecimento facial.
"""

from __future__ import annotations

import uuid

import numpy as np

LARGURA_MAXIMA = 1600  # fotos grandes de celular são reduzidas antes da leitura


def matriz(texto: str) -> np.ndarray:
    """Módulos do QR com a margem de silêncio: True = módulo escuro."""
    import cv2

    parametros = cv2.QRCodeEncoder_Params()
    # Nível Q: a credencial impressa continua legível com até ~25% do QR danificado.
    parametros.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_Q
    imagem = cv2.QRCodeEncoder.create(parametros).encode(texto)
    return imagem == 0


def svg(texto: str) -> str:
    """O QR em SVG (vetorial: sai nítido em qualquer impressora)."""
    modulos = matriz(texto)
    lado = modulos.shape[0]
    trechos = []
    for y, linha in enumerate(modulos):
        x = 0
        while x < lado:
            if linha[x]:
                inicio = x
                while x < lado and linha[x]:
                    x += 1
                trechos.append(f"M{inicio} {y}h{x - inicio}v1h-{x - inicio}z")
            else:
                x += 1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lado} {lado}" '
        f'shape-rendering="crispEdges" role="img" aria-label="QR da credencial">'
        f'<rect width="{lado}" height="{lado}" fill="#fff"/>'
        f'<path d="{"".join(trechos)}" fill="#000"/></svg>'
    )


def ler(imagem: bytes) -> str | None:
    """Texto do QR na foto, ou None se não achar um QR legível."""
    import cv2

    img = cv2.imdecode(np.frombuffer(imagem, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    altura, largura = img.shape[:2]
    if max(altura, largura) > LARGURA_MAXIMA:
        escala = LARGURA_MAXIMA / max(altura, largura)
        img = cv2.resize(img, (round(largura * escala), round(altura * escala)))
    for detector in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
        try:
            texto, _, _ = detector.detectAndDecode(img)
        except cv2.error:
            continue
        if texto:
            return texto
    return None


def token(texto: str | None) -> uuid.UUID | None:
    """O token da credencial lida, ou None se o QR não for de uma credencial."""
    try:
        return uuid.UUID((texto or "").strip())
    except ValueError:
        return None
