from django.test import TestCase


class ProfilesPageTest(TestCase):
    def test_landing_page_renders(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cdn.tailwindcss.com")
        self.assertContains(resp, "KulakAI")
        self.assertContains(resp, "/procurement/")

    def test_index_renders_blank_page(self):
        resp = self.client.get("/profiles/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Profil</h1>")
