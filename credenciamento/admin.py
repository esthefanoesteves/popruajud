from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from auditoria.models import diferencas, registrar

from .models import DadosFaciais, Pessoa


@admin.register(Pessoa)
class PessoaAdmin(admin.ModelAdmin):
    """Consulta e correção dos credenciados pela coordenação, com segunda via da credencial QR."""

    list_display = ["credencial", "nome_exibicao", "prioridade", "consentiu_foto", "mutirao"]
    list_filter = ["mutirao", "prioridade", "consentiu_foto"]
    search_fields = ["nome", "nome_social", "numero_credencial"]
    readonly_fields = ["numero_credencial", "credencial_qr", "credenciado_por", "credenciado_em"]
    filter_horizontal = ["servicos_desejados"]

    @admin.display(description="credencial QR")
    def credencial_qr(self, obj):
        """RF-06: segunda via. O endereço usa o token aleatório, nunca o número da credencial."""
        if obj is None or obj.pk is None:
            return "—"
        url = reverse("credenciamento:credencial_por_token", args=[obj.token_qr])
        return format_html('<a href="{}" target="_blank" rel="noopener">Imprimir credencial QR (segunda via)</a>', url)

    # RF-17: correções feitas no painel também vão para a auditoria.
    def save_model(self, request, obj, form, change):
        antes = Pessoa.objects.get(pk=obj.pk) if change else None
        if not change:
            obj.credenciado_por = request.user
        super().save_model(request, obj, form, change)
        if not change:
            registrar(request.user, "credenciamento_painel", obj)
            return
        campos = [campo for campo in form.changed_data if campo != "servicos_desejados"]
        if mudancas := diferencas(antes, obj, campos):
            registrar(request.user, "alteracao_pessoa", obj, mudancas=mudancas)


@admin.register(DadosFaciais)
class DadosFaciaisAdmin(admin.ModelAdmin):
    """Os dados ficam cifrados; o painel só mostra que existem."""

    list_display = ["pessoa", "criado_em"]
    fields = ["pessoa", "criado_em"]
    readonly_fields = ["pessoa", "criado_em"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
