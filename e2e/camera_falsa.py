"""Gera vídeos .y4m para a câmera falsa do Chrome (--use-file-for-fake-video-capture).

Uso: python camera_falsa.py <imagem> <saida.y4m> [altura_do_conteudo]
A imagem vai centralizada num quadro 640x480 de fundo cinza, como uma câmera de celular veria.
"""

import sys
from pathlib import Path

import cv2
import numpy as np

LARGURA, ALTURA, QUADROS = 640, 480, 15


def quadro(img, altura):
    fundo = np.full((ALTURA, LARGURA, 3), 90, np.uint8)
    h, w = img.shape[:2]
    escala = altura / h
    novo = cv2.resize(img, (round(w * escala), altura))
    if novo.shape[1] > LARGURA:
        novo = cv2.resize(novo, (LARGURA, round(altura * LARGURA / novo.shape[1])))
    y0 = (ALTURA - novo.shape[0]) // 2
    x0 = (LARGURA - novo.shape[1]) // 2
    fundo[y0:y0 + novo.shape[0], x0:x0 + novo.shape[1]] = novo
    return fundo


def gerar(imagem: Path, saida: Path, altura: int = 420) -> None:
    img = cv2.imread(str(imagem))
    if img is None:
        raise SystemExit(f"imagem inválida: {imagem}")
    yuv = cv2.cvtColor(quadro(img, altura), cv2.COLOR_BGR2YUV_I420).tobytes()
    with open(saida, "wb") as f:
        f.write(f"YUV4MPEG2 W{LARGURA} H{ALTURA} F15:1 Ip A1:1 C420jpeg\n".encode())
        for _ in range(QUADROS):
            f.write(b"FRAME\n")
            f.write(yuv)


if __name__ == "__main__":
    gerar(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 420)
