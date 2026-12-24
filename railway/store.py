"""Where the tools look things up. The source can change without a change to any tool or agent.

  RAILWAY_DATA=dummy      the dummy data from railway/dummy.py, in memory. The default, for tests and laptops
  RAILWAY_DATA=firestore  the same data in Firestore, loaded with `python -m railway.load_data`

A real railway API would be one more class with the same `get`, and one more line in SOURCES.
"""
import os
import re
import time
from functools import cache
from typing import Protocol

from . import dummy

KEY = re.compile(r"[\w -]{1,60}")  # a key from outside must not reach another collection


class Source(Protocol):
    def get(self, kind: str, key: str) -> dict | None: ...


class Dummy:
    def get(self, kind: str, key: str) -> dict | None:
        return dummy.build()[kind].get(key)


class Firestore:
    def __init__(self):
        from google.cloud import firestore

        self.client = firestore.Client()

    def get(self, kind: str, key: str) -> dict | None:
        return self.client.collection(kind).document(key).get(timeout=5).to_dict()


class Cached:
    """Remembers each answer for a while, a missing one too, so repeated questions cost no database read."""

    def __init__(self, source: Source, seconds: int = 300, most: int = 1000, clock=time.monotonic):
        self.source, self.seconds, self.most, self.clock = source, seconds, most, clock
        self.kept: dict[tuple[str, str], tuple[float, dict | None]] = {}

    def get(self, kind: str, key: str) -> dict | None:
        now, place = self.clock(), (kind, key)
        if place not in self.kept or now - self.kept[place][0] >= self.seconds:
            found = self.source.get(kind, key)
            if len(self.kept) >= self.most:
                self.kept.clear()
            self.kept[place] = (now, found)
        return self.kept[place][1]


SOURCES = {"dummy": Dummy, "firestore": lambda: Cached(Firestore())}


def name() -> str:
    return os.getenv("RAILWAY_DATA", "dummy")


@cache
def _source(which: str) -> Source:
    return SOURCES[which]()


def find(kind: str, key: str) -> dict | None:
    """One record, or None. Records are shared, so nobody may change one."""
    key = key.strip()
    return _source(name()).get(kind, key) if KEY.fullmatch(key) else None
