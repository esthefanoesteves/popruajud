from django.contrib import admin

from .models import Atendimento, Instituicao, Movimento, RegistroAcesso, TipoServico

admin.site.register(Instituicao)
admin.site.register(TipoServico)


class RegistradoNoPosto(admin.ModelAdmin):
    """Passagens e atendimentos entram pelas telas do posto, com auditoria (RF-17)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(RegistroAcesso)
class RegistroAcessoAdmin(RegistradoNoPosto):
    list_display = ["registrado_em", "pessoa", "posto", "metodo", "resultado", "decisao_operador"]
    list_filter = ["posto__mutirao", "posto", "metodo", "resultado"]
    list_select_related = ["pessoa", "posto"]


@admin.register(Movimento)
class MovimentoAdmin(RegistradoNoPosto):
    list_display = ["registrado_em", "sentido", "pessoa", "posto", "operador"]
    list_filter = ["posto__mutirao", "sentido", "posto"]
    list_select_related = ["pessoa", "posto", "operador"]
    search_fields = ["pessoa__nome", "pessoa__nome_social", "pessoa__numero_credencial"]


@admin.register(Atendimento)
class AtendimentoAdmin(RegistradoNoPosto):
    list_display = ["registrado_em", "pessoa", "instituicao", "tipo_servico", "posto"]
    list_filter = ["posto__mutirao", "instituicao", "tipo_servico"]
    list_select_related = ["pessoa", "posto", "instituicao", "tipo_servico"]
