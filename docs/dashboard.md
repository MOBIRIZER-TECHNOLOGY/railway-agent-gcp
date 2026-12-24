# A dashboard on your PC: OpenTelemetry collector and Grafana

The dashboard answers four questions at a glance: how many people asked, how fast the answers were, what Gemini cost, and what the guards refused. It runs on your own PC, costs nothing, and needs no account.

## Start it

You need Docker Desktop. In the `railway-agent-gcp` folder:

    docker compose -f observability/compose.yaml up --build

The first start downloads about 1 GB. Then:

1. Open the app at `http://localhost:8080` and choose a stand-in sign-in.
2. Ask a few questions, and send a phone number to see a guard refuse it.
3. Open the dashboard at `http://localhost:3000`. The numbers follow after about 10 seconds.
4. In **Latest questions, step by step**, click a trace ID. You see each agent and tool with its time.

Press `Ctrl+C` to stop it. `docker compose -f observability/compose.yaml down -v` also deletes the stored numbers.

If port 8080 or 3000 is in use on your PC, stop the other program first.

## How the numbers travel

App > collector > Prometheus and Tempo > Grafana.

| Part | Its job |
| --- | --- |
| The app | Measures each question. It knows one address only, `RAILWAY_OTLP_URL` |
| OpenTelemetry collector | One door for all measurements. It decides where they go, and removes anything private |
| Prometheus | Keeps the numbers: counts, times, tokens and cost |
| Tempo | Keeps the steps of each question |
| Grafana | Shows both on one page |

No question, answer, email or account number is in there. That was checked in the stored data.

**How to say it to a client:** "Your app speaks one open standard. Today the numbers go to Grafana. If you prefer Google Cloud Monitoring or Datadog, we change the collector and not the app."

## What the panels mean

- **The big numbers** count from the moment the app started.
- **Usual answer time:** half of the answers were faster than this.
- **Cost of Gemini** is zero here, because the stand-in model is free. It counts when the app runs with real Gemini.
- **Who picked the agent** shows Gemini or our own [BERT router](machine-learning.md#the-bert-router).

To see real Gemini on it, run the app outside Docker with your Google sign-in, and set `RAILWAY_OTLP_URL=http://localhost:4318`.

## Safe by default

- The three ports are open to your PC only. Nobody else on the network can reach them, which is why Grafana asks for no sign-in.
- Every image is fixed by its exact number.
- Attackers copied Grafana's source code in May 2026. The company said that the code was not changed ([report](https://www.securityweek.com/grafana-says-codebase-and-other-data-stolen-via-tanstack-supply-chain-attack/)).

## On Google Cloud

The live app doesn't use this dashboard. It sends its traces to Cloud Trace and Langfuse, and Cloud Run has its own charts. For a client, the same collector can run beside the app on Cloud Run and feed Cloud Monitoring. That is not built here, and it would add running cost.
