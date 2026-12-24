"""Count questions, so one caller cannot use up the demo and nobody can run up the model bill."""
import time
from collections import defaultdict, deque

CALLER, EVERYONE, DAY = 10, 30, 300


class Limits:
    """Lives in memory. That is enough while Cloud Run keeps one copy of the app; more copies need Redis."""

    def __init__(self, caller: int = CALLER, everyone: int = EVERYONE, day: int = DAY, clock=time.monotonic):
        self.rules = [(caller, 60, "caller", f"{caller} questions a minute for each key"),
                      (everyone, 60, "all", f"{everyone} questions a minute for everyone together"),
                      (day, 86400, "all", f"{day} questions a day for everyone together")]
        self.clock = clock
        self.seen: dict[tuple, deque] = defaultdict(deque)

    def refusal(self, caller: str) -> dict | None:
        """Count one question. Return the rule that it breaks and the seconds to wait, or None."""
        now = self.clock()
        for key in [k for k, times in self.seen.items() if times and now - times[-1] >= k[1]]:
            del self.seen[key]
        times_of = []
        for most, seconds, who, words in self.rules:
            times = self.seen[(caller if who == "caller" else "everyone", seconds, who)]
            while times and now - times[0] >= seconds:
                times.popleft()
            if len(times) >= most:
                return {"rule": words, "wait": int(seconds - (now - times[0])) + 1}
            times_of.append(times)
        for times in times_of:
            times.append(now)
        return None
