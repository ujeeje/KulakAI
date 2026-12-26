import datetime
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from finance.models import Invoice
from menu.models import Menu, RecipeComponent
from profiles.models import KitchenProfile, User
from suppliers.models import Supplier
from .models import ProcurementCycle, PurchaseOrder, SupplierOffer


class ProcurementWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="ops@dapurops.co.id",
            full_name="Manajer Operasional",
            password="secretpassword",
        )
        self.kitchen = KitchenProfile.objects.create(
            manager=self.user,
            kitchen_name="Dapur Operasional",
            address="Jababeka Cikarang",
            daily_portion_capacity=1000,
            official_whatsapp_number="628120000999",
            preferred_va_bank="BCA",
        )
        # 3 pemasok Ayam Broiler untuk menguji Split-PO + Pemasok Cadangan
        self.s1 = Supplier.objects.create(
            kitchen=self.kitchen,
            supplier_name="Ayam Lapak A",
            contact_name="Pak A",
            whatsapp_number="628101",
            area="Cikarang",
            commodities="Ayam Broiler",
            reputation_score=Decimal("98.0"),
        )
        self.s2 = Supplier.objects.create(
            kitchen=self.kitchen,
            supplier_name="Ayam Lapak B",
            contact_name="Pak B",
            whatsapp_number="628102",
            area="Cibitung",
            commodities="Ayam Broiler",
            reputation_score=Decimal("95.0"),
        )
        self.s3 = Supplier.objects.create(
            kitchen=self.kitchen,
            supplier_name="Ayam Cadangan C",
            contact_name="Pak C",
            whatsapp_number="628103",
            area="Tambun",
            commodities="Ayam Broiler",
            reputation_score=Decimal("91.0"),
        )

        self.menu = Menu.objects.create(kitchen=self.kitchen, menu_name="Paket Ayam Spesial")
        self.comp_ayam = RecipeComponent.objects.create(
            menu=self.menu,
            item_name="Ayam Broiler",
            quantity=Decimal("0.115"),
            unit="kg",
            max_unit_price=Decimal("39000"),
        )
        self.client.force_login(self.user)

    def test_full_5_stage_split_po_surat_jalan_adjustment_and_backup_flow(self):
        # TAHAP 1: Buat pengadaan 1.000 porsi (kotor 115 kg - sisa stok 15 kg = bersih 100 kg)
        target_dt = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        resp = self.client.post(
            reverse("procurement:cycle_create"),
            {
                "menu_id": str(self.menu.id),
                "portions": "1000",
                "target_date": target_dt,
                "sourcing_mode": "NETWORK",
                f"stock_{self.comp_ayam.id}": "15",
            },
        )
        self.assertEqual(resp.status_code, 302)
        cycle = ProcurementCycle.objects.get(kitchen=self.kitchen)
        self.assertEqual(cycle.status, ProcurementCycle.Status.SOURCING)

        offers = list(cycle.offers.order_by("-supplier__reputation_score"))
        self.assertEqual(len(offers), 3)
        self.assertEqual(offers[0].requested_qty, Decimal("100.000"))

        # TAHAP 2: Balasan WA parsial -> S1 sanggup 60 kg @ 36.500, S2 sanggup 50 kg @ 37.500, S3 timeout
        self.client.post(
            reverse("procurement:offer_action", args=[cycle.id]),
            {
                "action": "reply_single",
                "offer_id": str(offers[0].id),
                "available_qty": "60",
                "unit_price": "36500",
                "shipping_fee": "0",
            },
        )
        self.client.post(
            reverse("procurement:offer_action", args=[cycle.id]),
            {
                "action": "reply_single",
                "offer_id": str(offers[1].id),
                "available_qty": "50",
                "unit_price": "37500",
                "shipping_fee": "0",
            },
        )
        self.client.post(
            reverse("procurement:offer_action", args=[cycle.id]),
            {
                "action": "timeout",
                "offer_id": str(offers[2].id),
            },
        )

        cycle.refresh_from_db()
        # Kebutuhan 100 kg tertutup penuh oleh Split-PO (60 kg + 40 kg) dan di bawah plafon 39.000 -> Tahap 3
        self.assertEqual(cycle.status, ProcurementCycle.Status.PENDING_PO_APPROVAL)
        offers[0].refresh_from_db()
        offers[1].refresh_from_db()
        self.assertEqual(offers[0].allocated_qty, Decimal("60.000"))
        self.assertEqual(offers[1].allocated_qty, Decimal("40.000"))

        # TAHAP 3: Manajer menyetujui penerbitan Split-PO (2 PO terbit)
        self.client.post(
            reverse("procurement:po_approve", args=[cycle.id]),
            {"decision": "approve"},
        )
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, ProcurementCycle.Status.PO_ISSUED)
        pos = list(cycle.purchase_orders.order_by("-ordered_qty"))
        self.assertEqual(len(pos), 2)
        po_60, po_40 = pos[0], pos[1]

        # TAHAP 4A: PO pertama (60 kg @ 36.500 = 2.190.000) datang 58 kg -> Koreksi Berat Surat Jalan (-2 kg = -73.000)
        self.client.post(
            reverse("procurement:po_receive", args=[po_60.id]),
            {
                "outcome": "COMPLETED_ADJUSTED",
                "received_qty": "58",
                "receiving_notes": "Susut 2 kg disepakati sopir di Surat Jalan",
            },
        )
        po_60.refresh_from_db()
        self.assertEqual(po_60.status, PurchaseOrder.Status.COMPLETED_ADJUSTED)
        self.assertEqual(po_60.deduction_amount, Decimal("73000.00"))
        self.assertEqual(po_60.net_amount, Decimal("2117000.00"))

        inv_60 = Invoice.objects.get(purchase_order=po_60)
        self.assertEqual(inv_60.net_amount, Decimal("2117000.00"))
        self.assertEqual(inv_60.status, Invoice.Status.UNPAID)

        # TAHAP 4B: PO kedua (40 kg dari S2) ditolak saat QC fisik -> skor S2 turun & masuk PENDING_BACKUP_APPROVAL
        old_score_s2 = self.s2.reputation_score
        self.client.post(
            reverse("procurement:po_receive", args=[po_40.id]),
            {
                "outcome": "REJECTED",
                "receiving_notes": "Ayam tidak segar, dibawa balik sopir",
            },
        )
        po_40.refresh_from_db()
        self.s2.refresh_from_db()
        self.assertLess(self.s2.reputation_score, old_score_s2)
        self.assertEqual(po_40.status, PurchaseOrder.Status.PENDING_BACKUP_APPROVAL)
        self.assertIsNotNone(po_40.proposed_backup_supplier)

        # Manajer menyetujui pemasok cadangan -> PO lama CANCELLED, PO cadangan baru ISSUED
        backup_resp = self.client.post(
            reverse("procurement:backup_approve", args=[po_40.id]),
            {"decision": "approve"},
        )
        self.assertEqual(backup_resp.status_code, 302)
        po_40.refresh_from_db()
        self.assertEqual(po_40.status, PurchaseOrder.Status.CANCELLED)

        backup_po = cycle.purchase_orders.get(is_backup=True)
        self.assertEqual(backup_po.status, PurchaseOrder.Status.ISSUED)

        # PO cadangan tiba sesuai Surat Jalan (1 klik COMPLETED) -> Siklus otomatis naik ke TAHAP 5 COMPLETED
        self.client.post(
            reverse("procurement:po_receive", args=[backup_po.id]),
            {"outcome": "COMPLETED"},
        )
        backup_po.refresh_from_db()
        cycle.refresh_from_db()
        self.assertEqual(backup_po.status, PurchaseOrder.Status.COMPLETED)
        self.assertEqual(cycle.status, ProcurementCycle.Status.COMPLETED)
        self.assertEqual(Invoice.objects.filter(kitchen=self.kitchen).count(), 2)


