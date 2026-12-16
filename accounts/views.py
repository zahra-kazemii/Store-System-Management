from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import UserCreateForm, UserEditForm
from .lockout import MAX_ATTEMPTS, reset_attempts
from .models import User
from .permissions import MANAGER, role_required
from inventory.services import low_stock_count

# Menu items with the roles allowed to see each one.
MENU_ITEMS = [
    {'label': 'مدیریت کاربران', 'url_name': 'accounts:users', 'roles': ('manager',)},
    {'label': 'کالا و انبار', 'url_name': 'accounts:products', 'roles': ('manager', 'storekeeper')},
    {'label': 'فروش و مرجوعی', 'url_name': 'accounts:sales', 'roles': ('manager', 'cashier')},
    {'label': 'گزارش‌ها و هزینه‌ها', 'url_name': 'accounts:reports', 'roles': ('manager', 'accountant')},
]


def allowed_menu(role):
    """Return the menu items the given role is allowed to see."""
    return [item for item in MENU_ITEMS if role == MANAGER or role in item['roles']]


@login_required
def dashboard(request):
    context = {'menu': allowed_menu(request.user.role)}
    # The low-stock count is only relevant to the manager and storekeeper.
    if request.user.role in (MANAGER, 'storekeeper'):
        context['low_stock_count'] = low_stock_count()
    return render(request, 'accounts/dashboard.html', context)


@role_required('manager')
def user_management(request):
    """List all users with their status."""
    users = User.objects.all().order_by('username')
    for u in users:
        # A deactivated account that reached MAX_ATTEMPTS is shown as locked
        u.is_locked = (not u.is_active) and u.failed_login_attempts >= MAX_ATTEMPTS
    return render(request, 'accounts/users.html', {'users': users})


@role_required('manager')
def user_add(request):
    """Create a new user."""
    if request.method == 'POST':
        form = UserCreateForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'کاربر با موفقیت ایجاد شد.')
            return redirect('accounts:users')
    else:
        form = UserCreateForm()
    return render(request, 'accounts/user_form.html', {'form': form, 'title': 'افزودن کاربر'})


@role_required('manager')
def user_edit(request, pk):
    """Edit the name and role of a user (not username or password)."""
    user_obj = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        form = UserEditForm(request.POST, instance=user_obj)
        if form.is_valid():
            form.save()
            messages.success(request, 'اطلاعات کاربر به‌روزرسانی شد.')
            return redirect('accounts:users')
    else:
        form = UserEditForm(instance=user_obj)
    return render(request, 'accounts/user_form.html', {'form': form, 'title': 'ویرایش کاربر'})


@role_required('manager')
@require_POST
def user_toggle(request, pk):
    """Activate or deactivate a user (POST only). Never deletes."""
    user_obj = get_object_or_404(User, pk=pk)

    # A manager cannot deactivate himself
    if user_obj == request.user and user_obj.is_active:
        messages.error(request, 'نمی‌توانید حساب خودتان را غیرفعال کنید.')
        return redirect('accounts:users')

    if user_obj.is_active:
        user_obj.is_active = False
        user_obj.save(update_fields=['is_active'])
        messages.success(request, 'کاربر غیرفعال شد.')
    else:
        user_obj.is_active = True
        user_obj.save(update_fields=['is_active'])
        reset_attempts(user_obj)  # reset failed attempts on activation
        messages.success(request, 'کاربر فعال شد.')
    return redirect('accounts:users')


@role_required('manager', 'storekeeper')
def products(request):
    return render(request, 'accounts/products.html', {'low_stock_count': low_stock_count()})


@role_required('manager', 'cashier')
def sales(request):
    return render(request, 'accounts/sales.html')


@role_required('manager', 'accountant')
def reports(request):
    return render(request, 'accounts/reports.html')
