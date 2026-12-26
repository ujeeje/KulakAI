from django.test import TestCase
from django.urls import reverse
from suppliers.models import Supplier
from .models import KitchenProfile, User


class ProfilesModuleTests(TestCase):
    def test_landing_page_renders_without_old_jargon(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "KulakAI")
        self.assertContains(resp, "Split-PO")
        self.assertContains(resp, "Surat Jalan")
        self.assertNotContains(resp, "HITL")

    def test_guest_redirected_to_login(self):
        resp = self.client.get(reverse("profiles:profile_view"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/profiles/login/", resp["Location"])

    def test_register_creates_user_kitchen_and_network_suppliers(self):
        resp = self.client.post(
            reverse("profiles:register"),
            {
                "full_name": "Budi Santoso",
                "email": "budi@dapursehat.co.id",
                "password": "password123",
                "password_confirm": "password123",
                "kitchen_name": "Dapur Sehat Jababeka",
                "official_whatsapp_number": "6281211112222",
                "daily_portion_capacity": "1200",
                "rfq_timeout_minutes": "60",
                "delivery_deadline": "05:30",
                "preferred_va_bank": "MANDIRI",
                "address": "Jl. Industri Jababeka No. 10, Cikarang",
            },
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(email="budi@dapursehat.co.id")
        kitchen = KitchenProfile.objects.get(manager=user)
        self.assertEqual(kitchen.kitchen_name, "Dapur Sehat Jababeka")
        self.assertEqual(kitchen.preferred_va_bank, "MANDIRI")
        self.assertGreaterEqual(Supplier.objects.filter(kitchen=kitchen).count(), 8)

    def test_demo_instant_login_and_profile_update(self):
        resp = self.client.post(reverse("profiles:login"), {"demo_login": "1"})
        self.assertEqual(resp.status_code, 302)
        dash = self.client.get(reverse("profiles:profile_view"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "Katering Berkah Cikarang")

        upd = self.client.post(
            reverse("profiles:profile_update"),
            {
                "full_name": "Rizal Mahendra Updated",
                "email": "manajer@berkahcikarang.co.id",
                "kitchen_name": "Katering Berkah Cikarang Utama",
                "official_whatsapp_number": "6281299990000",
                "daily_portion_capacity": "1500",
                "rfq_timeout_minutes": "75",
                "delivery_deadline": "04:45",
                "preferred_va_bank": "BRI",
                "address": "Kawasan Jababeka II, Cikarang",
            },
        )
        self.assertEqual(upd.status_code, 302)
        kitchen = KitchenProfile.objects.get(manager__email="manajer@berkahcikarang.co.id")
        self.assertEqual(kitchen.daily_portion_capacity, 1500)
        self.assertEqual(kitchen.preferred_va_bank, "BRI")

    def test_session_cookie_issued_with_httponly(self):
        resp = self.client.post(reverse("profiles:login"), {"demo_login": "1"})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("kulakai_sessionid", self.client.cookies)
        cookie = self.client.cookies["kulakai_sessionid"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")

    def test_health_check_endpoint(self):
        resp = self.client.get(reverse("health_check"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "database": "ok"})
        self.assertIn("no-cache", resp.headers.get("Cache-Control", ""))
