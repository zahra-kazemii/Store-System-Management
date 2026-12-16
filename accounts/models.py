from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        MANAGER = 'manager', 'مدیر'
        CASHIER = 'cashier', 'صندوقدار'
        STOREKEEPER = 'storekeeper', 'انباردار'
        ACCOUNTANT = 'accountant', 'حسابدار'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CASHIER,
        verbose_name='نقش',
    )
    failed_login_attempts = models.IntegerField(
        default=0,
        verbose_name='تعداد تلاش‌های ناموفق ورود',
    )

    def __str__(self):
        return self.username
