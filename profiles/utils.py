import datetime
from .models import KitchenProfile


def get_manager_kitchen(user):
    """Mengambil KitchenProfile milik Manajer; membuat profil awal jika akun dibuat via CLI."""
    if not user or not user.is_authenticated:
        return None
    kitchen, created = KitchenProfile.objects.get_or_create(
        manager=user,
        defaults={
            "kitchen_name": f"Dapur {user.full_name}",
            "address": "Kawasan Industri Jababeka, Cikarang, Bekasi",
            "daily_portion_capacity": 1000,
            "official_whatsapp_number": "6281290001100",
            "rfq_timeout_minutes": 90,
            "delivery_deadline": datetime.time(5, 0),
            "preferred_va_bank": KitchenProfile.BankChoices.BCA,
        },
    )
    if created:
        try:
            from suppliers.services import provision_verified_suppliers_for_kitchen
            provision_verified_suppliers_for_kitchen(kitchen)
        except Exception:
            pass
    return kitchen
