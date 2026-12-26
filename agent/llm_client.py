import re
import time
from typing import Optional
from django.conf import settings
import requests
from .cooldown import (
    COOLDOWN_TIMEOUT_SECONDS,
    cooldown_seconds_for_http_error,
    mark_model_cooldown,
    order_candidates_by_health,
)
from .exceptions import AgentConfigError

GOOGLE_AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_TEXT_FALLBACKS = [
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]


def normalize_google_model_id(raw_model: Optional[str] = None) -> str:
    """Membersihkan awalan 'google/' atau akhiran ':free' agar cocok dengan ID model Google AI Studio."""
    model = (raw_model or getattr(settings, "GEMINI_MODEL", "") or "gemma-4-26b-a4b-it").strip()
    if model.startswith("google/"):
        model = model[len("google/") :]
    if model.endswith(":free"):
        model = model[: -len(":free")]
    if model.startswith("models/"):
        model = model[len("models/") :]
    return model or "gemma-4-26b-a4b-it"


def build_google_model_candidates(override_model: Optional[str] = None) -> list[str]:
    """
    Menyusun urutan kandidat model teks murni di Google AI Studio:
    gemma-4-26b-a4b-it -> gemma-4-31b-it -> gemini-3.5-flash-lite -> gemini-3.1-flash-lite
    """
    primary = normalize_google_model_id(override_model)
    configured_fallbacks = getattr(settings, "GEMINI_FALLBACK_MODELS", None)
    if override_model:
        extras = ["gemma-4-26b-a4b-it", *DEFAULT_TEXT_FALLBACKS]
    elif configured_fallbacks:
        extras = [normalize_google_model_id(m) for m in configured_fallbacks]
    else:
        extras = list(DEFAULT_TEXT_FALLBACKS)

    candidates = [primary]
    for m in extras:
        if m and m not in candidates:
            candidates.append(m)
    return candidates


def thinking_config_for_model(model_id: str) -> Optional[dict]:
    """Meminimalkan thinking mode panjang agar respons chat WA tetap 1-3 detik."""
    lower = model_id.lower()
    if "gemma-4" in lower or "gemini-3" in lower or "gemini-4" in lower:
        return {"thinkingLevel": "MINIMAL"}
    if "gemini-2.5" in lower:
        return {"thinkingBudget": 0}
    return None


def extract_json_object(raw_text: str) -> str:
    """Membersihkan blok markdown ```json atau tag <think> di sekitar objek JSON."""
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        cleaned = cleaned.strip()

    if not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return cleaned


def _format_google_error(status_code: int, body_text: str, model_id: str) -> str:
    if status_code in (400, 403) and "api_key_invalid" in (body_text or "").lower():
        return (
            "GEMINI_API_KEY di kulakai_web/.env tidak valid. "
            "Pastikan key diambil dari https://aistudio.google.com/apikey tanpa spasi/kutip berlebih."
        )
    if status_code == 404:
        return (
            f"HTTP 404 Model Not Found — Model '{model_id}' tidak ditemukan di Google AI Studio. "
            "Coba gunakan 'gemma-4-26b-a4b-it' atau 'gemini-3.5-flash-lite'."
        )
    if status_code == 429:
        return (
            f"HTTP 429 Rate Limit pada model '{model_id}' di Google AI Studio (batas RPM/TPM per menit atau RPD harian tercapai). "
            "Tunggu beberapa detik lalu coba lagi."
        )
    if status_code == 503:
        return (
            f"HTTP 503 High Demand — Server Google untuk '{model_id}' sedang lonjakan trafik sementara. "
            "Silakan coba kirim pesan sekali lagi."
        )
    return f"HTTP {status_code} dari Google AI Studio: {body_text[:400]}"


def call_google_ai_studio_json(
    *,
    system_prompt: str,
    user_prompt: str,
    response_schema: dict,
    override_model: Optional[str] = None,
    timeout_seconds: int = 16,
) -> tuple[str, str, int, int, int]:
    """
    Mengirim request JSON terstruktur ke Google AI Studio dengan Cooldown Cache + fast failover antar-model Google
    dan mengembalikan tuple (cleaned_json_str, model_used, latency_ms, input_tokens, output_tokens).
    """
    api_key = getattr(settings, "GEMINI_API_KEY", "").strip()
    if not api_key or "ganti_dengan" in api_key or "paste_" in api_key:
        raise AgentConfigError("GEMINI_API_KEY belum diisi di file kulakai_web/.env.")

    raw_candidates = build_google_model_candidates(override_model)
    candidates_chain = order_candidates_by_health(raw_candidates)
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    t0 = time.perf_counter()
    resp = None
    active_model_id = candidates_chain[0]
    last_network_error: Optional[Exception] = None

    for candidate_model in candidates_chain:
        active_model_id = candidate_model
        endpoint = f"{GOOGLE_AI_STUDIO_BASE_URL}/{candidate_model}:generateContent"
        thinking_cfg = thinking_config_for_model(candidate_model)

        gen_cfg_fast = {
            "temperature": 0.1,
            "maxOutputTokens": 256,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        }
        if thinking_cfg:
            gen_cfg_fast["thinkingConfig"] = thinking_cfg

        fast_payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg_fast,
        }
        compat_payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 256,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }
        plain_payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 256},
        }

        try:
            resp = requests.post(
                endpoint,
                headers=headers,
                json=fast_payload,
                timeout=(5, timeout_seconds),
            )
            if resp.status_code == 400 and "thinking" in resp.text.lower():
                resp = requests.post(
                    endpoint,
                    headers=headers,
                    json=compat_payload,
                    timeout=(5, timeout_seconds),
                )
            if resp.status_code == 400 and any(
                kw in resp.text.lower() for kw in ("responsemimetype", "responseschema", "generation_config", "json")
            ):
                resp = requests.post(
                    endpoint,
                    headers=headers,
                    json=plain_payload,
                    timeout=(5, timeout_seconds),
                )
        except (requests.Timeout, requests.ConnectionError) as exc:
            mark_model_cooldown(candidate_model, COOLDOWN_TIMEOUT_SECONDS, "timeout")
            last_network_error = exc
            resp = None
            continue
        except requests.RequestException as exc:
            raise AgentConfigError(f"Gagal menghubungi Google AI Studio: {exc}") from exc

        if resp is not None and resp.status_code == 200:
            break
        if resp is not None and resp.status_code in (503, 429, 404):
            cd = cooldown_seconds_for_http_error(resp.status_code, resp.text)
            mark_model_cooldown(candidate_model, cd, f"HTTP {resp.status_code}")
            continue
        break

    latency_ms = int((time.perf_counter() - t0) * 1000)

    if resp is None:
        raise AgentConfigError(
            f"Seluruh kandidat model Google AI Studio ({', '.join(candidates_chain)}) melebihi batas waktu "
            f"({timeout_seconds}s) atau koneksi terputus: {last_network_error}"
        )

    if resp.status_code != 200:
        raise AgentConfigError(_format_google_error(resp.status_code, resp.text, active_model_id))

    body = resp.json()
    candidates = body.get("candidates") or []
    if not candidates:
        raise AgentConfigError(f"Respons Google AI Studio tidak berisi kandidat jawaban: {body}")

    parts = candidates[0].get("content", {}).get("parts") or []
    non_thought_texts = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and p.get("text")
    ]
    raw_content = non_thought_texts[-1] if non_thought_texts else (parts[-1].get("text", "") if parts else "")
    cleaned_json = extract_json_object(raw_content)
    model_used = body.get("modelVersion") or active_model_id
    usage = body.get("usageMetadata") or {}
    input_tokens = int(usage.get("promptTokenCount") or 0)
    output_tokens = int(usage.get("candidatesTokenCount") or 0)
    return cleaned_json, model_used, latency_ms, input_tokens, output_tokens
