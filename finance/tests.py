from django.test import TestCase


class FinancePageTest(TestCase):
    def test_index_renders_blank_page(self):
        resp = self.client.get("/finance/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Keuangan</h1>")
