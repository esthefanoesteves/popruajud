"""Encerramento do mutirão."""

from django.db import transaction
from django.utils import timezone

from auditoria.models import registrar

from .models import Mutirao


def encerrar(mutirao: Mutirao, usuario) -> bool:
    """Encerra o mutirão: o credenciamento e os postos dele param.

    Pessoas, fotos, modelos faciais, passagens, entregas e auditoria continuam
    guardados. Devolve False se o mutirão já estava encerrado.
    """
    with transaction.atomic():
        travado = Mutirao.objects.select_for_update().get(pk=mutirao.pk)
        if travado.encerrado_em is not None:
            return False
        travado.encerrado_em = timezone.now()
        travado.save(update_fields=["encerrado_em"])
        registrar(usuario, "encerramento", travado)
    mutirao.encerrado_em = travado.encerrado_em
    return True
