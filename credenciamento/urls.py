from django.urls import path

from . import views

app_name = "credenciamento"

urlpatterns = [
    path("novo/", views.novo, name="novo"),
    path("credenciais/", views.credenciais, name="credenciais"),
    path("<int:pk>/", views.ficha, name="ficha"),
    path("<int:pk>/credencial/", views.credencial, name="credencial"),
]
