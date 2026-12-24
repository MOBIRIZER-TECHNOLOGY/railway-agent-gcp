"""Who is asking, and what they may do. Google says who it is. A short list of ours says who is staff."""
import base64
import hashlib
import hmac
import os
import secrets as random
from dataclasses import dataclass

import jwt

from railway import secrets

GOOGLE_KEYS = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", lifespan=3600, timeout=10)
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
_local_key = random.token_bytes(32)


class NotReady(Exception):
    """A setting or key that real sign-in needs is missing."""


@dataclass(frozen=True)
class Person:
    id: str  # a keyed hash, so nobody can turn it back into an account
    staff: bool = False

    @property
    def role(self) -> str:
        return "staff" if self.staff else "visitor"


def client_id() -> str:
    return os.getenv("RAILWAY_GOOGLE_CLIENT_ID", "").strip()


def is_live() -> bool:
    """True on Cloud Run, and wherever a real model answers. Real sign-in and stored counts are a must there."""
    return "K_SERVICE" in os.environ or os.getenv("RAILWAY_MODEL", "stand-in") != "stand-in"


def stand_in_allowed() -> bool:
    return not client_id() and not is_live()


def key(purpose: str) -> bytes:
    """One stored key gives a different key for each purpose."""
    stored = secrets.read("railway-signing-key")
    if not stored and is_live():
        raise NotReady("railway-signing-key")
    return hmac.digest(stored.encode() if stored else _local_key, purpose.encode(), hashlib.sha256)


def storage_key() -> bytes:
    return base64.urlsafe_b64encode(key("stored sign-ins"))


def from_google(claims: dict) -> Person:
    """The account number becomes a hash. The email is only compared with the staff list, never kept."""
    email = str(claims.get("email") or "").lower()
    # Google vouches for these addresses. Another provider's address may have changed hands since Google checked it.
    vouched = claims.get("email_verified") in (True, "true") and (email.endswith("@gmail.com") or claims.get("hd"))
    staff = os.getenv("RAILWAY_STAFF", "").lower().split()
    return Person(hmac.digest(key("people"), str(claims["sub"]).encode(), hashlib.sha256).hex()[:32],
                  bool(vouched) and email in staff)


def signed_in(token: str | None) -> Person | None:
    """Check a sign-in on every request: signature, audience, issuer and expiry. None means not signed in."""
    if stand_in_allowed():
        role = (token or "").removeprefix("stand-in ")
        return Person(f"stand-in-{role}", role == "staff") if role in ("visitor", "staff") else None
    if not client_id():
        raise NotReady("RAILWAY_GOOGLE_CLIENT_ID")
    if not token:
        return None
    try:
        claims = jwt.decode(token, GOOGLE_KEYS.get_signing_key_from_jwt(token).key, algorithms=["RS256"],
                            audience=client_id(), issuer=ISSUERS, leeway=10,
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except jwt.PyJWKClientConnectionError as error:
        raise NotReady("Google's public keys") from error
    except jwt.PyJWTError:
        return None
    return from_google(claims)
