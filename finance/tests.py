import datetime
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from menu.models import Menu, RecipeComponent
from procurement.models import ProcurementCycle, PurchaseOrder
from profiles.models import KitchenProfile, User
from suppliers.models import Supplier
from .models import Invoice


class FinanceModuleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="fin@dapurfin.co.id",
            full_name="Manajer Keuangan",
            password="secretpassword",
        )
        self.kitchen = KitchenProfile.objects.create(
            manager=self.user,
            kitchen_name="Dapur Fin",
            address="Cikarang",
            official_whatsapp_number="62813998877",
            preferred_va_bank="BCA",
        )
        self.sup_reg = Supplier.objects.create(
            kitchen=self.kitchen,
            supplier_name="CV Sayur Reguler",
            contact_name="Pak Reg",
            whatsapp_number="62811001",
            area="Cibitung",
            commodities="Wortel",
            status=Supplier.Status.REGULAR,
        )
        self.sup_con = Supplier.objects.create(
            kitchen=self.kitchen,
            supplier_name="PB Beras Kontrak",
            contact_name="Pak Kon",
            whatsapp_number="62811002",
            area="Karawang",
            commodities="Beras Medium",
            status=Supplier.Status.CONTRACT,
        )
        self.client.force_login(self.user)

    def test_single_va_and_monthly_recap_batch_payment(self):
        inv_va = Invoice.objects.create(
            kitchen=self.kitchen,
            supplier=self.sup_reg,
            invoice_type=Invoice.InvoiceType.PER_DELIVERY,
            billing_period="2026-12",
            description="Wortel 50 kg",
            gross_amount=Decimal("600000"),
            deduction_amount=Decimal("24000"),
            net_amount=Decimal("576000"),
            va_number="BCA 880101234567890",
            status=Invoice.Status.UNPAID,
        )
        r1 = Invoice.objects.create(
            kitchen=self.kitchen,
            supplier=self.sup_con,
            invoice_type=Invoice.InvoiceType.MONTHLY_CONTRACT,
            billing_period="2026-12",
            description="Beras Medium 100 kg (Kirim 1)",
            gross_amount=Decimal("1320000"),
            net_amount=Decimal("1320000"),
            status=Invoice.Status.IN_RECAP,
        )
        r2 = Invoice.objects.create(
            kitchen=self.kitchen,
            supplier=self.sup_con,
            invoice_type=Invoice.InvoiceType.MONTHLY_CONTRACT,
            billing_period="2026-12",
            description="Beras Medium 100 kg (Kirim 2)",
            gross_amount=Decimal("1320000"),
            net_amount=Decimal("1320000"),
            status=Invoice.Status.IN_RECAP,
        )

        # Pay single VA
        self.client.post(reverse("finance:invoice_pay"), {"invoice_id": str(inv_va.id)})
        inv_va.refresh_from_db()
        self.assertEqual(inv_va.status, Invoice.Status.PAID)

        # Pay monthly contract group in 1 batch -> unified VA number across all invoices
        self.client.post(
            reverse("finance:invoice_pay"),
            {"supplier_id": str(self.sup_con.id), "billing_period": "2026-12"},
        )
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.status, Invoice.Status.PAID)
        self.assertEqual(r2.status, Invoice.Status.PAID)
        self.assertTrue(r1.va_number.startswith("BCA "))
        self.assertEqual(r1.va_number, r2.va_number)

    def test_emergency_invoice_closes_emergency_manual_po_and_cycle(self):
        menu = Menu.objects.create(kitchen=self.kitchen, menu_name="Menu Darurat")
        comp = RecipeComponent.objects.create(
            menu=menu, item_name="Cabai Merah", quantity=Decimal("0.02"), unit="kg", max_unit_price=Decimal("50000")
        )
        cycle = ProcurementCycle.objects.create(
            kitchen=self.kitchen,
            menu=menu,
            target_date=datetime.date(2026, 12, 26),
            portions=500,
            status=ProcurementCycle.Status.PO_ISSUED,
        )
        po = PurchaseOrder.objects.create(
            cycle=cycle,
            recipe_component=comp,
            item_name="Cabai Merah",
            unit="kg",
            supplier=self.sup_reg,
            po_number="PO-20261226-999",
            ordered_qty=Decimal("10"),
            agreed_unit_price=Decimal("48000"),
            status=PurchaseOrder.Status.EMERGENCY_MANUAL,
        )

        resp = self.client.post(
            reverse("finance:invoice_create"),
            {
                "po_id": str(po.id),
                "billing_period": "2026-12",
                "description": "Beli tunai Cabai Merah 10 kg di Pasar Cikarang",
                "gross_amount": "510000",
            },
        )
        self.assertEqual(resp.status_code, 302)
        po.refresh_from_db()
        cycle.refresh_from_db()
        self.assertEqual(po.status, PurchaseOrder.Status.COMPLETED)
        self.assertEqual(cycle.status, ProcurementCycle.Status.COMPLETED)
