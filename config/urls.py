from django.contrib import admin
from django.urls import include, path

from portal.views import inicio

admin.site.site_header = "PopRuaJud · Controle de Acesso"
admin.site.site_title = "PopRuaJud"
admin.site.index_title = "Gestão do mutirão"

urlpatterns = [
    path("", inicio, name="inicio"),
    path("credenciamento/", include("credenciamento.urls")),
    path("posto/", include("acesso.urls")),
    path("mutirao/", include("mutirao.urls")),
    path("sincronizacao/", include("sincronizacao.urls")),
    path("admin/", admin.site.urls),
]
