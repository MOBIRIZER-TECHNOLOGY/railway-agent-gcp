# The railway database, with made-up data

The agents look up trains, PNRs, routes and complaints in a small Firestore database. All of it is made up. The city names are real, to keep it readable.

## What is in it

| Collection | Records | What the agents use it for |
| --- | --- | --- |
| `trains` | 32 | Where a train is, how late it is, when it arrives |
| `routes` | 30 | Which trains run between two cities |
| `pnrs` | 102 | Status, coach, seat, waiting list position and meal |
| `complaints` | 21 | How far a complaint has got |
| `fares` | 600 | Past fares, to train the fare model |

A made-up PNR has 4 digits, where a real one has 10, and no record holds a passenger's name. The records follow fixed rules in `railway/dummy.py`, so every run makes the same ones. Bookings and new complaints are not stored there: they last as long as the conversation.

## How a question reaches the data

Agent > MCP tool > `railway/store.py` > the source that is switched on.

The setting `RAILWAY_DATA` picks the source, and no agent or tool changes with it:

- **`dummy`** keeps the records in the app's memory. Tests, evaluations and laptops use it, so they need no Google account.
- **`firestore`** reads the same records from Google Cloud.

**Cost:** one lookup is one read, and the app remembers each answer for 5 minutes. A question normally costs one or two reads, and none when it repeats. Firestore gives 50,000 reads a day for free, and the demo allows 300 questions a day.

**How to say it to a client:** "The agents never know where the data lives. Today it is a demo database. Tomorrow it is your booking system, and only one small file changes."

## Load it, once

In Cloud Shell, in the `railway-agent-gcp` folder, after `git pull`. The first block writes 785 records, and Firestore allows 20,000 free writes a day.

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
python3 -m venv .venv && source .venv/bin/activate && pip install -q -r requirements.txt
GOOGLE_CLOUD_PROJECT=$PROJECT python -m railway.load_data
```

It prints the number of records in each collection. On December 24, 2026 it wrote all 785. Running it again writes the same ones and adds none.

Then tell the running app to use them:

```bash
gcloud run services update railway-staging --region=$REGION --update-env-vars=RAILWAY_DATA=firestore
```

Sign in as staff on the page. **Railway data** should say that it is read from a Firestore database. Then ask "Where is train 15001?", because that train exists only in the new data.

To go back, run the same command with `RAILWAY_DATA=dummy`.

## Later: real trains

RailRadar and similar services sell live running status through an API. To add one:

1. Write one more class in `railway/store.py` with the same `get`, and add it to `SOURCES`.
2. Keep its key in Secret Manager, set a daily cap, and fall back to the made-up data when it fails.
3. Read the provider's terms first, above all on showing the data in public and on storing it.

The evaluation stays on the made-up data, because a test needs answers that don't change. PNRs stay made up too: a real one belongs to a passenger.
