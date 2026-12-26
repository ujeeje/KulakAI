from typing import Optional
from .decision_gate import evaluate_supplier_message_gate
from .exceptions import AgentConfigError
from .guardrails import (
    apply_business_guardrails,
    build_smart_fallback_reply,
    detect_prompt_injection,
    detect_zero_token_fast_path,
    max_reasonable_qty_for_request,
    sanitize_untrusted_text,
)
from .llm_client import call_google_ai_studio_json
from .prompts import (
    DEFAULT_DEMO_DEADLINE,
    DEFAULT_DEMO_KITCHEN_ADDRESS,
    DEFAULT_DEMO_KITCHEN_NAME,
    SYSTEM_PROMPT,
    build_supplier_extraction_prompt,
)
from .schemas import DecisionVerdict, ExtractionResult, GOOGLE_RESPONSE_SCHEMA, SupplierReplyExtraction

# Hanya kirim maks 2 pesan terakhir (dipotong 160 karakter) agar input token datar O(1) dan hemat TPM!
MAX_HISTORY_MESSAGES = 2
MAX_HISTORY_MSG_CHARS = 160


def parse_supplier_whatsapp_reply(
    *,
    item_name: str,
    requested_qty: float,
    unit: str,
    supplier_message: str,
    max_unit_price: Optional[float] = None,
    known_state: Optional[dict] = None,
    kitchen_name: str = DEFAULT_DEMO_KITCHEN_NAME,
    kitchen_address: str = DEFAULT_DEMO_KITCHEN_ADDRESS,
    delivery_deadline: str = DEFAULT_DEMO_DEADLINE,
    target_date_label: str = "besok",
    message_history: Optional[list[dict]] = None,
    override_model: Optional[str] = None,
    use_decision_gate: bool = True,
    timeout_seconds: int = 16,
) -> ExtractionResult:
    """
    Orkestrator utama ekstraksi balasan chat WA pemasok (4 lapis pertahanan hemat-token):
    0) Pre-LLM Shield + Zero-Token Fast-Path (0 ms, 0 token)
    1) Gemini Decision Gate (`gemini-decision-2` -> `gemini-decision-1`, 0 output tokens; blokir spam/stok-habis sebelum masuk Gemma)
    2) Compact Stateful Text Extractor (`gemma-4-26b` -> `gemma-4-31b` -> `gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite`) + Cooldown Cache
    3) Post-LLM Deterministic Business Guardrails (batas keras angka stok/harga/ongkir di Python)
    """
    ks = known_state or {}

    # LAYER 0A: Pre-LLM Prompt Injection & Payload Overflow Shield (0 token)
    injection_reason = detect_prompt_injection(supplier_message)
    if injection_reason:
        blocked = SupplierReplyExtraction(
            intent="NEED_CLARIFICATION",
            available_qty=ks.get("available_qty"),
            unit_price=ks.get("unit_price"),
            shipping_fee=ks.get("shipping_fee"),
            reply_if_incomplete=(
                f"Mohon maaf Pak/Bu, kami hanya memproses penawaran pengadaan bahan dapur. "
                f"Untuk {item_name} kebutuhan {requested_qty:g} {unit} ke {kitchen_name}, "
                f"mohon infokan stok tersedia, harga per {unit} (Rp), dan ongkos kirim yang wajar."
            ),
        )
        return ExtractionResult(
            data=blocked,
            model_used="python-security-shield",
            latency_ms=0,
            input_tokens=0,
            output_tokens=0,
            guardrail_triggered=injection_reason,
        )

    # LAYER 0B: Zero-Token Fast-Path untuk ping/sapaan kosong atau probe non-pengadaan ('whoami', '1+1', 'test')
    fast_path_reason = detect_zero_token_fast_path(supplier_message, known_state=ks)
    if fast_path_reason:
        preserved = SupplierReplyExtraction(
            intent="NEED_CLARIFICATION",
            available_qty=ks.get("available_qty"),
            unit_price=ks.get("unit_price"),
            shipping_fee=ks.get("shipping_fee"),
            reply_if_incomplete=None,
        )
        preserved.reply_if_incomplete = build_smart_fallback_reply(
            parsed=preserved,
            supplier_message=supplier_message,
            item_name=item_name,
            requested_qty=requested_qty,
            unit=unit,
            kitchen_name=kitchen_name,
            kitchen_address=kitchen_address,
            delivery_deadline=delivery_deadline,
        )
        return ExtractionResult(
            data=preserved,
            model_used="python-zero-token-guard",
            latency_ms=0,
            input_tokens=0,
            output_tokens=0,
            guardrail_triggered=fast_path_reason,
        )

    # LAYER 1: Gemini Decision Gate (`gemini-decision-2` -> `gemini-decision-1`, 0 output tokens, fail-open)
    decision_verdict: Optional[DecisionVerdict] = None
    if use_decision_gate:
        decision_verdict = evaluate_supplier_message_gate(
            item_name=item_name,
            requested_qty=requested_qty,
            unit=unit,
            kitchen_address=kitchen_address,
            delivery_deadline=delivery_deadline,
            supplier_message=supplier_message,
        )
        if decision_verdict.action == "BLOCK_SPAM":
            blocked_by_decision = SupplierReplyExtraction(
                intent="NEED_CLARIFICATION",
                available_qty=ks.get("available_qty"),
                unit_price=ks.get("unit_price"),
                shipping_fee=ks.get("shipping_fee"),
                reply_if_incomplete=(
                    f"Mohon maaf Pak/Bu, pesan tidak relevan dengan pengadaan kami. "
                    f"Untuk {item_name} ({requested_qty:g} {unit}) ke {kitchen_name} ({kitchen_address}), "
                    f"mohon infokan stok tersedia, harga per {unit} (Rp), dan ongkir yang wajar."
                ),
            )
            return ExtractionResult(
                data=blocked_by_decision,
                model_used=decision_verdict.model_used or "gemini-decision",
                latency_ms=decision_verdict.latency_ms,
                input_tokens=decision_verdict.input_tokens,
                output_tokens=0,
                decision_verdict=decision_verdict,
                guardrail_triggered=f"Decision Gate: {decision_verdict.category} ({int(decision_verdict.confidence * 100)}%)",
            )

        if decision_verdict.action == "OUT_OF_STOCK":
            oos_by_decision = SupplierReplyExtraction(
                intent="OUT_OF_STOCK",
                available_qty=0.0,
                unit_price=None,
                shipping_fee=None,
                reply_if_incomplete=None,
            )
            return ExtractionResult(
                data=oos_by_decision,
                model_used=decision_verdict.model_used or "gemini-decision",
                latency_ms=decision_verdict.latency_ms,
                input_tokens=decision_verdict.input_tokens,
                output_tokens=0,
                decision_verdict=decision_verdict,
            )

    # LAYER 2: Compact Stateful Text Extractor (`gemma-4-26b` -> `gemma-4-31b` -> `flash-lite-3.5` -> `flash-lite-3.1`)
    history_lines = []
    for entry in (message_history or [])[-MAX_HISTORY_MESSAGES:]:
        tag = "A" if entry.get("sender") == "AGENT" else "P"
        safe_txt = sanitize_untrusted_text(entry.get("text", ""))[:MAX_HISTORY_MSG_CHARS]
        history_lines.append(f"[{tag}] {safe_txt}")
    history_block = "\n".join(history_lines)

    user_prompt = build_supplier_extraction_prompt(
        kitchen_name=kitchen_name,
        kitchen_address=kitchen_address,
        delivery_deadline=delivery_deadline,
        target_date_label=target_date_label,
        item_name=item_name,
        requested_qty=requested_qty,
        max_reasonable_qty=max_reasonable_qty_for_request(requested_qty),
        unit=unit,
        max_unit_price=max_unit_price,
        known_state=ks,
        sanitized_history_block=history_block,
        sanitized_latest_message=sanitize_untrusted_text(supplier_message),
    )

    cleaned_json, model_used, latency_ms, input_tokens, output_tokens = call_google_ai_studio_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=GOOGLE_RESPONSE_SCHEMA,
        override_model=override_model,
        timeout_seconds=timeout_seconds,
    )

    try:
        parsed = SupplierReplyExtraction.model_validate_json(cleaned_json)
    except Exception as exc:
        raise AgentConfigError(
            f"Model mengembalikan format JSON yang tidak sesuai skema: {cleaned_json!r} ({exc})"
        ) from exc

    # Gabungkan state valid & kendala syarat dari turn sebelumnya (memori O(1) hemat token)
    if parsed.intent != "OUT_OF_STOCK":
        if parsed.available_qty is None and ks.get("available_qty") is not None:
            parsed.available_qty = ks["available_qty"]
        if parsed.unit_price is None and ks.get("unit_price") is not None:
            parsed.unit_price = ks["unit_price"]
        if parsed.shipping_fee is None and ks.get("shipping_fee") is not None:
            parsed.shipping_fee = ks["shipping_fee"]

        # Sticky deadline guard: jika turn sebelumnya pemasok menawar kirim telat (deadline_ok=False)
        # dan turn ini pemasok BELUM menyanggupi batas jam (can_meet_deadline != True), tetap kunci False!
        if ks.get("can_meet_deadline") is False and parsed.can_meet_deadline is not True:
            parsed.can_meet_deadline = False
            if not parsed.constraint_issue:
                parsed.constraint_issue = "LATE_DELIVERY"
        elif parsed.can_meet_deadline is True and parsed.constraint_issue == "LATE_DELIVERY":
            parsed.constraint_issue = None

        # Sticky non-deadline constraint: jika sebelumnya ada kendala DP/satuan/barang & belum dikonfirmasi selesai
        if (
            ks.get("constraint_issue") in ("PAYMENT_TERMS", "UNIT_MISMATCH", "ITEM_SUBSTITUTION")
            and parsed.constraint_issue is None
            and parsed.intent != "OFFER_COMPLETE"
        ):
            parsed.constraint_issue = ks["constraint_issue"]

    # LAYER 3: Deterministic Business & Numeric Bounds Guardrails
    parsed, guardrail_reasons = apply_business_guardrails(
        parsed=parsed,
        item_name=item_name,
        requested_qty=requested_qty,
        unit=unit,
        max_unit_price=max_unit_price,
        supplier_message=supplier_message,
        kitchen_name=kitchen_name,
        kitchen_address=kitchen_address,
        delivery_deadline=delivery_deadline,
    )

    if (
        not guardrail_reasons
        and parsed.intent == "NEED_CLARIFICATION"
        and parsed.can_meet_deadline is not False
        and parsed.constraint_issue is None
        and parsed.available_qty is not None
        and parsed.available_qty > 0
        and parsed.unit_price is not None
        and parsed.unit_price > 0
        and parsed.shipping_fee is not None
        and parsed.shipping_fee >= 0
    ):
        parsed.intent = "OFFER_COMPLETE"
        parsed.reply_if_incomplete = None

    return ExtractionResult(
        data=parsed,
        model_used=model_used,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        decision_verdict=decision_verdict,
        guardrail_triggered="; ".join(guardrail_reasons) if guardrail_reasons else None,
    )
