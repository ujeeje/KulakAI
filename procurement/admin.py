from django.contrib import admin
from .models import ProcurementCycle, PurchaseOrder, SupplierOffer


@admin.register(ProcurementCycle)
class ProcurementCycleAdmin(admin.ModelAdmin):
    list_display = ("menu", "kitchen", "target_date", "portions", "sourcing_mode", "status", "created_at")
    list_filter = ("status", "sourcing_mode", "target_date")
    search_fields = ("menu__menu_name", "kitchen__kitchen_name")


@admin.register(SupplierOffer)
class SupplierOfferAdmin(admin.ModelAdmin):
    list_display = (
        "cycle",
        "recipe_component",
        "supplier",
        "requested_qty",
        "available_qty",
        "allocated_qty",
        "effective_unit_price",
        "status",
    )
    list_filter = ("status", "is_negotiated")


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = (
        "po_number",
        "item_name",
        "supplier",
        "ordered_qty",
        "received_qty",
        "net_amount",
        "status",
        "is_backup",
    )
    list_filter = ("status", "is_backup")
    search_fields = ("po_number", "item_name", "supplier__supplier_name")
