from django.test import TestCase


class SuppliersPageTest(TestCase):
    def test_index_renders_blank_page(self):
        resp = self.client.get("/suppliers/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Daftar Pemasok</h1>")
