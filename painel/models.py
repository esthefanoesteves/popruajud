"""Retratos dos números do mutirão para a nuvem (RNF-04).

Só números agregados saem do servidor local: nome, credencial, foto e modelo facial ficam nele.
"""

from django.db import models

from mutirao.models import Mutirao


class Retrato(models.Model):
    """Na nuvem: o último retrato recebido de cada mutirão de cada servidor local.

    Cada retrato é completo, então vale sempre o mais recente: não há fila nem perda.
    """

    origem = models.CharField("servidor de origem", max_length=80)
    mutirao_origem = models.PositiveIntegerField("mutirão na origem")
    mutirao_nome = models.CharField("mutirão", max_length=120)
    gerado_em = models.DateTimeField("gerado em")
    recebido_em = models.DateTimeField("recebido em", auto_now=True)
    dados = models.JSONField()

    class Meta:
        verbose_name = "retrato recebido"
        verbose_name_plural = "retratos recebidos"
        ordering = ["-gerado_em"]
        constraints = [
            models.UniqueConstraint(fields=["origem", "mutirao_origem"], name="um_retrato_por_mutirao_e_origem"),
        ]
        permissions = [("ver_painel", "Ver o painel em tempo real e o relatório do CNJ")]

    def __str__(self):
        return f"{self.mutirao_nome} ({self.origem}) · {self.gerado_em:%d/%m %H:%M}"


class EnvioRetrato(models.Model):
    """No servidor local: como foi o último envio de retrato de um mutirão para a nuvem."""

    mutirao = models.OneToOneField(Mutirao, on_delete=models.CASCADE, related_name="envio_retrato")
    tentativa_em = models.DateTimeField("última tentativa", null=True, blank=True)
    sucesso_em = models.DateTimeField("último envio com sucesso", null=True, blank=True)
    erro = models.CharField("erro da última tentativa", max_length=300, blank=True)

    class Meta:
        verbose_name = "envio de retrato"
        verbose_name_plural = "envios de retrato"

    def __str__(self):
        return f"Envio de {self.mutirao}"

    @property
    def ok(self) -> bool:
        return bool(self.sucesso_em) and not self.erro
