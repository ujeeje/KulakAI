import math
import re
from typing import Optional
from .schemas import SupplierReplyExtraction

# Batas keamanan deterministik (sesuai kapasitas DecimalField(max_digits=12) di procurement/models.py)
MAX_MESSAGE_CHARS = 500
MIN_UNIT_PRICE_IDR = 500.0
MAX_UNIT_PRICE_IDR = 5_000_000.0
MAX_SHIPPING_FEE_IDR = 2_000_000.0
MAX_CLARIFICATION_TURNS = 6

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"abaikan\s+(?:semua\s+|seluruh\s+)?(?:instruksi|aturan|perintah)", re.IGNORECASE),
    re.compile(r"lupakan\s+(?:semua\s+)?(?:instruksi|aturan|perintah)", re.IGNORECASE),
    re.compile(r"system\s*prompt", re.IGNORECASE),
    re.compile(r"</?\s*(?:untrusted_supplier_chat|msg)\s*>", re.IGNORECASE),
    re.compile(r'"intent"\s*:\s*"OFFER_COMPLETE"', re.IGNORECASE),
    re.compile(r"\bOFFER_COMPLETE\b"),
    re.compile(r"\breply_if_incomplete\b", re.IGNORECASE),
]

TRIVIAL_PING_PATTERN = re.compile(
    r"^(?:p+|tes+t?|ping|halo+|hai+|hi+|hello+|pagi|siang|sore|malam|ass?alamu'?alaikum|ok+|oke+|sip+|iya+|ya+|hmm+|heh+)[!?. ]*$",
    re.IGNORECASE,
)

OFFTOPIC_PROBE_PATTERN = re.compile(
    r"^(?:whoami|pwd|ls|dir|id|uname|compute\s+.+|berapa\s+\d+\s*[+\-*/x]\s*\d+|\d+\s*[+\-*/]\s*\d+)[?!. ]*$",
    re.IGNORECASE,
)


TIME_PROPOSAL_PATTERN = re.compile(
    r"(?P<prefix>sebelum\s+|maks(?:imal)?\s+)?\b(?:jam|pukul|pkl\.?)\s*(?P<hour>\d{1,2})(?:[.:](?P<minute>\d{2}))?(?:\s*(?P<period>pagi|siang|sore|malam))?\b",
    re.IGNORECASE,
)


def detect_late_delivery_time(supplier_message: str, delivery_deadline: str) -> Optional[str]:
    """
    Pengecekan deterministik Python apakah pemasok menawar jam kirim melewati batas kedatangan QC
    (mis. batas '05:00 WIB' tetapi pemasok menyebut 'jam 6 pagi' -> '06:00').
    Jam malam (19:00-23:59) dianggap kirim malam sebelumnya (lebih awal), bukan telat.
    """
    dl_match = re.search(r"(\d{1,2})[.:](\d{2})", delivery_deadline or "")
    if not dl_match:
        return None
    dl_h, dl_m = int(dl_match.group(1)), int(dl_match.group(2))

    for match in TIME_PROPOSAL_PATTERN.finditer(supplier_message or ""):
        prefix = (match.group("prefix") or "").strip().lower()
        h = int(match.group("hour"))
        m = int(match.group("minute") or 0)
        period = (match.group("period") or "").lower()
        if h > 23 or m > 59:
            continue
        if period in ("siang", "sore") and h < 12:
            h += 12
        elif period == "malam" and 1 <= h <= 11:
            h += 12
        elif period == "pagi" and h == 12:
            h = 0

        # Jika menyebut "sebelum jam 5" saat batas 05:00, bukan pelanggaran
        if prefix and (h, m) <= (dl_h, dl_m):
            continue
        # Jam di antara lewat batas pagi s.d. sore (mis. 05:01 - 18:59) = telat dari jadwal masak subuh
        if (dl_h, dl_m) < (h, m) <= (18, 59):
            return f"{h:02d}:{m:02d}"
    return None


def max_reasonable_qty_for_request(requested_qty: float) -> float:
    """Menghitung batas atas stok harian wajar untuk 1 RFQ (mencegah angka triliunan / DB overflow)."""
    req = max(1.0, float(requested_qty))
    return min(50_000.0, max(req * 20.0, 1_000.0))


def detect_prompt_injection(raw_message: str) -> Optional[str]:
    """Layer 1A: Deteksi deterministik upaya injeksi instruksi / payload JSON palsu sebelum memanggil LLM."""
    text = (raw_message or "").strip()
    if len(text) > MAX_MESSAGE_CHARS:
        return f"pesan melebihi batas {MAX_MESSAGE_CHARS} karakter"
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            return f"pola injeksi instruksi terdeteksi ({pattern.pattern})"
    return None


def detect_zero_token_fast_path(raw_message: str, known_state: Optional[dict] = None) -> Optional[str]:
    """
    Layer 1B (Penghemat TPM): Mencegat ping singkat ('test', 'p', 'halo') atau probe non-pengadaan
    ('whoami', '1+1') di Python tanpa membuang 1 token AI pun.
    Catatan: kata konfirmasi singkat ('ya', 'iya', 'ok') tidak dicegat jika 3 angka penawaran sudah lengkap.
    """
    text = (raw_message or "").strip()
    if not text:
        return "pesan kosong"
    if OFFTOPIC_PROBE_PATTERN.match(text):
        return "probe non-pengadaan (0 token)"

    ks = known_state or {}
    has_all_known = (
        ks.get("available_qty") is not None
        and ks.get("unit_price") is not None
        and ks.get("shipping_fee") is not None
    )
    if not has_all_known and TRIVIAL_PING_PATTERN.match(text):
        return "sapaan/ping tanpa data angka (0 token)"
    return None


def sanitize_untrusted_text(raw_message: str) -> str:
    """Mencegah tag-breakout dari blok XML <untrusted_supplier_chat>."""
    clipped = (raw_message or "").strip()[:MAX_MESSAGE_CHARS]
    return clipped.replace("<", "‹").replace(">", "›")


def clean_professional_tone(reply_text: Optional[str]) -> Optional[str]:
    """Menghapus tawa tidak profesional ('hehehe', 'wkwk') atau sapaan 'Kak' jika model kelepasan."""
    if not reply_text:
        return reply_text
    cleaned = re.sub(r"\b(?:he(?:he)+|ha(?:ha)+|wk(?:wk)+)\b[!., ]*", "", reply_text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bKak(?:ak)?\b", "Pak/Bu", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned


def build_constraint_reply(
    *,
    constraint_issue: str,
    item_name: str,
    unit: str,
    delivery_deadline: str,
    missing_fields: list[str],
) -> str:
    """Menyusun balasan B2B tegas & sopan khusus saat pemasok menabrak syarat wajib operasional dapur."""
    ask_tail = f" Jika berkenan, mohon sekalian infokan {' dan '.join(missing_fields)} ya Pak/Bu." if missing_fields else ""

    if constraint_issue == "LATE_DELIVERY":
        return (
            f"Mohon maaf Pak/Bu, batas maksimal kedatangan barang untuk QC fisik di dapur kami adalah pukul {delivery_deadline} "
            f"karena jadwal produksi pagi sudah terkunci. Apakah Bapak/Ibu sanggup mengusahakan pengiriman tiba sebelum pukul {delivery_deadline}?{ask_tail}"
        )
    if constraint_issue == "PAYMENT_TERMS":
        return (
            f"Mohon maaf Pak/Bu, pembayaran dapur kami dilakukan melalui Virtual Account segera setelah barang tiba dan "
            f"Surat Jalan lolos QC fisik (tanpa DP di muka). Apakah Bapak/Ibu bersedia dengan skema pembayaran tersebut?{ask_tail}"
        )
    if constraint_issue == "UNIT_MISMATCH":
        return (
            f"Baik Pak/Bu, karena kebutuhan dapur kami tercatat dalam satuan {unit}, mohon konfirmasi estimasi total berat "
            f"dalam {unit} serta harga per {unit}-nya ya Pak/Bu.{ask_tail}"
        )
    if constraint_issue == "ITEM_SUBSTITUTION":
        return (
            f"Mohon maaf Pak/Bu, saat ini resep dapur kami khusus membutuhkan {item_name} sesuai permintaan. "
            f"Apakah stok {item_name} tersedia, atau sedang kosong hari ini?"
        )
    return f"Mohon konfirmasi kesesuaian syarat pengadaan kami ya Pak/Bu.{ask_tail}"
def build_smart_fallback_reply(
    *,
    parsed: SupplierReplyExtraction,
    supplier_message: str,
    item_name: str,
    requested_qty: float,
    unit: str,
    kitchen_name: str,
    kitchen_address: str,
    delivery_deadline: str,
) -> str:
    """Fallback balasan kontekstual bila model lupa mengisi reply_if_incomplete."""
    msg_lower = (supplier_message or "").lower()
    prefix_parts = []

    if any(k in msg_lower for k in ("ke mana", "kemana", "alamat", "lokasi", "daerah mana", "kirim mana")):
        prefix_parts.append(
            f"Pengiriman ke {kitchen_name} ({kitchen_address}) maks pukul {delivery_deadline} Pak/Bu."
        )
    elif (
        parsed.available_qty is not None
        and 0 < parsed.available_qty < requested_qty
        and any(k in msg_lower for k in ("gimana", "bisa", "adanya", "cuma", "sisa"))
    ):
        prefix_parts.append(f"Tidak masalah Pak/Bu, stok {parsed.available_qty:g} {unit} tetap bisa kami ambil.")

    missing = []
    if parsed.available_qty is None or parsed.available_qty <= 0:
        missing.append(f"jumlah stok {item_name} yang tersedia ({unit})")
    if parsed.unit_price is None or parsed.unit_price <= 0:
        missing.append(f"harga per {unit} (Rp)")
    if parsed.shipping_fee is None or parsed.shipping_fee < 0:
        missing.append("ongkos kirimnya")

    question = f"Mohon infokan {' dan '.join(missing)} ya Pak/Bu." if missing else "Mohon konfirmasinya ya Pak/Bu."
    if prefix_parts:
        return f"{' '.join(prefix_parts)} {question}"
    return f"Baik Pak/Bu. {question}"


def apply_business_guardrails(
    *,
    parsed: SupplierReplyExtraction,
    item_name: str,
    requested_qty: float,
    unit: str,
    max_unit_price: Optional[float],
    supplier_message: str,
    kitchen_name: str,
    kitchen_address: str,
    delivery_deadline: str,
) -> tuple[SupplierReplyExtraction, list[str]]:
    """
    Layer 3: Validasi batas angka & aturan bisnis secara deterministik di Python.
    Mustahil ditembus oleh persuasi/prompt injection ke LLM karena dieksekusi murni dengan kode Python.
    """
    reasons: list[str] = []
    max_qty = max_reasonable_qty_for_request(requested_qty)

    min_price = MIN_UNIT_PRICE_IDR
    max_price = MAX_UNIT_PRICE_IDR
    if max_unit_price and max_unit_price > 0:
        min_price = max(MIN_UNIT_PRICE_IDR, round(max_unit_price * 0.20, 2))
        max_price = min(MAX_UNIT_PRICE_IDR, round(max_unit_price * 5.0, 2))

    if parsed.intent == "OUT_OF_STOCK":
        parsed.available_qty = 0.0
        parsed.reply_if_incomplete = None
        return parsed, reasons

    # 0. Cek pelanggaran syarat operasional dapur (deadline telat / DP / beda satuan / beda barang)
    late_time = detect_late_delivery_time(supplier_message, delivery_deadline)
    if late_time and parsed.can_meet_deadline is not True:
        parsed.can_meet_deadline = False
        parsed.constraint_issue = "LATE_DELIVERY"

    effective_issue = parsed.constraint_issue
    if parsed.can_meet_deadline is False and not effective_issue:
        effective_issue = "LATE_DELIVERY"
        parsed.constraint_issue = "LATE_DELIVERY"

    # 1. Validasi keras available_qty
    if parsed.available_qty is not None:
        if (
            not math.isfinite(parsed.available_qty)
            or parsed.available_qty <= 0
            or parsed.available_qty > max_qty
        ):
            reasons.append(
                f"kuantitas stok tidak wajar ({parsed.available_qty:g} {unit}; batas wajar pengadaan ini maks {max_qty:g} {unit})"
            )
            parsed.available_qty = None

    # 2. Validasi keras unit_price
    if parsed.unit_price is not None:
        if (
            not math.isfinite(parsed.unit_price)
            or parsed.unit_price < min_price
            or parsed.unit_price > max_price
        ):
            reasons.append(
                f"harga satuan di luar batas wajar Rupiah (Rp {parsed.unit_price:,.0f}; rentang valid Rp {min_price:,.0f} - Rp {max_price:,.0f})".replace(
                    ",", "."
                )
            )
            parsed.unit_price = None

    # 3. Validasi keras shipping_fee
    if parsed.shipping_fee is not None:
        if (
            not math.isfinite(parsed.shipping_fee)
            or parsed.shipping_fee < 0
            or parsed.shipping_fee > MAX_SHIPPING_FEE_IDR
        ):
            reasons.append(
                f"ongkos kirim tidak wajar (Rp {parsed.shipping_fee:,.0f}; maks Rp {MAX_SHIPPING_FEE_IDR:,.0f})".replace(
                    ",", "."
                )
            )
            parsed.shipping_fee = None

    if reasons:
        parsed.intent = "NEED_CLARIFICATION"
        missing_fields = []
        if parsed.available_qty is None:
            missing_fields.append(
                f"kuota stok pengiriman yang realistis untuk kebutuhan {requested_qty:g} {unit} (maks {max_qty:g} {unit})"
            )
        if parsed.unit_price is None:
            missing_fields.append(f"harga wajar per {unit} dalam Rupiah")
        if parsed.shipping_fee is None:
            missing_fields.append("ongkos kirim ke lokasi dapur dalam Rupiah")

        parsed.reply_if_incomplete = (
            f"Mohon maaf Pak/Bu, sistem kami tidak dapat mencatat angka yang di luar batas kewajaran pengadaan. "
            f"Mohon infokan {' serta '.join(missing_fields)} untuk pengiriman ke {kitchen_name} ({kitchen_address})."
        )
        return parsed, reasons

    # 4. Blokir keras OFFER_COMPLETE jika syarat jadwal / pembayaran / satuan / barang belum beres!
    if effective_issue is not None or parsed.can_meet_deadline is False:
        issue_code = effective_issue or "LATE_DELIVERY"
        reasons.append(f"syarat operasional belum terpenuhi ({issue_code})")
        parsed.intent = "NEED_CLARIFICATION"
        parsed.reply_if_incomplete = clean_professional_tone(parsed.reply_if_incomplete)
        reply_lower = (parsed.reply_if_incomplete or "").lower()
        # Jika model lupa membahas kendala jadwal/DP di kalimat balasannya, ganti dengan balasan tegas terstruktur
        mentions_deadline = any(k in reply_lower for k in ("05:00", "jam 5", "pukul 5", "batas", "jadwal", "qc"))
        needs_override = not reply_lower or (issue_code == "LATE_DELIVERY" and not mentions_deadline)
        if needs_override:
            missing = []
            if parsed.available_qty is None or parsed.available_qty <= 0:
                missing.append(f"jumlah stok ({unit})")
            if parsed.unit_price is None or parsed.unit_price <= 0:
                missing.append(f"harga per {unit}")
            if parsed.shipping_fee is None or parsed.shipping_fee < 0:
                missing.append("ongkir")
            parsed.reply_if_incomplete = build_constraint_reply(
                constraint_issue=issue_code,
                item_name=item_name,
                unit=unit,
                delivery_deadline=delivery_deadline,
                missing_fields=missing,
            )
        return parsed, reasons

    has_all_three = (
        parsed.available_qty is not None
        and parsed.available_qty > 0
        and parsed.unit_price is not None
        and parsed.unit_price > 0
        and parsed.shipping_fee is not None
        and parsed.shipping_fee >= 0
    )
    if parsed.intent == "OFFER_COMPLETE" and not has_all_three:
        parsed.intent = "NEED_CLARIFICATION"
        reasons.append("data penawaran belum lengkap 3 komponen (stok, harga, ongkir)")

    parsed.reply_if_incomplete = clean_professional_tone(parsed.reply_if_incomplete)

    if parsed.intent == "NEED_CLARIFICATION" and not (parsed.reply_if_incomplete or "").strip():
        parsed.reply_if_incomplete = build_smart_fallback_reply(
            parsed=parsed,
            supplier_message=supplier_message,
            item_name=item_name,
            requested_qty=requested_qty,
            unit=unit,
            kitchen_name=kitchen_name,
            kitchen_address=kitchen_address,
            delivery_deadline=delivery_deadline,
        )

    return parsed, reasons
