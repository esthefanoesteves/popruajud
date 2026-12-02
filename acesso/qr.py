"""Leitura do QR da credencial (RF-06, UC-08) no servidor, com o OpenCV já usado no rosto.

O celular só captura a imagem, como na face; não há biblioteca de QR no navegador (RNF-04: sem CDN).
"""

from __future__ import annotations

import numpy as np


def ler_qr(imagem: bytes) -> str | None:
    """Texto do primeiro QR encontrado na imagem, ou None."""
    import cv2  # import tardio, como em acesso/face.py

    img = cv2.imdecode(np.frombuffer(imagem, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    cinza = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    tentativas = [cinza]
    altura, largura = cinza.shape[:2]
    if max(altura, largura) < 900:
        # QR pequeno na imagem: ampliar ajuda o detector.
        tentativas.append(cv2.resize(cinza, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
    detectores = [cv2.QRCodeDetector()]
    if hasattr(cv2, "QRCodeDetectorAruco"):
        detectores.append(cv2.QRCodeDetectorAruco())
    for detector in detectores:
        for imagem_teste in tentativas:
            try:
                texto, _, _ = detector.detectAndDecode(imagem_teste)
            except cv2.error:
                continue
            if texto:
                return texto
    return None
