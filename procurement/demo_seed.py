import datetime
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from menu.models import Menu, RecipeComponent
from profiles.models import KitchenProfile, User
from suppliers.models import Supplier
from suppliers.services import provision_verified_suppliers_for_kitchen
from .models import ProcurementCycle, PurchaseOrder
from .services import (
    initiate_sourcing_for_cycle,
    issue_purchase_orders_for_cycle,
    record_po_receiving,
    simulate_all_pending_replies,
)

DEMO_EMAIL = "manajer@berkahcikarang.co.id"


def ensure_demo_workspace():
    """Menyiapkan akun demo Katering Berkah Cikarang beserta contoh data kaya di 5 modul."""
    existing = User.objects.filter(email=DEMO_EMAIL).first()
    if existing and hasattr(existing, "kitchenprofile") and existing.kitchenprofile.menus.exists():
        return existing

    with transaction.atomic():
        if existing:
            user = existing
        else:
            user = User.objects.create_user(
                email=DEMO_EMAIL,
                full_name="Rizal Mahendra",
                password="kulakai2026",
            )

        kitchen, _ = KitchenProfile.objects.get_or_create(
            manager=user,
            defaults={
                "kitchen_name": "Katering Berkah Cikarang",
                "address": "Kawasan Industri Jababeka II Blok EE-8, Cikarang, Kab. Bekasi",
                "daily_portion_capacity": 1000,
                "official_whatsapp_number": "6281295008800",
                "rfq_timeout_minutes": 90,
                "delivery_deadline": datetime.time(5, 0),
                "preferred_va_bank": KitchenProfile.BankChoices.BCA,
            },
        )
        provision_verified_suppliers_for_kitchen(kitchen)

        # Set 2 pemasok menjadi CONTRACT lengkap dengan contract_prices
        beras_sup = Supplier.objects.filter(kitchen=kitchen, supplier_name__icontains="Sumber Pangan").first()
        if beras_sup:
            beras_sup.status = Supplier.Status.CONTRACT
            beras_sup.contract_prices = {"Beras Medium": 13200, "Minyak Goreng": 16500}
            beras_sup.save()

        tahu_sup = Supplier.objects.filter(kitchen=kitchen, supplier_name__icontains="Tahu Tempe").first()
        if tahu_sup:
            tahu_sup.status = Supplier.Status.CONTRACT
            tahu_sup.contract_prices = {"Tahu Putih": 650, "Tempe Papan": 7500}
            tahu_sup.save()

        # Buat 3 Paket Menu
        m1 = Menu.objects.create(
            kitchen=kitchen,
            menu_name="Paket Ayam Bakar Madu & Capcay",
            description="Menu utama makan siang shift 1 pabrik (nasi, ayam bakar, capcay wortel kol, tahu goreng).",
            is_active=True,
        )
        c1_ayam = RecipeComponent.objects.create(menu=m1, item_name="Ayam Broiler", quantity=Decimal("0.115"), unit="kg", max_unit_price=Decimal("39000"))
        c1_beras = RecipeComponent.objects.create(menu=m1, item_name="Beras Medium", quantity=Decimal("0.110"), unit="kg", max_unit_price=Decimal("14000"))
        c1_wortel = RecipeComponent.objects.create(menu=m1, item_name="Wortel", quantity=Decimal("0.045"), unit="kg", max_unit_price=Decimal("13000"))
        RecipeComponent.objects.create(menu=m1, item_name="Tahu Putih", quantity=Decimal("1.000"), unit="pcs", max_unit_price=Decimal("750"))

        m2 = Menu.objects.create(
            kitchen=kitchen,
            menu_name="Paket Ikan Nila Pesmol & Tumis Buncis",
            description="Paket katering harian bebas unggas dengan bumbu kuning segar.",
            is_active=True,
        )
        RecipeComponent.objects.create(menu=m2, item_name="Ikan Nila", quantity=Decimal("0.125"), unit="kg", max_unit_price=Decimal("34000"))
        RecipeComponent.objects.create(menu=m2, item_name="Beras Medium", quantity=Decimal("0.110"), unit="kg", max_unit_price=Decimal("14000"))
        RecipeComponent.objects.create(menu=m2, item_name="Buncis", quantity=Decimal("0.050"), unit="kg", max_unit_price=Decimal("15000"))
        RecipeComponent.objects.create(menu=m2, item_name="Cabai Merah", quantity=Decimal("0.012"), unit="kg", max_unit_price=Decimal("48000"))

        m3 = Menu.objects.create(
            kitchen=kitchen,
            menu_name="Paket Telur Balado & Sayur Sop",
            description="Paket hemat bergizi shift malam.",
            is_active=True,
        )
        RecipeComponent.objects.create(menu=m3, item_name="Telur Ayam", quantity=Decimal("0.065"), unit="kg", max_unit_price=Decimal("29500"))
        RecipeComponent.objects.create(menu=m3, item_name="Beras Medium", quantity=Decimal("0.110"), unit="kg", max_unit_price=Decimal("14000"))
        RecipeComponent.objects.create(menu=m3, item_name="Kol Putih", quantity=Decimal("0.050"), unit="kg", max_unit_price=Decimal("10000"))

        today = timezone.localdate()

        # Siklus 1 (Kemarin - Tahap 5 COMPLETED, menampilkan Split-PO + Koreksi Berat Surat Jalan + Rekap Kontrak)
        cycle_done = ProcurementCycle.objects.create(
            kitchen=kitchen,
            menu=m1,
            target_date=today - datetime.timedelta(days=1),
            portions=1000,
            stock_snapshot={str(c1_ayam.id): "15", str(c1_beras.id): "10", str(c1_wortel.id): "5"},
            sourcing_mode=ProcurementCycle.SourcingMode.NETWORK,
            status=ProcurementCycle.Status.SOURCING,
        )
        initiate_sourcing_for_cycle(cycle_done)
        simulate_all_pending_replies(cycle_done, demo_split=True)
        issued_done = issue_purchase_orders_for_cycle(cycle_done)
        for idx, po in enumerate(issued_done):
            if idx == 0 and po.ordered_qty > Decimal("5"):
                # Koreksi berat Surat Jalan (-1.5 kg)
                record_po_receiving(
                    po,
                    outcome="COMPLETED_ADJUSTED",
                    received_qty=po.ordered_qty - Decimal("1.5"),
                    notes="Susut timbangan 1,5 kg disepakati bersama sopir di Surat Jalan.",
                )
            else:
                record_po_receiving(po, outcome="COMPLETED", notes="Diterima segar tepat waktu pukul 04:40 WIB.")

        # Siklus 2 (Hari Ini - Tahap 4 PO_ISSUED, siap diuji QC Surat Jalan & Persetujuan Cadangan)
        cycle_qc = ProcurementCycle.objects.create(
            kitchen=kitchen,
            menu=m2,
            target_date=today,
            portions=800,
            stock_snapshot={},
            sourcing_mode=ProcurementCycle.SourcingMode.CONTRACT,
            status=ProcurementCycle.Status.SOURCING,
        )
        initiate_sourcing_for_cycle(cycle_qc)
        simulate_all_pending_replies(cycle_qc, demo_split=False)
        issued_today = issue_purchase_orders_for_cycle(cycle_qc)
        # Buat 1 PO sudah selesai dan 1 PO lain masih ISSUED menunggu QC Manajer
        if len(issued_today) >= 2:
            record_po_receiving(issued_today[1], outcome="COMPLETED", notes="Beras kontrak diterima sesuai Surat Jalan.")

        # Siklus 3 (Besok - Tahap 3 PENDING_PO_APPROVAL dengan Split-PO siap disetujui Manajer)
        cycle_approval = ProcurementCycle.objects.create(
            kitchen=kitchen,
            menu=m1,
            target_date=today + datetime.timedelta(days=1),
            portions=1000,
            stock_snapshot={str(c1_ayam.id): "15"},
            sourcing_mode=ProcurementCycle.SourcingMode.NETWORK,
            status=ProcurementCycle.Status.SOURCING,
        )
        initiate_sourcing_for_cycle(cycle_approval)
        simulate_all_pending_replies(cycle_approval, demo_split=True)

    return user
