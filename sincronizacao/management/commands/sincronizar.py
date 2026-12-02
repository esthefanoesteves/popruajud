"""Envia para a nuvem o que o servidor do mutirão registrou (RNF-04).

    python manage.py sincronizar             # uma vez
    python manage.py sincronizar --a-cada 300  # tenta de 5 em 5 minutos até ser interrompido
    python manage.py sincronizar --tudo      # reenvia tudo (ex.: a nuvem foi reinstalada)
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from sincronizacao.envio import TAMANHO_DO_LOTE, ErroEnvio, SemConexao, enviar


class Command(BaseCommand):
    help = "Envia para a nuvem os registros novos ou alterados deste servidor de mutirão."

    def add_arguments(self, parser):
        parser.add_argument("--destino", default=settings.SINCRONIZACAO_DESTINO,
                            help="Endereço de recebimento na nuvem (padrão: SINCRONIZACAO_DESTINO).")
        parser.add_argument("--tudo", action="store_true", help="Reenvia tudo, não só o que mudou.")
        parser.add_argument("--lote", type=int, default=TAMANHO_DO_LOTE, help="Registros por lote.")
        parser.add_argument("--a-cada", type=int, metavar="SEGUNDOS",
                            help="Repete o envio a cada tantos segundos, até ser interrompido (Ctrl+C).")

    def handle(self, *args, **opcoes):
        destino, token = opcoes["destino"], settings.SINCRONIZACAO_TOKEN
        if not destino or not token:
            raise CommandError("Defina SINCRONIZACAO_DESTINO e SINCRONIZACAO_TOKEN no .env.")
        if not destino.startswith(("https://", "http://")):
            raise CommandError("O destino precisa começar com https://.")
        if destino.startswith("http://"):
            self.stderr.write(self.style.WARNING(
                "Atenção: sem https, o token e os dados das pessoas viajam sem criptografia."
            ))
        if opcoes["lote"] < 1:
            raise CommandError("O lote precisa ter pelo menos 1 registro.")
        intervalo = opcoes["a_cada"]
        if intervalo is None:
            erro = self._uma_vez(destino, token, opcoes)
            if erro:
                raise CommandError(f"O envio não terminou. {erro}")
            return
        if intervalo < 30:
            raise CommandError("Use um intervalo de pelo menos 30 segundos.")
        try:
            while True:
                self._uma_vez(destino, token, opcoes)
                opcoes["tudo"] = False
                time.sleep(intervalo)
        except KeyboardInterrupt:
            self.stdout.write("Sincronização interrompida.")

    def _uma_vez(self, destino, token, opcoes) -> str:
        """Faz um envio. Devolve a mensagem de erro, ou "" se deu certo."""
        try:
            envio = enviar(destino, token, tamanho=opcoes["lote"], tudo=opcoes["tudo"])
        except SemConexao as erro:
            mensagem = f"{erro}. Os dados continuam guardados aqui; rode de novo quando a conexão voltar."
            self.stderr.write(self.style.WARNING(mensagem))
            return mensagem
        except ErroEnvio as erro:
            self.stderr.write(self.style.ERROR(str(erro)))
            return str(erro)
        if envio.registros:
            self.stdout.write(self.style.SUCCESS(f"{envio.registros} registros enviados para a nuvem."))
        else:
            self.stdout.write("Nada novo para enviar: a nuvem já está em dia.")
        return ""
