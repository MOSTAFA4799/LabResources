"""Fill an empty database with sample categories, items and stock so the screens have something to show.

Run: py manage.py load_demo_data
Safe to run twice: it does nothing once sample items exist. Delete the sample items from the
Items screen when you start entering your real data.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from inventory import services
from inventory.models import Category, Item, Location, Supplier

CATEGORIES = [("Hematology", "أمراض الدم"), ("Clinical chemistry", "الكيمياء الإكلينيكية"), ("Microbiology", "الأحياء الدقيقة"),
              ("Immunology", "المناعة"), ("General lab supplies", "مستلزمات المعمل العامة"), ("Equipment and tools", "الأجهزة والأدوات")]
LOCATIONS = ["Fridge 1 (2-8 C)", "Freezer -20 C", "Chemical cabinet", "Shelf A", "Bench drawer"]
SUPPLIERS = [("MedLab Supplies", "+20 100 000 0001"), ("Nile Diagnostics", "+20 100 000 0002")]

# code, name, Arabic name, kind, category, unit, minimum, storage, expiry?, lots: (lot, days to expiry or None, qty, location)
ITEMS = [
    ("C-001", "Ethanol 96%", "إيثانول 96%", "chemical", "General lab supplies", "L", 5, "Flammable cabinet", True, [("E2410", 420, 12, "Chemical cabinet")]),
    ("C-002", "Hydrochloric acid 37%", "حمض الهيدروكلوريك 37%", "chemical", "General lab supplies", "L", 2, "Acid cabinet", True, [("HCL77", 600, 1, "Chemical cabinet")]),
    ("C-003", "Sodium hypochlorite 5%", "هيبوكلوريت الصوديوم 5%", "chemical", "General lab supplies", "L", 4, "Cool, dark", True, [("NH551", 25, 6, "Chemical cabinet")]),
    ("C-004", "Methanol HPLC grade", "ميثانول HPLC", "chemical", "Equipment and tools", "L", 2, "Flammable cabinet", True, [("MH930", 300, 3, "Chemical cabinet")]),
    ("R-001", "Glucose reagent", "كاشف الجلوكوز", "reagent", "Clinical chemistry", "mL", 200, "2-8 C", True, [("G2201", 12, 150, "Fridge 1 (2-8 C)"), ("G2190", -3, 40, "Fridge 1 (2-8 C)")]),
    ("R-002", "Creatinine reagent", "كاشف الكرياتينين", "reagent", "Clinical chemistry", "mL", 100, "2-8 C", True, [("CR118", 90, 250, "Fridge 1 (2-8 C)")]),
    ("R-003", "Giemsa stain", "صبغة جيمزا", "reagent", "Hematology", "mL", 250, "Room temperature", True, [("GS045", 200, 500, "Shelf A")]),
    ("R-004", "Gram stain set", "طقم صبغة جرام", "reagent", "Microbiology", "set", 2, "Room temperature", True, [("GM221", 150, 1, "Shelf A")]),
    ("K-001", "HbA1c kit (100 tests)", "كيت السكر التراكمي (100 اختبار)", "kit", "Clinical chemistry", "box", 3, "2-8 C", True, [("H88", 200, 2, "Fridge 1 (2-8 C)")]),
    ("K-002", "CRP latex kit", "كيت CRP", "kit", "Immunology", "box", 2, "2-8 C", True, [("CP310", 45, 4, "Fridge 1 (2-8 C)")]),
    ("K-003", "Hepatitis B rapid test", "اختبار سريع لالتهاب الكبد B", "kit", "Immunology", "box", 5, "Room temperature", True, [("HB772", 8, 3, "Shelf A")]),
    ("S-001", "EDTA tubes 4 mL", "أنابيب EDTA 4 مل", "consumable", "Hematology", "pcs", 200, "Room temperature", True, [("ED908", 360, 1000, "Shelf A")]),
    ("S-002", "Disposable gloves (M)", "قفازات للاستخدام مرة واحدة (M)", "consumable", "General lab supplies", "box", 10, "Room temperature", True, [("GL002", 700, 6, "Shelf A")]),
    ("T-001", "Micropipette 100 uL", "ميكروبيبت 100 ميكرولتر", "tool", "Equipment and tools", "pcs", 0, "", False, [("", None, 3, "Bench drawer")]),
    ("T-002", "Test tube rack", "حامل أنابيب اختبار", "tool", "Equipment and tools", "pcs", 0, "", False, [("", None, 5, "Bench drawer")]),
]


class Command(BaseCommand):
    help = "Add sample categories, items and stock (only when no sample items exist yet)."

    def handle(self, *args, **opts):
        user = get_user_model().objects.filter(is_superuser=True).order_by("id").first()
        if user is None:
            raise CommandError("Create an administrator first: py manage.py createsuperuser")
        if Item.objects.filter(code__in=[i[0] for i in ITEMS]).exists():
            self.stdout.write("Sample items already exist. Nothing added.")
            return
        today = timezone.localdate()
        cats = {n: Category.objects.get_or_create(name=n, defaults={"name_ar": a})[0] for n, a in CATEGORIES}
        locs = {n: Location.objects.get_or_create(name=n)[0] for n in LOCATIONS}
        sups = [Supplier.objects.get_or_create(name=n, defaults={"phone": p})[0] for n, p in SUPPLIERS]
        for n, (code, name, name_ar, kind, cat, unit, minimum, storage, expiry, lots) in enumerate(ITEMS):
            item = Item.objects.create(code=code, name=name, name_ar=name_ar, kind=kind, category=cats[cat], unit=unit,
                                       min_quantity=minimum, storage_note=storage, tracks_expiry=expiry)
            for lot, days, qty, loc in lots:
                services.receive(user=user, item=item, lot_number=lot, expiry_date=today + timedelta(days=days) if days is not None else None,
                                 quantity=qty, location=locs[loc], supplier=sups[n % len(sups)])
        self.stdout.write(self.style.SUCCESS(f"Added {len(ITEMS)} sample items, {len(CATEGORIES)} categories, {len(LOCATIONS)} locations."))
