from decimal import Decimal
import uuid
from django.db import models


class ProcurementCycle(models.Model):
    class SourcingMode(models.TextChoices):
        NETWORK = "NETWORK", "Jaringan Pemasok Terverifikasi"
        CONTRACT = "CONTRACT", "Pemasok Kontrak Bulanan"

    class Status(models.TextChoices):
        SOURCING = "SOURCING", "Tahap 2 · Menunggu Balasan WA"
        NEEDS_DECISION = "NEEDS_DECISION", "Tahap 2 · Perlu Keputusan Harga / Stok"
        PENDING_PO_APPROVAL = "PENDING_PO_APPROVAL", "Tahap 3 · Menunggu Persetujuan PO"
        PO_ISSUED = "PO_ISSUED", "Tahap 4 · Pengiriman & QC Surat Jalan"
        COMPLETED = "COMPLETED", "Tahap 5 · Selesai & Masuk Keuangan"
        CANCELLED = "CANCELLED", "Dibatalkan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kitchen = models.ForeignKey(
        "profiles.KitchenProfile",
        on_delete=models.CASCADE,
        related_name="cycles",
    )
    menu = models.ForeignKey(
        "menu.Menu",
        on_delete=models.PROTECT,
        related_name="cycles",
    )
    target_date = models.DateField()
    portions = models.PositiveIntegerField()
    stock_snapshot = models.JSONField(default=dict, blank=True)
    sourcing_mode = models.CharField(
        max_length=16,
        choices=SourcingMode.choices,
        default=SourcingMode.NETWORK,
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.SOURCING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.menu.menu_name} ({self.portions} porsi · {self.target_date})"

    @property
    def current_stage(self):
        mapping = {
            self.Status.SOURCING: 2,
            self.Status.NEEDS_DECISION: 2,
            self.Status.PENDING_PO_APPROVAL: 3,
            self.Status.PO_ISSUED: 4,
            self.Status.COMPLETED: 5,
            self.Status.CANCELLED: 0,
        }
        return mapping.get(self.status, 2)


class SupplierOffer(models.Model):
    class Status(models.TextChoices):
        WAITING_REPLY = "WAITING_REPLY", "Menunggu Balasan WA"
        REPLIED = "REPLIED", "Sudah Balas"
        TIMED_OUT = "TIMED_OUT", "Lewat Batas Waktu"
        SELECTED = "SELECTED", "Terpilih (Alokasi PO)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(
        ProcurementCycle,
        on_delete=models.CASCADE,
        related_name="offers",
    )
    recipe_component = models.ForeignKey(
        "menu.RecipeComponent",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    requested_qty = models.DecimalField(max_digits=12, decimal_places=3)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.WAITING_REPLY,
    )
    response_deadline = models.DateTimeField()
    available_qty = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    allocated_qty = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
    )
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    shipping_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    effective_unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    message_log = models.JSONField(default=list, blank=True)
    is_negotiated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["recipe_component__item_name", "effective_unit_price", "-supplier__reputation_score"]

    def __str__(self):
        return f"{self.supplier.supplier_name} -> {self.recipe_component.item_name} ({self.status})"

    @property
    def allocated_subtotal(self):
        if not self.unit_price or self.allocated_qty <= 0:
            return Decimal("0.00")
        return (self.allocated_qty * self.unit_price + (self.shipping_fee or Decimal("0"))).quantize(Decimal("0.01"))

    def save(self, *args, **kwargs):
        if self.unit_price is not None and Decimal(str(self.unit_price)) > 0:
            u_price = Decimal(str(self.unit_price))
            ship = Decimal(str(self.shipping_fee or 0))
            alloc = Decimal(str(self.allocated_qty or 0))
            avail = Decimal(str(self.available_qty or 0))
            req = Decimal(str(self.requested_qty or 0))

            if alloc > 0:
                basis = alloc
            elif avail > 0 and req > 0:
                basis = min(avail, req)
            elif avail > 0:
                basis = avail
            else:
                basis = req

            if basis > 0:
                self.effective_unit_price = (u_price + (ship / basis)).quantize(Decimal("0.01"))
            else:
                self.effective_unit_price = u_price.quantize(Decimal("0.01"))
        super().save(*args, **kwargs)


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Dikirim · Menunggu Kedatangan & QC"
        PENDING_BACKUP_APPROVAL = "PENDING_BACKUP_APPROVAL", "Menunggu Persetujuan Pemasok Cadangan"
        EMERGENCY_MANUAL = "EMERGENCY_MANUAL", "Cadangan Habis · Beli Mandiri Darurat"
        COMPLETED = "COMPLETED", "Selesai · Sesuai Surat Jalan"
        COMPLETED_ADJUSTED = "COMPLETED_ADJUSTED", "Selesai · Koreksi Berat Surat Jalan"
        CANCELLED = "CANCELLED", "Dibatalkan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(
        ProcurementCycle,
        on_delete=models.CASCADE,
        related_name="purchase_orders",
    )
    recipe_component = models.ForeignKey(
        "menu.RecipeComponent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )
    item_name = models.CharField(max_length=120)
    unit = models.CharField(max_length=16)
    supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.CASCADE,
        related_name="purchase_orders",
    )
    po_number = models.CharField(max_length=40, unique=True)
    ordered_qty = models.DecimalField(max_digits=12, decimal_places=3)
    agreed_unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    shipping_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    gross_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    is_backup = models.BooleanField(default=False)
    proposed_backup_supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="proposed_backup_pos",
    )
    excluded_supplier_ids = models.JSONField(default=list, blank=True)
    received_qty = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    delivery_note_photo = models.ImageField(
        upload_to="delivery_notes/%Y/%m/",
        null=True,
        blank=True,
    )
    receiving_notes = models.TextField(blank=True)
    deduction_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    net_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    status = models.CharField(
        max_length=28,
        choices=Status.choices,
        default=Status.ISSUED,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.po_number} · {self.item_name} ({self.supplier.supplier_name})"

    def save(self, *args, **kwargs):
        ord_q = Decimal(str(self.ordered_qty or 0))
        u_price = Decimal(str(self.agreed_unit_price or 0))
        ship = Decimal(str(self.shipping_fee or 0))
        self.gross_amount = (ord_q * u_price + ship).quantize(Decimal("0.01"))

        if self.received_qty is not None:
            rec_q = Decimal(str(self.received_qty))
            if rec_q < ord_q:
                shortfall = ord_q - rec_q
                self.deduction_amount = (shortfall * u_price).quantize(Decimal("0.01"))
            else:
                self.deduction_amount = Decimal("0.00")
        elif self.status == self.Status.COMPLETED:
            self.deduction_amount = Decimal("0.00")

        self.net_amount = max(Decimal("0.00"), (self.gross_amount - self.deduction_amount).quantize(Decimal("0.01")))
        super().save(*args, **kwargs)
