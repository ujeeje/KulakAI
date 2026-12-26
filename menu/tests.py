from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from profiles.models import KitchenProfile, User
from .models import Menu


class MenuModuleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="chef@dapur1.co.id",
            full_name="Chef Andi",
            password="secretpassword",
        )
        self.kitchen = KitchenProfile.objects.create(
            manager=self.user,
            kitchen_name="Dapur Satu",
            address="Cikarang",
            official_whatsapp_number="6281111111",
        )
        self.other_user = User.objects.create_user(
            email="chef@dapur2.co.id",
            full_name="ChefRival",
            password="secretpassword",
        )
        self.other_kitchen = KitchenProfile.objects.create(
            manager=self.other_user,
            kitchen_name="Dapur Dua",
            address="Bekasi",
            official_whatsapp_number="6282222222",
        )
        self.other_menu = Menu.objects.create(
            kitchen=self.other_kitchen,
            menu_name="Menu Rahasia Dapur Dua",
        )
        self.client.force_login(self.user)

    def test_create_update_delete_menu_and_kitchen_isolation(self):
        resp = self.client.post(
            reverse("menu:menu_create"),
            {
                "menu_name": "Paket Ayam Goreng Lengkuas",
                "description": "Menu makan siang",
                "is_active": "on",
                "comp_item_name": ["Ayam Broiler", "Beras Medium"],
                "comp_quantity": ["0.120", "0.110"],
                "comp_unit": ["kg", "kg"],
                "comp_max_unit_price": ["38000", "14000"],
            },
        )
        self.assertEqual(resp.status_code, 302)
        menu = Menu.objects.get(kitchen=self.kitchen, menu_name="Paket Ayam Goreng Lengkuas")
        self.assertEqual(menu.components.count(), 2)
        self.assertEqual(menu.max_budget_per_portion, Decimal("6100.00"))

        # Isolation check: Dapur Satu tidak melihat menu Dapur Dua
        list_resp = self.client.get(reverse("menu:menu_view"))
        self.assertContains(list_resp, "Paket Ayam Goreng Lengkuas")
        self.assertNotContains(list_resp, "Menu Rahasia Dapur Dua")

        # Dapur Satu tidak bisa mengedit menu Dapur Dua (404)
        forbidden = self.client.get(reverse("menu:menu_update", args=[self.other_menu.id]))
        self.assertEqual(forbidden.status_code, 404)

        # Delete unused menu removes it cleanly
        del_resp = self.client.post(reverse("menu:menu_delete", args=[menu.id]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(Menu.objects.filter(pk=menu.id).exists())
