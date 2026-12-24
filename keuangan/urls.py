from django.urls import path
from . import views

app_name = "keuangan"

urlpatterns = [
    path("", views.index, name="index"),
]
