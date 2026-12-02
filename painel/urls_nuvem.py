from django.urls import path

from . import views

app_name = "nuvem"

urlpatterns = [
    path("", views.nuvem_lista, name="lista"),
    path("retratos/", views.receber_retrato, name="receber"),
    path("<int:pk>/", views.nuvem_painel, name="painel"),
    path("<int:pk>/relatorio/", views.nuvem_relatorio, name="relatorio"),
]
