"""The fare model itself: a linear regression, kept as plain numbers in model.json, so anyone can read it.

  fare = a fixed part for the class + a price for each km in that class + a bit more in the last two days
"""
import json
from pathlib import Path

CLASSES = ["sleeper", "3A", "2A", "1A"]
FILE = Path(__file__).with_name("model.json")


def features(km: float, kind: str, days_before: int) -> list[float]:
    """The numbers that the regression sees, in the order of `names`."""
    row = []
    for one in CLASSES:
        mine, late = kind == one, days_before < 2
        row += [float(mine), km * mine, km * (mine and late)]
    return row


def names() -> list[str]:
    return [f"{one}: {part}" for one in CLASSES for part in ("fixed", "each km", "each km, last two days")]


def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf8"))


def predict(model: dict, km: float, kind: str, days_before: int) -> int:
    weights = [model["weights"][name] for name in names()]
    return max(0, round(sum(w * x for w, x in zip(weights, features(km, kind, days_before), strict=True))))
