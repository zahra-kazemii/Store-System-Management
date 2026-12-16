from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from products.models import Product, ProductGroup

from .models import StockMovement, StockTake, StockTakeItem
from .services import (
    apply_stock_movement,
    approve_stocktake,
    create_stocktake,
    low_stock_count,
    low_stock_products,
    reject_stocktake,
    submit_stocktake,
)
from .utils import to_jalali


class BaseInventoryTestCase(TestCase):
    """Common setup: one group, one product and one user for each role."""

    def setUp(self):
        self.group = ProductGroup.objects.create(name='خوراکی')
        self.product = Product.objects.create(
            name='برنج', barcode='1111', group=self.group, unit='kg',
            purchase_price=100000, sale_price=120000, min_stock=5,
        )
        self.manager = User.objects.create_user(username='mgr', password='pass12345', role='manager')
        self.storekeeper = User.objects.create_user(username='stk', password='pass12345', role='storekeeper')
        self.cashier = User.objects.create_user(username='csh', password='pass12345', role='cashier')
        self.accountant = User.objects.create_user(username='acc', password='pass12345', role='accountant')

    def stock_of(self, product=None):
        (product or self.product).refresh_from_db()
        return (product or self.product).stock


class ApplyStockMovementTests(BaseInventoryTestCase):
    def test_increase_stock(self):
        movement = apply_stock_movement(
            self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper,
        )
        self.assertEqual(self.stock_of(), 10)
        self.assertEqual(movement.quantity, 10)
        self.assertEqual(movement.balance_after, 10)
        self.assertEqual(movement.created_by, self.storekeeper)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_decrease_stock(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        movement = apply_stock_movement(
            self.product, StockMovement.MovementType.MANUAL_OUT, -4, self.storekeeper,
        )
        self.assertEqual(self.stock_of(), 6)
        self.assertEqual(movement.balance_after, 6)

    def test_balance_after_is_recorded_for_each_movement(self):
        first = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        second = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 3, self.storekeeper)
        third = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_OUT, -2, self.storekeeper)
        self.assertEqual(first.balance_after, 5)
        self.assertEqual(second.balance_after, 8)
        self.assertEqual(third.balance_after, 6)
        self.assertEqual(self.stock_of(), 6)

    def test_zero_quantity_rejected(self):
        with self.assertRaises(ValidationError):
            apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 0, self.storekeeper)
        self.assertEqual(self.stock_of(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_negative_stock_rejected(self):
        with self.assertRaises(ValidationError):
            apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_OUT, -1, self.storekeeper)
        self.assertEqual(self.stock_of(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_negative_stock_message_is_persian(self):
        with self.assertRaises(ValidationError) as ctx:
            apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_OUT, -1, self.storekeeper)
        self.assertIn('موجودی کالا نمی‌تواند منفی شود.', ctx.exception.messages)

    def test_inactive_product_cannot_be_reduced(self):
        self.product.is_active = False
        self.product.stock = 5
        self.product.save(update_fields=['is_active', 'stock'])
        with self.assertRaises(ValidationError):
            apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_OUT, -1, self.storekeeper)
        self.assertEqual(self.stock_of(), 5)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_inactive_product_can_receive_stock(self):
        self.product.is_active = False
        self.product.save(update_fields=['is_active'])
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        self.assertEqual(self.stock_of(), 5)

    def test_movements_are_newest_first(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 1, self.storekeeper)
        last = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 1, self.storekeeper)
        self.assertEqual(StockMovement.objects.first(), last)


class ManualMovementViewTests(BaseInventoryTestCase):
    def url(self):
        return reverse('inventory:movement_add')

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_manager_and_storekeeper_can_access(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            response = self.client.get(self.url())
            self.assertEqual(response.status_code, 200)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            response = self.client.get(self.url())
            self.assertEqual(response.status_code, 403)

    def test_manual_in_increases_stock(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.url(), {
            'product': self.product.pk,
            'movement_type': StockMovement.MovementType.MANUAL_IN,
            'quantity': 7,
            'reason': 'ورود اولیه',
        })
        self.assertRedirects(response, self.url())
        self.assertEqual(self.stock_of(), 7)
        movement = StockMovement.objects.get()
        self.assertEqual(movement.quantity, 7)
        self.assertEqual(movement.balance_after, 7)
        self.assertEqual(movement.created_by, self.storekeeper)
        self.assertEqual(movement.reason, 'ورود اولیه')

    def test_manual_out_decreases_stock(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.url(), {
            'product': self.product.pk,
            'movement_type': StockMovement.MovementType.MANUAL_OUT,
            'quantity': 4,
        })
        self.assertRedirects(response, self.url())
        self.assertEqual(self.stock_of(), 6)
        movement = StockMovement.objects.order_by('-pk').first()
        self.assertEqual(movement.quantity, -4)  # stored as negative
        self.assertEqual(movement.balance_after, 6)

    def test_manual_out_more_than_stock_shows_error(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.url(), {
            'product': self.product.pk,
            'movement_type': StockMovement.MovementType.MANUAL_OUT,
            'quantity': 5,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'موجودی کالا نمی‌تواند منفی شود.')
        self.assertEqual(self.stock_of(), 0)
        self.assertFalse(StockMovement.objects.exists())

    def test_invalid_movement_type_rejected(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.url(), {
            'product': self.product.pk,
            'movement_type': StockMovement.MovementType.PURCHASE,
            'quantity': 5,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('movement_type', response.context['form'].errors)
        self.assertEqual(self.stock_of(), 0)

    def test_zero_quantity_rejected(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.url(), {
            'product': self.product.pk,
            'movement_type': StockMovement.MovementType.MANUAL_IN,
            'quantity': 0,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('quantity', response.context['form'].errors)


class JalaliHelperTests(TestCase):
    """The date helper used to show Shamsi dates in the kardex."""

    def test_known_gregorian_dates(self):
        self.assertEqual(to_jalali(date(2024, 3, 20)), '1403/01/01')
        self.assertEqual(to_jalali(date(2026, 12, 6)), '1405/09/15')

    def test_datetime_uses_local_timezone(self):
        moment = timezone.make_aware(datetime(2026, 1, 10, 12, 0))
        self.assertEqual(to_jalali(moment), '1404/10/20')

    def test_none_returns_empty_string(self):
        self.assertEqual(to_jalali(None), '')


class StockListTests(BaseInventoryTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('inventory:stock_list')
        self.other_group = ProductGroup.objects.create(name='نوشیدنی')
        self.drink = Product.objects.create(
            name='نوشابه', barcode='2222', group=self.other_group, unit='bottle',
            purchase_price=10000, sale_price=15000, min_stock=3,
        )

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_manager_and_storekeeper_can_view(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_shows_products_with_stock_and_group(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 12, self.storekeeper)
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, 'برنج')
        self.assertContains(response, '1111')
        self.assertContains(response, 'خوراکی')
        self.assertContains(response, '12')

    def test_search_by_name(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url, {'q': 'نوشابه'})
        self.assertContains(response, 'نوشابه')
        self.assertNotContains(response, 'برنج')

    def test_search_by_barcode(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url, {'q': '1111'})
        self.assertContains(response, 'برنج')
        self.assertNotContains(response, 'نوشابه')

    def test_filter_by_group(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url, {'group': self.other_group.pk})
        self.assertContains(response, 'نوشابه')
        self.assertNotContains(response, 'برنج')

    def test_kardex_link_present(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, reverse('inventory:kardex', args=[self.product.pk]))

    def test_pagination_size_and_preserved_filters(self):
        for index in range(25):
            Product.objects.create(
                name=f'کالای {index:02d}', barcode=f'9{index:03d}', group=self.group,
                unit='kg', purchase_price=1, sale_price=2, min_stock=0,
            )
        self.client.force_login(self.manager)
        response = self.client.get(self.url, {'q': 'کالای', 'page': 2})
        self.assertEqual(len(response.context['page_obj']), 5)  # 25 matches -> 5 on page 2
        self.assertIn('q=', response.context['querystring'])
        self.assertNotIn('page=', response.context['querystring'])


class KardexTests(BaseInventoryTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('inventory:kardex', args=[self.product.pk])

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_manager_and_storekeeper_can_view(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_missing_product_returns_404(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('inventory:kardex', args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_shows_product_info(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, 'برنج')
        self.assertContains(response, '1111')
        self.assertContains(response, 'خوراکی')

    def test_shows_in_out_columns_and_balance(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_OUT, -4, self.storekeeper)
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertEqual(response.context['page_obj'].paginator.count, 2)
        self.assertContains(response, 'ورود دستی')
        self.assertContains(response, 'خروج دستی')
        self.assertContains(response, '10')   # incoming amount
        self.assertContains(response, '4')    # outgoing amount (shown positive)
        self.assertContains(response, '6')    # balance after the outgoing movement
        self.assertContains(response, 'stk')  # username of the recorder

    def test_date_range_filter(self):
        january = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        StockMovement.objects.filter(pk=january.pk).update(
            created_at=timezone.make_aware(datetime(2026, 1, 10, 12, 0)),
        )
        february = apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        StockMovement.objects.filter(pk=february.pk).update(
            created_at=timezone.make_aware(datetime(2026, 2, 10, 12, 0)),
        )

        self.client.force_login(self.manager)
        filtered = self.client.get(self.url, {'start': '2026-02-01', 'end': '2026-02-28'})
        self.assertEqual(filtered.context['page_obj'].paginator.count, 1)

        unfiltered = self.client.get(self.url)
        self.assertEqual(unfiltered.context['page_obj'].paginator.count, 2)


class LowStockTests(BaseInventoryTestCase):
    """The low-stock alert: querying, the page, marking rows and the counts."""

    def setUp(self):
        super().setUp()
        self.url = reverse('inventory:low_stock')

    def make_product(self, name, barcode, stock, min_stock, is_active=True):
        return Product.objects.create(
            name=name, barcode=barcode, group=self.group, unit='kg',
            purchase_price=1, sale_price=2, min_stock=min_stock,
            stock=stock, is_active=is_active,
        )

    # --- Query / helper -------------------------------------------------

    def test_product_below_minimum_is_low(self):
        # The base product has min_stock=5 and stock=0.
        self.assertTrue(low_stock_products().filter(pk=self.product.pk).exists())
        self.assertEqual(low_stock_products().get(pk=self.product.pk).shortage, 5)

    def test_stock_equal_to_minimum_is_not_low(self):
        Product.objects.filter(pk=self.product.pk).update(stock=5)
        self.assertFalse(low_stock_products().filter(pk=self.product.pk).exists())

    def test_stock_above_minimum_is_not_low(self):
        Product.objects.filter(pk=self.product.pk).update(stock=10)
        self.assertFalse(low_stock_products().filter(pk=self.product.pk).exists())

    def test_inactive_product_is_not_low(self):
        Product.objects.filter(pk=self.product.pk).update(is_active=False)
        self.assertFalse(low_stock_products().filter(pk=self.product.pk).exists())

    def test_zero_minimum_is_never_low(self):
        Product.objects.filter(pk=self.product.pk).update(min_stock=0)
        self.assertFalse(low_stock_products().filter(pk=self.product.pk).exists())

    def test_ordered_by_largest_shortage(self):
        self.make_product('کالای ب', '9001', stock=0, min_stock=100)  # shortage 100
        self.make_product('کالای الف', '9002', stock=3, min_stock=10)  # shortage 7
        names = [product.name for product in low_stock_products()]
        self.assertEqual(names[0], 'کالای ب')          # biggest shortage first
        self.assertEqual(names[-1], self.product.name)  # base product, shortage 5

    def test_count_helper_counts_only_low_products(self):
        self.assertEqual(low_stock_count(), 1)  # only the base product
        Product.objects.filter(pk=self.product.pk).update(stock=5)
        self.assertEqual(low_stock_count(), 0)

    # --- Low-stock page -------------------------------------------------

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_manager_and_storekeeper_can_view(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_shows_required_columns_and_shortage(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, 'برنج')
        self.assertContains(response, '1111')
        for header in ('نام کالا', 'بارکد', 'گروه', 'حداقل موجودی', 'مقدار کسری'):
            self.assertContains(response, header)
        self.assertContains(response, '5')  # shortage of the base product

    def test_page_has_print_button(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, 'window.print()')

    def test_empty_state_message(self):
        Product.objects.filter(pk=self.product.pk).update(stock=5)
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertContains(response, 'هیچ کالای کم‌موجودی وجود ندارد.')

    # --- Marking rows in the stock list ---------------------------------

    def test_stock_list_marks_low_rows(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('inventory:stock_list'))
        self.assertContains(response, 'class="row-low-stock"')
        self.assertContains(response, '<span class="badge-low">')

    def test_stock_list_leaves_normal_rows_unmarked(self):
        Product.objects.filter(pk=self.product.pk).update(stock=10)  # above minimum
        self.client.force_login(self.manager)
        response = self.client.get(reverse('inventory:stock_list'))
        self.assertNotContains(response, 'class="row-low-stock"')
        self.assertNotContains(response, '<span class="badge-low">')

    def test_stock_list_does_not_mark_inactive_low_product(self):
        Product.objects.filter(pk=self.product.pk).update(is_active=False)
        self.client.force_login(self.manager)
        response = self.client.get(reverse('inventory:stock_list'))
        self.assertNotContains(response, 'class="row-low-stock"')
        self.assertNotContains(response, '<span class="badge-low">')

    # --- Counts on the products page and dashboard ----------------------

    def test_products_page_shows_low_stock_count(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('accounts:products'))
        self.assertContains(response, 'کالاهای کم‌موجود (1)')

    def test_dashboard_shows_count_for_manager_and_storekeeper(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            response = self.client.get(reverse('accounts:dashboard'))
            self.assertEqual(response.context['low_stock_count'], 1)
            self.assertContains(response, 'کالاهای کم‌موجود: 1')

    def test_dashboard_hides_count_for_other_roles(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            response = self.client.get(reverse('accounts:dashboard'))
            self.assertNotIn('low_stock_count', response.context)
            self.assertNotContains(response, 'کالاهای کم‌موجود')


class StockTakeTests(BaseInventoryTestCase):
    """Stocktaking: creating, counting, submitting, approving and rejecting."""

    def setUp(self):
        super().setUp()
        self.list_url = reverse('inventory:stocktake_list')

    def make_stocktake(self, user=None):
        return create_stocktake(user or self.storekeeper)

    def count_url(self, stocktake):
        return reverse('inventory:stocktake_count', args=[stocktake.pk])

    def detail_url(self, stocktake):
        return reverse('inventory:stocktake_detail', args=[stocktake.pk])

    def approve_url(self, stocktake):
        return reverse('inventory:stocktake_approve', args=[stocktake.pk])

    def reject_url(self, stocktake):
        return reverse('inventory:stocktake_reject', args=[stocktake.pk])

    def make_product(self, name, barcode, stock=0, purchase_price=1):
        product = Product.objects.create(
            name=name, barcode=barcode, group=self.group, unit='kg',
            purchase_price=purchase_price, sale_price=purchase_price + 1, min_stock=0,
        )
        if stock:
            apply_stock_movement(product, StockMovement.MovementType.MANUAL_IN, stock, self.storekeeper)
        return product

    # --- Access control --------------------------------------------------

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_manager_and_storekeeper_can_view(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.list_url).status_code, 200)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_detail_and_count_follow_same_access_rules(self):
        stocktake = self.make_stocktake()
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.detail_url(stocktake)).status_code, 403)
            self.assertEqual(self.client.get(self.count_url(stocktake)).status_code, 403)

    # --- Model behaviour -------------------------------------------------

    def test_item_difference_properties(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.assertIsNone(item.difference)  # not counted yet
        self.assertFalse(item.is_shortage)
        self.assertFalse(item.is_surplus)
        self.assertEqual(item.difference_value, 0)

        item.system_quantity = 5
        item.counted_quantity = 3
        self.assertEqual(item.difference, -2)
        self.assertTrue(item.is_shortage)
        self.assertFalse(item.is_surplus)
        self.assertEqual(item.difference_value, -200000)  # 2 * purchase price

        item.counted_quantity = 8
        self.assertEqual(item.difference, 3)
        self.assertTrue(item.is_surplus)
        self.assertFalse(item.is_shortage)

    # --- Creating a stocktake -------------------------------------------

    def test_create_makes_item_for_every_active_product(self):
        inactive = Product.objects.create(
            name='غیرفعال', barcode='3333', group=self.group, unit='kg',
            purchase_price=1, sale_price=2, min_stock=0, is_active=False,
        )
        self.make_product('نان', '4444', stock=4)
        Product.objects.filter(pk=self.product.pk).update(stock=10)

        stocktake = self.make_stocktake()
        self.assertEqual(stocktake.status, StockTake.Status.DRAFT)
        self.assertEqual(stocktake.created_by, self.storekeeper)
        self.assertEqual(stocktake.items.count(), 2)  # فقط کالاهای فعال
        self.assertFalse(stocktake.items.filter(product=inactive).exists())
        item = stocktake.items.get(product=self.product)
        self.assertEqual(item.system_quantity, 10)  # موجودی در لحظهٔ ایجاد
        self.assertIsNone(item.counted_quantity)
        self.assertTrue(stocktake.is_editable)

    def test_create_view_is_post_only(self):
        self.client.force_login(self.storekeeper)
        response = self.client.get(reverse('inventory:stocktake_create'))
        self.assertEqual(response.status_code, 405)

    def test_create_view_creates_and_redirects_to_count(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            reverse('inventory:stocktake_create'), {'note': 'یادداشت تست'},
        )
        stocktake = StockTake.objects.get()
        self.assertRedirects(response, self.count_url(stocktake))
        self.assertEqual(stocktake.note, 'یادداشت تست')
        self.assertEqual(stocktake.items.count(), 1)

    # --- Counting --------------------------------------------------------

    def test_count_page_lists_products_and_inputs(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.client.force_login(self.storekeeper)
        response = self.client.get(self.count_url(stocktake))
        self.assertContains(response, 'برنج')
        self.assertContains(response, f'count_{item.pk}')

    def test_barcode_search_focuses_item(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.client.force_login(self.storekeeper)
        response = self.client.get(self.count_url(stocktake), {'q': '1111'})
        self.assertEqual(response.context['focus_item'], item.pk)

    def test_saving_draft_keeps_status_draft(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            self.count_url(stocktake), {f'count_{item.pk}': '7', 'action': 'save'},
        )
        self.assertRedirects(response, self.count_url(stocktake))
        item.refresh_from_db()
        stocktake.refresh_from_db()
        self.assertEqual(item.counted_quantity, 7)
        self.assertEqual(stocktake.status, StockTake.Status.DRAFT)

    def test_saving_partial_counts_keeps_other_lines(self):
        second = self.make_product('نان', '4444', stock=5)
        stocktake = self.make_stocktake()
        rice = stocktake.items.get(product=self.product)
        bread = stocktake.items.get(product=second)
        self.client.force_login(self.storekeeper)

        self.client.post(self.count_url(stocktake), {f'count_{rice.pk}': '5', 'action': 'save'})
        # دومی جداگانه ثبت می‌شود، مثل وقتی که جست‌وجو لیست را فیلتر کرده است.
        self.client.post(self.count_url(stocktake), {f'count_{bread.pk}': '8', 'action': 'save'})

        rice.refresh_from_db()
        bread.refresh_from_db()
        self.assertEqual(rice.counted_quantity, 5)
        self.assertEqual(bread.counted_quantity, 8)

    def test_count_rejects_invalid_value(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            self.count_url(stocktake), {f'count_{item.pk}': 'abc', 'action': 'save'}, follow=True,
        )
        self.assertContains(response, 'باید یک عدد صحیح باشد')
        item.refresh_from_db()
        self.assertIsNone(item.counted_quantity)

    # --- Submitting ------------------------------------------------------

    def test_submitting_sets_status_and_locks_editing(self):
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            self.count_url(stocktake), {f'count_{item.pk}': '3', 'action': 'submit'},
        )
        self.assertRedirects(response, self.detail_url(stocktake))
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.SUBMITTED)
        self.assertIsNotNone(stocktake.submitted_at)
        self.assertFalse(stocktake.is_editable)

        # صفحهٔ شمارش دیگر باز نمی‌شود.
        response = self.client.get(self.count_url(stocktake))
        self.assertRedirects(response, self.detail_url(stocktake))

    def test_submit_twice_raises(self):
        stocktake = self.make_stocktake()
        submit_stocktake(stocktake)
        with self.assertRaises(ValidationError):
            submit_stocktake(stocktake)

    # --- Approving / rejecting (manager only) ---------------------------

    def test_storekeeper_cannot_approve(self):
        Product.objects.filter(pk=self.product.pk).update(stock=10)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 7
        item.save(update_fields=['counted_quantity'])
        submit_stocktake(stocktake)

        self.client.force_login(self.storekeeper)
        response = self.client.post(self.approve_url(stocktake))
        self.assertEqual(response.status_code, 403)
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.SUBMITTED)  # بدون تغییر
        self.assertEqual(self.stock_of(), 10)
        self.assertFalse(StockMovement.objects.filter(movement_type=StockMovement.MovementType.STOCKTAKE).exists())

    def test_storekeeper_cannot_reject(self):
        stocktake = self.make_stocktake()
        submit_stocktake(stocktake)
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.reject_url(stocktake))
        self.assertEqual(response.status_code, 403)
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.SUBMITTED)

    def test_approve_and_reject_are_post_only(self):
        stocktake = self.make_stocktake()
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(self.approve_url(stocktake)).status_code, 405)
        self.assertEqual(self.client.get(self.reject_url(stocktake)).status_code, 405)

    def test_full_workflow_create_count_submit_approve(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)

        # ۱) انباردار انبارگردانی می‌سازد و می‌شمارد.
        self.client.force_login(self.storekeeper)
        response = self.client.post(reverse('inventory:stocktake_create'))
        stocktake = StockTake.objects.get()
        self.assertRedirects(response, self.count_url(stocktake))
        item = stocktake.items.get(product=self.product)
        self.assertEqual(item.system_quantity, 10)

        # ۲) ذخیرهٔ پیش‌نویس.
        response = self.client.post(
            self.count_url(stocktake), {f'count_{item.pk}': '7', 'action': 'save'},
        )
        self.assertRedirects(response, self.count_url(stocktake))
        item.refresh_from_db()
        self.assertEqual(item.counted_quantity, 7)

        # ۳) ارسال برای تایید.
        response = self.client.post(
            self.count_url(stocktake), {f'count_{item.pk}': '7', 'action': 'submit'},
        )
        self.assertRedirects(response, self.detail_url(stocktake))
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.SUBMITTED)

        # ۴) مدیر تایید می‌کند و اختلاف اعمال می‌شود.
        self.client.force_login(self.manager)
        response = self.client.post(self.approve_url(stocktake), follow=True)
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.APPROVED)
        self.assertEqual(stocktake.approved_by, self.manager)
        self.assertIsNotNone(stocktake.approved_at)
        self.assertEqual(self.stock_of(), 7)  # 10 + (-3)
        movement = StockMovement.objects.get(movement_type=StockMovement.MovementType.STOCKTAKE)
        self.assertEqual(movement.quantity, -3)
        self.assertEqual(movement.balance_after, 7)

    def test_approving_twice_does_not_change_stock_again(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 7
        item.save(update_fields=['counted_quantity'])
        submit_stocktake(stocktake)

        self.client.force_login(self.manager)
        self.client.post(self.approve_url(stocktake))
        self.assertEqual(self.stock_of(), 7)
        self.assertEqual(
            StockMovement.objects.filter(movement_type=StockMovement.MovementType.STOCKTAKE).count(), 1,
        )

        # تایید دوباره نباید موجودی را دوباره تغییر دهد.
        self.client.post(self.approve_url(stocktake))
        self.assertEqual(self.stock_of(), 7)
        self.assertEqual(
            StockMovement.objects.filter(movement_type=StockMovement.MovementType.STOCKTAKE).count(), 1,
        )

    def test_approve_service_raises_when_not_submitted(self):
        stocktake = self.make_stocktake()  # draft
        with self.assertRaises(ValidationError):
            approve_stocktake(stocktake, self.manager)
        self.assertEqual(self.stock_of(), 0)

    def test_reject_keeps_stock_unchanged(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 7
        item.save(update_fields=['counted_quantity'])
        submit_stocktake(stocktake)

        self.client.force_login(self.manager)
        self.client.post(self.reject_url(stocktake), follow=True)
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, StockTake.Status.REJECTED)
        self.assertEqual(stocktake.approved_by, self.manager)
        self.assertEqual(self.stock_of(), 10)
        self.assertFalse(StockMovement.objects.filter(movement_type=StockMovement.MovementType.STOCKTAKE).exists())

    # --- Differences, kardex and the report -----------------------------

    def test_movements_are_recorded_in_kardex(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 7
        item.save(update_fields=['counted_quantity'])
        submit_stocktake(stocktake)
        approve_stocktake(stocktake, self.manager)

        self.client.force_login(self.manager)
        response = self.client.get(reverse('inventory:kardex', args=[self.product.pk]))
        movements = list(response.context['page_obj'])
        self.assertEqual(len(movements), 2)
        stocktake_movement = next(
            movement for movement in movements
            if movement.movement_type == StockMovement.MovementType.STOCKTAKE
        )
        self.assertEqual(stocktake_movement.quantity, -3)
        self.assertEqual(stocktake_movement.balance_after, 7)
        self.assertEqual(stocktake_movement.reason, f'انبارگردانی #{stocktake.pk}')
        self.assertContains(response, f'انبارگردانی #{stocktake.pk}')

    def test_uncounted_lines_are_ignored_on_approval(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        second = self.make_product('نان', '4444', stock=5)
        stocktake = self.make_stocktake()
        rice = stocktake.items.get(product=self.product)
        rice.counted_quantity = 7
        rice.save(update_fields=['counted_quantity'])
        # ردیف «نان» عمداً شمارش نمی‌شود.
        submit_stocktake(stocktake)

        approve_stocktake(stocktake, self.manager)
        self.assertEqual(self.stock_of(), 7)         # برنج تغییر کرد
        self.assertEqual(self.stock_of(second), 5)   # نان دست‌نخورده ماند
        self.assertEqual(
            StockMovement.objects.filter(movement_type=StockMovement.MovementType.STOCKTAKE).count(), 1,
        )

    def test_difference_is_relative_to_recorded_system_quantity_even_if_stock_changed(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 12  # اختلاف نسبت به موجودی ثبتی: +2
        item.save(update_fields=['counted_quantity'])
        # موجودی سیستم بین ایجاد و تایید تغییر می‌کند: 10 -> 15
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        submit_stocktake(stocktake)

        changed = approve_stocktake(stocktake, self.manager)
        self.assertEqual(self.stock_of(), 17)      # 15 + 2
        self.assertEqual(changed, ['برنج'])         # هشدار دربارهٔ تغییر موجودی سیستم
        movement = StockMovement.objects.get(movement_type=StockMovement.MovementType.STOCKTAKE)
        self.assertEqual(movement.quantity, 2)      # اختلاف نسبت به system_quantity

    def test_approve_view_warns_when_system_stock_changed(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 12
        item.save(update_fields=['counted_quantity'])
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 5, self.storekeeper)
        submit_stocktake(stocktake)

        self.client.force_login(self.manager)
        response = self.client.post(self.approve_url(stocktake), follow=True)
        self.assertContains(response, 'تغییر کرده بود')

    def test_no_warning_when_stock_is_unchanged(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        stocktake = self.make_stocktake()
        item = stocktake.items.get(product=self.product)
        item.counted_quantity = 7
        item.save(update_fields=['counted_quantity'])
        submit_stocktake(stocktake)

        changed = approve_stocktake(stocktake, self.manager)
        self.assertEqual(changed, [])

    def test_report_lists_differences_and_totals(self):
        apply_stock_movement(self.product, StockMovement.MovementType.MANUAL_IN, 10, self.storekeeper)
        second = self.make_product('نان', '4444', stock=5, purchase_price=50000)
        stocktake = self.make_stocktake()
        rice = stocktake.items.get(product=self.product)
        rice.counted_quantity = 7    # کسری ۳ => ۳ * ۱۰۰۰۰۰
        rice.save(update_fields=['counted_quantity'])
        bread = stocktake.items.get(product=second)
        bread.counted_quantity = 9   # اضافی ۴ => ۴ * ۵۰۰۰۰
        bread.save(update_fields=['counted_quantity'])

        self.client.force_login(self.manager)
        response = self.client.get(self.detail_url(stocktake))
        self.assertEqual(response.context['shortage_total'], 300000)
        self.assertEqual(response.context['surplus_total'], 200000)
        self.assertContains(response, 'کسری')
        self.assertContains(response, 'اضافی')
        self.assertContains(response, 'window.print()')

    def test_detail_shows_approve_and_reject_for_manager_only(self):
        stocktake = self.make_stocktake()
        submit_stocktake(stocktake)

        self.client.force_login(self.manager)
        response = self.client.get(self.detail_url(stocktake))
        self.assertContains(response, self.approve_url(stocktake))
        self.assertContains(response, self.reject_url(stocktake))

        self.client.force_login(self.storekeeper)
        response = self.client.get(self.detail_url(stocktake))
        self.assertNotContains(response, self.approve_url(stocktake))
        self.assertNotContains(response, self.reject_url(stocktake))
