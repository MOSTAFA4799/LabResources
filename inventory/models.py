import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Category(models.Model):
    name = models.CharField(_("name"), max_length=120, unique=True)
    name_ar = models.CharField(_("Arabic name"), max_length=120, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Location(models.Model):
    name = models.CharField(_("name"), max_length=120, unique=True)
    note = models.CharField(_("note"), max_length=200, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField(_("name"), max_length=120, unique=True)
    phone = models.CharField(_("phone"), max_length=40, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Item(models.Model):
    class Kind(models.TextChoices):
        CHEMICAL = "chemical", _("Chemical")
        REAGENT = "reagent", _("Reagent")
        KIT = "kit", _("Kit")
        CONSUMABLE = "consumable", _("Consumable")
        TOOL = "tool", _("Tool")

    code = models.CharField(_("code"), max_length=40, unique=True)
    name = models.CharField(_("name"), max_length=200)
    name_ar = models.CharField(_("Arabic name"), max_length=200, blank=True)
    kind = models.CharField(_("type"), max_length=12, choices=Kind.choices, default=Kind.REAGENT)
    category = models.ForeignKey(Category, verbose_name=_("category"), on_delete=models.SET_NULL, null=True, blank=True, related_name="items")
    unit = models.CharField(_("unit"), max_length=20, default="pcs", help_text=_("For example pcs, mL, g, box, test"))
    min_quantity = models.DecimalField(_("minimum quantity"), max_digits=12, decimal_places=3, default=0)
    storage_note = models.CharField(_("storage"), max_length=200, blank=True, help_text=_("For example 2-8 C, dark, dry"))
    tracks_expiry = models.BooleanField(_("has an expiry date"), default=True)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.CheckConstraint(condition=Q(min_quantity__gte=0), name="item_min_quantity_gte_0")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Lot(models.Model):
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="lots")
    lot_number = models.CharField(_("lot number"), max_length=60)
    expiry_date = models.DateField(_("expiry date"), null=True, blank=True)
    received_date = models.DateField(_("received date"), default=timezone.localdate)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = [models.F("expiry_date").asc(nulls_last=True), "lot_number"]
        constraints = [models.UniqueConstraint(fields=["item", "lot_number"], name="lot_unique_per_item")]

    def __str__(self):
        return f"{self.item.code} / {self.lot_number}"

    @property
    def is_expired(self):
        return self.expiry_date is not None and self.expiry_date < timezone.localdate()


class StockBalance(models.Model):
    """Quantity of one lot in one location. Changed only through inventory.services."""

    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="balances")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="balances")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lot", "location"], name="balance_unique_lot_location"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="balance_quantity_gte_0"),
        ]


class StockMovement(models.Model):
    """Append-only history. A correction is a new movement, never an edit."""

    class Kind(models.TextChoices):
        RECEIVE = "receive", _("Received")
        ISSUE = "issue", _("Issued")
        DISCARD = "discard", _("Discarded")
        TRANSFER_OUT = "transfer_out", _("Transferred out")
        TRANSFER_IN = "transfer_in", _("Transferred in")

    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=14, choices=Kind.choices)
    delta = models.DecimalField(max_digits=12, decimal_places=3)  # positive adds stock, negative removes
    reason = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)
    key = models.UUIDField(default=uuid.uuid4, unique=True)  # a repeated submit cannot add a second row

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=~Q(delta=0), name="movement_delta_not_zero")]
