from django.urls import path

from . import views

app_name = "sincronizacao"

urlpatterns = [
    path("receber/", views.receber, name="receber"),
]
