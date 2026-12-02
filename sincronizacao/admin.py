from django.contrib import admin

from .models import Envio, Vinculo


class SomenteLeitura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Envio)
class EnvioAdmin(SomenteLeitura):
    list_display = ("iniciado_em", "concluido_em", "registros", "situacao", "destino")
    readonly_fields = ("destino", "iniciado_em", "concluido_em", "registros", "erro")


@admin.register(Vinculo)
class VinculoAdmin(SomenteLeitura):
    list_display = ("origem", "modelo", "id_origem", "id_local", "atualizado_em")
    list_filter = ("origem", "modelo")
