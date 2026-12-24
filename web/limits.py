"""Count questions, so one person cannot use up the demo and nobody can run up the model bill."""
import asyncio
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

PERSON, EVERYONE = 10, 30  # a minute
INDIA = timezone(timedelta(hours=5, minutes=30))


def setting(name: str, default: int) -> int:
    return int(os.getenv(name) or default)


class MinuteLimits:
    """Stops bursts. It lives in memory, which is enough while Cloud Run keeps one copy of the app."""

    def __init__(self, person: int = PERSON, everyone: int = EVERYONE, clock=time.monotonic):
        self.rules = [(person, "person", f"{person} a minute for each person"),
                      (everyone, "everyone", f"{everyone} a minute for everyone together")]
        self.clock = clock
        self.seen: dict[tuple, deque] = defaultdict(deque)

    def refusal(self, person: str) -> dict | None:
        """Count one question. Return the rule that it breaks and the seconds to wait, or None."""
        now = self.clock()
        for key in [k for k, times in self.seen.items() if times and now - times[-1] >= 60]:
            del self.seen[key]
        times_of = []
        for most, who, words in self.rules:
            times = self.seen[(who, person if who == "person" else "")]
            while times and now - times[0] >= 60:
                times.popleft()
            if len(times) >= most:
                return {"rule": words, "wait": int(60 - (now - times[0])) + 1}
            times_of.append(times)
        for times in times_of:
            times.append(now)
        return None


class MemoryCounts:
    """For a computer of your own. A restart forgets it."""

    def __init__(self):
        self.counts: dict[str, int] = defaultdict(int)

    async def add(self, most: dict[str, int], until: datetime) -> tuple[str | None, dict[str, int]]:
        full = next((name for name, limit in most.items() if self.counts[name] >= limit), None)
        for name in most:
            self.counts[name] += not full
        return full, {name: self.counts[name] for name in most}


class FirestoreCounts:
    """The same counts in Firestore, so they last when Cloud Run stops the app between visits."""

    def __init__(self):
        self.client = None
        self.one_at_a_time = asyncio.Lock()  # everyone shares one count, and Firestore gives up when many write at once

    async def add(self, most: dict[str, int], until: datetime) -> tuple[str | None, dict[str, int]]:
        from google.cloud import firestore

        self.client = self.client or firestore.AsyncClient()
        places = {name: self.client.collection("daily-counts").document(name) for name in most}

        @firestore.async_transactional
        async def count(transaction) -> tuple[str | None, dict[str, int]]:
            now = {}
            for name, place in places.items():
                now[name] = (await place.get(transaction=transaction)).to_dict() or {}
                now[name] = now[name].get("count", 0)
            full = next((name for name, limit in most.items() if now[name] >= limit), None)
            if not full:
                for name, place in places.items():
                    now[name] += 1
                    transaction.set(place, {"count": now[name], "delete_after": until + timedelta(days=2)})
            return full, now

        async with self.one_at_a_time:
            return await count(self.client.transaction())


class DailyLimits:
    """The cap on cost. A day runs from midnight to midnight in India."""

    def __init__(self, what: str, person: int, everyone: int, counts, clock=lambda: datetime.now(INDIA)):
        self.what, self.person, self.everyone, self.counts, self.clock = what, person, everyone, counts, clock
        self.rules = [f"{person} {what} a day for each person", f"{everyone} {what} a day for everyone together"]

    async def refusal(self, person: str) -> tuple[dict | None, int]:
        """Count one. Return the rule that it breaks, or None, and how many this person has left today."""
        now = self.clock()
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        mine, all_ = (f"{now:%Y-%m-%d} {self.what} {who}" for who in (person, "everyone"))
        full, counts = await self.counts.add({mine: self.person, all_: self.everyone}, midnight)
        left = max(self.person - counts[mine], 0)
        if not full:
            return None, left
        return {"rule": self.rules[full == all_], "wait": int((midnight - now).total_seconds()) + 1}, left
