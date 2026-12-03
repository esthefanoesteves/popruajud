"""Cria um mutirão fictício deste ano, em andamento, com movimento de exemplo.

    python manage.py criar_mutirao_teste
    python manage.py criar_mutirao_teste --pessoas 80 --senha uma-senha-longa
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from mutirao.exemplo import JaExiste, criar_mutirao_de_teste


class Command(BaseCommand):
    help = "Cria um mutirão fictício deste ano, em andamento, com pessoas, passagens e entregas para testar as telas."

    def add_arguments(self, parser):
        parser.add_argument("--pessoas", type=int, default=48, help="Quantas pessoas credenciar (padrão: 48).")
        parser.add_argument("--senha", help="Senha dos usuários de teste. Sem ela, uma senha aleatória é gerada.")
        parser.add_argument("--nome", help="Nome do mutirão. Padrão: Pop Rua Jud Sé <ano> (teste).")
        parser.add_argument("--semente", type=int, default=2026,
                            help="Semente do sorteio: a mesma semente gera os mesmos dados.")

    def handle(self, *args, **opcoes):
        if not 1 <= opcoes["pessoas"] <= 500:
            raise CommandError("Use de 1 a 500 pessoas.")
        try:
            resumo = criar_mutirao_de_teste(
                pessoas=opcoes["pessoas"], senha=opcoes["senha"], nome=opcoes["nome"], semente=opcoes["semente"]
            )
        except JaExiste as erro:
            raise CommandError(f"Já existe o mutirão {erro}. Para criar outro, use --nome.") from None

        m = resumo.mutirao
        escrever = self.stdout.write
        escrever(self.style.SUCCESS(f"Mutirão de teste criado: {m.nome}"))
        hoje = timezone.localdate()
        escrever(f"  {m.local} · {m.data_inicio:%d/%m} a {m.data_fim:%d/%m/%Y} (hoje é {hoje:%d/%m}), "
                 f"das {m.hora_abertura:%H:%M} às {m.hora_encerramento:%H:%M}")
        escrever(f"  {m.postos.count()} postos · {resumo.pessoas} pessoas ({resumo.com_foto} com foto de teste) · "
                 f"{resumo.passagens} passagens · {resumo.refeicoes} refeições · {resumo.pecas} peças de roupa · "
                 f"{resumo.atendimentos} atendimentos")
        lotado = f" · {resumo.sem_vaga} chegaram com o evento lotado" if resumo.sem_vaga else ""
        escrever(f"  Lotação de {m.lotacao} pessoas ao mesmo tempo · {resumo.entradas} entradas e "
                 f"{resumo.saidas} saídas pelo portão{lotado}")
        escrever("")
        escrever("Usuários da equipe, um por perfil:")
        for login, perfil, criado in resumo.usuarios:
            situacao = "" if criado or opcoes["senha"] else "  (já existia: senha mantida)"
            escrever(f"  {login:<20} {perfil}{situacao}")
        if resumo.senha:
            escrever(f"Senha: {resumo.senha}")
        escrever("")
        escrever("As pessoas e as fotos são fictícias: o reconhecimento com uma foto real nunca confirma "
                 "uma delas. Para testar o rosto, credencie você mesmo com foto.")
