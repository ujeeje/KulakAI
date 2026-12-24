from django.urls import path
from . import views

app_name = "pengadaan"

urlpatterns = [
    path("", views.index, name="index"),
]
