from django.urls import path

from . import views

app_name = "posto"

urlpatterns = [
    path("", views.escolher, name="escolher"),
    path("<int:pk>/", views.posto, name="posto"),
    path("<int:pk>/identificar/", views.identificar, name="identificar"),
    path("<int:pk>/registro/<int:rid>/", views.registro, name="registro"),
    path("<int:pk>/registro/<int:rid>/decidir/", views.decidir, name="decidir"),
    path("<int:pk>/registro/<int:rid>/foto/", views.foto, name="foto"),
    path("<int:pk>/registro/<int:rid>/movimento/", views.movimento, name="movimento"),
    path("<int:pk>/registro/<int:rid>/refeicao/", views.refeicao, name="refeicao"),
    path("<int:pk>/registro/<int:rid>/roupa/", views.roupa, name="roupa"),
    path("<int:pk>/registro/<int:rid>/atendimento/", views.atendimento, name="atendimento"),
]
