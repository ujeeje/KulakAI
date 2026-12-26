def kulakai_shell(request):
    """Navigation context for the 5 core KulakAI modules."""
    path = request.path

    if path.startswith("/menu"):
        active_nav = "menu"
    elif path.startswith("/suppliers"):
        active_nav = "suppliers"
    elif path.startswith("/finance"):
        active_nav = "finance"
    elif path.startswith("/profiles"):
        active_nav = "profiles"
    else:
        active_nav = "procurement"

    shell_kitchen = None
    pending_procurement = 0
    unpaid_finance = 0

    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        try:
            shell_kitchen = getattr(user, "kitchenprofile", None)
            if shell_kitchen is not None:
                from procurement.models import ProcurementCycle, PurchaseOrder
                from finance.models import Invoice

                cycle_attention = ProcurementCycle.objects.filter(
                    kitchen=shell_kitchen,
                    status__in=["SOURCING", "NEEDS_DECISION", "PENDING_PO_APPROVAL"],
                ).count()
                po_attention = PurchaseOrder.objects.filter(
                    cycle__kitchen=shell_kitchen,
                    status__in=["ISSUED", "PENDING_BACKUP_APPROVAL", "EMERGENCY_MANUAL"],
                ).count()
                pending_procurement = cycle_attention + po_attention

                unpaid_single = Invoice.objects.filter(
                    kitchen=shell_kitchen,
                    status="UNPAID",
                ).count()
                recap_groups = (
                    Invoice.objects.filter(
                        kitchen=shell_kitchen,
                        status="IN_RECAP",
                    )
                    .values("supplier_id", "billing_period")
                    .distinct()
                    .count()
                )
                unpaid_finance = unpaid_single + recap_groups
        except Exception:
            pass

    nav_items = [
        {
            "key": "procurement",
            "label": "Procurement",
            "url": "/procurement/",
            "count": pending_procurement if pending_procurement > 0 else None,
        },
        {
            "key": "menu",
            "label": "Menus",
            "url": "/menu/",
            "count": None,
        },
        {
            "key": "suppliers",
            "label": "Suppliers",
            "url": "/suppliers/",
            "count": None,
        },
        {
            "key": "finance",
            "label": "Finance",
            "url": "/finance/",
            "count": unpaid_finance if unpaid_finance > 0 else None,
        },
        {
            "key": "profiles",
            "label": "Kitchen Profile",
            "url": "/profiles/",
            "count": None,
        },
    ]

    return {
        "nav_items": nav_items,
        "active_nav": active_nav,
        "shell_kitchen": shell_kitchen,
    }
