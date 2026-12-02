"""Envia os retratos dos mutirões em andamento para a nuvem, a cada 5 minutos (RNF-04).

Uso:
    python manage.py enviar_retratos            # roda sem parar, a cada NUVEM_INTERVALO segundos
    python manage.py enviar_retratos --uma-vez  # um envio só (para testar ou agendar no sistema)
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from painel.nuvem import enviar_retrato, mutiroes_para_enviar, nuvem_configurada


class Command(BaseCommand):
    help = "Envia à nuvem o retrato dos números de cada mutirão em andamento (só agregados)."

    def add_arguments(self, parser):
        parser.add_argument("--uma-vez", action="store_true", help="Envia uma vez e termina.")
        parser.add_argument(
            "--a-cada", type=int, default=settings.NUVEM_INTERVALO,
            help="Intervalo entre os envios, em segundos (padrão: NUVEM_INTERVALO, 300).",
        )

    def handle(self, *args, uma_vez=False, a_cada=300, **options):
        if not nuvem_configurada():
            self.stderr.write("Defina NUVEM_URL e NUVEM_CHAVE no .env para enviar os retratos.")
        while True:
            self.ciclo()
            if uma_vez:
                return
            time.sleep(max(a_cada, 30))

    def ciclo(self):
        agora = timezone.localtime()
        mutiroes = list(mutiroes_para_enviar())
        if not mutiroes:
            self.stdout.write(f"{agora:%H:%M:%S} nenhum mutirão em andamento")
        for mutirao in mutiroes:
            ok, mensagem = enviar_retrato(mutirao)
            estilo = self.style.SUCCESS if ok else self.style.WARNING
            self.stdout.write(estilo(f"{agora:%H:%M:%S} {mutirao}: {mensagem}"))
