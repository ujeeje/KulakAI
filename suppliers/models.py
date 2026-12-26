from decimal import Decimal, InvalidOperation
import re
import uuid
from django.db import models


def _tokenize_words(text):
    return [w for w in re.split(r"[^a-z0-9]+", (text or "").lower()) if w]


def commodity_matches_item(commodity_phrase, item_phrase):
    """
    Pencocokan komoditas berbasis kata & kata benda utama Bahasa Indonesia.
    Mencegah jebakan substring seperti 'Ayam' cocok dengan 'Bayam' atau
    'Telur Ayam' cocok dengan 'Ayam Broiler'.
    """
    c_words = _tokenize_words(commodity_phrase)
    i_words = _tokenize_words(item_phrase)
    if not c_words or not i_words:
        return False

    c_set = set(c_words)
    i_set = set(i_words)

    # Semua kata di salah satu frasa termuat utuh di frasa lainnya DAN kata utama (pertama) sama
    if c_words[0] == i_words[0]:
        # Khusus kata utama generik seperti 'bawang', 'minyak', 'tepung', 'daging', cek kata kedua jika keduanya punya
        if c_words[0] in {"bawang", "tepung", "daging"} and len(c_words) > 1 and len(i_words) > 1:
            return c_words[1] == i_words[1]
        return True

    # Jika seluruh token komoditas ada di dalam nama bahan dan panjang token >= 2 kata (mis. 'Ayam Broiler' vs 'Dada Ayam Broiler')
    if len(c_words) >= 2 and c_set.issubset(i_set):
        return True
    if len(i_words) >= 2 and i_set.issubset(c_set) and i_words[0] != "telur" and c_words[0] != "telur":
        return True

    return False


class Supplier(models.Model):
    class Status(models.TextChoices):
        REGULAR = "REGULAR", "Regular (Bayar Per Kirim)"
        CONTRACT = "CONTRACT", "Contract (Kontrak Bulanan)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kitchen = models.ForeignKey(
        "profiles.KitchenProfile",
        on_delete=models.CASCADE,
        related_name="suppliers",
    )
    supplier_name = models.CharField(max_length=160)
    contact_name = models.CharField(max_length=120)
    whatsapp_number = models.CharField(max_length=32)
    area = models.CharField(max_length=140)
    commodities = models.TextField(help_text="Daftar bahan dipisahkan koma, mis. Ayam Broiler, Telur Ayam")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.REGULAR,
    )
    contract_prices = models.JSONField(default=dict, blank=True)
    reputation_score = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        default=Decimal("95.0"),
    )
    is_verified = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-reputation_score", "supplier_name"]

    def __str__(self):
        return f"{self.supplier_name} ({self.get_status_display()})"

    @property
    def commodity_list(self):
        return [c.strip() for c in (self.commodities or "").split(",") if c.strip()]

    def matches_item(self, item_name):
        return any(commodity_matches_item(c, item_name) for c in self.commodity_list)

    def get_contract_price(self, item_name):
        if not isinstance(self.contract_prices, dict):
            return None
        for key, raw_val in self.contract_prices.items():
            if raw_val in (None, "", 0, "0"):
                continue
            if key.strip().lower() == (item_name or "").strip().lower() or commodity_matches_item(key, item_name):
                try:
                    val = Decimal(str(raw_val))
                    if val > 0:
                        return val
                except (InvalidOperation, ValueError):
                    continue
        return None
