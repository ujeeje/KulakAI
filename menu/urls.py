from django.urls import path
from . import views

app_name = "menu"

urlpatterns = [
    path("", views.menu_view, name="menu_view"),
    path("create/", views.menu_create, name="menu_create"),
    path("<uuid:menu_id>/edit/", views.menu_update, name="menu_update"),
    path("<uuid:menu_id>/delete/", views.menu_delete, name="menu_delete"),
]
