"""The only place stock changes. Each call is one transaction that locks the balance row."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import Item, Location, Lot, StockBalance, StockMovement


class StockError(Exception):
    """A rule was broken. The message is safe to show to the user."""


def _positive(quantity):
    quantity = Decimal(quantity)
    if quantity <= 0:
        raise StockError(_("Quantity must be greater than zero."))
    return quantity


def _locked_balance(lot, location):
    StockBalance.objects.get_or_create(lot=lot, location=location)
    return StockBalance.objects.select_for_update().get(lot=lot, location=location)


def _already_done(key):
    return StockMovement.objects.filter(key=key).exists()


@transaction.atomic
def receive(*, user, item, lot_number, expiry_date, quantity, location, supplier=None, key=None):
    quantity = _positive(quantity)
    key = key or uuid.uuid4()
    if _already_done(key):
        return
    if item.tracks_expiry and not expiry_date:
        raise StockError(_("This item needs an expiry date."))
    lot, _created = Lot.objects.get_or_create(
        item=item, lot_number=lot_number.strip() or "N/A",
        defaults={"expiry_date": expiry_date if item.tracks_expiry else None, "supplier": supplier},
    )
    if item.tracks_expiry and lot.expiry_date != expiry_date:
        raise StockError(_("Lot %(lot)s already exists with expiry %(date)s.") % {"lot": lot.lot_number, "date": lot.expiry_date})
    bal = _locked_balance(lot, location)
    bal.quantity += quantity
    bal.save(update_fields=["quantity"])
    try:
        StockMovement.objects.create(lot=lot, location=location, kind=StockMovement.Kind.RECEIVE, delta=quantity, user=user, key=key)
    except IntegrityError:  # two identical submits raced; the first one won
        raise StockError(_("This entry was already saved."))


@transaction.atomic
def remove(*, user, balance_id, quantity, kind, reason="", key=None):
    """Issue or discard. Expired lots cannot be issued, only discarded."""
    quantity = _positive(quantity)
    key = key or uuid.uuid4()
    if _already_done(key):
        return
    bal = StockBalance.objects.select_for_update().select_related("lot", "location").get(pk=balance_id)
    if kind == StockMovement.Kind.ISSUE and bal.lot.is_expired:
        raise StockError(_("This lot has expired. It can only be discarded."))
    if quantity > bal.quantity:
        raise StockError(_("Only %(q)s available.") % {"q": bal.quantity.normalize()})
    if kind == StockMovement.Kind.DISCARD and not reason.strip():
        raise StockError(_("Write a reason for the discard."))
    bal.quantity -= quantity
    bal.save(update_fields=["quantity"])
    StockMovement.objects.create(lot=bal.lot, location=bal.location, kind=kind, delta=-quantity, reason=reason.strip(), user=user, key=key)


@transaction.atomic
def transfer(*, user, balance_id, quantity, to_location, key=None):
    quantity = _positive(quantity)
    key = key or uuid.uuid4()
    if _already_done(key):
        return
    src = StockBalance.objects.select_for_update().select_related("lot", "location").get(pk=balance_id)
    if to_location.pk == src.location_id:
        raise StockError(_("Choose a different location."))
    if quantity > src.quantity:
        raise StockError(_("Only %(q)s available.") % {"q": src.quantity.normalize()})
    src.quantity -= quantity
    src.save(update_fields=["quantity"])
    dst = _locked_balance(src.lot, to_location)
    dst.quantity += quantity
    dst.save(update_fields=["quantity"])
    StockMovement.objects.create(lot=src.lot, location=src.location, kind=StockMovement.Kind.TRANSFER_OUT, delta=-quantity, user=user, key=key)
    StockMovement.objects.create(lot=src.lot, location=to_location, kind=StockMovement.Kind.TRANSFER_IN, delta=quantity, user=user, key=uuid.uuid5(key, "in"))


def usable_quantity(today):
    """Stock that can still be issued: expired lots do not count toward the minimum."""
    return Sum("lots__balances__quantity", filter=Q(lots__expiry_date__isnull=True) | Q(lots__expiry_date__gte=today))


def dashboard_counts(today=None):
    from django.db.models import Q, Sum

    today = today or timezone.localdate()
    held = StockBalance.objects.filter(quantity__gt=0)
    on_hand = Item.objects.filter(is_active=True, min_quantity__gt=0).annotate(total=usable_quantity(today))
    low = sum(1 for i in on_hand if (i.total or 0) < i.min_quantity)
    return {
        "expiring": held.filter(lot__expiry_date__gte=today, lot__expiry_date__lte=today + timedelta(days=30)).count(),
        "expired": held.filter(lot__expiry_date__lt=today).count(),
        "low": low,
    }
