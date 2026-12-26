from decimal import Decimal
import uuid
from django.db import models


class Menu(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kitchen = models.ForeignKey(
        "profiles.KitchenProfile",
        on_delete=models.CASCADE,
        related_name="menus",
    )
    menu_name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-created_at"]

    def __str__(self):
        return self.menu_name

    @property
    def max_budget_per_portion(self):
        total = Decimal("0")
        for comp in self.components.all():
            total += comp.quantity * comp.max_unit_price
        return total.quantize(Decimal("0.01"))


class RecipeComponent(models.Model):
    class UnitChoices(models.TextChoices):
        KG = "kg", "kg"
        LITER = "liter", "liter"
        PCS = "pcs", "pcs"
        IKAT = "ikat", "ikat"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    menu = models.ForeignKey(
        Menu,
        on_delete=models.CASCADE,
        related_name="components",
    )
    item_name = models.CharField(max_length=120)
    quantity = models.DecimalField(max_digits=10, decimal_places=3)
    unit = models.CharField(
        max_length=16,
        choices=UnitChoices.choices,
        default=UnitChoices.KG,
    )
    max_unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["item_name"]

    def __str__(self):
        return f"{self.item_name} ({self.quantity} {self.unit})"

    @property
    def max_cost_per_portion(self):
        return (self.quantity * self.max_unit_price).quantize(Decimal("0.01"))
