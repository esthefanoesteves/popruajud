from django.contrib import admin

from .models import EnvioRetrato, Retrato


class SomenteLeitura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Retrato)
class RetratoAdmin(SomenteLeitura):
    """Na nuvem: o último retrato recebido de cada mutirão (RNF-04)."""

    list_display = ["mutirao_nome", "origem", "gerado_em", "recebido_em"]
    exclude = ["dados"]


@admin.register(EnvioRetrato)
class EnvioRetratoAdmin(SomenteLeitura):
    """No servidor local: situação do último envio à nuvem de cada mutirão."""

    list_display = ["mutirao", "tentativa_em", "sucesso_em", "erro"]
