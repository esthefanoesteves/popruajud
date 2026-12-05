from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from .models import Mutirao, Posto


class PostoInline(admin.TabularInline):
    model = Posto
    extra = 0


@admin.register(Mutirao)
class MutiraoAdmin(admin.ModelAdmin):
    list_display = ["nome", "local", "data_inicio", "data_fim", "lotacao_maxima", "encerrado_em", "telas"]
    inlines = [PostoInline]
    readonly_fields = ["encerrado_em"]

    @admin.display(description="Lotação máxima", ordering="lotacao")
    def lotacao_maxima(self, obj):
        return "sem limite" if obj.lotacao is None else obj.lotacao

    @admin.display(description="Telas")
    def telas(self, obj):
        links = [
            (reverse("mutirao:painel", args=[obj.pk]), "Painel"),
            (reverse("mutirao:relatorio", args=[obj.pk]), "Relatório"),
        ]
        if obj.aberto:
            links.append((reverse("mutirao:encerrar", args=[obj.pk]), "Encerrar"))
        return format_html_join(" · ", '<a href="{}">{}</a>', links)


@admin.register(Posto)
class PostoAdmin(admin.ModelAdmin):
    list_display = ["nome", "setor", "mutirao", "ativo", "tela"]
    list_filter = ["mutirao", "setor", "ativo"]
    list_select_related = ["mutirao"]

    @admin.display(description="Tela do posto")
    def tela(self, obj):
        if not (obj.ativo and obj.mutirao.aberto):
            return "—"
        return format_html('<a href="{}">Abrir</a>', reverse("posto:posto", args=[obj.pk]))
