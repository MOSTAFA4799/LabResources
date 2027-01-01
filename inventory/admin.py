from django.contrib import admin

from .models import Category, Item, Location, Lot, StockBalance, StockMovement, Supplier

admin.site.register([Category, Item, Location, Supplier, Lot])


@admin.register(StockBalance)
class BalanceAdmin(admin.ModelAdmin):
    """Read-only: quantities change only through the app so the history stays complete."""

    list_display = ("lot", "location", "quantity")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockMovement)
class MovementAdmin(BalanceAdmin):
    list_display = ("created_at", "lot", "location", "kind", "delta", "user")
