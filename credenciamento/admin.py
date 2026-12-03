from django.contrib import admin
from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils.html import format_html

from .models import DadosFaciais, Pessoa


@admin.register(Pessoa)
class PessoaAdmin(admin.ModelAdmin):
    """Corrigir dados de quem já tem credencial. Credenciar é pela tela do
    credenciamento, que exige a foto do rosto."""

    list_display = ["credencial", "nome_exibicao", "apelido", "prioridade", "com_foto", "mutirao", "ficha"]
    list_filter = ["mutirao", "prioridade", "uf_nascimento"]
    search_fields = ["nome", "nome_social", "apelido", "nome_mae", "documento", "numero_credencial"]
    readonly_fields = ["numero_credencial", "token_qr", "credenciado_por", "credenciado_em"]
    filter_horizontal = ["servicos_desejados"]

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        fotos = DadosFaciais.objects.filter(pessoa=OuterRef("pk"))
        return super().get_queryset(request).annotate(_com_foto=Exists(fotos))

    @admin.display(description="Foto", boolean=True, ordering="_com_foto")
    def com_foto(self, obj):
        return obj._com_foto

    @admin.display(description="Credencial")
    def ficha(self, obj):
        return format_html('<a href="{}">Ficha e QR</a>', reverse("credenciamento:ficha", args=[obj.pk]))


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
