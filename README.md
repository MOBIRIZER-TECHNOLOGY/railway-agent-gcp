# Railway assistant on Google Cloud (demo)

A supervisor agent sends each question to one of four specialists: PNR, tickets, train status and food complaints. They share 16 tools. Every train, ticket and passenger is made up.

It runs in two ways:

- **Stand-in:** simple rules take the place of the AI model. It is free and needs no Google account. It tests everything around the model, not how well a real model understands people.
- **Gemini:** the same agents on Gemini 3.5 Flash-Lite. It needs a Google Cloud project with billing.

## Run it on a computer

Python 3.12, from this folder:

    python3.12 -m venv .venv
    source .venv/bin/activate           # Windows PowerShell: .venv\Scripts\Activate.ps1
    pip install -r requirements-dev.txt
    python demo.py                      # plays a sample conversation
    uvicorn web.app:app --port 8080     # then open http://localhost:8080
    python -m pytest -q
    python -m evals.run
    python -m evals.run --simulate-regression    # must fail: one agent is missing

## How it is built

| Folder | What it holds |
| --- | --- |
| `railway/` | The agents, tools, message checks, stand-in model and tracing |
| `web/` | The demo page and its API |
| `evals/` | 33 questions, and the scores that a release must reach |
| `tests/` | Tests. They cannot reach the internet, so they cannot cost money |
| `infra/` | Terraform for the Google Cloud project |
| `deploy/` | Cloud Run settings for staging and production |
| `.github/workflows/` | `checks.yml` runs on every change. `release.yml` is started by hand |

Three rules are kept in code, not left to the model:

- **Changes need a yes.** A booking, cancellation or date change happens only after the user types "confirm". The model can prepare one but cannot do it.
- **Private details stop at the door.** A message with a phone number, an email address or a known trick phrase is refused before it is stored, traced or sent to a model. A real PNR has 10 digits and is refused too, so the demo uses 4-digit ones.
- **Loops end.** One question may use at most 12 model calls.

## Put it on Google Cloud

Nothing here has run on Google Cloud yet. These steps create resources and can cost money. The project owner does steps 1 to 3 once.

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

   Commit the `.terraform.lock.hcl` file that `init` writes.

4. In GitHub, add the five values from `terraform -chdir=infra output github_variables` as repository variables. None of them is a secret.

5. Start **Release to Google Cloud** in GitHub Actions on `main`. It runs the checks, evaluates the agents on Gemini, and puts the container in staging.

6. Open staging privately, then promote the release in Cloud Deploy and approve it for production:

       gcloud run services proxy railway-staging --region="$REGION"

Remove everything with `terraform -chdir=infra destroy`, then delete the two Cloud Run services, which Terraform does not manage.

## Known limits

- Conversations live in memory, so a restart forgets them and only one copy runs.
- The message checks are simple patterns. Add Model Armor before real users.
- The evaluation questions were written along with the stand-in, so its perfect score proves the wiring only. Expect to tune the instructions when Gemini first runs them.
