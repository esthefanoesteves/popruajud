from django.urls import path

from . import views

app_name = "entregas"

urlpatterns = [
    path("refeicao/", views.refeicao, name="refeicao"),
    path("roupa/", views.roupa, name="roupa"),
    path("recebimento/", views.recebimento, name="recebimento"),
    path("doacao/", views.doacao, name="doacao"),
]
