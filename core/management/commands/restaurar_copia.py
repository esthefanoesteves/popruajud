"""Volta uma cópia feita pelo copia_seguranca (RNF-03).

Use num banco vazio e já migrado (python manage.py migrate), com a mesma CHAVE_DADOS_FACIAIS
de quando a cópia foi feita.

Uso:
    python manage.py restaurar_copia copias/popruajud-20261204-1300.json.gz.aes
"""

import gzip
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core.cripto import decifrar


class Command(BaseCommand):
    help = "Restaura uma cópia de segurança cifrada num banco vazio e migrado."

    def add_arguments(self, parser):
        parser.add_argument("arquivo", help="Arquivo .json.gz.aes gerado pelo copia_seguranca.")

    def handle(self, *args, arquivo, **options):
        caminho = Path(arquivo)
        if not caminho.exists():
            raise CommandError(f"Arquivo não encontrado: {caminho}")
        try:
            conteudo = gzip.decompress(decifrar(caminho.read_bytes()))
        except InvalidTag as erro:
            raise CommandError("Não deu para abrir a cópia: a CHAVE_DADOS_FACIAIS é outra ou o arquivo foi alterado.") from erro
        with tempfile.TemporaryDirectory() as pasta:
            json = Path(pasta) / "copia.json"
            json.write_bytes(conteudo)
            call_command("loaddata", str(json), stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(f"Cópia restaurada: {caminho.name}"))
