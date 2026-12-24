"""What training, the service and the comparison with Gemini all agree on."""
import json
from pathlib import Path

GEMINI = "gemini"  # not one clear railway request, so Gemini should look at it
LABELS = ["pnr_agent", "ticket_agent", "status_agent", "food_agent", "fare_agent", GEMINI]
FILES = ("model.onnx", "tokenizer.json")
CHAMPION = Path(__file__).with_name("champion.json")
MAX_TOKENS = 128
SURE_FROM = 0.8  # below this the model is guessing, so Gemini decides


def champion() -> dict | None:
    """The version in use: its number, its scores and the fingerprints of its files."""
    return json.loads(CHAMPION.read_text(encoding="utf8")) if CHAMPION.exists() else None
