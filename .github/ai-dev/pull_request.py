"""Writes the title and the text of the pull request, and marks it as a draft when something is wrong."""
import json
import os
from pathlib import Path


def write(key: str, note: dict, review: dict, tests: str) -> tuple[str, str, bool]:
    title = f"{key}: {' '.join(note['title'].split())[:70]}"
    good = review["ok"] and tests == "success"
    body = [
        note["summary"],
        "### Review by a second agent",
        review["summary"],
        *[f"- {' '.join(problem.split())}" for problem in review["problems"]],
        "### Tests",
        "The tests and the evaluation passed." if tests == "success" else "The tests failed. Look at the run before you go on.",
        "### Before you merge",
        "An AI model wrote this change and its review. A person reads it, presses **Approve workflows to run** "
        "for the full checks, and merges it. A merge to `main` goes live.",
    ]
    # Without this, an @name in the model's words would notify a stranger.
    return title, "\n\n".join(body).replace("@", "@\u200b") + "\n", not good


if __name__ == "__main__":
    temp = Path(os.environ["RUNNER_TEMP"])
    note, review = (json.loads((temp / "change" / f).read_text(encoding="utf8")) for f in ("note.json", "review.json"))
    title, body, draft = write(os.environ["KEY"], note, review, os.environ["TESTS"])
    (temp / "title.txt").write_text(title, encoding="utf8")
    (temp / "body.md").write_text(body, encoding="utf8")
    if draft:
        (temp / "draft").touch()
