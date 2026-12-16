from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import role_required
from products.models import Product

from .forms import (
    KardexFilterForm,
    ManualMovementForm,
    StockSearchForm,
    StockTakeCreateForm,
    StockTakeSearchForm,
)
from .models import StockMovement, StockTake, StockTakeItem
from .services import (
    apply_stock_movement,
    approve_stocktake,
    create_stocktake,
    low_stock_products,
    reject_stocktake,
    submit_stocktake,
)

PAGE_SIZE = 20


@role_required('manager', 'storekeeper')
def movement_add(request):
    """Record a manual stock-in or stock-out movement."""
    if request.method == 'POST':
        form = ManualMovementForm(request.POST)
        if form.is_valid():
            product = form.cleaned_data['product']
            movement_type = form.cleaned_data['movement_type']
            magnitude = form.cleaned_data['quantity']
            # Stock-out is stored as a negative quantity.
            if movement_type == StockMovement.MovementType.MANUAL_OUT:
                quantity = -magnitude
            else:
                quantity = magnitude

            try:
                apply_stock_movement(
                    product,
                    movement_type,
                    quantity,
                    request.user,
                    form.cleaned_data['reason'],
                )
            except ValidationError as error:
                for message in error.messages:
                    form.add_error(None, message)
            else:
                messages.success(request, 'حرکت انبار با موفقیت ثبت شد.')
                return redirect('inventory:movement_add')
    else:
        form = ManualMovementForm()

    return render(request, 'inventory/movement_form.html', {'form': form})


@role_required('manager', 'storekeeper')
def stock_list(request):
    """Current stock of every product, with search, group filter and paging."""
    form = StockSearchForm(request.GET or None)
    products = Product.objects.select_related('group').order_by('name')
    if form.is_valid():
        query = form.cleaned_data.get('q')
        group = form.cleaned_data.get('group')
        if query:
            products = products.filter(Q(name__icontains=query) | Q(barcode__icontains=query))
        if group:
            products = products.filter(group=group)

    page_obj = Paginator(products, PAGE_SIZE).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    return render(request, 'inventory/stock_list.html', {
        'form': form,
        'page_obj': page_obj,
        'querystring': params.urlencode(),
    })


@role_required('manager', 'storekeeper')
def low_stock(request):
    """Active products whose stock is below their minimum, largest shortage first."""
    return render(request, 'inventory/low_stock.html', {'products': low_stock_products()})


@role_required('manager', 'storekeeper')
def kardex(request, product_id):
    """Movement history of a single product, with an optional date range."""
    product = get_object_or_404(Product, pk=product_id)
    form = KardexFilterForm(request.GET or None)
    movements = product.movements.select_related('created_by').order_by('-created_at', '-pk')
    if form.is_valid():
        start = form.cleaned_data.get('start')
        end = form.cleaned_data.get('end')
        if start:
            movements = movements.filter(created_at__date__gte=start)
        if end:
            movements = movements.filter(created_at__date__lte=end)

    page_obj = Paginator(movements, PAGE_SIZE).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    return render(request, 'inventory/kardex.html', {
        'product': product,
        'form': form,
        'page_obj': page_obj,
        'querystring': params.urlencode(),
    })


@role_required('manager', 'storekeeper')
def stocktake_list(request):
    """List stocktakes and offer a form to start a new one."""
    stocktakes = StockTake.objects.select_related('created_by', 'approved_by').order_by('-created_at')
    page_obj = Paginator(stocktakes, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'inventory/stocktake_list.html', {
        'page_obj': page_obj,
        'form': StockTakeCreateForm(),
    })


@role_required('manager', 'storekeeper')
@require_POST
def stocktake_create(request):
    """Create a draft stocktake with a line for every active product."""
    form = StockTakeCreateForm(request.POST)
    if form.is_valid():
        stocktake = create_stocktake(request.user, form.cleaned_data['note'])
        messages.success(request, 'انبارگردانی جدید ساخته شد.')
        return redirect('inventory:stocktake_count', pk=stocktake.pk)
    messages.error(request, 'ساخت انبارگردانی ناموفق بود.')
    return redirect('inventory:stocktake_list')


def _save_counts(stocktake, data):
    """Save the counted quantities for the lines present in the POST data.

    Lines that are not part of the submitted form keep their current value, so
    searching/filtering while counting never loses earlier entries. An empty
    box means "not counted" (``counted_quantity = None``).
    """
    items = {item.pk: item for item in stocktake.items.select_related('product')}
    changed = []
    for key, raw in data.items():
        if not key.startswith('count_'):
            continue
        try:
            item_pk = int(key[len('count_'):])
        except (TypeError, ValueError):
            continue
        item = items.get(item_pk)
        if item is None:
            continue
        raw = raw.strip()
        if raw == '':
            counted = None
        else:
            try:
                counted = int(raw)
            except ValueError:
                raise ValidationError(f'تعداد «{item.product.name}» باید یک عدد صحیح باشد.')
            if counted < 0:
                raise ValidationError(f'تعداد «{item.product.name}» نمی‌تواند منفی باشد.')
        if counted != item.counted_quantity:
            item.counted_quantity = counted
            changed.append(item)
    if changed:
        StockTakeItem.objects.bulk_update(changed, ['counted_quantity'])


@role_required('manager', 'storekeeper')
def stocktake_count(request, pk):
    """Counting page: enter the counted quantity for each product.

    Saving keeps the stocktake editable; "ارسال برای تایید" submits it.
    """
    stocktake = get_object_or_404(StockTake, pk=pk)
    if not stocktake.is_editable:
        messages.error(request, 'این انبارگردانی دیگر قابل ویرایش نیست.')
        return redirect('inventory:stocktake_detail', pk=pk)

    if request.method == 'POST':
        try:
            _save_counts(stocktake, request.POST)
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
        else:
            if request.POST.get('action') == 'submit':
                submit_stocktake(stocktake)
                messages.success(request, 'انبارگردانی برای تایید ارسال شد.')
                return redirect('inventory:stocktake_detail', pk=pk)
            messages.success(request, 'پیش‌نویس ذخیره شد.')
        return redirect('inventory:stocktake_count', pk=pk)

    form = StockTakeSearchForm(request.GET or None)
    items = stocktake.items.select_related('product', 'product__group')
    focus_item = None
    if form.is_valid():
        query = form.cleaned_data.get('q')
        if query:
            items = items.filter(Q(product__name__icontains=query) | Q(product__barcode__icontains=query))
            # A barcode scan finds exactly one line: focus its quantity box.
            barcode_match = items.filter(product__barcode=query).first()
            if barcode_match is not None:
                focus_item = barcode_match.pk

    return render(request, 'inventory/stocktake_count.html', {
        'stocktake': stocktake,
        'form': form,
        'items': items,
        'focus_item': focus_item,
    })


@role_required('manager', 'storekeeper')
def stocktake_detail(request, pk):
    """Details and the printable difference report of a stocktake."""
    stocktake = get_object_or_404(
        StockTake.objects.select_related('created_by', 'approved_by'), pk=pk,
    )
    items = list(stocktake.items.select_related('product', 'product__group'))
    report_items = [item for item in items if item.difference]
    shortage_total = sum(
        (-item.difference) * item.product.purchase_price for item in report_items if item.is_shortage
    )
    surplus_total = sum(
        item.difference * item.product.purchase_price for item in report_items if item.is_surplus
    )
    return render(request, 'inventory/stocktake_detail.html', {
        'stocktake': stocktake,
        'report_items': report_items,
        'shortage_total': shortage_total,
        'surplus_total': surplus_total,
        'uncounted_count': sum(1 for item in items if item.counted_quantity is None),
    })


@role_required('manager')
@require_POST
def stocktake_approve(request, pk):
    """Approve a submitted stocktake and apply its differences (manager only)."""
    stocktake = get_object_or_404(StockTake, pk=pk)
    try:
        changed = approve_stocktake(stocktake, request.user)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, 'انبارگردانی تایید شد و موجودی‌ها به‌روزرسانی شدند.')
        for name in changed:
            messages.warning(
                request,
                f'موجودی سیستم «{name}» از زمان ایجاد انبارگردانی تغییر کرده بود؛ '
                'اختلاف بر اساس موجودی ثبت‌شده محاسبه شد.',
            )
    return redirect('inventory:stocktake_detail', pk=pk)


@role_required('manager')
@require_POST
def stocktake_reject(request, pk):
    """Reject a submitted stocktake without touching any stock (manager only)."""
    stocktake = get_object_or_404(StockTake, pk=pk)
    try:
        reject_stocktake(stocktake, request.user)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, 'انبارگردانی رد شد.')
    return redirect('inventory:stocktake_detail', pk=pk)
