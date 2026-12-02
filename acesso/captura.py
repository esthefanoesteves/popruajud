"""Imagem vinda do celular: modelo facial com tratamento de erro e foto de referência de volta.

Usado no credenciamento (UC-06) e na identificação nos postos (UC-08).
"""

from __future__ import annotations

import logging

from django.http import HttpResponse

from . import face

logger = logging.getLogger(__name__)

INDISPONIVEL = "Reconhecimento facial indisponível. Siga sem foto e entregue a credencial QR."


def extrair_modelo(imagem: bytes):
    """Modelo facial da foto. Devolve (modelo, mensagem de erro, status HTTP)."""
    try:
        return face.obter_reconhecedor().extrair_modelo(imagem), None, 200
    except face.FaceNaoEncontrada as erro:
        return None, str(erro), 422
    except Exception:  # modelos .onnx ausentes ou erro do OpenCV: o atendimento não para (RD-01)
        logger.exception("Falha no reconhecimento facial")
        return None, INDISPONIVEL, 503


def resposta_de_foto(imagem: bytes) -> HttpResponse:
    """Foto de referência decifrada, sem cache no navegador."""
    tipo = "image/png" if imagem.startswith(b"\x89PNG") else "image/jpeg"
    resposta = HttpResponse(imagem, content_type=tipo)
    resposta["Cache-Control"] = "no-store, private"
    return resposta
