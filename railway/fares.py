"""Asks the fare model for an estimate.

On Google Cloud the model is a private service of its own. RAILWAY_FARE_URL is its address, and only the
app's own account may call it. On a laptop and in the tests the same model runs right here instead.
"""
import os
import threading
import time
from importlib.util import find_spec

import httpx

TOKEN_LIVES_SECONDS = 50 * 60  # Google's pass is good for an hour
_pass: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()


def url() -> str:
    return os.getenv("RAILWAY_FARE_URL", "").rstrip("/")


def ready() -> bool:
    """The app's container holds no model, so there the address decides."""
    return bool(url()) or find_spec("services") is not None


def _identity(service: str) -> str:
    """A short-lived pass from Google that says which account is calling. There is no key to keep."""
    with _lock:
        made, token = _pass.get(service, (0.0, ""))
        if not token or time.monotonic() - made > TOKEN_LIVES_SECONDS:
            from google.auth.transport.requests import Request
            from google.oauth2 import id_token

            token = id_token.fetch_id_token(Request(), service)
            _pass[service] = (time.monotonic(), token)
        return token


def estimate(km: int, travel_class: str, days_before: int) -> int:
    trip = {"km": km, "travel_class": travel_class, "days_before": days_before}
    if not url():
        from services.fare import model

        return model.predict(model.load(), km, travel_class, days_before)
    answer = httpx.post(f"{url()}/predict", json=trip, timeout=15,  # it may be asleep, and wakes in seconds
                        headers={"Authorization": f"Bearer {_identity(url())}"})
    answer.raise_for_status()
    return answer.json()["fare"]
