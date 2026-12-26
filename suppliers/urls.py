from django.urls import path
from . import views

app_name = "suppliers"

urlpatterns = [
    path("", views.supplier_view, name="supplier_view"),
    path("<uuid:supplier_id>/", views.supplier_detail, name="supplier_detail"),
    path("<uuid:supplier_id>/status/", views.supplier_status_update, name="supplier_status_update"),
]
