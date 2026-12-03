"""Credenciamento (EAP 2.0): dados da pessoa, foto, credencial QR e triagem.

RF-03, RF-05 a RF-07; RD-01, RD-05, RD-06; RNF-08.
"""

import uuid

import numpy as np
from django.conf import settings
from django.db import models, transaction

from core.cripto import cifrar, decifrar
from mutirao.models import Mutirao


class Prioridade(models.TextChoices):
    """RD-06: atendimento prioritário sinalizado em todos os postos."""

    IDOSA = "IDOSA", "Pessoa idosa"
    GESTANTE = "GESTANTE", "Gestante"
    LACTANTE = "LACTANTE", "Lactante"
    DEFICIENCIA = "DEFICIENCIA", "Pessoa com deficiência"
    CRIANCA_COLO = "CRIANCA_COLO", "Com criança de colo"


class UF(models.TextChoices):
    """Estado onde a pessoa nasceu."""

    AC = "AC", "Acre"
    AL = "AL", "Alagoas"
    AP = "AP", "Amapá"
    AM = "AM", "Amazonas"
    BA = "BA", "Bahia"
    CE = "CE", "Ceará"
    DF = "DF", "Distrito Federal"
    ES = "ES", "Espírito Santo"
    GO = "GO", "Goiás"
    MA = "MA", "Maranhão"
    MT = "MT", "Mato Grosso"
    MS = "MS", "Mato Grosso do Sul"
    MG = "MG", "Minas Gerais"
    PA = "PA", "Pará"
    PB = "PB", "Paraíba"
    PR = "PR", "Paraná"
    PE = "PE", "Pernambuco"
    PI = "PI", "Piauí"
    RJ = "RJ", "Rio de Janeiro"
    RN = "RN", "Rio Grande do Norte"
    RS = "RS", "Rio Grande do Sul"
    RO = "RO", "Rondônia"
    RR = "RR", "Roraima"
    SC = "SC", "Santa Catarina"
    SP = "SP", "São Paulo"
    SE = "SE", "Sergipe"
    TO = "TO", "Tocantins"
    EXTERIOR = "EX", "Outro país"


class Pessoa(models.Model):
    """Pessoa credenciada. O credenciamento exige o nome e a foto do rosto."""

    mutirao = models.ForeignKey(Mutirao, on_delete=models.PROTECT, related_name="pessoas")
    numero_credencial = models.PositiveIntegerField("credencial", editable=False)
    nome = models.CharField(max_length=150)
    # RD-05: telas e credencial usam o nome social quando informado.
    nome_social = models.CharField(max_length=150, blank=True)
    apelido = models.CharField(max_length=80, blank=True)
    # RF-03 / RD-01: data de nascimento e documento só se a pessoa tiver.
    data_nascimento = models.DateField(null=True, blank=True)
    documento = models.CharField(max_length=30, blank=True)
    # Para identificar quem não tem documento: filiação e onde nasceu, se a pessoa souber.
    nome_mae = models.CharField("nome da mãe", max_length=150, blank=True)
    nome_pai = models.CharField("nome do pai", max_length=150, blank=True)
    cidade_nascimento = models.CharField("cidade onde nasceu", max_length=100, blank=True)
    uf_nascimento = models.CharField("estado onde nasceu", max_length=2, choices=UF.choices, blank=True)
    prioridade = models.CharField(max_length=20, choices=Prioridade.choices, blank=True)
    # RF-06: o QR da credencial carrega só este token, nunca dados pessoais.
    token_qr = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # RF-07: triagem dos serviços desejados.
    servicos_desejados = models.ManyToManyField("acesso.TipoServico", blank=True)
    credenciado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    credenciado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["mutirao", "numero_credencial"]
        constraints = [
            models.UniqueConstraint(
                fields=["mutirao", "numero_credencial"], name="credencial_unica_no_mutirao"
            ),
        ]

    def __str__(self):
        return f"{self.credencial} · {self.nome_exibicao}"

    @property
    def nome_exibicao(self) -> str:
        return self.nome_social or self.nome

    @property
    def credencial(self) -> str:
        return f"{self.numero_credencial:04d}"

    @property
    def naturalidade(self) -> str:
        """Cidade e estado onde nasceu, como a pessoa informou: "Salvador/BA"."""
        if self.uf_nascimento == UF.EXTERIOR:
            return self.cidade_nascimento or "Outro país"
        return "/".join(parte for parte in (self.cidade_nascimento, self.uf_nascimento) if parte)

    @property
    def tem_dados_faciais(self) -> bool:
        return DadosFaciais.objects.filter(pessoa_id=self.pk).exists()

    def save(self, *args, **kwargs):
        if self.numero_credencial is None:
            with transaction.atomic():
                # Trava o mutirão para numerar as credenciais sem colisão.
                Mutirao.objects.select_for_update().get(pk=self.mutirao_id)
                ultimo = (
                    Pessoa.objects.filter(mutirao_id=self.mutirao_id)
                    .aggregate(m=models.Max("numero_credencial"))["m"]
                    or 0
                )
                self.numero_credencial = ultimo + 1
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)


class DadosFaciais(models.Model):
    """Foto de referência e modelo facial (RF-05), cifrados em repouso (RNF-08).

    Ficam guardados depois que o mutirão é encerrado.
    """

    pessoa = models.OneToOneField(Pessoa, on_delete=models.CASCADE, related_name="dados_faciais")
    foto_cifrada = models.BinaryField(editable=False)
    modelo_cifrado = models.BinaryField(editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "dados faciais"
        verbose_name_plural = "dados faciais"

    def __str__(self):
        return f"Dados faciais de {self.pessoa}"

    # Foto (JPEG ou PNG em bytes)
    def definir_foto(self, imagem: bytes) -> None:
        self.foto_cifrada = cifrar(imagem)

    def obter_foto(self) -> bytes:
        return decifrar(bytes(self.foto_cifrada))

    # Modelo facial (vetor de características do SFace)
    def definir_modelo(self, vetor: np.ndarray) -> None:
        self.modelo_cifrado = cifrar(np.asarray(vetor, dtype=np.float32).tobytes())

    def obter_modelo(self) -> np.ndarray:
        return np.frombuffer(decifrar(bytes(self.modelo_cifrado)), dtype=np.float32).reshape(1, -1)
