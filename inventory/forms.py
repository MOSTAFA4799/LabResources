import uuid

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Category, Item, Location, Supplier


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kw):
        super().__init__(format="%Y-%m-%d", **kw)


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ["code", "name", "name_ar", "kind", "category", "unit", "min_quantity", "storage_note", "tracks_expiry", "is_active"]


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "name_ar"]


class LocationForm(forms.ModelForm):
    class Meta:
        model = Location
        fields = ["name", "note"]


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["name", "phone"]


class ReceiveForm(forms.Form):
    item = forms.ModelChoiceField(Item.objects.filter(is_active=True), label=_("Item"))
    lot_number = forms.CharField(label=_("Lot number"), max_length=60, required=False, help_text=_("Leave empty for tools without a lot"))
    expiry_date = forms.DateField(label=_("Expiry date"), required=False, widget=DateInput())
    quantity = forms.DecimalField(label=_("Quantity"), max_digits=12, decimal_places=3, min_value=0.001)
    location = forms.ModelChoiceField(Location.objects.all(), label=_("Location"))
    supplier = forms.ModelChoiceField(Supplier.objects.all(), label=_("Supplier"), required=False)
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


class RemoveForm(forms.Form):
    quantity = forms.DecimalField(label=_("Quantity"), max_digits=12, decimal_places=3, min_value=0.001)
    reason = forms.CharField(label=_("Reason"), max_length=200, required=False)
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


class TransferForm(forms.Form):
    quantity = forms.DecimalField(label=_("Quantity"), max_digits=12, decimal_places=3, min_value=0.001)
    to_location = forms.ModelChoiceField(Location.objects.all(), label=_("Move to"))
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
