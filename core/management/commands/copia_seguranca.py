"""Cópia de segurança cifrada do banco (RNF-03), para guardar num segundo disco.

O conteúdo do banco é exportado, compactado e cifrado em AES-256-GCM com a CHAVE_DADOS_FACIAIS.
Sem a chave, a cópia não abre: guarde a chave fora do servidor do evento.

Uso:
    python manage.py copia_seguranca                 # uma cópia agora
    python manage.py copia_seguranca --a-cada 3600   # uma cópia por hora, sem parar
    python manage.py restaurar_copia <arquivo>       # volta uma cópia num banco vazio e migrado
"""

import gzip
import io
import time
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.cripto import cifrar

EXCLUIR = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]
PADRAO_NOME = "popruajud-*.json.gz.aes"


def banco_sem_mutirao() -> bool:
    """Banco recém-criado, sem nenhum mutirão: não há o que copiar.

    Quando o banco se perde, sobe-se um banco novo para restaurar a cópia. Se o serviço de cópias
    copiasse esse banco vazio, a cópia vazia viraria a mais recente da pasta e seria a restaurada.
    """
    return not apps.get_model("mutirao", "Mutirao").objects.exists()


def fazer_copia(pasta: Path, manter: int) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    saida = io.StringIO()
    call_command("dumpdata", "--natural-foreign", "--natural-primary", exclude=EXCLUIR, stdout=saida)
    conteudo = cifrar(gzip.compress(saida.getvalue().encode("utf-8")))
    destino = pasta / f"popruajud-{timezone.localtime():%Y%m%d-%H%M%S}.json.gz.aes"
    temporario = destino.with_suffix(".tmp")
    temporario.write_bytes(conteudo)
    temporario.replace(destino)  # a cópia só aparece inteira
    for antiga in sorted(pasta.glob(PADRAO_NOME))[:-manter or None]:
        antiga.unlink()
    return destino


class Command(BaseCommand):
    help = "Faz uma cópia de segurança cifrada do banco (RNF-03)."

    def add_arguments(self, parser):
        parser.add_argument("--pasta", default=str(settings.COPIA_SEGURANCA_PASTA),
                            help="Pasta de destino, de preferência num segundo disco.")
        parser.add_argument("--manter", type=int, default=settings.COPIA_SEGURANCA_MANTER,
                            help="Quantas cópias manter (as mais antigas saem).")
        parser.add_argument("--a-cada", type=int, default=0,
                            help="Repete a cada N segundos (3600 = de hora em hora). 0 faz uma cópia só.")

    def handle(self, *args, pasta, manter, a_cada, **options):
        while True:
            if banco_sem_mutirao():
                self.stdout.write(f"{timezone.localtime():%d/%m %H:%M} nenhum mutirão cadastrado: nada para copiar")
            else:
                destino = fazer_copia(Path(pasta), max(manter, 1))
                tamanho = destino.stat().st_size // 1024
                self.stdout.write(self.style.SUCCESS(f"{timezone.localtime():%d/%m %H:%M} cópia: {destino} ({tamanho} KB)"))
            if not a_cada:
                return
            time.sleep(max(a_cada, 60))
