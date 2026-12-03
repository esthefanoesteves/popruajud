"""Mutirão de teste: um evento fictício deste ano, em andamento, com movimento.

Serve para ver as telas com dados (painel, relatório, postos, credenciais) sem
esperar um mutirão de verdade. Tudo é inventado: nomes, documentos, doadores e
"fotos" (desenhos com as iniciais e o aviso FOTO DE TESTE). Os modelos faciais
são vetores aleatórios, então uma foto real nunca confirma uma pessoa de teste:
para testar o reconhecimento, credencie alguém de verdade, com foto.

O movimento segue as regras do sistema: todo mundo com foto, uma refeição
de cada tipo por dia, cota de roupas, entrega só depois da passagem liberada e
cada ação na trilha de auditoria. Nada fica com horário depois de agora.
"""

from __future__ import annotations

import heapq
import random
import secrets
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import numpy as np
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone

from acesso.models import (
    Atendimento,
    Decisao,
    Instituicao,
    Metodo,
    Movimento,
    RegistroAcesso,
    Resultado,
    Sentido,
    TipoServico,
)
from auditoria.models import RegistroAuditoria, registrar
from credenciamento.models import DadosFaciais, Pessoa, Prioridade
from entregas.models import DoacaoRoupa, EntregaRefeicao, EntregaRoupa, RecebimentoRefeicao, TipoRefeicao

from . import perfis
from .models import Mutirao, Posto, Setor

NOME_PADRAO = "Pop Rua Jud Sé {ano} (teste)"
LOCAL = "Praça da Sé, São Paulo/SP"
ABERTURA, ENCERRAMENTO = time(8), time(17)
COTA_ROUPAS = 3

EQUIPE = (
    ("coordenacao.teste", "Coordenação", perfis.COORDENACAO),
    ("credenciador.teste", "Credenciador", perfis.CREDENCIADOR),
    ("operador.teste", "Operador", perfis.OPERADOR_POSTO),
    ("operadora.teste", "Operadora", perfis.OPERADOR_POSTO),
)

POSTOS = (
    ("Portão", Setor.ENTRADA, "operador.teste"),
    ("Serviços A", Setor.SERVICOS, "operadora.teste"),
    ("Serviços B", Setor.SERVICOS, "operador.teste"),
    ("Alimentação", Setor.ALIMENTOS, "operador.teste"),
    ("Roupas", Setor.ROUPAS, "operadora.teste"),
)

# Instituição que faz cada tipo de serviço.
SERVICOS = (
    ("Defensoria Pública da União", "Orientação jurídica"),
    ("Justiça Federal da 3ª Região", "Atendimento processual"),
    ("Ministério Público Federal", "Encaminhamento de demandas"),
    ("INSS", "Benefícios previdenciários"),
    ("Receita Federal", "Regularização do CPF"),
    ("Caixa Econômica Federal", "Conta e benefícios sociais"),
    ("Justiça Eleitoral", "Título de eleitor"),
    ("Assistência Social do Município", "Cadastro Único"),
    ("Instituto de Identificação", "Emissão de RG"),
    ("Consultório na Rua", "Atendimento de saúde"),
)

DOACOES = (
    ("Campanha do Agasalho (teste)", "Agasalho", "M", 8),
    ("Campanha do Agasalho (teste)", "Agasalho", "G", 10),
    ("Campanha do Agasalho (teste)", "Cobertor", "Casal", 12),
    ("Coletivo Solidário (teste)", "Camiseta", "P", 10),
    ("Coletivo Solidário (teste)", "Camiseta", "M", 20),
    ("Coletivo Solidário (teste)", "Camiseta", "G", 20),
    ("Coletivo Solidário (teste)", "Camiseta", "GG", 8),
    ("Coletivo Solidário (teste)", "Meia", "Único", 30),
    ("Igreja do Bairro (teste)", "Calça", "38", 6),
    ("Igreja do Bairro (teste)", "Calça", "40", 10),
    ("Igreja do Bairro (teste)", "Calça", "42", 10),
    ("Igreja do Bairro (teste)", "Calça", "44", 6),
    ("Igreja do Bairro (teste)", "Chinelo", "38", 6),
    ("Igreja do Bairro (teste)", "Chinelo", "40", 8),
    ("Igreja do Bairro (teste)", "Chinelo", "42", 8),
)

NOMES_F = ("Maria", "Ana", "Francisca", "Antônia", "Adriana", "Juliana", "Márcia", "Fernanda", "Patrícia",
           "Aline", "Sandra", "Camila", "Luciana", "Simone", "Vera", "Rosa", "Cláudia", "Tereza")
NOMES_M = ("José", "João", "Antônio", "Francisco", "Carlos", "Paulo", "Pedro", "Lucas", "Luiz", "Marcos",
           "Rafael", "Daniel", "Sebastião", "Raimundo", "Severino", "Edson", "Márcio", "Roberto")
SOBRENOMES = ("Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Alves", "Pereira", "Lima",
              "Gomes", "Costa", "Ribeiro", "Martins", "Carvalho", "Almeida", "Lopes", "Soares", "Fernandes",
              "Vieira", "Barbosa", "Rocha", "Dias", "Nascimento", "Andrade", "Moreira", "Nunes", "Marques",
              "Machado", "Mendes", "Freitas")
# Nome de registro e nome social (RD-05); o último indica se o nome social é feminino.
NOMES_SOCIAIS = (("Carlos Eduardo", "Carla", True), ("Rodrigo", "Rebeca", True), ("Mariana", "Mário", False))
APELIDOS = ("Baiano", "Mineiro", "Professor", "Magrão", "Pezão", "Grandão", "Vô", "Tia", "Cabeça", "Doutor")
# Onde nasceu; "EX" é outro país (a cidade leva o país junto).
NATURALIDADES = (
    ("São Paulo", "SP"), ("São Paulo", "SP"), ("Guarulhos", "SP"), ("Salvador", "BA"), ("Feira de Santana", "BA"),
    ("Recife", "PE"), ("Caruaru", "PE"), ("Fortaleza", "CE"), ("Belo Horizonte", "MG"), ("Teresina", "PI"),
    ("São Luís", "MA"), ("Maceió", "AL"), ("Campina Grande", "PB"), ("Curitiba", "PR"),
    ("Caracas, Venezuela", "EX"), ("Porto Príncipe, Haiti", "EX"), ("Santa Cruz de la Sierra, Bolívia", "EX"),
)

# Cores de fundo das fotos de teste (BGR, tons escuros).
CORES = ((92, 64, 51), (120, 85, 60), (110, 90, 70), (60, 110, 90), (110, 70, 100), (130, 80, 80))


class JaExiste(Exception):
    """Já há um mutirão com este nome."""


@dataclass
class Resumo:
    mutirao: Mutirao
    usuarios: list[tuple[str, str, bool]] = field(default_factory=list)  # (login, perfil, criado agora)
    senha: str | None = None
    pessoas: int = 0
    com_foto: int = 0
    entradas: int = 0
    saidas: int = 0
    sem_vaga: int = 0  # chegaram com o evento lotado e não entraram
    passagens: int = 0
    refeicoes: int = 0
    pecas: int = 0
    atendimentos: int = 0


@dataclass
class _Dia:
    """O dia de uma pessoa no mutirão: chegada, o que faz em cada posto e saída."""

    pessoa: Pessoa
    dia: date
    entrada: datetime
    saida: datetime | None = None
    cafe: datetime | None = None
    servicos: tuple[str, datetime] | None = None  # (posto, hora)
    almoco: datetime | None = None
    roupas: datetime | None = None


def criar_mutirao_de_teste(
    *, pessoas: int = 48, semente: int = 2026, senha: str | None = None, nome: str | None = None, agora=None
) -> Resumo:
    """Cria o mutirão de teste e devolve o resumo. `agora` só muda nos testes automáticos."""
    agora = timezone.localtime(agora or timezone.now())
    nome = nome or NOME_PADRAO.format(ano=agora.year)
    if Mutirao.objects.filter(nome=nome).exists():
        raise JaExiste(nome)
    with transaction.atomic():
        return _Gerador(random.Random(semente), agora).criar(nome, pessoas, senha)


def _inserir(obj):
    """Grava com o horário de registro já preenchido.

    O auto_now_add trocaria pelo horário de agora; aqui cada registro leva o
    horário simulado. Só inclui registros novos (a auditoria segue imutável).
    """
    obj.save_base(raw=True)
    return obj


def _iniciais(nome: str) -> str:
    partes = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().split()
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


def _foto_de_teste(iniciais: str, cor: tuple[int, int, int]) -> bytes:
    """Um desenho no lugar da foto: silhueta, iniciais e o aviso FOTO DE TESTE."""
    import cv2

    largura, altura = 480, 600
    imagem = np.zeros((altura, largura, 3), np.uint8)
    imagem[:] = cor
    claro = (226, 229, 233)
    cv2.circle(imagem, (largura // 2, 250), 100, claro, -1, cv2.LINE_AA)
    cv2.ellipse(imagem, (largura // 2, altura), (200, 170), 0, 180, 360, claro, -1, cv2.LINE_AA)
    fonte = cv2.FONT_HERSHEY_DUPLEX
    (w, h), _ = cv2.getTextSize(iniciais, fonte, 2.4, 4)
    cv2.putText(imagem, iniciais, ((largura - w) // 2, 250 + h // 2), fonte, 2.4, cor, 4, cv2.LINE_AA)
    (w, _), _ = cv2.getTextSize("FOTO DE TESTE", fonte, 1.0, 2)
    cv2.putText(imagem, "FOTO DE TESTE", ((largura - w) // 2, 70), fonte, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
    ok, jpeg = cv2.imencode(".jpg", imagem, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return jpeg.tobytes()


class _Gerador:
    def __init__(self, rng: random.Random, agora: datetime):
        self.rng = rng
        self.vetores = np.random.default_rng(rng.randrange(2**32))
        self.agora = agora
        self.hoje = agora.date()
        self.refeicoes_feitas: set[tuple[int, str, date]] = set()
        self.entregues: Counter = Counter()  # (dia, tipo) -> refeições entregues
        self.receberam_roupas: set[int] = set()
        self.estoque: dict[tuple[str, str], int] = {}

    # ===== Tempo =====

    def momento(self, dia: date, hora: time, minutos: int = 0) -> datetime:
        return timezone.make_aware(datetime.combine(dia, hora)) + timedelta(minutes=minutos)

    def ja_aconteceu(self, momento: datetime) -> bool:
        """No passado e dentro do horário do mutirão."""
        return momento <= self.agora - timedelta(minutes=1) and momento.time() <= ENCERRAMENTO

    # ===== Montagem =====

    def criar(self, nome: str, quantidade: int, senha: str | None) -> Resumo:
        inicio = max(self.hoje - timedelta(days=1), date(self.hoje.year, 1, 1))
        fim = min(self.hoje + timedelta(days=1), date(self.hoje.year, 12, 31))
        self.mutirao = Mutirao.objects.create(
            nome=nome, local=LOCAL, data_inicio=inicio, data_fim=fim, hora_abertura=ABERTURA,
            hora_encerramento=ENCERRAMENTO, cota_cafe_dia=1, cota_almoco_dia=1, cota_roupas_pessoa=COTA_ROUPAS,
            lotacao=max(10, quantidade * 3 // 4),
        )
        self.resumo = Resumo(self.mutirao)
        self.dias = [inicio + timedelta(days=i) for i in range((self.hoje - inicio).days + 1)]
        self.equipe(senha)
        self.postos = {}
        for nome_posto, setor, login in POSTOS:
            posto = Posto.objects.create(mutirao=self.mutirao, nome=nome_posto, setor=setor)
            self.postos[nome_posto] = (posto, self.usuarios[login])
        self.servicos = []
        for nome_instituicao, nome_tipo in SERVICOS:
            instituicao, _ = Instituicao.objects.get_or_create(nome=nome_instituicao)
            tipo, _ = TipoServico.objects.get_or_create(nome=nome_tipo)
            self.servicos.append((instituicao, tipo))
        self.doacoes()
        self.credenciar(quantidade)
        planos = [
            self.planejar(pessoa, dia, chegada) for pessoa, dias in self.presencas.items() for dia, chegada in dias
        ]
        for plano in self.admitidos(planos):
            self.dia_da_pessoa(plano)
        self.casos_para_conferir()
        self.recebimentos()
        registrar(None, "dados_de_teste", self.mutirao, pessoas=self.resumo.pessoas)
        return self.resumo

    def equipe(self, senha: str | None) -> None:
        Usuario = get_user_model()
        nova = senha or secrets.token_urlsafe(9)
        self.usuarios = {}
        for login, primeiro_nome, perfil in EQUIPE:
            usuario, criado = Usuario.objects.get_or_create(
                username=login, defaults={"first_name": primeiro_nome, "last_name": "Teste", "is_staff": True}
            )
            if criado or senha:
                usuario.set_password(nova)
                usuario.save()
            usuario.groups.add(Group.objects.get(name=perfil))
            self.usuarios[login] = usuario
            self.resumo.usuarios.append((login, perfil, criado))
        if senha or any(criado for _, _, criado in self.resumo.usuarios):
            self.resumo.senha = nova

    def auditar(self, usuario, acao: str, objeto, momento: datetime, posto=None, **detalhes) -> None:
        _inserir(RegistroAuditoria(
            usuario=usuario, acao=acao, objeto=str(objeto)[:200], posto=posto,
            detalhes={**detalhes, "teste": True}, registrado_em=momento,
        ))

    def doacoes(self) -> None:
        coordenacao = self.usuarios["coordenacao.teste"]
        quando = min(self.momento(self.dias[0], time(7, 40)), self.agora - timedelta(minutes=2))
        for doador, tipo, tamanho, quantidade in DOACOES:
            _inserir(DoacaoRoupa(
                mutirao=self.mutirao, doador=doador, tipo_peca=tipo, tamanho=tamanho, quantidade=quantidade,
                registrado_por=coordenacao, registrado_em=quando,
            ))
            self.estoque[(tipo, tamanho)] = self.estoque.get((tipo, tamanho), 0) + quantidade

    # ===== Credenciamento =====

    def chegadas(self, quantidade: int) -> list[tuple[date, datetime]]:
        """Dia e hora do credenciamento de cada pessoa, em ordem (a credencial segue a ordem)."""
        janelas = []
        for dia in self.dias:
            ultimo = self.momento(dia, time(15))
            if dia == self.hoje:
                ultimo = min(ultimo, self.agora - timedelta(minutes=10))
            minutos = int((ultimo - self.momento(dia, ABERTURA)).total_seconds() // 60)
            if minutos > 0:
                janelas.append((dia, minutos))
        if not janelas:  # antes da abertura no primeiro dia: todos agora há pouco
            return [(self.hoje, self.agora - timedelta(minutes=2))] * quantidade
        pesos = [0.6 if dia < self.hoje else 0.4 for dia, _ in janelas]
        sorteio = []
        for _ in range(quantidade):
            dia, minutos = self.rng.choices(janelas, weights=pesos)[0]
            sorteio.append((dia, self.momento(dia, ABERTURA, self.rng.randrange(minutos))))
        return sorted(sorteio, key=lambda item: item[1])

    def credenciar(self, quantidade: int) -> None:
        credenciador = self.usuarios["credenciador.teste"]
        com_nome_social = set(self.rng.sample(range(quantidade), min(len(NOMES_SOCIAIS), quantidade)))
        self.presencas: dict[Pessoa, list[tuple[date, datetime]]] = {}
        for indice, (dia, chegada) in enumerate(self.chegadas(quantidade)):
            pessoa = self.pessoa(indice, chegada, credenciador, indice in com_nome_social)
            self.presencas[pessoa] = [(dia, chegada)]
            amanha = dia + timedelta(days=1)
            if amanha <= self.hoje and self.rng.random() < 0.55:
                volta = self.momento(amanha, ABERTURA, self.rng.randrange(240))
                if self.ja_aconteceu(volta):
                    self.presencas[pessoa].append((amanha, volta))

    def pessoa(self, indice: int, chegada: datetime, credenciador, usa_nome_social: bool) -> Pessoa:
        rng = self.rng
        feminino = rng.random() < 0.45
        primeiro = rng.choice(NOMES_F if feminino else NOMES_M)
        meio, ultimo = rng.sample(SOBRENOMES, 2)
        nome, nome_social = f"{primeiro} {meio} {ultimo}", ""
        if usa_nome_social:
            registro, social, feminino = NOMES_SOCIAIS[indice % len(NOMES_SOCIAIS)]
            nome, nome_social = f"{registro} {meio} {ultimo}", f"{social} {ultimo}"
        nascimento = None
        if rng.random() < 0.7:  # RD-01: muita gente não sabe ou não tem o dado
            idade = rng.randint(19, 79)
            nascimento = date(self.hoje.year - idade, rng.randint(1, 12), rng.randint(1, 28))
        prioridade, sorteio = "", rng.random()
        if nascimento and self.hoje.year - nascimento.year >= 60 and sorteio < 0.85:
            prioridade = Prioridade.IDOSA
        elif feminino and sorteio < 0.04:
            prioridade = Prioridade.GESTANTE
        elif feminino and sorteio < 0.07:
            prioridade = Prioridade.LACTANTE
        elif feminino and sorteio < 0.10:
            prioridade = Prioridade.CRIANCA_COLO
        elif sorteio > 0.93:
            prioridade = Prioridade.DEFICIENCIA
        # Quem não tem documento é identificado pela filiação e por onde nasceu, se souber.
        mae = f"{rng.choice(NOMES_F)} {rng.choice(SOBRENOMES)} {meio}" if rng.random() < 0.7 else ""
        pai = f"{rng.choice(NOMES_M)} {rng.choice(SOBRENOMES)} {ultimo}" if rng.random() < 0.4 else ""
        cidade, uf = rng.choice(NATURALIDADES) if rng.random() < 0.65 else ("", "")
        pessoa = Pessoa(
            mutirao=self.mutirao, nome=nome, nome_social=nome_social,
            apelido=rng.choice(APELIDOS) if rng.random() < 0.25 else "", data_nascimento=nascimento,
            documento=f"RG TESTE-{indice + 1:04d}" if rng.random() < 0.55 else "", nome_mae=mae, nome_pai=pai,
            cidade_nascimento=cidade, uf_nascimento=uf, prioridade=prioridade, credenciado_por=credenciador,
        )
        pessoa.save()  # numera a credencial
        Pessoa.objects.filter(pk=pessoa.pk).update(credenciado_em=chegada)
        desejados = [tipo for _, tipo in rng.sample(self.servicos, rng.randint(0, 3))]
        pessoa.servicos_desejados.set(desejados)
        pessoa.desejados = desejados
        dados = DadosFaciais(pessoa=pessoa)
        dados.definir_foto(_foto_de_teste(_iniciais(pessoa.nome_exibicao), rng.choice(CORES)))
        vetor = self.vetores.standard_normal(128).astype(np.float32)
        dados.definir_modelo(vetor / np.linalg.norm(vetor))
        dados.save()
        DadosFaciais.objects.filter(pk=dados.pk).update(criado_em=chegada)
        self.resumo.com_foto += 1
        self.auditar(credenciador, "credenciamento", pessoa, chegada, com_dados_faciais=True)
        self.resumo.pessoas += 1
        return pessoa

    # ===== Postos =====

    def planejar(self, pessoa: Pessoa, dia: date, chegada: datetime) -> _Dia:
        """O que a pessoa vai fazer no dia e a hora em que sai: depois da última coisa que fez."""
        rng = self.rng
        hora = ultimo = chegada + timedelta(minutes=rng.randint(5, 20))
        plano = _Dia(pessoa, dia, entrada=chegada + timedelta(minutes=2))
        if hora.time() < time(10):
            plano.cafe = hora
        if rng.random() < 0.65:
            quando = max(hora + timedelta(minutes=rng.randint(10, 60)), self.momento(dia, time(9)))
            plano.servicos = (rng.choice(("Serviços A", "Serviços B")), quando)
            ultimo = max(ultimo, quando + timedelta(minutes=35))
        if rng.random() < 0.85:
            almoco = max(self.momento(dia, time(11, 30), rng.randrange(150)), hora + timedelta(minutes=10))
            if almoco.time() <= time(14, 30):
                plano.almoco = almoco
                ultimo = max(ultimo, almoco)
        if rng.random() < 0.5:
            plano.roupas = max(self.momento(dia, time(10), rng.randrange(360)), hora + timedelta(minutes=15))
            ultimo = max(ultimo, plano.roupas + timedelta(minutes=COTA_ROUPAS))
        fechamento = self.momento(dia, ENCERRAMENTO) - timedelta(minutes=1)
        plano.saida = min(ultimo + timedelta(minutes=rng.randint(10, 45)), fechamento)
        return plano

    def admitidos(self, planos: list[_Dia]):
        """Na ordem de chegada. Com o evento lotado, quem chega não entra."""
        saidas: list[datetime] = []  # de quem está no evento
        dia = None
        for plano in sorted(planos, key=lambda p: p.entrada):
            if plano.dia != dia:  # cada dia começa com o evento vazio
                saidas, dia = [], plano.dia
            while saidas and saidas[0] <= plano.entrada:
                heapq.heappop(saidas)
            if self.mutirao.lotacao is not None and len(saidas) >= self.mutirao.lotacao:
                self.resumo.sem_vaga += 1
                continue
            heapq.heappush(saidas, plano.saida)
            yield plano

    def dia_da_pessoa(self, plano: _Dia) -> None:
        """Entra pelo portão, passa pelos postos e sai."""
        pessoa, dia = plano.pessoa, plano.dia
        if not self.portao(pessoa, Sentido.ENTRADA, plano.entrada):
            return
        alimentacao = self.postos["Alimentação"]
        if plano.cafe:
            self.refeicao(pessoa, alimentacao, TipoRefeicao.CAFE, plano.cafe, dia)
        if plano.servicos:
            posto, quando = plano.servicos
            self.atendimentos(pessoa, self.postos[posto], quando)
        if plano.almoco:
            self.refeicao(pessoa, alimentacao, TipoRefeicao.ALMOCO, plano.almoco, dia)
        if plano.roupas:
            self.roupas(pessoa, self.postos["Roupas"], plano.roupas)
        self.portao(pessoa, Sentido.SAIDA, plano.saida)

    def portao(self, pessoa: Pessoa, sentido: str, momento: datetime) -> bool:
        """Entrada ou saída do evento: identificação no portão e depois o registro."""
        registro = self.passagem(pessoa, self.postos["Portão"], momento)
        quando = momento + timedelta(seconds=30)
        if registro is None or not registro.liberado or not self.ja_aconteceu(quando):
            return False
        posto, operador = self.postos["Portão"]
        _inserir(Movimento(pessoa=pessoa, posto=posto, sentido=sentido, operador=operador, registrado_em=quando))
        self.auditar(operador, "entrada" if sentido == Sentido.ENTRADA else "saida", pessoa, quando, posto)
        if sentido == Sentido.ENTRADA:
            self.resumo.entradas += 1
        else:
            self.resumo.saidas += 1
        return True

    def identificacao(self, pessoa: Pessoa) -> tuple[str, str, float | None, str]:
        """Quase sempre pelo rosto; às vezes a pessoa mostra a credencial (RF-08, RF-14)."""
        sorteio = self.rng.random()
        if sorteio < 0.8:
            return Metodo.FACE, Resultado.CONFIRMADO, round(self.rng.uniform(0.45, 0.9), 4), ""
        if sorteio < 0.9:
            return Metodo.FACE, Resultado.CONFERENCIA, round(self.rng.uniform(0.22, 0.35), 4), Decisao.LIBERADO
        if sorteio < 0.97:
            return Metodo.QR, Resultado.CONFIRMADO, None, ""
        return Metodo.NUMERO, Resultado.CONFERENCIA, None, Decisao.LIBERADO

    def passagem(self, pessoa, posto_e_operador, momento, identificacao=None) -> RegistroAcesso | None:
        if not self.ja_aconteceu(momento):
            return None
        posto, operador = posto_e_operador
        metodo, resultado, similaridade, decisao = identificacao or self.identificacao(pessoa)
        registro = _inserir(RegistroAcesso(
            pessoa=pessoa, posto=posto, metodo=metodo, resultado=resultado, similaridade=similaridade,
            decisao_operador=decisao, operador=operador, registrado_em=momento,
        ))
        self.auditar(operador, "acesso", pessoa, momento, posto, metodo=metodo, resultado=resultado,
                     similaridade=similaridade)
        if decisao:
            self.auditar(operador, "conferencia", pessoa, momento + timedelta(seconds=40), posto,
                         registro=registro.pk, decisao=decisao)
        self.resumo.passagens += 1
        return registro

    def refeicao(self, pessoa, posto_e_operador, tipo: str, momento: datetime, dia: date) -> None:
        if (pessoa.pk, tipo, dia) in self.refeicoes_feitas:  # RF-10: uma por dia
            return
        registro = self.passagem(pessoa, posto_e_operador, momento)
        entrega = momento + timedelta(minutes=1)
        if registro is None or not registro.liberado or not self.ja_aconteceu(entrega):
            return
        posto, operador = posto_e_operador
        _inserir(EntregaRefeicao(pessoa=pessoa, posto=posto, tipo=tipo, data=dia, operador=operador,
                                 registrado_em=entrega))
        self.auditar(operador, "entrega_refeicao", pessoa, entrega, posto, tipo=tipo, data=dia.isoformat())
        self.refeicoes_feitas.add((pessoa.pk, tipo, dia))
        self.entregues[(dia, tipo)] += 1
        self.resumo.refeicoes += 1

    def roupas(self, pessoa, posto_e_operador, momento: datetime) -> None:
        if pessoa.pk in self.receberam_roupas:  # RF-12: a cota vale para o mutirão inteiro
            return
        registro = self.passagem(pessoa, posto_e_operador, momento)
        if registro is None or not registro.liberado:
            return
        posto, operador = posto_e_operador
        for minuto in range(1, self.rng.randint(1, COTA_ROUPAS) + 1):
            disponiveis = sorted(peca for peca, saldo in self.estoque.items() if saldo > 0)
            quando = momento + timedelta(minutes=minuto)
            if not disponiveis or not self.ja_aconteceu(quando):
                break
            tipo, tamanho = self.rng.choice(disponiveis)
            _inserir(EntregaRoupa(pessoa=pessoa, posto=posto, tipo_peca=tipo, tamanho=tamanho, quantidade=1,
                                  operador=operador, registrado_em=quando))
            self.auditar(operador, "entrega_roupa", pessoa, quando, posto, tipo_peca=tipo, tamanho=tamanho,
                         quantidade=1)
            self.estoque[(tipo, tamanho)] -= 1
            self.resumo.pecas += 1
        self.receberam_roupas.add(pessoa.pk)

    def atendimentos(self, pessoa, posto_e_operador, momento: datetime) -> None:
        registro = self.passagem(pessoa, posto_e_operador, momento)
        if registro is None or not registro.liberado:
            return
        posto, operador = posto_e_operador
        instituicao_do_tipo = {tipo.pk: instituicao for instituicao, tipo in self.servicos}
        tipos = pessoa.desejados[:2] or [self.rng.choice(self.servicos)[1]]
        for ordem, tipo in enumerate(tipos):
            quando = momento + timedelta(minutes=5 + 15 * ordem)
            if not self.ja_aconteceu(quando):
                break
            instituicao = instituicao_do_tipo[tipo.pk]
            _inserir(Atendimento(pessoa=pessoa, posto=posto, instituicao=instituicao, tipo_servico=tipo,
                                 operador=operador, registrado_em=quando))
            self.auditar(operador, "atendimento", pessoa, quando, posto, instituicao=str(instituicao),
                         tipo_servico=str(tipo))
            self.resumo.atendimentos += 1

    def casos_para_conferir(self) -> None:
        """Hoje: alguém disse um número que não era o seu e duas pessoas esperam a conferência."""
        fim = min(self.agora, self.momento(self.hoje, ENCERRAMENTO))
        if fim - timedelta(minutes=25) < self.momento(self.hoje, ABERTURA):
            return
        candidatas = [p for p, dias in self.presencas.items() if dias[0][1] < fim - timedelta(minutes=25)]
        if len(candidatas) < 3:
            return
        recusada, *esperando = self.rng.sample(candidatas, 3)
        self.passagem(recusada, self.postos["Roupas"], fim - timedelta(minutes=22),
                      (Metodo.NUMERO, Resultado.CONFERENCIA, None, Decisao.NAO_LIBERADO))
        for pessoa, minutos, posto in zip(esperando, (7, 3), ("Alimentação", "Serviços A"), strict=True):
            self.passagem(pessoa, self.postos[posto], fim - timedelta(minutes=minutos),
                          (Metodo.NUMERO, Resultado.CONFERENCIA, None, ""))

    # ===== Estoque de refeições =====

    def recebimentos(self) -> None:
        """Refeições recebidas por dia. Hoje o café está quase no fim, para o painel avisar."""
        coordenacao = self.usuarios["coordenacao.teste"]
        for dia in self.dias:
            cafe = self.entregues[(dia, TipoRefeicao.CAFE)]
            almoco = self.entregues[(dia, TipoRefeicao.ALMOCO)]
            if dia < self.hoje:
                pedidos = ((TipoRefeicao.CAFE, "Padaria Parceira (teste)", cafe + 12, time(7, 30)),
                           (TipoRefeicao.ALMOCO, "Cozinha Solidária (teste)", round((almoco + 20) * 0.7), time(11)),
                           (TipoRefeicao.ALMOCO, "Restaurante Parceiro (teste)",
                            almoco + 20 - round((almoco + 20) * 0.7), time(11)))
            else:
                pedidos = ((TipoRefeicao.CAFE, "Padaria Parceira (teste)", cafe + 2, time(7, 30)),
                           (TipoRefeicao.ALMOCO, "Cozinha Solidária (teste)", max(almoco + 25, 60), time(11)))
            for tipo, fornecedor, quantidade, hora in pedidos:
                quando = min(self.momento(dia, hora), self.agora - timedelta(minutes=2))
                _inserir(RecebimentoRefeicao(
                    mutirao=self.mutirao, fornecedor=fornecedor, tipo=tipo, quantidade=quantidade, data=dia,
                    registrado_por=coordenacao, registrado_em=quando,
                ))
