from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from products.models import Product

from .models import StockMovement, StockTake, StockTakeItem


def apply_stock_movement(product, movement_type, quantity, user, reason=''):
    """Change a product's stock and record a StockMovement for it.

    The stock is updated inside a transaction while the product row is locked,
    so concurrent movements cannot corrupt the balance. Returns the created
    StockMovement.

    Rules:
    - quantity must not be zero;
    - the stock must not become negative;
    - an inactive product cannot have stock taken out (outgoing movements).
    """
    if quantity == 0:
        raise ValidationError('مقدار حرکت نمی‌تواند صفر باشد.')

    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)

        # An inactive product may receive stock but nothing may be taken out.
        if not locked.is_active and quantity < 0:
            raise ValidationError('برای کالای غیرفعال امکان ثبت خروج موجودی وجود ندارد.')

        new_stock = locked.stock + quantity
        if new_stock < 0:
            raise ValidationError('موجودی کالا نمی‌تواند منفی شود.')

        locked.stock = new_stock
        locked.save(update_fields=['stock'])

        movement = StockMovement.objects.create(
            product=locked,
            movement_type=movement_type,
            quantity=quantity,
            balance_after=new_stock,
            reason=reason,
            created_by=user,
        )

    return movement


def low_stock_products():
    """Active products whose stock is below their minimum.

    A product whose minimum is zero is never considered low on stock, and a
    stock exactly equal to the minimum is not low either (only strictly less).
    The result is annotated with ``shortage`` and ordered by the largest
    shortage first.
    """
    return (
        Product.objects.select_related('group')
        .filter(is_active=True, min_stock__gt=0, stock__lt=F('min_stock'))
        .annotate(shortage=F('min_stock') - F('stock'))
        .order_by('-shortage', 'name')
    )


def low_stock_count():
    """Number of active products that are below their positive minimum."""
    return (
        Product.objects
        .filter(is_active=True, min_stock__gt=0, stock__lt=F('min_stock'))
        .count()
    )


def create_stocktake(user, note=''):
    """Create a draft stocktake with one line per active product.

    Each line records the product's current stock as ``system_quantity``.
    """
    with transaction.atomic():
        stocktake = StockTake.objects.create(created_by=user, note=note)
        items = [
            StockTakeItem(stocktake=stocktake, product=product, system_quantity=product.stock)
            for product in Product.objects.filter(is_active=True).order_by('name')
        ]
        StockTakeItem.objects.bulk_create(items)
    return stocktake


def submit_stocktake(stocktake):
    """Move a draft stocktake to "در انتظار تایید" so it can no longer be edited."""
    if stocktake.status != StockTake.Status.DRAFT:
        raise ValidationError('فقط انبارگردانی پیش‌نویس قابل ارسال برای تایید است.')
    stocktake.status = StockTake.Status.SUBMITTED
    stocktake.submitted_at = timezone.now()
    stocktake.save(update_fields=['status', 'submitted_at'])


def approve_stocktake(stocktake, user):
    """Approve a submitted stocktake and apply every difference as a movement.

    The whole operation runs in one transaction. For each counted line with a
    non-zero difference an adjustment relative to the recorded
    ``system_quantity`` is applied through ``apply_stock_movement``.

    Returns the list of product names whose current stock no longer matches the
    recorded ``system_quantity`` (these lines still use the recorded value, as
    required, and the caller should warn the user about them).
    """
    if stocktake.status != StockTake.Status.SUBMITTED:
        raise ValidationError('فقط انبارگردانی در انتظار تایید قابل تایید است.')

    changed_products = []
    with transaction.atomic():
        # Lock the stocktake row so it cannot be approved twice at the same time.
        locked = StockTake.objects.select_for_update().get(pk=stocktake.pk)
        if locked.status != StockTake.Status.SUBMITTED:
            raise ValidationError('وضعیت انبارگردانی تغییر کرده است.')

        for item in locked.items.select_related('product'):
            difference = item.difference
            if not difference:
                # Not counted yet or no difference: nothing to adjust.
                continue
            product = item.product
            if product.stock != item.system_quantity:
                changed_products.append(product.name)
            apply_stock_movement(
                product,
                StockMovement.MovementType.STOCKTAKE,
                difference,
                user,
                reason=f'انبارگردانی #{locked.pk}',
            )

        locked.status = StockTake.Status.APPROVED
        locked.approved_by = user
        locked.approved_at = timezone.now()
        locked.save(update_fields=['status', 'approved_by', 'approved_at'])

    return changed_products


def reject_stocktake(stocktake, user):
    """Reject a submitted stocktake without changing any stock."""
    if stocktake.status != StockTake.Status.SUBMITTED:
        raise ValidationError('فقط انبارگردانی در انتظار تایید قابل رد است.')
    stocktake.status = StockTake.Status.REJECTED
    stocktake.approved_by = user
    stocktake.approved_at = timezone.now()
    stocktake.save(update_fields=['status', 'approved_by', 'approved_at'])
