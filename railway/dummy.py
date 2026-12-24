"""The dummy railway database, made from fixed rules, so every run gives the same data.

Nothing here is a real passenger, ticket, fare or timetable. The city names are real, to keep it readable.
"""
import math
from datetime import date, timedelta
from functools import cache
from random import Random

CITIES = {  # latitude and longitude, for the distances
    "Delhi": (28.6, 77.2), "Mumbai": (19.1, 72.9), "Kolkata": (22.6, 88.4), "Chennai": (13.1, 80.3),
    "Bengaluru": (13.0, 77.6), "Hyderabad": (17.4, 78.5), "Patna": (25.6, 85.1), "Lucknow": (26.8, 80.9),
    "Kanpur": (26.4, 80.3), "Varanasi": (25.3, 83.0), "Jaipur": (26.9, 75.8), "Ahmedabad": (23.0, 72.6),
    "Bhopal": (23.3, 77.4), "Nagpur": (21.1, 79.1), "Pune": (18.5, 73.9),
}
PAIRS = [("Patna", "Delhi"), ("Mumbai", "Delhi"), ("Kolkata", "Delhi"), ("Chennai", "Delhi"), ("Bengaluru", "Mumbai"),
         ("Hyderabad", "Delhi"), ("Lucknow", "Mumbai"), ("Varanasi", "Delhi"), ("Jaipur", "Mumbai"), ("Ahmedabad", "Delhi"),
         ("Pune", "Nagpur"), ("Kolkata", "Patna"), ("Chennai", "Hyderabad"), ("Bhopal", "Mumbai"), ("Kanpur", "Kolkata")]
CLASSES = {"sleeper": (60, 0.45), "3A": (180, 1.20), "2A": (260, 1.75), "1A": (400, 2.95)}  # rupees: fixed, for each km
MEALS = ["veg", "non-veg", "no meal"]
FIRST_DAY = date(2027, 1, 15)

# These come first and never change, because the tests, the questions and the documents use them.
PNRS = {
    "2342": {"status": "CONFIRMED", "train": "12301 Rajdhani Express", "date": "2027-01-20",
             "coach": "B3", "seat": 42, "waitlist_position": 0, "meal": "veg"},
    "4521": {"status": "WAITLISTED", "train": "12951 Mumbai Rajdhani", "date": "2027-01-22",
             "coach": None, "seat": None, "waitlist_position": 12, "meal": "veg"},
}
TRAINS = {
    "12301": {"name": "Rajdhani Express", "last_station": "Kanpur Central", "status": "RUNNING", "delay_minutes": 25,
              "eta": {"new delhi": "10:30", "delhi": "10:30", "prayagraj": "05:15"}},
    "12951": {"name": "Mumbai Rajdhani", "last_station": "Vadodara", "status": "RUNNING", "delay_minutes": 0,
              "eta": {"new delhi": "08:32", "delhi": "08:32", "kota": "03:25"}},
}
ROUTES = {
    "patna-delhi": ["12309 Rajdhani Express", "12393 Sampoorna Kranti"],
    "mumbai-delhi": ["12951 Mumbai Rajdhani"],
}
COMPLAINTS = {"C1001": {"status": "IN PROGRESS"}}
# Every new conversation starts with this one ticket, so there is something to change.
TICKETS = {"12345": {"from": "Patna", "to": "Delhi", "date": "2027-01-15", "status": "BOOKED"}}


def km(a: str, b: str) -> int:
    """The way by rail, taken as the straight line and a fifth more."""
    (lat1, lon1), (lat2, lon2) = CITIES[a], CITIES[b]
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return round(6371 * math.hypot(x, math.radians(lat2 - lat1)) * 1.2)


def _stops(a: str, b: str) -> list[str]:
    """The cities that lie almost on the way."""
    whole = km(a, b)
    between = [c for c in CITIES if c not in (a, b) and km(a, c) + km(c, b) < whole * 1.08]
    return [a, *sorted(between, key=lambda c: km(a, c)), b]


def _clock(minutes: float) -> str:
    return f"{int(minutes) // 60 % 24:02d}:{int(minutes) % 60:02d}"


@cache
def build() -> dict[str, dict[str, dict]]:
    """Every collection of the database: name, then key, then record."""
    rnd = Random(2027)  # noqa: S311  the same dummy data each time, nothing secret
    trains = {number: dict(row) for number, row in TRAINS.items()}
    routes = {key: {"trains": list(names)} for key, names in ROUTES.items()}
    number = 15001
    for a, b in [pair for one in PAIRS for pair in (one, one[::-1])]:
        stops, start = _stops(a, b), rnd.randrange(0, 1440, 5)
        delay = rnd.choice([0, 0, 0, 5, 10, 20, 35, 60])
        name = f"{a} {b} Demo Express"
        trains[str(number)] = {
            "name": name, "last_station": rnd.choice(stops[:-1]), "delay_minutes": delay, "status": "RUNNING",
            "eta": {stop.lower(): _clock(start + km(a, stop) / 65 * 60 + delay) for stop in stops[1:]}}
        route = routes.setdefault(f"{a}-{b}".lower(), {"trains": []})
        route["trains"].append(f"{number} {name}")
        route["km"] = km(a, b)
        number += 1
    pnrs = {pnr: dict(row) for pnr, row in PNRS.items()}
    names = [f"{n} {row['name']}" for n, row in trains.items()]
    for pnr in rnd.sample(range(5000, 9000), 100):
        waiting = rnd.random() < 0.3
        pnrs[str(pnr)] = {
            "status": "WAITLISTED" if waiting else "CONFIRMED", "train": rnd.choice(names),
            "date": str(FIRST_DAY + timedelta(days=rnd.randrange(60))),
            "coach": None if waiting else rnd.choice(["S1", "S4", "B1", "B3", "A1", "H1"]),
            "seat": None if waiting else rnd.randint(1, 64),
            "waitlist_position": rnd.randint(1, 40) if waiting else 0, "meal": rnd.choice(MEALS)}
    complaints = {**COMPLAINTS, **{
        f"C{1002 + n}": {"status": rnd.choice(["REGISTERED", "IN PROGRESS", "RESOLVED"])} for n in range(20)}}
    return {"trains": trains, "routes": routes, "pnrs": pnrs, "complaints": complaints, "fares": _fares(rnd)}


def _fares(rnd: Random) -> dict[str, dict]:
    """Past fares for the fare model: a fixed part, a price for each km, dearer near the day, and some chance."""
    rows = {}
    for n in range(600):
        a, b = rnd.sample(list(CITIES), 2)
        kind, days = rnd.choice(list(CLASSES)), rnd.randrange(0, 60)
        fixed, each = CLASSES[kind]
        fare = (fixed + each * km(a, b)) * (1.25 if days < 2 else 1) * rnd.gauss(1, 0.05)
        rows[f"F{n + 1:04d}"] = {"from": a, "to": b, "km": km(a, b), "class": kind, "days_before": days,
                                 "fare": round(fare)}
    return rows
