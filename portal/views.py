from django.shortcuts import render
from django.utils import timezone

from mutirao.models import Mutirao

from .acessos import areas_liberadas


def inicio(request):
    """Portal: as áreas de acesso de cada perfil e o mutirão em andamento ou o próximo."""
    mutirao = Mutirao.objects.atual()
    return render(
        request,
        "portal/inicio.html",
        {
            "areas": areas_liberadas(request.user),
            "mutirao": mutirao,
            "em_andamento": mutirao is not None and mutirao.data_inicio <= timezone.localdate(),
        },
    )
