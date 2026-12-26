from django.test import TestCase
from django.urls import reverse
from profiles.models import KitchenProfile, User
from .models import Supplier, commodity_matches_item
from .services import provision_verified_suppliers_for_kitchen


class SuppliersModuleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="mgr@dapurmitra.co.id",
            full_name="Manajer Mitra",
            password="secretpassword",
        )
        self.kitchen = KitchenProfile.objects.create(
            manager=self.user,
            kitchen_name="Dapur Mitra",
            address="Cibitung",
            official_whatsapp_number="62812345678",
        )
        provision_verified_suppliers_for_kitchen(self.kitchen)
        self.client.force_login(self.user)

    def test_indonesian_commodity_matcher_prevents_false_positives(self):
        self.assertTrue(commodity_matches_item("Ayam Broiler", "Ayam Broiler"))
        self.assertTrue(commodity_matches_item("Ayam Broiler", "Dada Ayam Broiler"))
        self.assertFalse(commodity_matches_item("Ayam Broiler", "Bayam"))
        self.assertFalse(commodity_matches_item("Telur Ayam", "Ayam Broiler"))
        self.assertFalse(commodity_matches_item("Bawang Merah", "Bawang Putih"))
        self.assertTrue(commodity_matches_item("Beras Medium", "Beras"))

    def test_supplier_status_contract_update_appears_in_partner_list(self):
        # Sebelum transaksi / kontrak, daftar mitra aktif kosong meskipun jaringan siaga ada
        dash_initial = self.client.get(reverse("suppliers:supplier_view"))
        self.assertEqual(dash_initial.status_code, 200)
        self.assertEqual(len(dash_initial.context["suppliers"]), 0)

        sup = Supplier.objects.filter(kitchen=self.kitchen, supplier_name__icontains="Sumber Pangan").first()
        upd = self.client.post(
            reverse("suppliers:supplier_status_update", args=[sup.id]),
            {
                "status": "CONTRACT",
                "contract_price_0": "13200",
            },
        )
        self.assertEqual(upd.status_code, 302)
        sup.refresh_from_db()
        self.assertEqual(sup.status, Supplier.Status.CONTRACT)
        self.assertEqual(sup.get_contract_price("Beras Medium"), 13200)

        dash_after = self.client.get(reverse("suppliers:supplier_view") + "?status=CONTRACT")
        self.assertEqual(len(dash_after.context["suppliers"]), 1)
