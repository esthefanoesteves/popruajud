from django.urls import path

from . import views

app_name = "credenciamento"

urlpatterns = [
    path("", views.pagina, name="pagina"),
    path("checar-foto/", views.checar_foto, name="checar_foto"),
    path("foto/<int:pk>/", views.foto_parecido, name="foto"),
    path("mesma-pessoa/<int:pk>/", views.mesma_pessoa, name="mesma_pessoa"),
    path("pronto/", views.pronto, name="pronto"),
    path("credencial/", views.credencial, name="credencial"),
    path("credencial/<uuid:token>/", views.credencial_por_token, name="credencial_por_token"),
]
