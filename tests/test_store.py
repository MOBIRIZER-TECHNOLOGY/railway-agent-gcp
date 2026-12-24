"""The dummy database, and the layer that reads it."""
import re

from railway import dummy, store


class Counted:
    def __init__(self):
        self.reads = 0

    def get(self, kind, key):
        self.reads += 1
        return dummy.build()[kind].get(key)


def test_the_same_rules_give_the_same_data():
    first = dummy.build()
    dummy.build.cache_clear()
    assert dummy.build() == first and {k: len(v) for k, v in first.items()} == {
        "trains": 32, "routes": 30, "pnrs": 102, "complaints": 21, "fares": 600}


def test_the_data_is_plainly_made_up_and_fits_together():
    data = dummy.build()
    assert all(re.fullmatch(r"\d{4}", pnr) for pnr in data["pnrs"])  # a real PNR has 10 digits
    assert not any("passenger" in row or "name" in row for row in data["pnrs"].values())
    listed = {name for route in data["routes"].values() for name in route["trains"]}
    assert {f"{n} {t['name']}" for n, t in data["trains"].items() if n >= "15001"} <= listed
    for row in data["pnrs"].values():
        assert (row["seat"] is None) == (row["status"] == "WAITLISTED") == bool(row["waitlist_position"])


def test_repeated_questions_cost_one_read_until_the_time_is_up():
    now, source = [0], Counted()
    cached = store.Cached(source, seconds=60, clock=lambda: now[0])
    assert [bool(cached.get("pnrs", key)) for key in ("2342", "2342", "9999", "9999")] == [True, True, False, False]
    assert source.reads == 2
    now[0] = 60
    cached.get("pnrs", "2342")
    assert source.reads == 3


def test_a_key_cannot_leave_its_collection():
    for key in ("../fares/F0001", "2342/x", "", "x" * 61):
        assert store.find("pnrs", key) is None
    assert store.find("pnrs", " 2342 ")["seat"] == 42
