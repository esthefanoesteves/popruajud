"""Sincronização do servidor do mutirão com a nuvem (RNF-04)."""

from django.db import models
from django.utils import timezone


class Vinculo(models.Model):
    """Na nuvem: o registro daqui que corresponde a cada registro recebido de um servidor de mutirão."""

    origem = models.CharField(max_length=80)
    modelo = models.CharField(max_length=60)
    id_origem = models.BigIntegerField()
    id_local = models.BigIntegerField()
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "vínculo de sincronização"
        verbose_name_plural = "vínculos de sincronização"
        constraints = [
            models.UniqueConstraint(fields=["origem", "modelo", "id_origem"], name="vinculo_unico_por_origem"),
        ]

    def __str__(self):
        return f"{self.origem} · {self.modelo} {self.id_origem} → {self.id_local}"


class Enviado(models.Model):
    """No servidor do mutirão: o resumo de cada registro que a nuvem já recebeu.

    Na próxima sincronização só vai o que mudou desde então.
    """

    destino = models.CharField(max_length=300)
    modelo = models.CharField(max_length=60)
    id_origem = models.BigIntegerField()
    resumo = models.CharField(max_length=64)

    class Meta:
        verbose_name = "registro enviado"
        verbose_name_plural = "registros enviados"
        constraints = [
            models.UniqueConstraint(fields=["destino", "modelo", "id_origem"], name="enviado_unico_por_destino"),
        ]

    def __str__(self):
        return f"{self.modelo} {self.id_origem}"


class Envio(models.Model):
    """No servidor do mutirão: cada vez que os dados foram enviados para a nuvem."""

    destino = models.CharField(max_length=300)
    iniciado_em = models.DateTimeField(auto_now_add=True)
    concluido_em = models.DateTimeField(null=True, blank=True)
    registros = models.PositiveIntegerField(default=0)
    erro = models.TextField(blank=True)

    class Meta:
        verbose_name = "envio para a nuvem"
        verbose_name_plural = "envios para a nuvem"
        ordering = ["-iniciado_em"]

    def __str__(self):
        return f"{timezone.localtime(self.iniciado_em):%d/%m/%Y %H:%M} · {self.registros} registros · {self.situacao}"

    @property
    def situacao(self) -> str:
        if self.erro:
            return "falhou"
        return "concluído" if self.concluido_em else "em andamento"
