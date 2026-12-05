"""Gestão do mutirão (EAP 1.0): evento, postos e cotas. RF-02."""

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Setor(models.TextChoices):
    CREDENCIAMENTO = "CREDENCIAMENTO", "Credenciamento"
    # Portão do evento: registra quem entra e quem sai, dentro da lotação.
    ENTRADA = "ENTRADA", "Entrada e saída"
    SERVICOS = "SERVICOS", "Serviços"
    ALIMENTOS = "ALIMENTOS", "Alimentos"
    ROUPAS = "ROUPAS", "Roupas"


class MutiraoQuerySet(models.QuerySet):
    def abertos(self):
        """Mutirões ainda não encerrados."""
        return self.filter(encerrado_em__isnull=True)

    def atual(self):
        """O mutirão aberto em andamento ou, se não houver, o próximo."""
        hoje = timezone.localdate()
        return self.abertos().filter(data_fim__gte=hoje).order_by("data_inicio").first()


class Mutirao(models.Model):
    nome = models.CharField(max_length=120)
    local = models.CharField(max_length=200)
    data_inicio = models.DateField("início")
    data_fim = models.DateField("fim")
    hora_abertura = models.TimeField("abertura")
    hora_encerramento = models.TimeField("encerramento")
    # RF-10: a segunda retirada no mesmo dia é bloqueada, então a cota padrão é 1.
    cota_cafe_dia = models.PositiveSmallIntegerField("cota de café por dia", default=1)
    cota_almoco_dia = models.PositiveSmallIntegerField("cota de almoço por dia", default=1)
    # RF-12: definida pela coordenação antes do evento (premissa do escopo).
    cota_roupas_pessoa = models.PositiveSmallIntegerField("cota de peças de roupa por pessoa")
    # Controle de lotação: com o evento cheio, a entrada só libera quando alguém sai.
    lotacao = models.PositiveIntegerField(
        "lotação máxima", null=True, blank=True,
        help_text="Quantas pessoas podem estar no evento ao mesmo tempo. Em branco, não há limite.",
    )
    # Encerrado, o credenciamento e os postos param; os dados continuam guardados.
    encerrado_em = models.DateTimeField(null=True, blank=True)

    objects = MutiraoQuerySet.as_manager()

    class Meta:
        verbose_name = "mutirão"
        verbose_name_plural = "mutirões"
        ordering = ["-data_inicio"]

    def __str__(self):
        return self.nome

    @property
    def aberto(self) -> bool:
        return self.encerrado_em is None

    def clean(self):
        erros = {}
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            erros["data_fim"] = "O fim não pode ser antes do início."
        # Zero fecharia o portão para todos; quem quer sem limite deixa em branco.
        if self.lotacao == 0:
            erros["lotacao"] = "A lotação precisa ser de pelo menos 1 pessoa. Para não ter limite, deixe em branco."
        if erros:
            raise ValidationError(erros)


class Posto(models.Model):
    mutirao = models.ForeignKey(Mutirao, on_delete=models.CASCADE, related_name="postos")
    nome = models.CharField(max_length=80)
    setor = models.CharField(max_length=20, choices=Setor.choices)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["mutirao", "setor", "nome"]
        constraints = [
            models.UniqueConstraint(fields=["mutirao", "nome"], name="posto_nome_unico_no_mutirao"),
        ]

    def __str__(self):
        return f"{self.nome} ({self.get_setor_display()})"
