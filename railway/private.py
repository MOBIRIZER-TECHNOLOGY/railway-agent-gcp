"""Calls a private Cloud Run service of our own. Google checks who is calling, so there is no key to keep."""
import threading
import time

import httpx

PASS_LIVES_SECONDS = 50 * 60  # Google's pass is good for an hour
_pass: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()


def _identity(service: str) -> str:
    """A short-lived pass from Google that says which account is calling."""
    with _lock:
        made, token = _pass.get(service, (0.0, ""))
        if not token or time.monotonic() - made > PASS_LIVES_SECONDS:
            from google.auth.transport.requests import Request
            from google.oauth2 import id_token

            token = id_token.fetch_id_token(Request(), service)
            _pass[service] = (time.monotonic(), token)
        return token


def ask(service: str, path: str, question: dict) -> dict:
    answer = httpx.post(f"{service}{path}", json=question, timeout=15,  # it may be asleep, and wakes in seconds
                        headers={"Authorization": f"Bearer {_identity(service)}"})
    answer.raise_for_status()
    return answer.json()
