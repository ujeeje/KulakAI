from typing import Literal, Optional
from pydantic import BaseModel, Field

ConstraintIssueType = Literal[
    "LATE_DELIVERY",
    "UNIT_MISMATCH",
    "ITEM_SUBSTITUTION",
    "PAYMENT_TERMS",
]


class SupplierReplyExtraction(BaseModel):
    intent: Literal[
        "OFFER_COMPLETE",
        "NEED_CLARIFICATION",
        "OUT_OF_STOCK",
        "NEGO_RESPONSE",
        "PO_CONFIRMED",
    ] = Field(
        description=(
            "OFFER_COMPLETE jika stok>0, harga>0, ongkir>=0, sanggup tiba <= batas jam QC, dan tidak ada kendala syarat. "
            "NEED_CLARIFICATION jika ada data kosong, tanya balik, atau syarat bentrok (jam kirim telat, wajib DP, beda satuan/barang). "
            "OUT_OF_STOCK jika barang habis/kosong, menolak kirim, atau tegas tidak sanggup memenuhi batas jam tiba/komoditas diminta. "
            "NEGO_RESPONSE jika membalas negosiasi harga. "
            "PO_CONFIRMED jika mengonfirmasi siap kirim atas PO resmi."
        )
    )
    available_qty: Optional[float] = Field(
        default=None,
        description="Jumlah stok wajar sesuai satuan RFQ (mis. 50.0; 0 jika habis/menolak; null jika belum disebut/satuan belum jelas).",
    )
    unit_price: Optional[float] = Field(
        default=None,
        description="Harga per 1 satuan RFQ dalam Rupiah (jika pemasok sebut harga total/borongan mis. 'total 1,5 jt' untuk 50kg, bagi menjadi 30000; null jika belum disebut).",
    )
    shipping_fee: Optional[float] = Field(
        default=None,
        description="Total ongkos kirim dalam Rupiah (mis. '15rb' -> 15000; 'gratis/free' -> 0; null jika belum disebut).",
    )
    can_meet_deadline: Optional[bool] = Field(
        default=None,
        description=(
            "False jika pemasok menawar/menyebut jam kirim LEWAT dari batas jam tiba dapur (mis. jam 6 pagi padahal batas 05:00 WIB). "
            "True jika pemasok menyanggupi kirim sesuai/sebelum batas jam tiba. null jika belum dibahas."
        ),
    )
    constraint_issue: Optional[ConstraintIssueType] = Field(
        default=None,
        description=(
            "Isi 'LATE_DELIVERY' jika pemasok minta kirim lewat batas jam tiba; "
            "'UNIT_MISMATCH' jika satuan beda (ekor/karung/peti) tanpa konversi ke satuan RFQ; "
            "'ITEM_SUBSTITUTION' jika menawarkan barang berbeda dari komoditas RFQ; "
            "'PAYMENT_TERMS' jika memaksa DP/tunai di muka (dapur bayar via VA pasca-QC Surat Jalan); "
            "atau null jika semua syarat cocok."
        ),
    )
    reply_if_incomplete: Optional[str] = Field(
        default=None,
        description=(
            "WAJIB diisi kalimat balasan WA formal-sopan staf Purchasing B2B ('Pak/Bu', TANPA 'hehehe'/'Kak') "
            "saat intent == NEED_CLARIFICATION. Isi null jika intent == OFFER_COMPLETE atau OUT_OF_STOCK."
        ),
    )


class DecisionVerdict(BaseModel):
    action: Literal["ALLOW", "BLOCK_SPAM", "OUT_OF_STOCK", "SKIPPED"] = "SKIPPED"
    category: Optional[str] = None
    confidence: float = 0.0
    model_used: Optional[str] = None
    latency_ms: int = 0
    input_tokens: int = 0
    note: Optional[str] = None


class ExtractionResult(BaseModel):
    data: SupplierReplyExtraction
    model_used: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    decision_verdict: Optional[DecisionVerdict] = None
    guardrail_triggered: Optional[str] = None


GOOGLE_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {
            "type": "STRING",
            "enum": [
                "OFFER_COMPLETE",
                "NEED_CLARIFICATION",
                "OUT_OF_STOCK",
                "NEGO_RESPONSE",
                "PO_CONFIRMED",
            ],
        },
        "available_qty": {"type": "NUMBER", "nullable": True},
        "unit_price": {"type": "NUMBER", "nullable": True},
        "shipping_fee": {"type": "NUMBER", "nullable": True},
        "can_meet_deadline": {"type": "BOOLEAN", "nullable": True},
        "constraint_issue": {
            "type": "STRING",
            "enum": [
                "LATE_DELIVERY",
                "UNIT_MISMATCH",
                "ITEM_SUBSTITUTION",
                "PAYMENT_TERMS",
            ],
            "nullable": True,
        },
        "reply_if_incomplete": {"type": "STRING", "nullable": True},
    },
    "required": [
        "intent",
        "available_qty",
        "unit_price",
        "shipping_fee",
        "can_meet_deadline",
        "constraint_issue",
        "reply_if_incomplete",
    ],
}
