"""Made-up railway data. Nothing here is a real passenger, ticket or timetable."""

PNRS = {
    "2342": {
        "status": "CONFIRMED", "train": "12301 Rajdhani Express", "date": "2027-01-20",
        "coach": "B3", "seat": 42, "waitlist_position": 0,
    },
    "4521": {
        "status": "WAITLISTED", "train": "12951 Mumbai Rajdhani", "date": "2027-01-22",
        "coach": None, "seat": None, "waitlist_position": 12,
    },
}

TRAINS = {
    "12301": {"last_station": "Kanpur Central", "status": "RUNNING", "delay_minutes": 25,
              "eta": {"new delhi": "10:30", "prayagraj": "05:15"}},
    "12951": {"last_station": "Vadodara", "status": "RUNNING", "delay_minutes": 0,
              "eta": {"new delhi": "08:32", "kota": "03:25"}},
}

ROUTES = {
    ("patna", "delhi"): ["12309 Rajdhani Express", "12393 Sampoorna Kranti"],
    ("mumbai", "delhi"): ["12951 Mumbai Rajdhani"],
}

# Every new conversation starts with this one ticket, so there is something to change.
TICKETS = {"12345": {"from": "Patna", "to": "Delhi", "date": "2027-01-15", "status": "BOOKED"}}

COMPLAINTS = {"C1001": "IN PROGRESS"}
