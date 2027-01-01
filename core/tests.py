from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class AccessTests(TestCase):
    def setUp(self):
        self.tech = User.objects.create_user("tech", password="a-long-test-password-1", role=User.Role.TECHNICIAN)
        self.viewer = User.objects.create_user("view", password="a-long-test-password-1")

    def test_dashboard_requires_login(self):
        r = self.client.get("/en/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/en/accounts/login/", r["Location"])

    def test_login_then_dashboard_in_both_languages(self):
        self.client.force_login(self.tech)
        en = self.client.get("/en/")
        self.assertContains(en, 'dir="ltr"')
        self.assertContains(en, "Expiring in 30 days")
        self.assertContains(en, "data-theme-toggle")
        ar = self.client.get("/ar/")
        self.assertContains(ar, 'dir="rtl"')
        self.assertContains(ar, "تنتهي صلاحيتها")

    def test_login_page_is_public(self):
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)

    def test_roles(self):
        self.assertTrue(self.tech.can_edit_stock)
        self.assertFalse(self.viewer.can_edit_stock)

    def test_healthz(self):
        self.assertEqual(self.client.get("/healthz").content, b"ok")

    def test_no_inline_scripts(self):
        self.client.force_login(self.tech)
        self.assertNotRegex(self.client.get("/en/").content.decode(), r"<script(?![^>]*\bsrc=)")


class LoginFlowTests(TestCase):
    def test_real_login_with_axes_and_lockout(self):
        User.objects.create_user("tech", password="a-long-test-password-1")
        url = reverse("accounts:login")
        r = self.client.post(url, {"username": "tech", "password": "a-long-test-password-1"})
        self.assertRedirects(r, "/en/", fetch_redirect_response=False)
        self.client.post(reverse("accounts:logout"))
        for _ in range(5):
            self.client.post(url, {"username": "tech", "password": "wrong"})
        r = self.client.post(url, {"username": "tech", "password": "a-long-test-password-1"})
        self.assertEqual(r.status_code, 429)  # locked out after 5 failures


class GreetingTests(TestCase):
    def test_dashboard_shows_full_name_when_set(self):
        u = User.objects.create_user("dr.m", password="a-long-test-password-1", first_name="Dr. Mostafa", last_name="Shhata")
        self.client.force_login(u)
        self.assertContains(self.client.get("/en/"), "Signed in as Dr. Mostafa Shhata")
