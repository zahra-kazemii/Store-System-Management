from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from accounts.permissions import role_required

from .forms import (
    LabelSelectForm,
    ProductEditForm,
    ProductForm,
    ProductGroupForm,
    ProductSearchForm,
)
from .models import PriceChangeLog, Product, ProductGroup

# The two kinds of label that can be printed.
LABEL_TYPES = {
    'barcode': 'برچسب بارکد',
    'shelf': 'برچسب قیمت قفسه',
}
MAX_LABEL_COPIES = 50


def _parse_label_type(value):
    return value if value in LABEL_TYPES else 'barcode'


def _parse_copies(value):
    """Return a safe label count between 1 and MAX_LABEL_COPIES."""
    try:
        copies = int(value)
    except (TypeError, ValueError):
        return 1
    return max(1, min(copies, MAX_LABEL_COPIES))


@role_required('manager', 'storekeeper')
def group_list(request):
    """List groups with the number of products in each one."""
    groups = ProductGroup.objects.annotate(product_count=Count('products')).order_by('name')
    return render(request, 'products/group_list.html', {'groups': groups})


@role_required('manager', 'storekeeper')
def group_add(request):
    """Add a new group."""
    if request.method == 'POST':
        form = ProductGroupForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'گروه کالا با موفقیت ایجاد شد.')
            return redirect('products:group_list')
    else:
        form = ProductGroupForm()
    return render(request, 'products/group_form.html', {'form': form, 'title': 'افزودن گروه'})


@role_required('manager', 'storekeeper')
def group_edit(request, pk):
    """Edit an existing group."""
    group = get_object_or_404(ProductGroup, pk=pk)
    if request.method == 'POST':
        form = ProductGroupForm(request.POST, instance=group)
        if form.is_valid():
            form.save()
            messages.success(request, 'گروه کالا با موفقیت به‌روزرسانی شد.')
            return redirect('products:group_list')
    else:
        form = ProductGroupForm(instance=group)
    return render(request, 'products/group_form.html', {'form': form, 'title': 'ویرایش گروه'})


@role_required('manager', 'storekeeper')
def product_list(request):
    """Show products with search, filters and pagination."""
    form = ProductSearchForm(request.GET or None)
    products = Product.objects.select_related('group').order_by('name')

    if form.is_valid():
        q = form.cleaned_data.get('q')
        group = form.cleaned_data.get('group')
        status = form.cleaned_data.get('status')

        # Search by name OR barcode (partial, case-insensitive).
        if q:
            products = products.filter(Q(name__icontains=q) | Q(barcode__icontains=q))
        if group:
            products = products.filter(group=group)
        if status == 'active':
            products = products.filter(is_active=True)
        elif status == 'inactive':
            products = products.filter(is_active=False)

    page_obj = Paginator(products, 20).get_page(request.GET.get('page'))

    # Keep search/filters in pagination links (drop the page number).
    params = request.GET.copy()
    params.pop('page', None)
    querystring = params.urlencode()

    return render(request, 'products/product_list.html', {
        'form': form,
        'page_obj': page_obj,
        'querystring': querystring,
    })


@role_required('manager', 'storekeeper')
def product_add(request):
    """Add a new product (a new product is always active with stock 0)."""
    # Without any group there is nothing to choose, so show a hint instead.
    if not ProductGroup.objects.exists():
        return render(request, 'products/product_form.html', {'no_groups': True})

    if request.method == 'POST':
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save()
            # Success message includes the barcode (generated one when empty)
            # and a link to print the new product's label.
            label_link = format_html(
                '<a href="{}">چاپ برچسب</a>',
                reverse('products:product_label', args=[product.pk]),
            )
            if product.is_internal_barcode:
                messages.success(request, format_html(
                    'کالا با موفقیت ثبت شد. بارکد داخلی ساخته‌شده: {} {}',
                    product.barcode, label_link,
                ))
            else:
                messages.success(request, format_html(
                    'کالا با موفقیت ثبت شد. بارکد: {} {}',
                    product.barcode, label_link,
                ))
            # A sale price below the purchase price is only a warning, not an error.
            if product.sale_price < product.purchase_price:
                messages.warning(request, 'قیمت فروش از قیمت خرید کمتر است.')
            return redirect('products:product_list')
    else:
        form = ProductForm()

    return render(request, 'products/product_form.html', {'form': form})


@role_required('manager', 'storekeeper')
def product_edit(request, pk):
    """Edit a product. Only the manager may change the prices."""
    product = get_object_or_404(Product, pk=pk)
    is_manager = request.user.role == 'manager'

    if request.method == 'POST':
        # Keep the old values to detect an internal barcode change or a price change.
        old_barcode = product.barcode
        old_purchase = product.purchase_price
        old_sale = product.sale_price

        form = ProductEditForm(request.POST, instance=product, is_manager=is_manager)
        if form.is_valid():
            price_changed = is_manager and (
                form.cleaned_data['purchase_price'] != old_purchase
                or form.cleaned_data['sale_price'] != old_sale
            )
            # Saving the product and logging a price change must be atomic:
            # either both happen or neither does.
            with transaction.atomic():
                obj = form.save(commit=False)
                # If an internal barcode was replaced with a new value, it is no longer internal.
                if obj.is_internal_barcode and obj.barcode != old_barcode:
                    obj.is_internal_barcode = False
                obj.save()
                # Log every price change made by a manager (a sensitive operation).
                if price_changed:
                    PriceChangeLog.objects.create(
                        product=obj,
                        old_purchase_price=old_purchase,
                        new_purchase_price=obj.purchase_price,
                        old_sale_price=old_sale,
                        new_sale_price=obj.sale_price,
                        changed_by=request.user,
                    )
            messages.success(request, 'کالا با موفقیت به‌روزرسانی شد.')
            if price_changed:
                messages.info(request, 'قیمت کالا تغییر کرد')
            return redirect('products:product_list')
    else:
        form = ProductEditForm(instance=product, is_manager=is_manager)

    # The price-change history is only shown to the manager.
    price_changes = (
        product.price_changes.select_related('changed_by') if is_manager else None
    )

    return render(request, 'products/product_edit.html', {
        'form': form,
        'product': product,
        'is_manager': is_manager,
        'price_changes': price_changes,
    })


@role_required('manager', 'storekeeper')
@require_POST
def product_toggle(request, pk):
    """Activate or deactivate a product (POST only). Never deletes."""
    product = get_object_or_404(Product, pk=pk)
    product.is_active = not product.is_active
    product.save(update_fields=['is_active'])
    if product.is_active:
        messages.success(request, 'کالا فعال شد.')
    else:
        messages.success(request, 'کالا غیرفعال شد.')
    return redirect('products:product_list')


@role_required('manager', 'storekeeper')
def product_label(request, pk):
    """Printable label(s) for a single product (barcode or shelf price)."""
    product = get_object_or_404(Product, pk=pk)
    label_type = _parse_label_type(request.GET.get('type'))
    copies = _parse_copies(request.GET.get('copies'))
    return render(request, 'products/label.html', {
        'product': product,
        'label_type': label_type,
        'copies': copies,
        'copies_range': range(copies),
        'label_types': LABEL_TYPES,
        'max_copies': MAX_LABEL_COPIES,
    })


@role_required('manager', 'storekeeper')
def product_labels(request):
    """Pick several products and label counts, then print them in a grid."""
    if request.method == 'POST':
        return _render_labels(request)

    form = LabelSelectForm(request.GET or None)
    products = Product.objects.select_related('group').order_by('name')
    if form.is_valid():
        query = form.cleaned_data.get('q')
        group = form.cleaned_data.get('group')
        internal_only = form.cleaned_data.get('internal_only')
        if query:
            products = products.filter(Q(name__icontains=query) | Q(barcode__icontains=query))
        if group:
            products = products.filter(group=group)
        if internal_only:
            products = products.filter(is_internal_barcode=True)

    return render(request, 'products/labels_form.html', {
        'form': form,
        'products': products,
        'label_types': LABEL_TYPES,
        'label_type': _parse_label_type(request.GET.get('type')),
        'max_copies': MAX_LABEL_COPIES,
    })


def _render_labels(request):
    """Build the print page from the posted selection and label counts."""
    label_type = _parse_label_type(request.POST.get('type'))
    labels = []
    for key, value in request.POST.items():
        if not key.startswith('select_') or not value:
            continue
        try:
            product_pk = int(key[len('select_'):])
        except ValueError:
            continue
        product = (
            Product.objects.select_related('group').filter(pk=product_pk).first()
        )
        if product is None:
            continue
        copies = _parse_copies(request.POST.get(f'count_{product_pk}'))
        labels.extend([product] * copies)

    return render(request, 'products/labels_print.html', {
        'labels': labels,
        'label_type': label_type,
        'label_type_label': LABEL_TYPES[label_type],
    })
