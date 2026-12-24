# Railway assistant on Google Cloud (demo)

A supervisor agent sends each question to one of four specialists: PNR, tickets, train status and food complaints. Their 16 tools sit on an MCP server inside the same container. Every train, ticket and passenger is made up.

It runs in two ways:

- **Stand-in:** simple rules take the place of the AI model. It is free and needs no Google account. It tests everything around the model, not how well a real model understands people.
- **Gemini:** the same agents on Gemini 3.5 Flash-Lite. It needs a Google Cloud project with billing.

## Open everything from here

| Open | What it shows | Who can open it |
| --- | --- | --- |
| [Local page](http://localhost:8080) | The test page on your own computer, while the app runs there | You, on that computer |
| [App on Cloud Run](https://railway-staging-40546043912.asia-south1.run.app) | The same app on Google Cloud | Private for now: it answers 403 without sign-in |
| [Google Cloud project](https://console.cloud.google.com/home/dashboard?project=railway-agent-demo) | The project's home page | Members of the project |
| [Cloud Run](https://console.cloud.google.com/run/services?project=railway-agent-demo) | The running service, its versions and logs | Members of the project |
| [Secret Manager](https://console.cloud.google.com/security/secret-manager?project=railway-agent-demo) | The names of the stored keys | Members of the project |
| [Trace](https://console.cloud.google.com/traces/explorer?project=railway-agent-demo) | The path and time of each question | Members of the project |
| [Artifact Registry](https://console.cloud.google.com/artifacts?project=railway-agent-demo) | The stored container images | Members of the project |
| [Cloud Build](https://console.cloud.google.com/cloud-build/builds?project=railway-agent-demo) | Each build of the container | Members of the project |
| [Budgets](https://console.cloud.google.com/billing/budgets?project=railway-agent-demo) | Spending against the budget alert | People with access to the billing account |
| [API Gateway](https://console.cloud.google.com/api-gateway/gateway?project=railway-agent-demo) | The public door with API keys. Not made yet | Members of the project |
| [Model Armor](https://console.cloud.google.com/security/modelarmor?project=railway-agent-demo) | The safety template. Not made yet | Members of the project |
| [Langfuse](https://cloud.langfuse.com) | Each question, agent and tool call, with its cost | Members of the Langfuse project |
| [Code on GitHub](https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp) | This repository | Anyone |
| [GitHub Actions](https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp/actions) | The checks on each change, and the release | Anyone can look |

## Run it on a computer

Python 3.12, from this folder:

    python3.12 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt
    python demo.py                      # plays a sample conversation
    uvicorn web.app:app --port 8080     # then open http://localhost:8080
    python -m pytest -q
    python -m evals.run
    python -m evals.run --simulate-regression    # must fail: one agent is missing
    python -m evals.run --only pnr-6 ticket-7 --repeat 5    # look closely at a few questions

## How it is built

| Folder | What it holds |
| --- | --- |
| `railway/` | The agents, the MCP server with the tools, safety checks, stand-in model and tracing |
| `web/` | The test page, its API and the rate limits |
| `gateway/` | What API Gateway lets through, with API keys and its own limit |
| `k8s/` | The same container on GKE. Files only, never run |
| `evals/` | 33 questions, and the scores that a release must reach |
| `tests/` | Tests. They cannot reach the internet, so they cannot cost money |
| `infra/` | Terraform for the Google Cloud project |
| `deploy/` | Cloud Run settings for staging and production |
| `.github/workflows/` | `checks.yml` runs on every change. `release.yml` is started by hand |

Three rules are kept in code, not left to the model:

- **Changes need a yes.** A booking, cancellation or date change happens only after the user types "confirm". The model can prepare one, but the tool that confirms it is never offered to the model.
- **Private details stop at the door.** A message with a phone number, an email address or a known trick phrase is refused before it is stored, traced or sent to a model. A real PNR has 10 digits and is refused too, so the demo uses 4-digit ones.
- **Loops end.** One question may use at most 12 model calls.

## The path of one question

API Gateway (API key, limit for each project) > `web/limits.py` (limit for each key, for everyone and for the day) > `railway/guard.py` (private numbers, trick phrases) > Model Armor > supervisor > specialist > MCP tool > Model Armor again > answer.

Each part outside the code is off until its setting exists, so the demo also runs with none of them:

| Part | Switched on by |
| --- | --- |
| Model Armor | `RAILWAY_ARMOR=projects/PROJECT/locations/REGION/templates/NAME` |
| Langfuse | Two secrets as files: `/secrets/langfuse-public-key/value` and `/secrets/langfuse-secret-key/value` |
| Words of each question in Langfuse | `RAILWAY_LANGFUSE_TEXT=on` |
| Links from the page to Langfuse | `LANGFUSE_PROJECT_ID`, and `LANGFUSE_BASE_URL` outside Europe |
| Cloud Trace | `RAILWAY_TRACE=cloud` |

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

5. Start **Release to Google Cloud** in GitHub Actions on `main`. It runs the checks, evaluates the agents on Gemini, and puts the container in staging.

6. Open staging privately, then promote the release in Cloud Deploy and approve it for production:

       gcloud run services proxy railway-staging --region="$REGION"

Remove everything with `terraform -chdir=infra destroy`, then delete the two Cloud Run services, which Terraform does not manage. API Gateway, the Model Armor template and the secrets are made with gcloud and are not in Terraform either.

## Known limits

- Conversations, tickets and the app's rate limits live in memory, so a restart forgets them and only one copy runs.
- API Gateway counts its limit for the project that a key belongs to. The app counts each key by itself.
- A release through Cloud Deploy uses the settings in `deploy/`, not those of an earlier `gcloud run deploy`.
- The evaluation questions were written along with the stand-in, so its perfect score proves the wiring only. Expect to tune the instructions when Gemini first runs them.
