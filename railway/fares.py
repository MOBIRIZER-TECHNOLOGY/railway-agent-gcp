"""Asks the fare model for an estimate.

On Google Cloud the model is a private service of its own, and RAILWAY_FARE_URL is its address.
On a laptop and in the tests the same model runs right here instead.
"""
import os
from importlib.util import find_spec

from . import private


def url() -> str:
    return os.getenv("RAILWAY_FARE_URL", "").rstrip("/")


def ready() -> bool:
    """The app's container holds no model, so there the address decides."""
    return bool(url()) or find_spec("services") is not None


def estimate(km: int, travel_class: str, days_before: int) -> int:
    if url():
        return private.ask(url(), "/predict", {"km": km, "travel_class": travel_class, "days_before": days_before})["fare"]
    from services.fare import model

    return model.predict(model.load(), km, travel_class, days_before)
