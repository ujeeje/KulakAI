import threading
import time
from typing import Optional

COOLDOWN_429_MINUTE_SECONDS = 65
COOLDOWN_429_DAILY_SECONDS = 1800
COOLDOWN_503_SECONDS = 90
COOLDOWN_TIMEOUT_SECONDS = 90
COOLDOWN_404_SECONDS = 3600

_LOCK = threading.Lock()
# {model_id: (until_monotonic, reason)}
_COOLDOWN_STATE: dict[str, tuple[float, str]] = {}


def mark_model_cooldown(model_id: str, seconds: int, reason: str = "") -> None:
    """Mengistirahatkan model sementara agar chat berikutnya langsung lompat ke model sehat dalam 0 ms."""
    until = time.monotonic() + max(1, int(seconds))
    with _LOCK:
        _COOLDOWN_STATE[model_id] = (until, reason)


def cooldown_seconds_for_http_error(status_code: int, body_text: str = "") -> int:
    """Menentukan durasi istirahat model berdasarkan jenis error Google AI Studio."""
    if status_code == 404:
        return COOLDOWN_404_SECONDS
    if status_code == 429:
        lower = (body_text or "").lower()
        if any(kw in lower for kw in ("per day", "rpd", "daily", "limit: 0")):
            return COOLDOWN_429_DAILY_SECONDS
        return COOLDOWN_429_MINUTE_SECONDS
    if status_code == 503:
        return COOLDOWN_503_SECONDS
    return 30


def get_cooldown_remaining(model_id: str) -> float:
    """Mengembalikan sisa detik cooldown (>0 jika masih istirahat, 0 jika siap dipakai)."""
    now = time.monotonic()
    with _LOCK:
        entry = _COOLDOWN_STATE.get(model_id)
        if not entry:
            return 0.0
        until, _ = entry
        if now >= until:
            _COOLDOWN_STATE.pop(model_id, None)
            return 0.0
        return until - now


def order_candidates_by_health(candidates: list[str]) -> list[str]:
    """
    Menyaring model yang sedang sehat di depan.
    Jika seluruh model kebetulan sedang cooldown bersamaan, urutkan dari yang paling cepat selesai istirahatnya.
    """
    healthy = []
    cooling = []
    for model_id in candidates:
        rem = get_cooldown_remaining(model_id)
        if rem <= 0:
            healthy.append(model_id)
        else:
            cooling.append((rem, model_id))

    if healthy:
        return healthy
    cooling.sort(key=lambda item: item[0])
    return [m for _, m in cooling]


def clear_model_cooldowns() -> None:
    """Mereset seluruh cache cooldown (berguna untuk unit test atau reset manual)."""
    with _LOCK:
        _COOLDOWN_STATE.clear()


def get_active_cooldowns() -> dict[str, tuple[int, str]]:
    """Mengembalikan daftar model yang saat ini sedang istirahat: {model_id: (sisa_detik, alasan)}."""
    now = time.monotonic()
    active: dict[str, tuple[int, str]] = {}
    with _LOCK:
        expired = []
        for model_id, (until, reason) in _COOLDOWN_STATE.items():
            if now >= until:
                expired.append(model_id)
            else:
                active[model_id] = (int(until - now), reason)
        for m in expired:
            _COOLDOWN_STATE.pop(m, None)
    return active
