from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from mutirao import views as mutirao_views

admin.site.site_header = "PopRuaJud · Controle de Acesso"
admin.site.site_title = "PopRuaJud"
admin.site.index_title = "Gestão do mutirão"

urlpatterns = [
    # Telas do celular dos postos (UC-01 e UC-06 a UC-14). A coordenação usa o /admin/.
    path("", mutirao_views.inicio, name="inicio"),
    path(
        "entrar/",
        auth_views.LoginView.as_view(template_name="celular/entrar.html", redirect_authenticated_user=True),
        name="entrar",
    ),
    path("sair/", auth_views.LogoutView.as_view(), name="sair"),
    path("posto/", mutirao_views.escolher_posto, name="escolher_posto"),
    path("credenciamento/", include("credenciamento.urls")),
    path("atender/", include("acesso.urls")),
    path("atender/", include("entregas.urls")),
    # Coordenação: painel em tempo real e relatório do CNJ (UC-15, UC-16), dentro do painel administrativo.
    path("admin/painel/", include("painel.urls")),
    path("admin/", admin.site.urls),
    path("favicon.ico", RedirectView.as_view(url=static("core/icone.svg"), permanent=True)),
]
