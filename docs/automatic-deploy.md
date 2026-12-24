# Every change goes live by itself, after the tests

A change that reaches the `main` branch goes live without anyone typing a command. If a check fails, the old version stays live.

## What happens after a change

1. **Checks:** the tests, the 37 questions, the scans, the container and the setup files. A red check stops everything here.
2. **Build:** GitHub packs the app into a container and tries it.
3. **Start beside the old one:** the new version runs on Cloud Run, with no visitors yet. Only the code changes. Settings, secrets and access stay as they are.
4. **Try it:** the pipeline opens the page, and makes sure that questions, the staff part and the MCP server still ask for a sign-in.
5. **Switch:** everyone goes to the new version.
6. **Look again:** the pipeline checks the live address and the version's name.

You can watch it under **Actions > Deploy** on GitHub.

## What is checked, and with what

Every tool here is free for this repository.

| Check | Tool | What stops the pipeline |
| --- | --- | --- |
| The app does what it should | pytest | Any failed test |
| The agents choose well | Our 37 questions | A score under the pass mark |
| Mistakes and unsafe habits in the code | Ruff and Bandit | Any finding from Ruff, or a medium one from Bandit |
| Deeper flaws, such as data that reaches a dangerous place | CodeQL, from GitHub | Any finding. On its first run it found a slow search pattern in `railway/guard.py`, which is fixed |
| Packages with known holes | pip-audit | Any known hole |
| The container image: system and Python packages | Grype | A high or critical hole that already has a fix |
| Keys in the code, or in any older version of it | Gitleaks | Any key |
| The container starts and answers on a read-only disk | Our own script | Any wrong answer |
| The Google Cloud files | Terraform | A wrong format, or a failed test |

**How to say it to a client:** "Nothing reaches users before nine checks agree. If one of them is unhappy, the version that works stays up."

**Why not Trivy?** It is the best known image scanner, but attackers got into it in March 2026 and used it to steal keys from pipelines ([the maker's report](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)). So this pipeline uses Grype. It also fixes the exact version of every tool, and runs the scanner before it signs in to Google, so a scanner never sees a pass.

**When the image scan turns red** and you changed nothing, someone has found a new hole. Get the newer base image with `docker pull python:3.12-slim`, copy its number into the `Dockerfile`, and commit.

**What it doesn't test:** the 37 questions run on the stand-in model here, because each run on Gemini costs a little. After you change an agent's instructions, run them on Gemini yourself, as step 5 of [go live](go-live.md) shows. Conversations and tickets live in memory, so each new version starts with empty ones.

## Who can put a version live

- **Only this repository's `main` branch.** Google checks GitHub's signed token for the repository's number, the branch and the exact workflow file.
- **No stored key.** The token lasts for minutes, and there is nothing to steal from GitHub.
- **Not a stranger.** Anyone can suggest a change to a public repository. Their change runs the tests with no access to Google, and it goes live only if you merge it.
- **Few rights.** The deploy account can change this one service and add images to one store. It can't open the service to the public or close it, and it can't reach other services.

Be careful whom you let write to `main`. New code runs as the app, so it can read the app's four keys.

## Set it up, once

Run this in Cloud Shell. It was first run on December 24, 2026, and every command worked. It costs nothing at demo use: the image store is free up to 0.5 GB, then about $0.10 a month for each GB, and old images are deleted.

```bash
export PROJECT=railway-agent-demo REGION=asia-south1 REPO_ID=1509360658
export NUMBER=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
export SA=railway-app@$PROJECT.iam.gserviceaccount.com
export LIVE=railway-live-deploy@$PROJECT.iam.gserviceaccount.com
gcloud config set project $PROJECT
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com artifactregistry.googleapis.com
```

A store for the images. It keeps the newest five:

```bash
gcloud artifacts repositories create railway-live --location=$REGION --repository-format=docker
cat > /tmp/cleanup.json <<'JSON'
[{"name": "delete-old", "action": {"type": "Delete"}, "condition": {"olderThan": "1d"}},
 {"name": "keep-five", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 5}}]
JSON
gcloud artifacts repositories set-cleanup-policies railway-live --location=$REGION \
  --policy=/tmp/cleanup.json --no-dry-run
```

An account for the deploy, with three narrow roles. The first is on the image store, the second on this one service, and the third lets it start the app as the app's own account:

```bash
gcloud iam service-accounts create railway-live-deploy
gcloud artifacts repositories add-iam-policy-binding railway-live --location=$REGION \
  --member=serviceAccount:$LIVE --role=roles/artifactregistry.writer --format='value(etag)'
gcloud run services add-iam-policy-binding railway-staging --region=$REGION \
  --member=serviceAccount:$LIVE --role=roles/run.developer --format='value(etag)'
gcloud iam service-accounts add-iam-policy-binding $SA \
  --member=serviceAccount:$LIVE --role=roles/iam.serviceAccountUser --format='value(etag)'
```

The link from GitHub. The condition is the lock:

```bash
gcloud iam workload-identity-pools create github-live --location=global
gcloud iam workload-identity-pools providers create-oidc railway \
  --location=global --workload-identity-pool=github-live \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping='google.subject=assertion.sub,attribute.repository_id=assertion.repository_id' \
  --attribute-condition="assertion.repository_id == '$REPO_ID' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref == 'MOBIRIZER-TECHNOLOGY/railway-agent-gcp/.github/workflows/deploy.yml@refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding $LIVE \
  --role=roles/iam.workloadIdentityUser --format='value(etag)' \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/github-live/attribute.repository_id/$REPO_ID"
```

If a line says that there were concurrent policy changes, run that line again. A new account can also take a minute to be found.

Then print the four values:

```bash
echo "GCP_PROJECT        $PROJECT"
echo "GCP_REGION         $REGION"
echo "GCP_LIVE_ACCOUNT   $LIVE"
echo "GCP_LIVE_PROVIDER  projects/$NUMBER/locations/global/workloadIdentityPools/github-live/providers/railway"
```

On GitHub, open **Settings > Secrets and variables > Actions > Variables** and add each one with **New repository variable**. None of them is a secret. Add `GCP_LIVE_PROVIDER` last, because the deploy is skipped until it exists.

## Prove that it works

**What we saw on December 24, 2026:** one new example question on the page went from GitHub to the live app with no command typed. Later that day the code analysis found three weak spots in a new part, and the deploy did not start: the older version stayed up until they were fixed. To try both yourself:

1. Open **Actions > Deploy > Run workflow**. The job **Put it live** should be green.
2. Open the app's address followed by `/health`, and note the version.
3. Make one small change, as in [change it from VS Code](change-from-vs-code.md), and merge it.
4. When **Deploy** is green, `/health` shows a new version, and your change is on the page.
5. Break a test on purpose in a branch, and open a pull request. The check turns red, and `/health` still shows the same version.

## Go back, or stop it

To go back to an older version, find its name in the list, then send everyone there:

```bash
gcloud run revisions list --service=railway-staging --region=$REGION
gcloud run services update-traffic railway-staging --region=$REGION --to-revisions=REVISION_NAME=100
```

To stop automatic deploys, delete the variable `GCP_LIVE_PROVIDER` on GitHub.

If you ever deploy by hand after a failed pipeline, finish with `gcloud run services update-traffic railway-staging --region=$REGION --to-latest`. A failed pipeline leaves visitors fixed on the old version.

This link is only for `railway-staging`. The Terraform files make another one, for a release with approval before production. When you use that pipeline, delete the variable above, so that two pipelines don't change the same service.

## Sources

- [Deploy to Cloud Run](https://docs.cloud.google.com/run/docs/deploying)
- [Try a version before it gets visitors](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration)
- [GitHub without keys](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines)
