import threading
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from . import services
from .models import Item, Location, StockBalance, StockMovement


def make_user(name="tech", role=User.Role.TECHNICIAN):
    return User.objects.create_user(name, password="a-long-test-password-1", role=role)


def make_item(**kw):
    defaults = dict(code="R1", name="Glucose reagent", kind=Item.Kind.REAGENT, unit="mL", min_quantity=10)
    defaults.update(kw)
    return Item.objects.create(**defaults)


class ServiceTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.item = make_item()
        self.fridge = Location.objects.create(name="Fridge 1")
        self.shelf = Location.objects.create(name="Shelf A")
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def receive(self, qty=20, lot="L1", expiry=None, key=None):
        services.receive(user=self.user, item=self.item, lot_number=lot, expiry_date=expiry or self.tomorrow,
                         quantity=qty, location=self.fridge, key=key)
        return StockBalance.objects.get(lot__lot_number=lot, location=self.fridge)

    def test_receive_adds_stock_and_history(self):
        bal = self.receive()
        self.assertEqual(bal.quantity, Decimal("20"))
        self.assertEqual(StockMovement.objects.get().delta, Decimal("20"))

    def test_same_submit_twice_saves_once(self):
        key = uuid.uuid4()
        self.receive(key=key)
        self.receive(key=key)
        self.assertEqual(StockBalance.objects.get().quantity, Decimal("20"))
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_cannot_issue_more_than_available(self):
        bal = self.receive(5)
        with self.assertRaises(services.StockError):
            services.remove(user=self.user, balance_id=bal.pk, quantity=6, kind=StockMovement.Kind.ISSUE)
        bal.refresh_from_db()
        self.assertEqual(bal.quantity, Decimal("5"))

    def test_expired_lot_cannot_be_issued_but_can_be_discarded(self):
        bal = self.receive(5, expiry=timezone.localdate() - timedelta(days=1))
        with self.assertRaises(services.StockError):
            services.remove(user=self.user, balance_id=bal.pk, quantity=1, kind=StockMovement.Kind.ISSUE)
        with self.assertRaises(services.StockError):  # a discard needs a reason
            services.remove(user=self.user, balance_id=bal.pk, quantity=1, kind=StockMovement.Kind.DISCARD)
        services.remove(user=self.user, balance_id=bal.pk, quantity=5, kind=StockMovement.Kind.DISCARD, reason="expired")
        bal.refresh_from_db()
        self.assertEqual(bal.quantity, 0)

    def test_item_with_expiry_requires_date_and_lot_dates_must_match(self):
        with self.assertRaises(services.StockError):
            services.receive(user=self.user, item=self.item, lot_number="X", expiry_date=None, quantity=1, location=self.fridge)
        self.receive(lot="L1")
        with self.assertRaises(services.StockError):
            self.receive(lot="L1", expiry=self.tomorrow + timedelta(days=5))

    def test_transfer_moves_quantity_and_writes_two_rows(self):
        bal = self.receive(10)
        services.transfer(user=self.user, balance_id=bal.pk, quantity=4, to_location=self.shelf)
        self.assertEqual(StockBalance.objects.get(location=self.fridge).quantity, Decimal("6"))
        self.assertEqual(StockBalance.objects.get(location=self.shelf).quantity, Decimal("4"))
        self.assertEqual(StockMovement.objects.filter(kind__startswith="transfer").count(), 2)

    def test_database_rejects_negative_balance(self):
        from django.db import IntegrityError, transaction

        bal = self.receive(1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockBalance.objects.filter(pk=bal.pk).update(quantity=-1)

    def test_tool_without_expiry_and_lot(self):
        tool = make_item(code="T1", name="Pipette", kind=Item.Kind.TOOL, tracks_expiry=False, min_quantity=0)
        services.receive(user=self.user, item=tool, lot_number="", expiry_date=None, quantity=2, location=self.shelf)
        self.assertEqual(StockBalance.objects.get(lot__item=tool).lot.lot_number, "N/A")

    def test_dashboard_counts(self):
        self.receive(5, lot="SOON", expiry=timezone.localdate() + timedelta(days=10))
        self.receive(5, lot="OLD", expiry=timezone.localdate() - timedelta(days=2))
        c = services.dashboard_counts()
        self.assertEqual((c["expiring"], c["expired"], c["low"]), (1, 1, 1))  # only 5 usable (the other 5 expired) against a minimum of 10


class ConcurrencyTests(TransactionTestCase):
    def test_two_simultaneous_issues_never_go_negative(self):
        if connection.vendor == "sqlite":
            self.skipTest("Row locks need PostgreSQL; SQLite serializes writers.")
        user = make_user()
        item = make_item()
        loc = Location.objects.create(name="F")
        services.receive(user=user, item=item, lot_number="L", expiry_date=timezone.localdate() + timedelta(days=9), quantity=5, location=loc)
        bal = StockBalance.objects.get()
        errors = []

        def go():
            try:
                services.remove(user=user, balance_id=bal.pk, quantity=4, kind=StockMovement.Kind.ISSUE)
            except services.StockError as e:
                errors.append(e)
            finally:
                connection.close()

        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        bal.refresh_from_db()
        self.assertEqual((bal.quantity, len(errors)), (Decimal("1"), 1))


class ViewTests(TestCase):
    def setUp(self):
        self.tech, self.viewer = make_user(), make_user("view", User.Role.VIEWER)
        self.item = make_item()
        self.loc = Location.objects.create(name="Fridge 1")

    def test_pages_need_login(self):
        for name in ("inventory:items", "inventory:stock", "inventory:receive", "inventory:locations"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_viewer_can_read_but_not_change(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("inventory:items")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inventory:receive")).status_code, 403)
        self.assertEqual(self.client.post(reverse("inventory:item_new"), {"code": "X", "name": "X"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("inventory:locations"), {"name": "Z"}).status_code, 403)
        self.assertFalse(Location.objects.filter(name="Z").exists())

    def test_receive_flow_in_both_languages(self):
        self.client.force_login(self.tech)
        r = self.client.post(reverse("inventory:receive"), {
            "item": self.item.pk, "lot_number": "A1", "expiry_date": str(timezone.localdate() + timedelta(days=90)),
            "quantity": "12", "location": self.loc.pk, "key": str(uuid.uuid4())})
        self.assertRedirects(r, reverse("inventory:stock"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("inventory:stock")), "Glucose reagent")
        self.assertContains(self.client.get("/ar/stock/"), 'dir="rtl"')
        self.assertContains(self.client.get("/ar/items/"), "الأصناف")

    def test_add_item_and_location(self):
        self.client.force_login(self.tech)
        r = self.client.post(reverse("inventory:item_new"), {"code": "K1", "name": "HbA1c kit", "kind": "kit", "unit": "box", "min_quantity": "2", "tracks_expiry": "on", "is_active": "on"})
        self.assertRedirects(r, reverse("inventory:items"), fetch_redirect_response=False)
        self.assertTrue(Item.objects.filter(code="K1", kind="kit").exists())


class CrudTests(TestCase):
    def setUp(self):
        self.tech, self.viewer = make_user(), make_user("view", User.Role.VIEWER)
        self.client.force_login(self.tech)

    def test_category_create_edit_delete_and_item_keeps_working(self):
        from .models import Category

        self.client.post(reverse("inventory:categories"), {"name": "Hematology", "name_ar": "أمراض الدم"})
        cat = Category.objects.get(name="Hematology")
        self.client.post(reverse("inventory:categories_edit", args=[cat.pk]), {"name": "Haematology", "name_ar": ""})
        cat.refresh_from_db()
        self.assertEqual(cat.name, "Haematology")
        item = make_item(category=cat)
        self.assertContains(self.client.get(reverse("inventory:items") + f"?category={cat.pk}"), item.name)
        self.client.post(reverse("inventory:categories_delete", args=[cat.pk]))
        item.refresh_from_db()
        self.assertIsNone(item.category)  # the item stays, uncategorised

    def test_location_with_stock_cannot_be_deleted(self):
        item, loc = make_item(), Location.objects.create(name="Fridge")
        services.receive(user=self.tech, item=item, lot_number="L", expiry_date=timezone.localdate() + timedelta(days=5), quantity=1, location=loc)
        r = self.client.post(reverse("inventory:locations_delete", args=[loc.pk]), follow=True)
        self.assertTrue(Location.objects.filter(pk=loc.pk).exists())
        self.assertContains(r, "cannot be deleted")

    def test_item_delete_rules(self):
        fresh = make_item(code="N1", name="Fresh")
        self.client.post(reverse("inventory:item_delete", args=[fresh.pk]))
        self.assertFalse(Item.objects.filter(pk=fresh.pk).exists())
        used, loc = make_item(code="U1", name="Used"), Location.objects.create(name="F")
        services.receive(user=self.tech, item=used, lot_number="L", expiry_date=timezone.localdate() + timedelta(days=5), quantity=1, location=loc)
        self.client.post(reverse("inventory:item_delete", args=[used.pk]))
        self.assertTrue(Item.objects.filter(pk=used.pk).exists())

    def test_viewer_cannot_edit_or_delete(self):
        self.client.force_login(self.viewer)
        item = make_item()
        self.assertEqual(self.client.post(reverse("inventory:item_delete", args=[item.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:item_edit", args=[item.pk])).status_code, 403)
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())

    def test_movements_are_not_editable_in_admin(self):
        from inventory.admin import MovementAdmin
        from django.contrib import admin

        ma = MovementAdmin(StockMovement, admin.site)
        self.assertFalse(ma.has_change_permission(None) or ma.has_delete_permission(None) or ma.has_add_permission(None))


class CspTests(TestCase):
    def test_pages_have_no_inline_style_attributes(self):
        """The policy blocks inline styles, so a style="" would silently not apply."""
        import re

        tech = make_user()
        self.client.force_login(tech)
        item, loc = make_item(), Location.objects.create(name="F")
        services.receive(user=tech, item=item, lot_number="OLD", expiry_date=timezone.localdate() - timedelta(days=2), quantity=1, location=loc)
        for url in ("/en/stock/", f"/en/items/{item.pk}/", "/en/items/", f"/en/items/{item.pk}/edit/", f"/en/items/{item.pk}/delete/", "/en/locations/"):
            html = self.client.get(url).content.decode()
            self.assertIsNone(re.search(r"<[^>]+\sstyle=", html), url)


class DemoDataTests(TestCase):
    def test_demo_loader_needs_admin_and_is_safe_to_repeat(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("load_demo_data")
        User.objects.create_superuser("boss", password="a-long-test-password-1")
        call_command("load_demo_data", stdout=__import__("io").StringIO())
        n = Item.objects.count()
        self.assertGreater(n, 10)
        call_command("load_demo_data", stdout=__import__("io").StringIO())
        self.assertEqual(Item.objects.count(), n)
        self.assertEqual(services.dashboard_counts()["expired"], 1)  # the sample expired glucose lot


class UsableStockTests(TestCase):
    def test_expired_stock_does_not_count_toward_minimum(self):
        user, item, loc = make_user(), make_item(min_quantity=10), Location.objects.create(name="F")
        services.receive(user=user, item=item, lot_number="OLD", expiry_date=timezone.localdate() - timedelta(days=1), quantity=50, location=loc)
        self.assertEqual(services.dashboard_counts()["low"], 1)
        services.receive(user=user, item=item, lot_number="NEW", expiry_date=timezone.localdate() + timedelta(days=60), quantity=10, location=loc)
        self.assertEqual(services.dashboard_counts()["low"], 0)
