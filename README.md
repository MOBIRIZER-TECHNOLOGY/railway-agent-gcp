# Railway assistant on Google Cloud (demo)

A supervisor agent sends each question to a specialist: PNR, tickets, train status, food complaints or fares. Their 17 tools sit on an MCP server inside the same container. Every train, ticket and passenger is made up.

It runs in two ways:

- **Stand-in:** simple rules take the place of the AI model. It is free and needs no Google account. It tests everything around the model, not how well a real model understands people.
- **Gemini:** the same agents on Gemini 3.5 Flash-Lite. It needs a Google Cloud project with billing.

**Documents**

- [Setup guide](docs/setup-guide.md): each step so far, from an empty Google account to the first real answer.
- [Go live](docs/go-live.md): the commands for the public version, the live checks and the costs.
- [How it works](docs/how-it-works.md): where sign-in, limits, keys, security and MCP sit, with a picture.
- [Change it from VS Code](docs/change-from-vs-code.md): one small change, from your PC to the released app.
- [Automatic deploy](docs/automatic-deploy.md): how each change goes live by itself, and who can do it.
- [From a Jira story to a pull request](docs/jira-ai-dev.md): a label or a comment on a ticket, and an AI developer writes the change for you to merge.
- [Railway data](docs/railway-data.md): the made-up database, and how a real system would take its place.
- [Our own models](docs/machine-learning.md): training, MLflow, the registry, and how a version goes live.
- [LLM gateway](docs/llm-gateway.md): one door in front of Gemini, with a budget, a log and a switch of models.
- [Dashboard](docs/dashboard.md): an OpenTelemetry collector and Grafana on your PC.
- [Terraform and Kubernetes](docs/terraform-and-kubernetes.md): the same setup from files.
- [Plan](docs/google-cloud-plan.md): what replaces what, running cost and choices.

## Open everything from here

| Open | What it shows | Who can open it |
| --- | --- | --- |
| [Local page](http://localhost:8080) | The test page on your own computer, while the app runs there | You, on that computer |
| [App on Cloud Run](https://railway-staging-40546043912.asia-south1.run.app) | The same app on Google Cloud | Anyone. Questions need Google sign-in |
| Public MCP server: `https://railway-staging-40546043912.asia-south1.run.app/mcp` | The railway tools, for apps such as Claude | Anyone, after Google sign-in |
| [Google Cloud project](https://console.cloud.google.com/home/dashboard?project=railway-agent-demo) | The project's home page | Members of the project |
| [Cloud Run](https://console.cloud.google.com/run/services?project=railway-agent-demo) | The running service, its versions and logs | Members of the project |
| [Secret Manager](https://console.cloud.google.com/security/secret-manager?project=railway-agent-demo) | The names of the stored keys | Members of the project |
| [Trace](https://console.cloud.google.com/traces/explorer?project=railway-agent-demo) | The path and time of each question | Members of the project |
| [Artifact Registry](https://console.cloud.google.com/artifacts?project=railway-agent-demo) | The stored container images | Members of the project |
| [Cloud Build](https://console.cloud.google.com/cloud-build/builds?project=railway-agent-demo) | Each build of the container | Members of the project |
| [Budgets](https://console.cloud.google.com/billing/budgets?project=railway-agent-demo) | Spending against the budget alert | People with access to the billing account |
| [API Gateway](https://console.cloud.google.com/api-gateway/gateway?project=railway-agent-demo) | A door with API keys. Not made yet | Members of the project |
| [Model Armor](https://console.cloud.google.com/security/modelarmor?project=railway-agent-demo) | The safety template | Members of the project |
| [Langfuse](https://cloud.langfuse.com) | Each question, agent and tool call, with its cost | Members of the Langfuse project |
| [Code on GitHub](https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp) | This repository | Anyone |
| [GitHub Actions](https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp/actions) | The checks on each change, and the release | Anyone can look |

## Run it on a computer

Python 3.12, from this folder:

    python3.12 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt
    python demo.py                      # plays a sample conversation
    uvicorn web.app:app --port 8080     # then open http://localhost:8080 and choose a stand-in sign-in
    python -m pytest -q
    python -m evals.run
    python -m evals.run --simulate-regression    # must fail: one agent is missing
    python -m evals.run --only pnr-6 ticket-7 --repeat 5    # look closely at a few questions

## How it is built

| Folder | What it holds |
| --- | --- |
| `railway/` | The agents, the MCP server with the tools, the made-up data and where it is read from, safety checks, stand-in model and tracing |
| `web/` | The test page, its API, Google sign-in, the limits and the public MCP server |
| `services/` | Small private services beside the app. The fare model, the BERT router and the LLM gateway |
| `training/` | How the models are trained, tested, and registered in MLflow. It runs on a PC only |
| `observability/` | A Grafana dashboard with an OpenTelemetry collector, for your own PC |
| `gateway/` | What API Gateway lets through, with API keys and its own limit |
| `k8s/` | The same container on GKE. Files only, never run |
| `evals/` | 37 questions, and the scores that a release must reach |
| `tests/` | Tests. They cannot reach the internet, so they cannot cost money |
| `infra/` | Terraform for the Google Cloud project |
| `deploy/` | Cloud Run settings for staging and production |
| `.github/workflows/` | `checks.yml` tests every change. `deploy.yml` puts a change on `main` live. `release.yml` is started by hand. `ai-dev.yml` turns a Jira story into a pull request |

Four rules are kept in code, not left to the model:

- **Changes need a yes.** A booking, cancellation or date change happens only after the user types "confirm". The model can prepare one, but the tool that confirms it is never offered to the model.
- **Money back needs staff.** A visitor can ask for a cancellation, but only a person on the staff list can approve it.
- **Private details stop at the door.** A message with a phone number, an email address or a known trick phrase is refused before it is stored, traced or sent to a model. A real PNR has 10 digits and is refused too, so the demo uses 4-digit ones.
- **Loops end.** One question may use at most 12 model calls.

## The path of one question

Google sign-in (`web/people.py`) > limits (`web/limits.py`) > private numbers and trick phrases (`railway/guard.py`) > Model Armor > supervisor > specialist > MCP tool > Model Armor again > answer.

API Gateway can stand in front of all of it, with an API key for each partner. It is not switched on.

## Sign-in, roles and limits

- **Sign-in** says who you are. The page gets a signed pass from Google, and the app checks its signature, audience, issuer and expiry on every request.
- **Authorization** says what you may do. A visitor can ask questions, and confirm their own booking or date change. Staff can also approve cancellations and see what is switched on.
- **Limits** are 10 questions a minute and 20 a day for each person, and 30 a minute and 300 a day for everyone. The daily counts are in Firestore, so a restart doesn't reset them. With no count, no question goes to Gemini.
- **Privacy:** the app turns the Google account number into a keyed hash. It stores no name and no email.

On your own computer, a marked stand-in takes the place of Google sign-in. It works only with the stand-in model, so it can never open a paid one.

## The public MCP server

Any MCP client can use the railway tools at `/mcp`, after Google sign-in through OAuth. FastMCP gives each client a token made for this server alone and keeps Google's token to itself, encrypted in Firestore. These tools never call Gemini. Each person has 100 calls a day.

A booking, change or cancellation is only prepared there. The person confirms it on the demo page, so no outside AI can do it for them.

To add it in Claude: **Customize > Connectors > Add custom connector**, then paste the address from the table above.

## Settings

A part is off until its setting exists. The sign-in, scrambling, daily counts and Gemini rows are a must on Google Cloud, because questions are refused without them.

| Part | Switched on by |
| --- | --- |
| Google sign-in | `RAILWAY_GOOGLE_CLIENT_ID` |
| Scrambling account numbers, and tokens for MCP clients | Secret `railway-signing-key` |
| Railway data from Firestore | `RAILWAY_DATA=firestore`, after [loading it](docs/railway-data.md) |
| Fare agent | `RAILWAY_FARE_URL`, the address of the [fare model](docs/machine-learning.md) |
| BERT router | `RAILWAY_ROUTER_URL`, the address of the [router](docs/machine-learning.md#the-bert-router). `RAILWAY_ROUTER=bert` makes it the first choice |
| Daily counts | A Firestore database in the project |
| [LLM gateway](docs/llm-gateway.md) | `RAILWAY_GATEWAY_URL`, its address |
| Gemini | `RAILWAY_MODEL=gemini-3.5-flash-lite` |
| Public MCP server | `RAILWAY_URL` with the app's own https address, and secret `google-oauth-client-secret` |
| Staff | `RAILWAY_STAFF`, a list of emails with spaces between them |
| Daily limits | `RAILWAY_QUESTIONS_PERSON`, `RAILWAY_QUESTIONS_EVERYONE`, `RAILWAY_TOOL_CALLS_PERSON`, `RAILWAY_TOOL_CALLS_EVERYONE` |
| Model Armor | `RAILWAY_ARMOR=projects/PROJECT/locations/REGION/templates/NAME` |
| Langfuse | Secrets `langfuse-public-key` and `langfuse-secret-key` |
| Words of each question in Langfuse | `RAILWAY_LANGFUSE_TEXT=on` |
| Links from the page to Langfuse | `LANGFUSE_PROJECT_ID`, and `LANGFUSE_BASE_URL` outside Europe |
| Cloud Trace | `RAILWAY_TRACE=cloud` |
| [Dashboard](docs/dashboard.md) | `RAILWAY_OTLP_URL`, the address of an OpenTelemetry collector |

Each secret reaches the app as a file from Secret Manager, such as `/secrets/railway-signing-key/value`. The values are never in the code.

## Put it on Google Cloud

The Terraform files have not run on Google Cloud yet. These steps create resources and can cost money. The project owner does steps 1 to 3 once.

1. Create a Google Cloud project with billing, then choose names:

       export PROJECT=your-project-id REGION=asia-south1
       gcloud auth application-default login
       gcloud config set project "$PROJECT"
       gcloud services enable cloudresourcemanager.googleapis.com serviceusage.googleapis.com storage.googleapis.com
       gcloud storage buckets create "gs://$PROJECT-tfstate" --location="$REGION" --uniform-bucket-level-access --public-access-prevention
       gcloud storage buckets update "gs://$PROJECT-tfstate" --versioning

2. Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars` and fill it in. `gh api repos/OWNER/REPO --jq .id` prints the repository's number.

3. Read the plan before you apply it:

       terraform -chdir=infra init -backend-config="bucket=$PROJECT-tfstate"
       terraform -chdir=infra plan -out=railway.tfplan
       terraform -chdir=infra apply railway.tfplan

   If gcloud already made the `railway-app` account or the budget, set `app_account_exists` and `existing_budget_id` first, so Terraform takes them over. Stop if the plan would destroy anything.

   Commit the `.terraform.lock.hcl` file that `init` writes.

4. In GitHub, add the five values from `terraform -chdir=infra output github_variables` as repository variables. None of them is a secret.

   The two services also need the Firestore database and the four secrets from the settings table. Cloud Run won't start without them.

5. Start **Release to Google Cloud** in GitHub Actions on `main`. It runs the checks, evaluates the agents on Gemini, and puts the container in staging.

6. Open staging privately, then promote the release in Cloud Deploy and approve it for production:

       gcloud run services proxy railway-staging --region="$REGION"

Remove everything with `terraform -chdir=infra destroy`, then delete the two Cloud Run services, which Terraform does not manage. API Gateway, the Model Armor template, the Firestore database and the secrets are made with gcloud and are not in Terraform either.

## Known limits

- Conversations, tickets and the limits for a minute live in memory, so a restart forgets them and only one copy runs.
- The daily limits cap the Gemini bill, not every bill. Someone who floods the page can still keep Cloud Run busy, and a budget only sends emails.
- API Gateway counts its limit for the project that a key belongs to. The app counts each person by itself.
- A release through Cloud Deploy uses the settings in `deploy/`, not those of an earlier `gcloud run deploy`.
- The evaluation questions were written along with the stand-in, so its perfect score proves the wiring only. Expect to tune the instructions when Gemini first runs them.
