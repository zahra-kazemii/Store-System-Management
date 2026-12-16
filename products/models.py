from django.conf import settings
from django.db import models


class ProductGroup(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name='نام گروه')
    is_returnable = models.BooleanField(default=True, verbose_name='قابل برگشت')

    def __str__(self):
        return self.name


class Product(models.Model):
    class Unit(models.TextChoices):
        COUNT = 'count', 'عدد'
        KG = 'kg', 'کیلوگرم'
        GRAM = 'g', 'گرم'
        LITER = 'liter', 'لیتر'
        PACK = 'pack', 'بسته'
        CARTON = 'carton', 'کارتن'

    name = models.CharField(max_length=200, verbose_name='نام کالا')
    barcode = models.CharField(max_length=50, unique=True, blank=True, verbose_name='بارکد')
    is_internal_barcode = models.BooleanField(default=False, editable=False, verbose_name='بارکد داخلی')
    group = models.ForeignKey(
        ProductGroup,
        on_delete=models.PROTECT,
        related_name='products',
        verbose_name='گروه',
    )
    unit = models.CharField(max_length=10, choices=Unit.choices, verbose_name='واحد')
    purchase_price = models.PositiveIntegerField(verbose_name='قیمت خرید')
    sale_price = models.PositiveIntegerField(verbose_name='قیمت فروش')
    min_stock = models.PositiveIntegerField(default=0, verbose_name='حداقل موجودی')
    stock = models.IntegerField(default=0, editable=False, verbose_name='موجودی')
    is_active = models.BooleanField(default=True, verbose_name='فعال')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # If a new product has no barcode, insert it first to get an id,
        # then build the internal barcode: "2" + id padded to 13 digits.
        if self.pk is None and not self.barcode:
            super().save(*args, **kwargs)
            self.barcode = '2' + str(self.pk).zfill(12)
            self.is_internal_barcode = True
            super().save(update_fields=['barcode', 'is_internal_barcode'])
            return
        super().save(*args, **kwargs)


class PriceChangeLog(models.Model):
    """A history record of a product price change made by a manager.

    Sensitive operations (changing prices) must be logged, so every price
    change by a manager is stored here instead of only being shown as a message.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='price_changes',
        verbose_name='کالا',
    )
    old_purchase_price = models.PositiveIntegerField(verbose_name='قیمت خرید قبلی')
    new_purchase_price = models.PositiveIntegerField(verbose_name='قیمت خرید جدید')
    old_sale_price = models.PositiveIntegerField(verbose_name='قیمت فروش قبلی')
    new_sale_price = models.PositiveIntegerField(verbose_name='قیمت فروش جدید')
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name='تغییردهنده',
    )
    changed_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ تغییر')

    class Meta:
        # Newest changes first.
        ordering = ['-changed_at']

    def __str__(self):
        return f'{self.product} ({self.changed_at:%Y-%m-%d %H:%M})'
