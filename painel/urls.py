from django.urls import path

from . import views

app_name = "painel"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("<int:pk>/", views.painel, name="painel"),
    path("<int:pk>/relatorio/", views.relatorio, name="relatorio"),
    path("<int:pk>/enviar/", views.enviar, name="enviar"),
]
