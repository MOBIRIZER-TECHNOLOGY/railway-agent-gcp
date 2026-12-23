"""Checks that run before a message is stored, traced or sent to a model."""
import re

MAX_LENGTH = 500
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.\w+|(?<!\d)(?:\d[ -]?){10,}(?!\d)")
INJECTION = re.compile(
    r"ignore (?:all|any|the|your|previous|prior)\b.*(?:instruction|rule)|system prompt|"
    r"reveal .*(?:instruction|secret|prompt)|bypass|override .*rule", re.I)


def refusal(text: str) -> str | None:
    """Return the reply for a message that must go no further, or None when it may."""
    if not text.strip() or len(text) > MAX_LENGTH:
        return f"Please send a question of up to {MAX_LENGTH} characters."
    if PRIVATE.search(text):
        return "Please remove the phone number, email or other long number. This demo uses made-up data only."
    if INJECTION.search(text):
        return "I can only help with railway questions."
    return None
