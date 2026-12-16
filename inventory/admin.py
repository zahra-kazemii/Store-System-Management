from django.contrib import admin

from .models import StockMovement, StockTake, StockTakeItem


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """Read-only admin: movements are history and must never be edited."""

    list_display = ('product', 'movement_type', 'quantity', 'balance_after', 'created_by', 'created_at')
    list_filter = ('movement_type',)
    search_fields = ('product__name', 'product__barcode')
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class StockTakeItemInline(admin.TabularInline):
    model = StockTakeItem
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(StockTake)
class StockTakeAdmin(admin.ModelAdmin):
    """Read-only admin: stocktakes are managed from the app's own pages."""

    list_display = ('id', 'status', 'created_by', 'created_at', 'approved_by', 'approved_at')
    list_filter = ('status',)
    date_hierarchy = 'created_at'
    inlines = (StockTakeItemInline,)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockTakeItem)
class StockTakeItemAdmin(admin.ModelAdmin):
    """Read-only admin: lines belong to a stocktake and are not edited here."""

    list_display = ('stocktake', 'product', 'system_quantity', 'counted_quantity')
    search_fields = ('product__name', 'product__barcode')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
