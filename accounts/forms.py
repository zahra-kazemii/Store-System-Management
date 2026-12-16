from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .lockout import register_failed_attempt, reset_attempts
from .models import User


class LoginForm(AuthenticationForm):
    error_messages = {
        # (5) Same generic error for wrong username or wrong password
        'invalid_login': 'نام کاربری یا رمز عبور اشتباه است.',
        # (4) Already inactive / locked account
        'inactive': 'حساب کاربری غیرفعال یا قفل شده است. لطفاً با مدیر تماس بگیرید.',
        # (1) Account got locked now because of too many failed attempts
        'locked': 'حساب کاربری شما قفل شد. لطفاً از مدیر بخواهید آن را باز کند.',
    }

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')

        if username is not None and password:
            user = User.objects.filter(username=username).first()

            # (4) Existing but already inactive/locked user
            if user is not None and not user.is_active:
                raise ValidationError(self.error_messages['inactive'], code='inactive')

            self.user_cache = authenticate(self.request, username=username, password=password)

            if self.user_cache is None:
                # (1) Wrong password for an existing active user
                if user is not None:
                    register_failed_attempt(user)
                    if not user.is_active:
                        raise ValidationError(self.error_messages['locked'], code='locked')
                # (3)(5) Unknown username or wrong password -> same generic error
                raise ValidationError(self.error_messages['invalid_login'], code='invalid_login')

            # (2) Successful login resets the counter
            reset_attempts(self.user_cache)

        return self.cleaned_data


class UserCreateForm(forms.ModelForm):
    """Form to create a new user, with password confirmation."""
    password = forms.CharField(
        label='رمز عبور',
        widget=forms.PasswordInput,
    )
    password_confirm = forms.CharField(
        label='تکرار رمز عبور',
        widget=forms.PasswordInput,
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'role']
        labels = {
            'username': 'نام کاربری',
            'first_name': 'نام',
            'last_name': 'نام خانوادگی',
            'role': 'نقش',
        }

    def clean_password(self):
        # Use Django's password validators
        password = self.cleaned_data['password']
        validate_password(password)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        password_confirm = cleaned_data.get('password_confirm')
        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', 'رمز عبور و تکرار آن یکسان نیستند.')
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        # Never store the plain password
        user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
        return user


class UserEditForm(forms.ModelForm):
    """Form to edit only the name and role of a user."""

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'role']
        labels = {
            'first_name': 'نام',
            'last_name': 'نام خانوادگی',
            'role': 'نقش',
        }
