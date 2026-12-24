from django.test import TestCase


class ProcurementPageTest(TestCase):
    def test_index_renders_blank_page(self):
        resp = self.client.get("/procurement/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cdn.tailwindcss.com")
        self.assertContains(resp, ">Pengadaan</h1>")
