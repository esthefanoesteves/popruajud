"""Encerramento do mutirão (RF-18 / RD-08)."""

from django.db import transaction
from django.utils import timezone

from auditoria.models import registrar
from credenciamento.models import DadosFaciais

from .models import Mutirao


def encerrar(mutirao: Mutirao, usuario) -> int:
    """Encerra o mutirão e apaga as fotos e os modelos faciais das pessoas dele.

    Devolve quantos registros de dados faciais foram eliminados. Encerrar duas
    vezes não faz nada na segunda.
    """
    with transaction.atomic():
        travado = Mutirao.objects.select_for_update().get(pk=mutirao.pk)
        if travado.encerrado_em is not None:
            return 0
        eliminados, _ = DadosFaciais.objects.filter(pessoa__mutirao=travado).delete()
        travado.encerrado_em = timezone.now()
        travado.save(update_fields=["encerrado_em"])
        registrar(usuario, "encerramento", travado, dados_faciais_eliminados=eliminados)
    mutirao.encerrado_em = travado.encerrado_em
    return eliminados
