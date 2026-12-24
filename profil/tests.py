from django.test import TestCase


class ProfilPageTest(TestCase):
    def test_landing_page_renders(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cdn.tailwindcss.com")
        self.assertContains(resp, "KulakAI")
        self.assertContains(resp, "/pengadaan/")

    def test_index_renders_blank_page(self):
        resp = self.client.get("/profil/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Profil</h1>")
