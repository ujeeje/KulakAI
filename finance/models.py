from decimal import Decimal
import hashlib
import uuid
from django.db import models


def build_va_number(bank_code, seed_text):
    prefixes = {
        "BCA": "88010",
        "BRI": "77882",
        "BNI": "98814",
        "MANDIRI": "89022",
    }
    prefix = prefixes.get((bank_code or "BCA").upper(), "88010")
    digest = hashlib.sha256(str(seed_text).encode("utf-8")).hexdigest()
    numeric_tail = str(int(digest[:12], 16))[-10:].zfill(10)
    return f"{(bank_code or 'BCA').upper()} {prefix}{numeric_tail}"


class Invoice(models.Model):
    class InvoiceType(models.TextChoices):
        PER_DELIVERY = "PER_DELIVERY", "Per Kirim (VA)"
        MONTHLY_CONTRACT = "MONTHLY_CONTRACT", "Rekap Kontrak Bulanan"
        EMERGENCY = "EMERGENCY", "Beli Mandiri Darurat"

    class Status(models.TextChoices):
        IN_RECAP = "IN_RECAP", "Dalam Rekap Bulanan"
        UNPAID = "UNPAID", "Belum Dibayar"
        PAID = "PAID", "Lunas"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kitchen = models.ForeignKey(
        "profiles.KitchenProfile",
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    purchase_order = models.ForeignKey(
        "procurement.PurchaseOrder",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    invoice_type = models.CharField(max_length=24, choices=InvoiceType.choices)
    billing_period = models.CharField(max_length=7, help_text="Format YYYY-MM, mis. 2026-12")
    description = models.CharField(max_length=255)
    gross_amount = models.DecimalField(max_digits=14, decimal_places=2)
    deduction_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    net_amount = models.DecimalField(max_digits=14, decimal_places=2)
    va_number = models.CharField(max_length=40, blank=True)
    receipt_photo = models.ImageField(upload_to="receipts/%Y/%m/", blank=True, null=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.invoice_type} · {self.description} ({self.status})"
