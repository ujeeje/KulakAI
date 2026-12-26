from django.urls import path
from . import views

app_name = "finance"

urlpatterns = [
    path("", views.finance_view, name="finance_view"),
    path("pay/", views.invoice_pay, name="invoice_pay"),
    path("emergency/create/", views.invoice_create, name="invoice_create"),
]
