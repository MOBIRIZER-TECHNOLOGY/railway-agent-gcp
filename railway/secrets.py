"""Read keys that Cloud Run places in files from Secret Manager. A missing key is normal."""
import os
from pathlib import Path


def read(name: str) -> str | None:
    file = Path(os.getenv("RAILWAY_SECRETS", "/secrets")) / name / "value"
    try:
        return file.read_text(encoding="utf8").strip() or None
    except OSError:
        return None
