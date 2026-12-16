from django.conf import settings
from django.db import models

from products.models import Product


class StockMovement(models.Model):
    """A single change of a product's stock, kept as a history record."""

    class MovementType(models.TextChoices):
        PURCHASE = 'purchase', 'خرید'
        SALE = 'sale', 'فروش'
        SALE_RETURN = 'sale_return', 'مرجوعی فروش'
        PURCHASE_RETURN = 'purchase_return', 'مرجوعی خرید'
        WASTE = 'waste', 'ضایعات'
        STOCKTAKE = 'stocktake', 'انبارگردانی'
        MANUAL_IN = 'manual_in', 'ورود دستی'
        MANUAL_OUT = 'manual_out', 'خروج دستی'

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='movements',
        verbose_name='کالا',
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices, verbose_name='نوع حرکت')
    # Positive means stock comes in, negative means stock goes out.
    quantity = models.IntegerField(verbose_name='مقدار')
    balance_after = models.IntegerField(verbose_name='موجودی بعد از حرکت')
    reason = models.TextField(blank=True, verbose_name='دلیل')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name='ثبت‌کننده',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ثبت')

    class Meta:
        # Newest movements first.
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['product', 'created_at']),
        ]

    def __str__(self):
        return f'{self.product} - {self.get_movement_type_display()} ({self.quantity})'


class StockTake(models.Model):
    """A stocktaking session: counting the real quantity against the system."""

    class Status(models.TextChoices):
        DRAFT = 'draft', 'پیش‌نویس'
        SUBMITTED = 'submitted', 'در انتظار تایید'
        APPROVED = 'approved', 'تایید شده'
        REJECTED = 'rejected', 'رد شده'

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, verbose_name='وضعیت',
    )
    note = models.TextField(blank=True, verbose_name='یادداشت')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stocktakes',
        verbose_name='سازنده',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')
    submitted_at = models.DateTimeField(null=True, blank=True, verbose_name='تاریخ ارسال')
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_stocktakes',
        verbose_name='تاییدکننده',
    )
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name='تاریخ تایید')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'انبارگردانی #{self.pk}'

    @property
    def is_editable(self):
        """Only a draft can still be counted/changed."""
        return self.status == self.Status.DRAFT


class StockTakeItem(models.Model):
    """One product's line inside a stocktake."""

    stocktake = models.ForeignKey(
        StockTake,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='انبارگردانی',
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='stocktake_items',
        verbose_name='کالا',
    )
    # The product's stock when the stocktake was created.
    system_quantity = models.IntegerField(verbose_name='موجودی سیستم')
    # Filled in during counting; stays empty until counted.
    counted_quantity = models.IntegerField(null=True, blank=True, verbose_name='تعداد شمارش‌شده')

    class Meta:
        ordering = ['product__name']
        constraints = [
            models.UniqueConstraint(fields=['stocktake', 'product'], name='unique_stocktake_product'),
        ]

    def __str__(self):
        return f'{self.product} ({self.counted_quantity})'

    @property
    def difference(self):
        """Counted minus system; ``None`` while the line is not counted yet."""
        if self.counted_quantity is None:
            return None
        return self.counted_quantity - self.system_quantity

    @property
    def is_shortage(self):
        """True when the real count is less than the system (کمبود)."""
        difference = self.difference
        return difference is not None and difference < 0

    @property
    def is_surplus(self):
        """True when the real count is more than the system (اضافه)."""
        difference = self.difference
        return difference is not None and difference > 0

    @property
    def difference_value(self):
        """The difference valued at the product's purchase price."""
        difference = self.difference
        if difference is None:
            return 0
        return difference * self.product.purchase_price
