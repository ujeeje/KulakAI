from django.test import TestCase


class PengadaanPageTest(TestCase):
    def test_index_renders_blank_page(self):
        resp = self.client.get("/pengadaan/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cdn.tailwindcss.com")
        self.assertContains(resp, ">Pengadaan</h1>")
