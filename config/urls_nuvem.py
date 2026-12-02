"""Endereços da instância na nuvem (MODO_NUVEM=1, RNF-04).

Só recebe os retratos do servidor local e mostra painel e relatório, sem edição. As telas dos
postos não existem aqui: nome, credencial, foto e modelo facial ficam no servidor local.
"""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "PopRuaJud · Nuvem"
admin.site.site_title = "PopRuaJud · Nuvem"
admin.site.index_title = "Retratos dos mutirões"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="nuvem:lista", permanent=False)),
    path("nuvem/", include("painel.urls_nuvem")),
    path("admin/", admin.site.urls),
]
