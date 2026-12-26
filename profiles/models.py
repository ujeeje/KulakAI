import datetime
import uuid
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    def create_user(self, email, full_name, password=None, **extra_fields):
        if not email:
            raise ValueError("Email wajib diisi.")
        email = self.normalize_email(email)
        user = self.model(email=email, full_name=full_name, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, full_name, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(email, full_name, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=140)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"


class KitchenProfile(models.Model):
    class BankChoices(models.TextChoices):
        BCA = "BCA", "BCA"
        BRI = "BRI", "BRI"
        BNI = "BNI", "BNI"
        MANDIRI = "MANDIRI", "MANDIRI"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    manager = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kitchenprofile",
    )
    kitchen_name = models.CharField(max_length=160)
    address = models.TextField()
    daily_portion_capacity = models.PositiveIntegerField(default=1000)
    official_whatsapp_number = models.CharField(max_length=32)
    rfq_timeout_minutes = models.PositiveIntegerField(default=90)
    delivery_deadline = models.TimeField(default=datetime.time(5, 0))
    preferred_va_bank = models.CharField(
        max_length=16,
        choices=BankChoices.choices,
        default=BankChoices.BCA,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.kitchen_name} — {self.manager.full_name}"
