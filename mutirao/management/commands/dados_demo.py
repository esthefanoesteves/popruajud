"""Cria um mutirão de demonstração pronto para testar e apresentar.

Mutirão de ontem até daqui a 4 dias, postos dos quatro setores, instituições e os serviços do CNJ
oferecidos, estoque de refeições e roupas e três operadores, um de cada perfil. Com --movimento, também
cria pessoas fictícias com um dia inteiro de atendimentos e entregas ontem, para o painel e o relatório
terem números; hoje fica livre para testar ao vivo.

Uso:
    python manage.py dados_demo --senha <senha dos operadores>
    python manage.py dados_demo --senha <senha> --movimento 60

Pode rodar de novo: o que já existe é aproveitado.
"""

import random
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from acesso.models import (
    Atendimento, IndicadorCNJ, Instituicao, Metodo, OfertaServico, RegistroAcesso, Resultado, Servico,
)
from acesso.regras import registrar_acesso, registrar_atendimento
from credenciamento.models import Pessoa, Prioridade
from credenciamento.regras import credenciar
from entregas.models import EntregaRefeicao, EntregaRoupa, TipoRefeicao
from entregas.regras import (
    CotaExcedida, SemEstoque, entregar_refeicao, entregar_roupa_do_estoque, registrar_doacao, registrar_recebimento,
)
from mutirao import perfis
from mutirao.models import Mutirao, Posto, Setor

NOME_MUTIRAO = "Pop Rua Jud Sampa (demonstração)"

POSTOS = [
    ("Credenciamento 1", Setor.CREDENCIAMENTO),
    ("Credenciamento 2", Setor.CREDENCIAMENTO),
    ("Entrada de Serviços", Setor.SERVICOS),
    ("Mesa Receita Federal", Setor.SERVICOS),
    ("Alimentos 1", Setor.ALIMENTOS),
    ("Roupas 1", Setor.ROUPAS),
]

# (instituição, sigla, indicadores do CNJ que ela atende no mutirão)
INSTITUICOES = [
    ("Associação dos Registradores Civis (ARPEN-SP)", "ARPEN", [IndicadorCNJ.CERTIDAO_NASCIMENTO]),
    ("Poupatempo", "", [IndicadorCNJ.RG]),
    ("Receita Federal", "RFB", [IndicadorCNJ.CPF]),
    ("Tribunal Regional Eleitoral de São Paulo", "TRE-SP", [IndicadorCNJ.TITULO_ELEITOR]),
    ("Ministério do Trabalho e Emprego", "MTE", [IndicadorCNJ.CARTEIRA_TRABALHO, IndicadorCNJ.SEGURO_DESEMPREGO]),
    ("Junta de Serviço Militar", "JSM", [IndicadorCNJ.SERVICO_MILITAR]),
    ("Secretaria Municipal de Assistência Social", "SMADS", [IndicadorCNJ.CADUNICO]),
    ("Instituto Nacional do Seguro Social", "INSS", [IndicadorCNJ.BPC_LOAS, IndicadorCNJ.PERICIA]),
    ("Caixa Econômica Federal", "CAIXA", [IndicadorCNJ.PIS, IndicadorCNJ.FGTS]),
    ("Central de Conciliação do TRF3", "CECON", [IndicadorCNJ.CONCILIACAO]),
    ("Defensoria Pública da União", "DPU", [IndicadorCNJ.ORIENTACAO_JURIDICA]),
    ("Juizado Especial Federal", "JEF", [IndicadorCNJ.NOVO_PROCESSO]),
]
SERVICOS_EXTRAS = [("Corte de cabelo", "Cortar o cabelo com voluntários.", "Voluntários do mutirão", "VOL")]

OPERADORES = [
    ("credenciador", "Carla", "Credenciadora", perfis.CREDENCIADOR, False),
    ("operador", "Otávio", "Operador", perfis.OPERADOR_POSTO, False),
    ("coordenacao", "Cecília", "Coordenação", perfis.COORDENACAO, True),
]

DOACOES = [
    ("Camiseta", "P", 30), ("Camiseta", "M", 40), ("Camiseta", "G", 30), ("Calça", "38", 15),
    ("Calça", "40", 15), ("Calça", "42", 15), ("Agasalho", "M", 20), ("Agasalho", "G", 20),
    ("Meia", "ÚNICO", 60), ("Cobertor", "ÚNICO", 25),
]

PRIMEIROS = ["Ana", "Antônio", "Benedita", "Carlos", "Cláudia", "Daniel", "Edson", "Fátima", "Francisco",
             "Gilberto", "Helena", "Ivone", "João", "Joana", "José", "Luzia", "Marcos", "Maria", "Paulo",
             "Raimundo", "Rita", "Roberto", "Sebastião", "Sônia", "Teresa", "Valdir"]
SOBRENOMES = ["Almeida", "Barbosa", "Cardoso", "Costa", "Ferreira", "Gomes", "Lima", "Moreira", "Nunes",
              "Oliveira", "Pereira", "Ribeiro", "Rodrigues", "Santos", "Silva", "Souza"]


class Command(BaseCommand):
    help = "Cria um mutirão de demonstração com postos, serviços, estoque e operadores."

    def add_arguments(self, parser):
        parser.add_argument("--senha", required=True,
                            help="Senha dos operadores de demonstração criados agora. Quem já existe mantém a senha.")
        parser.add_argument("--redefinir-senhas", action="store_true",
                            help="Troca também a senha dos operadores de demonstração que já existem.")
        parser.add_argument("--movimento", type=int, default=0,
                            help="Quantas pessoas fictícias credenciar, com um dia de atendimentos e entregas.")
        parser.add_argument("--semente", type=int, default=2026, help="Semente do sorteio do movimento.")

    @transaction.atomic
    def handle(self, *args, senha, movimento, semente, redefinir_senhas=False, **options):
        if len(senha) < 8:
            raise CommandError("Use uma senha com pelo menos 8 caracteres.")
        hoje = timezone.localdate()
        mutirao, criado = Mutirao.objects.get_or_create(
            nome=NOME_MUTIRAO,
            defaults=dict(
                local="Praça da Sé, São Paulo", data_inicio=hoje - timedelta(days=1), data_fim=hoje + timedelta(days=4),
                hora_abertura=time(8), hora_encerramento=time(17), cota_roupas_pessoa=3,
            ),
        )
        if not criado and not (mutirao.data_inicio <= hoje <= mutirao.data_fim) and not mutirao.encerrado_em:
            # Mantém a demonstração utilizável em outro dia.
            mutirao.data_inicio, mutirao.data_fim = hoje - timedelta(days=1), hoje + timedelta(days=4)
            mutirao.save(update_fields=["data_inicio", "data_fim"])
        self.stdout.write(f"Mutirão: {mutirao} ({mutirao.data_inicio:%d/%m} a {mutirao.data_fim:%d/%m})")

        for nome, setor in POSTOS:
            Posto.objects.get_or_create(mutirao=mutirao, nome=nome, defaults={"setor": setor})

        usuarios, mantidos = {}, []
        for login, nome, sobrenome, perfil, equipe in OPERADORES:
            usuario, novo = get_user_model().objects.get_or_create(
                username=login, defaults={"first_name": nome, "last_name": sobrenome, "is_staff": equipe}
            )
            if novo or redefinir_senhas:
                usuario.set_password(senha)
            else:
                mantidos.append(login)
            usuario.is_active = True
            usuario.is_staff = usuario.is_staff or equipe
            usuario.save()
            usuario.groups.add(Group.objects.get(name=perfil))
            usuarios[perfil] = usuario
        coordenacao = usuarios[perfis.COORDENACAO]

        ofertas = []
        for nome, sigla, indicadores in INSTITUICOES:
            instituicao, _ = Instituicao.objects.get_or_create(nome=nome, defaults={"sigla": sigla})
            for indicador in indicadores:
                servico = Servico.objects.filter(indicador_cnj=indicador).order_by("pk").first()
                oferta, _ = OfertaServico.objects.get_or_create(mutirao=mutirao, servico=servico, instituicao=instituicao)
                ofertas.append(oferta)
        for nome, descricao, instituicao_nome, sigla in SERVICOS_EXTRAS:
            servico, _ = Servico.objects.get_or_create(nome=nome, defaults={"descricao": descricao})
            instituicao, _ = Instituicao.objects.get_or_create(nome=instituicao_nome, defaults={"sigla": sigla})
            oferta, _ = OfertaServico.objects.get_or_create(mutirao=mutirao, servico=servico, instituicao=instituicao)
            ofertas.append(oferta)

        for dia in sorted({max(mutirao.data_inicio, hoje - timedelta(days=1)), hoje}):
            if not mutirao.recebimentos.filter(data=dia).exists():
                for tipo, quantidade in ((TipoRefeicao.CAFE, 300), (TipoRefeicao.ALMOCO, 500)):
                    registrar_recebimento(mutirao=mutirao, fornecedor="Bom Prato", tipo=tipo, quantidade=quantidade,
                                          data=dia, operador=coordenacao)
        if not mutirao.doacoes.exists():
            for peca, tamanho, quantidade in DOACOES:
                registrar_doacao(mutirao=mutirao, doador="Campanha do Agasalho", tipo_peca=peca, tamanho=tamanho,
                                 quantidade=quantidade, operador=coordenacao)

        if movimento:
            self._movimento(mutirao, movimento, random.Random(semente), usuarios, ofertas)

        self.stdout.write(self.style.SUCCESS("Pronto. Operadores de demonstração:"))
        for login, _, _, perfil, equipe in OPERADORES:
            onde = "telas do celular e /admin/" if equipe else "telas do celular"
            senha_usada = "senha mantida (já existia)" if login in mantidos else "senha informada"
            self.stdout.write(f"  {login:<13} {perfil:<18} {onde:<28} {senha_usada}")

    def _movimento(self, mutirao, quantidade, sorte, usuarios, ofertas):
        """Pessoas fictícias, sem foto (usam o QR), com acessos, atendimentos e entregas ao longo de ontem.

        Tudo passa pelas mesmas regras das telas (e vai para a auditoria); só o horário é espalhado
        pelo dia, sem passar de agora, para o gráfico de entregas por hora ter forma.
        """
        credenciamento = mutirao.postos.filter(setor=Setor.CREDENCIAMENTO).order_by("nome").first()
        postos = {p.setor: p for p in mutirao.postos.order_by("nome")}
        credenciador = usuarios[perfis.CREDENCIADOR]
        operador = usuarios[perfis.OPERADOR_POSTO]
        hoje = max(mutirao.data_inicio, timezone.localdate() - timedelta(days=1))
        agora = timezone.now()
        prioridades = [""] * 8 + [valor for valor, _ in Prioridade.choices]
        validas = [o for o in ofertas if o.ativo]
        inicio = mutirao.hora_abertura.hour
        fim = max(mutirao.hora_encerramento.hour - 2, inicio)

        def horario(hora, minuto):
            momento = timezone.make_aware(datetime.combine(hoje, time(min(hora, 23), minuto)))
            return min(momento, agora - timedelta(minutes=1))

        ja_criadas = mutirao.pessoas.count()
        for numero in range(quantidade):
            nome = f"{sorte.choice(PRIMEIROS)} {sorte.choice(SOBRENOMES)} {sorte.choice(SOBRENOMES)}"
            pessoa = credenciar(
                posto=credenciamento, operador=credenciador, codigo_envio=f"demo-{ja_criadas + numero}",
                consentiu=False, nome=nome, prioridade=sorte.choice(prioridades),
                servicos={o.servico for o in sorte.sample(validas, k=2)},
            )
            chegada = horario(sorte.randint(inicio, fim), sorte.randint(0, 59))
            Pessoa.objects.filter(pk=pessoa.pk).update(credenciado_em=chegada)

            acesso = registrar_acesso(pessoa=pessoa, posto=postos[Setor.SERVICOS], operador=operador,
                                      metodo=Metodo.QR, resultado=Resultado.CONFIRMADO)
            RegistroAcesso.objects.filter(pk=acesso.pk).update(registrado_em=min(chegada + timedelta(minutes=10), agora))
            for oferta in sorte.sample(validas, k=sorte.randint(1, 2)):
                feito = registrar_atendimento(pessoa=pessoa, oferta=oferta, posto=postos[Setor.SERVICOS], operador=operador)
                Atendimento.objects.filter(pk=feito.atendimento.pk).update(
                    registrado_em=min(chegada + timedelta(minutes=sorte.randint(15, 90)), agora))

            def passagem(setor, quando):
                # Toda entrega começa pela identificação no posto (RF-08), como nas telas.
                registro = registrar_acesso(pessoa=pessoa, posto=postos[setor], operador=operador,
                                            metodo=Metodo.QR, resultado=Resultado.CONFIRMADO)
                RegistroAcesso.objects.filter(pk=registro.pk).update(registrado_em=quando)

            for tipo, chance, hora in ((TipoRefeicao.CAFE, 0.6, inicio), (TipoRefeicao.ALMOCO, 0.9, 12)):
                if sorte.random() < chance:
                    quando = horario(hora + sorte.randint(0, 2), sorte.randint(0, 59))
                    passagem(Setor.ALIMENTOS, quando)
                    entrega = entregar_refeicao(pessoa, tipo, postos[Setor.ALIMENTOS], operador, hoje)
                    EntregaRefeicao.objects.filter(pk=entrega.pk).update(registrado_em=quando)
            if sorte.random() < 0.5:
                peca, tamanho, _ = sorte.choice(DOACOES)
                quando = min(chegada + timedelta(minutes=sorte.randint(30, 150)), agora)
                try:
                    entrega = entregar_roupa_do_estoque(pessoa, peca, tamanho, postos[Setor.ROUPAS], operador,
                                                        sorte.randint(1, 2))
                except (CotaExcedida, SemEstoque):
                    continue
                passagem(Setor.ROUPAS, quando)
                EntregaRoupa.objects.filter(pk=entrega.pk).update(registrado_em=quando)
        self.stdout.write(f"Movimento: {quantidade} pessoas fictícias com acessos, atendimentos e entregas.")
