from django.contrib import admin
from .models import Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = (
        "supplier_name",
        "kitchen",
        "area",
        "status",
        "reputation_score",
        "is_verified",
        "is_active",
    )
    list_filter = ("status", "is_verified", "is_active")
    search_fields = ("supplier_name", "contact_name", "commodities", "area")
