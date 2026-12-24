from django.test import TestCase


class MenuPageTest(TestCase):
    def test_index_renders_blank_page(self):
        resp = self.client.get("/menu/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Penyusunan Menu</h1>")
