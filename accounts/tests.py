from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .lockout import MAX_ATTEMPTS

User = get_user_model()

# A password that passes Django's validators.
GOOD_PASSWORD = 'Passw0rd!23'
NEW_PASSWORD = 'NewStr0ng!23'


def make_user(username, password=GOOD_PASSWORD, role='cashier', **kwargs):
    """Small helper to create a user with a role."""
    return User.objects.create_user(username=username, password=password, role=role, **kwargs)


class LoginTests(TestCase):
    def setUp(self):
        self.user = make_user('ali')

    def test_successful_login_redirects_and_resets_attempts(self):
        # A previous failure should be cleared by a successful login.
        self.user.failed_login_attempts = 3
        self.user.save()

        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'ali', 'password': GOOD_PASSWORD},
        )

        self.assertRedirects(response, reverse('accounts:dashboard'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 0)

    def test_wrong_password_increases_attempts(self):
        self.client.post(
            reverse('accounts:login'),
            {'username': 'ali', 'password': 'wrong-password'},
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 1)

    def test_account_locked_after_five_wrong_passwords(self):
        for _ in range(MAX_ATTEMPTS):
            self.client.post(
                reverse('accounts:login'),
                {'username': 'ali', 'password': 'wrong-password'},
            )

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

        # Even the correct password must not work now.
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'ali', 'password': GOOD_PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unknown_username_shows_generic_error_and_creates_nothing(self):
        before = User.objects.count()
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'nobody', 'password': 'whatever'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'نام کاربری یا رمز عبور اشتباه است.')
        self.assertEqual(User.objects.count(), before)
        self.assertNotIn('_auth_user_id', self.client.session)


class AccessTests(TestCase):
    def setUp(self):
        self.cashier = make_user('cash', role='cashier')
        self.storekeeper = make_user('store', role='storekeeper')

    def test_unauthenticated_user_is_redirected_to_login(self):
        response = self.client.get(reverse('accounts:users'))
        self.assertRedirects(
            response,
            '/login/?next=' + reverse('accounts:users'),
            fetch_redirect_response=False,
        )

    def test_cashier_gets_403_on_users_and_products(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse('accounts:users')).status_code, 403)
        self.assertEqual(self.client.get(reverse('accounts:products')).status_code, 403)

    def test_storekeeper_gets_200_on_products(self):
        self.client.force_login(self.storekeeper)
        self.assertEqual(self.client.get(reverse('accounts:products')).status_code, 200)


class UserManagementTests(TestCase):
    def setUp(self):
        self.manager = make_user('boss', role='manager')
        self.cashier = make_user('cash', role='cashier')

    def test_manager_can_open_user_list(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('accounts:users')).status_code, 200)

    def test_manager_can_add_user(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('accounts:user_add'), {
            'username': 'newuser',
            'first_name': 'نام',
            'last_name': 'خانوادگی',
            'role': 'cashier',
            'password': GOOD_PASSWORD,
            'password_confirm': GOOD_PASSWORD,
        })
        self.assertRedirects(response, reverse('accounts:users'))
        self.assertTrue(User.objects.filter(username='newuser').exists())

    def test_cashier_gets_403_on_add_user(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse('accounts:user_add')).status_code, 403)

    def test_manager_cannot_deactivate_himself(self):
        self.client.force_login(self.manager)
        self.client.post(reverse('accounts:user_toggle', args=[self.manager.pk]))
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

    def test_activating_user_resets_failed_attempts(self):
        locked = make_user('locked', role='cashier')
        locked.is_active = False
        locked.failed_login_attempts = MAX_ATTEMPTS
        locked.save()

        self.client.force_login(self.manager)
        self.client.post(reverse('accounts:user_toggle', args=[locked.pk]))

        locked.refresh_from_db()
        self.assertTrue(locked.is_active)
        self.assertEqual(locked.failed_login_attempts, 0)


class PasswordChangeTests(TestCase):
    def test_user_can_change_password_and_login_with_new_one(self):
        user = make_user('ali', role='cashier')
        self.client.force_login(user)

        response = self.client.post(reverse('accounts:password_change'), {
            'old_password': GOOD_PASSWORD,
            'new_password1': NEW_PASSWORD,
            'new_password2': NEW_PASSWORD,
        })
        self.assertRedirects(response, reverse('accounts:password_change_done'))

        # Log out, then log in with the new password.
        self.client.logout()
        login_response = self.client.post(
            reverse('accounts:login'),
            {'username': 'ali', 'password': NEW_PASSWORD},
        )
        self.assertRedirects(login_response, reverse('accounts:dashboard'))
