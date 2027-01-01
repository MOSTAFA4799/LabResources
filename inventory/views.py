from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import ProtectedError, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from . import services
from .forms import CategoryForm, ItemForm, LocationForm, ReceiveForm, RemoveForm, SupplierForm, TransferForm
from .models import Category, Item, Location, StockBalance, StockMovement, Supplier


def editor_required(view):
    """Signed in and allowed to change stock (administrator or technician)."""

    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.can_edit_stock:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    return wrapper


@login_required
def item_list(request):
    items = Item.objects.select_related("category").annotate(total=services.usable_quantity(timezone.localdate()))
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    cat = request.GET.get("category", "")
    if q:
        items = items.filter(name__icontains=q) | items.filter(code__icontains=q) | items.filter(name_ar__icontains=q)
    if kind:
        items = items.filter(kind=kind)
    if cat.isdigit():
        items = items.filter(category_id=int(cat))
    rows = [{"item": i, "total": i.total or 0, "low": i.min_quantity > 0 and (i.total or 0) < i.min_quantity} for i in items]
    return render(request, "inventory/item_list.html", {"rows": rows, "q": q, "kind": kind, "kinds": Item.Kind.choices, "cat": cat, "categories": Category.objects.all()})


@login_required
def item_detail(request, pk):
    item = get_object_or_404(Item, pk=pk)
    balances = StockBalance.objects.filter(lot__item=item, quantity__gt=0).select_related("lot", "location")
    moves = StockMovement.objects.filter(lot__item=item).select_related("lot", "location", "user")[:30]
    return render(request, "inventory/item_detail.html", {"item": item, "balances": balances, "moves": moves, "today": timezone.localdate()})


def _simple_form(request, form, title, done_url, delete_url=""):
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Saved."))
        return redirect(done_url)
    return render(request, "inventory/form.html", {"form": form, "title": title, "cancel": done_url, "delete_url": delete_url})


@editor_required
def item_create(request):
    form = ItemForm(request.POST or None)
    return _simple_form(request, form, _("New item"), "inventory:items")


@editor_required
def item_edit(request, pk):
    item = get_object_or_404(Item, pk=pk)
    form = ItemForm(request.POST or None, instance=item)
    return _simple_form(request, form, _("Edit item"), "inventory:items", reverse("inventory:item_delete", args=[item.pk]))


# Small lookup lists share one set of screens: list with add form, edit, delete.
LOOKUPS = {
    "categories": dict(model=Category, form=CategoryForm, title=_("Categories"), cols=("name", "name_ar")),
    "locations": dict(model=Location, form=LocationForm, title=_("Locations"), cols=("name", "note")),
    "suppliers": dict(model=Supplier, form=SupplierForm, title=_("Suppliers"), cols=("name", "phone")),
}


def _lookup(key):
    return LOOKUPS[key]


@login_required
def lookup_list(request, key):
    cfg = _lookup(key)
    form = cfg["form"](request.POST or None) if request.user.can_edit_stock else None
    if request.method == "POST":
        if form is None:
            raise PermissionDenied
        if form.is_valid():
            form.save()
            messages.success(request, _("Saved."))
            return redirect("inventory:" + key)
    objects = [{"obj": o, "cols": [getattr(o, c) for c in cfg["cols"]]} for o in cfg["model"].objects.all()]
    return render(request, "inventory/simple_list.html", {"objects": objects, "form": form, "title": cfg["title"], "key": key})


@editor_required
def lookup_edit(request, key, pk):
    cfg = _lookup(key)
    obj = get_object_or_404(cfg["model"], pk=pk)
    form = cfg["form"](request.POST or None, instance=obj)
    return _simple_form(request, form, _("Edit"), "inventory:" + key, reverse(f"inventory:{key}_delete", args=[obj.pk]))


@editor_required
@require_http_methods(["GET", "POST"])
def lookup_delete(request, key, pk):
    cfg = _lookup(key)
    obj = get_object_or_404(cfg["model"], pk=pk)
    if request.method == "POST":
        try:
            obj.delete()
        except ProtectedError:
            messages.error(request, _("This is used by stock records, so it cannot be deleted."))
        else:
            messages.success(request, _("Deleted."))
        return redirect("inventory:" + key)
    return render(request, "inventory/confirm_delete.html", {"obj": obj, "cancel": "inventory:" + key})


@editor_required
@require_http_methods(["GET", "POST"])
def item_delete(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if request.method == "POST":
        if item.lots.exists():
            messages.error(request, _("This item has stock history, so it cannot be deleted. Mark it inactive instead."))
            return redirect("inventory:item_edit", pk=item.pk)
        item.delete()
        messages.success(request, _("Deleted."))
        return redirect("inventory:items")
    return render(request, "inventory/confirm_delete.html", {"obj": item, "cancel": "inventory:items"})


@login_required
def stock_list(request):
    today = timezone.localdate()
    balances = StockBalance.objects.filter(quantity__gt=0).select_related("lot", "lot__item", "location")
    balances = balances.order_by("lot__expiry_date", "lot__item__name")  # earliest expiry first (FEFO)
    rows = []
    for b in balances:
        d = b.lot.expiry_date
        status = "ok"
        if d and d < today:
            status = "expired"
        elif d and (d - today).days <= 30:
            status = "soon"
        rows.append({"b": b, "status": status, "days": (d - today).days if d else None})
    return render(request, "inventory/stock_list.html", {"rows": rows})


@editor_required
@require_http_methods(["GET", "POST"])
def receive(request):
    form = ReceiveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            services.receive(user=request.user, item=cd["item"], lot_number=cd["lot_number"], expiry_date=cd["expiry_date"],
                             quantity=cd["quantity"], location=cd["location"], supplier=cd["supplier"], key=cd["key"])
        except services.StockError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("Stock received."))
            return redirect("inventory:stock")
    return render(request, "inventory/form.html", {"form": form, "title": _("Receive stock"), "cancel": "inventory:stock", "submit": _("Receive")})


def _move_view(request, pk, kind, title):
    bal = get_object_or_404(StockBalance.objects.select_related("lot", "lot__item", "location"), pk=pk)
    form = RemoveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            services.remove(user=request.user, balance_id=bal.pk, quantity=cd["quantity"], kind=kind, reason=cd["reason"], key=cd["key"])
        except services.StockError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("Saved."))
            return redirect("inventory:stock")
    return render(request, "inventory/move.html", {"form": form, "bal": bal, "title": title, "cancel": "inventory:stock"})


@editor_required
def issue(request, pk):
    return _move_view(request, pk, StockMovement.Kind.ISSUE, _("Issue stock"))


@editor_required
def discard(request, pk):
    return _move_view(request, pk, StockMovement.Kind.DISCARD, _("Discard stock"))


@editor_required
def transfer(request, pk):
    bal = get_object_or_404(StockBalance.objects.select_related("lot", "lot__item", "location"), pk=pk)
    form = TransferForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            services.transfer(user=request.user, balance_id=bal.pk, quantity=cd["quantity"], to_location=cd["to_location"], key=cd["key"])
        except services.StockError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("Saved."))
            return redirect("inventory:stock")
    return render(request, "inventory/move.html", {"form": form, "bal": bal, "title": _("Move stock"), "cancel": "inventory:stock"})
