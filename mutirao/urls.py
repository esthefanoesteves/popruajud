from django.urls import path

from . import views

app_name = "mutirao"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("painel/", views.painel_atual, name="painel_atual"),
    path("relatorio/", views.relatorio_atual, name="relatorio_atual"),
    path("<int:pk>/painel/", views.painel, name="painel"),
    path("<int:pk>/relatorio/", views.relatorio, name="relatorio"),
    path("<int:pk>/relatorio.csv", views.relatorio_csv, name="relatorio_csv"),
    path("<int:pk>/encerrar/", views.encerrar, name="encerrar"),
]
