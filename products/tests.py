from django.contrib.admin.sites import AdminSite
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .admin import PriceChangeLogAdmin
from .models import PriceChangeLog, Product, ProductGroup
from .views import MAX_LABEL_COPIES


class BaseProductsTestCase(TestCase):
    """Common setup: one group and one user for each role."""

    def setUp(self):
        self.group = ProductGroup.objects.create(name='خوراکی')
        self.manager = User.objects.create_user(username='mgr', password='pass12345', role='manager')
        self.storekeeper = User.objects.create_user(username='stk', password='pass12345', role='storekeeper')
        self.cashier = User.objects.create_user(username='csh', password='pass12345', role='cashier')
        self.accountant = User.objects.create_user(username='acc', password='pass12345', role='accountant')

    def make_product(self, **kwargs):
        data = {
            'name': 'برنج', 'barcode': '1111', 'group': self.group, 'unit': 'kg',
            'purchase_price': 100000, 'sale_price': 120000, 'min_stock': 5,
        }
        data.update(kwargs)
        return Product.objects.create(**data)


class ProductModelTests(BaseProductsTestCase):
    def test_empty_barcode_creates_internal_barcode(self):
        product = self.make_product(barcode='')
        self.assertTrue(product.is_internal_barcode)
        self.assertEqual(len(product.barcode), 13)  # 13 digits
        self.assertTrue(product.barcode.startswith('2'))

    def test_typed_barcode_is_kept(self):
        product = self.make_product(barcode='9999')
        self.assertEqual(product.barcode, '9999')
        self.assertFalse(product.is_internal_barcode)

    def test_duplicate_barcode_not_allowed(self):
        self.make_product(barcode='5555')
        # A second product with the same barcode must fail.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_product(name='شکر', barcode='5555')

    def test_group_with_products_cannot_be_deleted(self):
        self.make_product()  # the group now has a product
        with self.assertRaises(ProtectedError):
            self.group.delete()


class GroupPageTests(BaseProductsTestCase):
    def test_manager_and_storekeeper_can_see_list(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            response = self.client.get(reverse('products:group_list'))
            self.assertEqual(response.status_code, 200)

    def test_storekeeper_can_add_group(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(reverse('products:group_add'), {'name': 'لبنیات'})
        self.assertRedirects(response, reverse('products:group_list'))
        self.assertTrue(ProductGroup.objects.filter(name='لبنیات').exists())

    def test_manager_can_edit_group(self):
        self.client.force_login(self.manager)
        url = reverse('products:group_edit', args=[self.group.pk])
        response = self.client.post(url, {'name': 'خوراکی جدید'})
        self.assertRedirects(response, reverse('products:group_list'))
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, 'خوراکی جدید')

    def test_duplicate_group_name_rejected(self):
        ProductGroup.objects.create(name='لبنیات')
        self.client.force_login(self.manager)
        response = self.client.post(reverse('products:group_add'), {'name': 'لبنیات'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'گروهی با این نام از قبل وجود دارد.')

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            response = self.client.get(reverse('products:group_list'))
            self.assertEqual(response.status_code, 403)

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(reverse('products:group_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)


class ProductListTests(BaseProductsTestCase):
    def setUp(self):
        super().setUp()
        self.make_product(name='برنج', barcode='1111')
        self.make_product(name='شکر', barcode='2222')

    def test_search_by_name(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'), {'q': 'برنج'})
        self.assertContains(response, 'برنج')
        self.assertNotContains(response, 'شکر')

    def test_search_by_barcode(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'), {'q': '2222'})
        self.assertContains(response, 'شکر')
        self.assertNotContains(response, 'برنج')

    def test_group_filter(self):
        other = ProductGroup.objects.create(name='لبنیات')
        sugar = Product.objects.get(name='شکر')
        sugar.group = other
        sugar.save(update_fields=['group'])
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'), {'group': self.group.pk})
        self.assertContains(response, 'برنج')
        self.assertNotContains(response, 'شکر')

    def test_status_filter(self):
        sugar = Product.objects.get(name='شکر')
        sugar.is_active = False
        sugar.save(update_fields=['is_active'])
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'), {'status': 'active'})
        self.assertContains(response, 'برنج')
        self.assertNotContains(response, 'شکر')

    def test_empty_result_shows_message(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'), {'q': 'کالای‌ناموجود'})
        self.assertContains(response, 'کالایی پیدا نشد')

    def test_cashier_forbidden(self):
        self.client.force_login(self.cashier)
        response = self.client.get(reverse('products:product_list'))
        self.assertEqual(response.status_code, 403)


class ProductAddTests(BaseProductsTestCase):
    def payload(self, **over):
        data = {
            'name': 'ماست', 'barcode': '7777', 'group': self.group.pk, 'unit': 'kg',
            'purchase_price': 50000, 'sale_price': 60000, 'min_stock': 2,
        }
        data.update(over)
        return data

    def test_product_created_with_defaults(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(reverse('products:product_add'), self.payload())
        self.assertRedirects(response, reverse('products:product_list'))
        product = Product.objects.get(name='ماست')
        self.assertEqual(product.stock, 0)
        self.assertTrue(product.is_active)

    def test_empty_barcode_creates_internal(self):
        self.client.force_login(self.storekeeper)
        self.client.post(reverse('products:product_add'), self.payload(barcode=''))
        product = Product.objects.get(name='ماست')
        self.assertTrue(product.is_internal_barcode)
        self.assertEqual(len(product.barcode), 13)

    def test_spaces_only_barcode_creates_internal(self):
        self.client.force_login(self.storekeeper)
        self.client.post(reverse('products:product_add'), self.payload(barcode='   '))
        product = Product.objects.get(name='ماست')
        self.assertTrue(product.is_internal_barcode)

    def test_duplicate_barcode_shows_error(self):
        self.make_product(name='شکر', barcode='7777')
        self.client.force_login(self.storekeeper)
        response = self.client.post(reverse('products:product_add'), self.payload(barcode='7777'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('barcode', response.context['form'].errors)
        self.assertFalse(Product.objects.filter(name='ماست').exists())

    def test_negative_price_rejected(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(reverse('products:product_add'), self.payload(purchase_price=-5))
        self.assertEqual(response.status_code, 200)
        self.assertIn('purchase_price', response.context['form'].errors)
        self.assertFalse(Product.objects.filter(name='ماست').exists())

    def test_sale_price_lower_shows_warning(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            reverse('products:product_add'),
            self.payload(purchase_price=90000, sale_price=80000),
            follow=True,
        )
        self.assertTrue(Product.objects.filter(name='ماست').exists())
        self.assertContains(response, 'قیمت فروش از قیمت خرید کمتر است.')


class ProductEditPriceRuleTests(BaseProductsTestCase):
    """Tests the price rule and barcode rules on the edit page."""

    def setUp(self):
        super().setUp()
        self.product = self.make_product()

    def edit_url(self, product=None):
        return reverse('products:product_edit', args=[(product or self.product).pk])

    def post_data(self, **over):
        # A NEW name and NEW prices, as if the user removed the "disabled"
        # attribute in the browser before submitting.
        data = {
            'name': 'برنج ممتاز', 'barcode': '1111', 'group': self.group.pk, 'unit': 'kg',
            'min_stock': 5, 'purchase_price': 1, 'sale_price': 2,
        }
        data.update(over)
        return data

    def test_storekeeper_prices_are_ignored(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(self.edit_url(), self.post_data())
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        # Prices must NOT change for a storekeeper ...
        self.assertEqual(self.product.purchase_price, 100000)
        self.assertEqual(self.product.sale_price, 120000)
        # ... but other fields did change.
        self.assertEqual(self.product.name, 'برنج ممتاز')

    def test_manager_prices_are_changed(self):
        self.client.force_login(self.manager)
        response = self.client.post(self.edit_url(), self.post_data())
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.purchase_price, 1)
        self.assertEqual(self.product.sale_price, 2)

    def test_barcode_cannot_become_empty(self):
        self.client.force_login(self.manager)
        response = self.client.post(self.edit_url(), self.post_data(barcode=''))
        self.assertEqual(response.status_code, 200)
        self.assertIn('barcode', response.context['form'].errors)
        self.product.refresh_from_db()
        self.assertEqual(self.product.barcode, '1111')  # unchanged

    def test_barcode_cannot_become_existing(self):
        self.make_product(name='شکر', barcode='2222')
        self.client.force_login(self.manager)
        response = self.client.post(self.edit_url(), self.post_data(barcode='2222'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('barcode', response.context['form'].errors)

    def test_internal_barcode_change_sets_flag_false(self):
        internal = self.make_product(name='چای', barcode='')
        self.assertTrue(internal.is_internal_barcode)
        self.client.force_login(self.manager)
        self.client.post(self.edit_url(internal), self.post_data(name='چای', barcode='9999'))
        internal.refresh_from_db()
        self.assertEqual(internal.barcode, '9999')
        self.assertFalse(internal.is_internal_barcode)


class ProductToggleTests(BaseProductsTestCase):
    def setUp(self):
        super().setUp()
        self.product = self.make_product()

    def toggle_url(self):
        return reverse('products:product_toggle', args=[self.product.pk])

    def test_manager_and_storekeeper_can_toggle(self):
        for user in (self.manager, self.storekeeper):
            self.product.is_active = True
            self.product.save(update_fields=['is_active'])
            self.client.force_login(user)
            # Deactivate
            self.client.post(self.toggle_url())
            self.product.refresh_from_db()
            self.assertFalse(self.product.is_active)
            # Reactivate
            self.client.post(self.toggle_url())
            self.product.refresh_from_db()
            self.assertTrue(self.product.is_active)

    def test_get_not_allowed(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.toggle_url())
        self.assertEqual(response.status_code, 405)

    def test_product_is_never_deleted(self):
        self.client.force_login(self.storekeeper)
        self.client.post(self.toggle_url())
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())


class LabelPrintTests(BaseProductsTestCase):
    """Label printing pages: server-side SVG, label types and access (step 5)."""

    def setUp(self):
        super().setUp()
        self.product = self.make_product(name='برنج', barcode='1111', sale_price=120000)

    def label_url(self, product=None):
        return reverse('products:product_label', args=[(product or self.product).pk])

    def test_manager_and_storekeeper_see_label_with_svg(self):
        for user in (self.manager, self.storekeeper):
            self.client.force_login(user)
            response = self.client.get(self.label_url())
            self.assertEqual(response.status_code, 200)
            # The barcode itself must be rendered server-side as inline SVG.
            self.assertContains(response, '<svg')
            self.assertContains(response, 'برنج')
            self.assertContains(response, '1111')
            self.assertContains(response, '120,000')

    def test_barcode_uses_code128_not_ean13(self):
        """The 13-digit internal code has no EAN-13 check digit, so Code 128
        is used. The human-readable text must be the code unchanged, with no
        check digit appended (an EAN-13 writer would append one)."""
        self.client.force_login(self.manager)
        response = self.client.get(self.label_url())
        self.assertContains(response, '<svg')
        self.assertContains(response, '>1111</text>')

    def test_shelf_label_has_no_barcode(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.label_url(), {'type': 'shelf'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<svg')
        self.assertContains(response, 'label-shelf')
        self.assertContains(response, '120,000')

    def test_invalid_label_type_falls_back_to_barcode(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.label_url(), {'type': 'unknown'})
        self.assertEqual(response.context['label_type'], 'barcode')
        self.assertContains(response, '<svg')

    def test_inactive_product_label_is_still_printed(self):
        self.product.is_active = False
        self.product.save(update_fields=['is_active'])
        self.client.force_login(self.storekeeper)
        response = self.client.get(self.label_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'برنج')
        self.assertContains(response, '<svg')

    def test_copies_is_clamped_to_max(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.label_url(), {'copies': 9999})
        self.assertEqual(response.context['copies'], MAX_LABEL_COPIES)
        self.assertEqual(response.content.count(b'class="label"'), MAX_LABEL_COPIES)

    def test_invalid_copies_defaults_to_one(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.label_url(), {'copies': 'abc'})
        self.assertEqual(response.context['copies'], 1)

    def test_cashier_and_accountant_forbidden(self):
        for user in (self.cashier, self.accountant):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.label_url()).status_code, 403)
            self.assertEqual(
                self.client.get(reverse('products:product_labels')).status_code, 403
            )

    def test_unauthenticated_redirected_to_login(self):
        response = self.client.get(self.label_url())
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_selection_page_lists_products_and_checkboxes(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_labels'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'برنج')
        self.assertContains(response, f'select_{self.product.pk}')

    def test_internal_only_filter(self):
        self.make_product(name='چای', barcode='')  # gets an internal barcode
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse('products:product_labels'), {'internal_only': '1'}
        )
        self.assertContains(response, 'چای')
        self.assertNotContains(response, 'برنج')

    def test_batch_print_repeats_labels_per_count(self):
        other = self.make_product(name='شکر', barcode='2222')
        self.client.force_login(self.manager)
        response = self.client.post(reverse('products:product_labels'), {
            f'select_{self.product.pk}': '1', f'count_{self.product.pk}': '3',
            f'select_{other.pk}': '1', f'count_{other.pk}': '2',
            'type': 'barcode',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<svg')
        # 3 copies of the first product plus 2 of the second = 5 labels.
        self.assertEqual(response.content.count(b'class="label"'), 5)

    def test_batch_print_with_no_selection_shows_nothing(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('products:product_labels'), {'type': 'barcode'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.count(b'class="label"'), 0)
        self.assertContains(response, 'هیچ کالایی برای چاپ انتخاب نشده است.')

    def test_product_list_has_label_buttons(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('products:product_list'))
        self.assertContains(response, reverse('products:product_label', args=[self.product.pk]))
        self.assertContains(response, reverse('products:product_labels'))

    def test_add_success_message_contains_label_link(self):
        self.client.force_login(self.storekeeper)
        response = self.client.post(
            reverse('products:product_add'),
            {
                'name': 'ماست', 'barcode': '', 'group': self.group.pk, 'unit': 'kg',
                'purchase_price': 50000, 'sale_price': 60000, 'min_stock': 2,
            },
            follow=True,
        )
        product = Product.objects.get(name='ماست')
        self.assertContains(response, reverse('products:product_label', args=[product.pk]))
        self.assertContains(response, 'چاپ برچسب')


class PriceChangeLogTests(BaseProductsTestCase):
    """A manager's price changes are logged and shown in the edit page (step 6)."""

    def setUp(self):
        super().setUp()
        self.product = self.make_product(
            name='برنج', barcode='1111', purchase_price=100000, sale_price=120000,
        )

    def edit_url(self):
        return reverse('products:product_edit', args=[self.product.pk])

    def post_data(self, **over):
        data = {
            'name': 'برنج', 'barcode': '1111', 'group': self.group.pk, 'unit': 'kg',
            'min_stock': 5, 'purchase_price': 100000, 'sale_price': 120000,
        }
        data.update(over)
        return data

    def test_manager_price_change_creates_log(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.edit_url(), self.post_data(purchase_price=150000, sale_price=180000)
        )
        self.assertEqual(response.status_code, 302)
        log = PriceChangeLog.objects.get(product=self.product)
        self.assertEqual(log.old_purchase_price, 100000)
        self.assertEqual(log.new_purchase_price, 150000)
        self.assertEqual(log.old_sale_price, 120000)
        self.assertEqual(log.new_sale_price, 180000)
        self.assertEqual(log.changed_by, self.manager)

    def test_manager_edit_without_price_change_creates_no_log(self):
        self.client.force_login(self.manager)
        self.client.post(self.edit_url(), self.post_data(name='برنج ممتاز'))
        self.assertEqual(PriceChangeLog.objects.count(), 0)

    def test_partial_price_change_logs_both_prices(self):
        self.client.force_login(self.manager)
        self.client.post(self.edit_url(), self.post_data(sale_price=200000))
        log = PriceChangeLog.objects.get(product=self.product)
        # The purchase price did not change but is still recorded.
        self.assertEqual(log.old_purchase_price, 100000)
        self.assertEqual(log.new_purchase_price, 100000)
        self.assertEqual(log.new_sale_price, 200000)

    def test_storekeeper_price_change_creates_no_log(self):
        self.client.force_login(self.storekeeper)
        self.client.post(self.edit_url(), self.post_data(purchase_price=1, sale_price=2))
        self.assertEqual(PriceChangeLog.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.purchase_price, 100000)
        self.assertEqual(self.product.sale_price, 120000)

    def test_history_visible_to_manager(self):
        self.client.force_login(self.manager)
        self.client.post(self.edit_url(), self.post_data(sale_price=180000))
        response = self.client.get(self.edit_url())
        self.assertContains(response, 'تاریخچهٔ قیمت')
        self.assertContains(response, '180,000')

    def test_history_hidden_from_storekeeper(self):
        self.client.force_login(self.manager)
        self.client.post(self.edit_url(), self.post_data(sale_price=180000))
        self.client.force_login(self.storekeeper)
        response = self.client.get(self.edit_url())
        self.assertNotContains(response, 'تاریخچهٔ قیمت')

    def test_admin_is_read_only(self):
        model_admin = PriceChangeLogAdmin(PriceChangeLog, AdminSite())
        self.assertFalse(model_admin.has_add_permission(None))
        self.assertFalse(model_admin.has_change_permission(None))
        self.assertFalse(model_admin.has_delete_permission(None))
