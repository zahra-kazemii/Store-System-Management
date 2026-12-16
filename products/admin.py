from django.contrib import admin

from .models import PriceChangeLog, Product, ProductGroup


@admin.register(ProductGroup)
class ProductGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_returnable')
    search_fields = ('name',)
    list_filter = ('is_returnable',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'barcode', 'group', 'unit', 'sale_price', 'stock', 'is_active')
    search_fields = ('name', 'barcode')
    list_filter = ('group', 'is_active')


@admin.register(PriceChangeLog)
class PriceChangeLogAdmin(admin.ModelAdmin):
    """Read-only admin: price changes are history and must never be edited."""

    list_display = (
        'product', 'old_purchase_price', 'new_purchase_price',
        'old_sale_price', 'new_sale_price', 'changed_by', 'changed_at',
    )
    search_fields = ('product__name', 'product__barcode')
    list_filter = ('changed_at',)
    date_hierarchy = 'changed_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
