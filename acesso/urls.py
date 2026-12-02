from django.urls import path

from . import views

app_name = "acesso"

urlpatterns = [
    path("", views.atender, name="atender"),
    path("identificar/", views.identificar, name="identificar"),
    path("conferir/", views.conferir, name="conferir"),
    path("foto/<int:pk>/", views.foto, name="foto"),
    path("pessoa/", views.pessoa, name="pessoa"),
    path("proxima/", views.proxima, name="proxima"),
    path("atendimento/", views.atendimento, name="atendimento"),
]
