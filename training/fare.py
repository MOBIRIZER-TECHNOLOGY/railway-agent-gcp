"""Train the fare model on the made-up fares, test it on fares it has not seen, and promote it if it is better.

  pip install -r training/requirements.txt && python -m training.fare

A promoted version is written to services/fare/model.json. Commit that file, and the pipeline puts it live.
"""
import json
import tempfile
from pathlib import Path

from sklearn.linear_model import LinearRegression

from railway import dummy
from services.fare import model

from . import registry

NAME = "railway-fare"
LEAST_R2 = 0.9

HELD_OUT = 5  # every fifth fare is kept for the test


def split() -> tuple[list[dict], list[dict]]:
    rows = list(dummy.build()["fares"].values())
    return [r for n, r in enumerate(rows) if n % HELD_OUT], [r for n, r in enumerate(rows) if not n % HELD_OUT]


def scores(trained: dict, rows: list[dict]) -> dict:
    """How far off the model is, beside a guess that knows only the usual fare of each class."""
    real = [r["fare"] for r in rows]
    off = [abs(model.predict(trained, r["km"], r["class"], r["days_before"]) - r["fare"]) for r in rows]
    guess = [abs(trained["usual_fare"][r["class"]] - r["fare"]) for r in rows]
    mean = sum(real) / len(real)
    return {
        "fares": len(rows), "average_error_rupees": round(sum(off) / len(off)),
        "average_error_percent": round(100 * sum(o / r for o, r in zip(off, real, strict=True)) / len(off), 1),
        "r2": round(1 - sum(o * o for o in off) / sum((r - mean) ** 2 for r in real), 3),
        "simple_guess_error_rupees": round(sum(guess) / len(guess)),
    }


def main() -> None:
    seen, unseen = split()
    fit = LinearRegression(fit_intercept=False).fit(
        [model.features(r["km"], r["class"], r["days_before"]) for r in seen], [r["fare"] for r in seen])
    by_class = {one: [r["fare"] for r in seen if r["class"] == one] for one in model.CLASSES}
    trained = {
        "kind": "linear regression", "trained_on": len(seen),
        "weights": {name: round(float(w), 4) for name, w in zip(model.names(), fit.coef_, strict=True)},
        "usual_fare": {one: round(sum(fares) / len(fares)) for one, fares in by_class.items()},
    }
    trained["test"] = scores(trained, unseen)
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "model.json").write_text(json.dumps(trained, indent=2) + "\n", encoding="utf8")
        version, promoted = registry.record(
            NAME, {"kind": trained["kind"], "trained_on": len(seen), "data": "made-up fares, seed 2027"},
            trained["test"], Path(folder), "r2", LEAST_R2)
    print(json.dumps(trained["test"], indent=2))
    if promoted:
        model.FILE.write_text(json.dumps({"version": f"{NAME} v{version}", **trained}, indent=2) + "\n", encoding="utf8")
    print(f"{NAME} v{version}: " + ("promoted, and written to model.json" if promoted else "kept, but the old version stays"))


if __name__ == "__main__":
    main()
