from django.contrib import admin
from .models import Invoice


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "description",
        "kitchen",
        "supplier",
        "invoice_type",
        "billing_period",
        "net_amount",
        "status",
        "paid_at",
    )
    list_filter = ("invoice_type", "status", "billing_period")
    search_fields = ("description", "va_number", "supplier__supplier_name")
