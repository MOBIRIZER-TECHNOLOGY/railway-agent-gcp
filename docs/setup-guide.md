# Railway demo on Google Cloud: setup steps

December 24, 2026

This guide follows the setup of the demo in the order it really happened, up to the first real Gemini answer. Each step says what it is, what to click or type, and what you should see. [Go live](go-live.md) carries on from there.

## Where it stands

| Step | What it gives you | Status |
| --- | --- | --- |
| 1 to 7 | The project, billing, a budget alert and an identity for the app | Done |
| 8 and 9 | The first version on Cloud Run, privately, with a first real answer | Done |
| 10. Full test on Gemini | All questions on the real AI model | Passed at the second run, with 33 questions. [The result](how-it-works.md#the-test-on-real-gemini) |
| 11. Google sign-in, limits, MCP and Model Armor | A page that anyone may open safely | Live since December 24, with [these commands](go-live.md) |
| 12. GitHub link | [Each change goes live by itself](automatic-deploy.md), with no stored key | Working since December 24. The first change went live by itself, after every check passed |
| 13. Railway database | [Made-up trains, PNRs and fares in Firestore](railway-data.md) | Loaded, and in use since December 24 |
| 14. Fare model | [Our own model, trained and registered in MLflow](machine-learning.md) | Live since December 24, 2026, as a private service |
| 15. BERT router | [Our own small language model that picks the agent](machine-learning.md#the-bert-router), and one small training job on Google | Trained on Google: 86% right on new questions, against 100% for Gemini. Not connected to the page yet |
| 16. Collector and Grafana | [Charts of speed, cost and errors, on a PC](dashboard.md) | Built and tested. Run it with one command |
| 17. LLM gateway | [One door in front of Gemini](llm-gateway.md) for limits, logs and switching models | Live since December 24, 2026. The app's calls to Gemini go through it |
| 18. Production | The released version, after an approval | Not done yet |

## Step 1: Create the project (done)

**What it is:** a project is a box for one piece of work. The app, its permissions and its costs all sit inside it. If you delete the project, everything in it goes too.

**What to do:**

1. Open the Google Cloud console and sign in with the Google account you chose for this demo.
2. Click the project picker in the top bar, then **New Project**.
3. Type the name `railway-agent-demo`.
4. Pick your billing account.
5. Leave the organization at **No organization**, then click **Create**.

**What you should see:** `railway-agent-demo` in the project picker. A project has a name and an ID. The ID is what commands use, and here it came out the same as the name.

**What happened to us:** Google created the project without linking the billing account. Step 4 shows how to check for that.

## Step 2: Open Cloud Shell (done)

**What it is:** Cloud Shell is a small Linux computer that Google lends you inside the browser. Commands you type there run on Google’s computer, not on your laptop. `gcloud`, Google’s command tool, and `git` are already on it.

**What to do:**

1. Check that the project picker shows `railway-agent-demo`.
2. Click the terminal icon at the top right of the console, then **Continue**.
3. Click **Authorize** when Google asks. This lets the commands act with your account.

**What you should see:** a black panel at the bottom of the page, with a prompt waiting for a command. The project ID should appear in the prompt. If it doesn’t, run this:

```bash
gcloud config set project railway-agent-demo
```

**Good to know:** Cloud Shell closes after 40 minutes without use, and you get 50 hours a week. Files in your home folder stay, up to 5 GB, unless you don’t open Cloud Shell for 120 days.

## Step 3: Get the code and switch on the first services (done)

**What it is:** `git clone` copies the demo code from GitHub into Cloud Shell. Google also keeps most services switched off in a new project, so you switch on each one you need.

First, store the project ID and the region under short names. `asia-south1` is Mumbai.

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
```

Then copy the code and go into its folder.

```bash
git clone https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp
cd railway-agent-gcp
```

Then switch on the first four services. They manage projects, other services, storage and billing.

```bash
gcloud services enable \
  cloudresourcemanager.googleapis.com \
  serviceusage.googleapis.com \
  storage.googleapis.com \
  cloudbilling.googleapis.com
```

**What you should see:** the folder name in the prompt after `cd`, and a line saying that the operation finished successfully after the last command.

**Good to know:** Cloud Shell forgets `PROJECT` and `REGION` when you open a new session. Run the `export` line again if a later command says that the project is empty.

## Step 4: Link billing (done)

**What it is:** a billing account is what pays, and a project is what spends. Until the two are linked, Google won’t run paid services such as Cloud Run in the project.

Check whether the project is linked.

```bash
gcloud billing projects describe $PROJECT
```

**What we saw:** `billingEnabled: false`, so the project had no billing.

To link it, replace `BILLING_ACCOUNT_ID` with the ID shown on the console’s Billing page.

```bash
gcloud billing projects link $PROJECT --billing-account=BILLING_ACCOUNT_ID
```

**What you should see:** `billingEnabled: true`.

**The problem we met:** Google answered “Cloud billing quota exceeded”. A billing account can be linked to a limited number of projects, and ours had no place left.

**How we solved it:** we took billing off an older project to free one place. Replace `OLD_PROJECT_ID` with the ID of the project you choose.

```bash
gcloud billing projects unlink OLD_PROJECT_ID
```

It shows `billingEnabled: false` for the old project. The project itself stays. After that, the link command above worked.

**Be careful:** Google stops the old project’s paid services when you unlink it, and it may remove some of its data for good. The other way is to ask Google for a higher limit.

## Step 5: Switch on the other services (done)

**What it is:** the app needs eight more Google services. `aiplatform` reaches Gemini, `run` runs the app, `cloudbuild` packs it into a container, and `artifactregistry` stores the container. `iam` handles identities, `cloudtrace` and `telemetry` record what the agents did, and `billingbudgets` handles the budget alert.

```bash
gcloud services enable {aiplatform,run,cloudbuild,artifactregistry,iam,cloudtrace,telemetry,billingbudgets}.googleapis.com
```

The curly brackets are a shortcut. The shell turns them into eight full names.

**What you should see:** a line saying that the operation finished successfully.

## Step 6: Set a budget alert (done)

**What it is:** Google emails you when this project’s spending reaches ₹250, which is 50%, and again at ₹500. It only warns you. It does not stop the spending.

```bash
gcloud billing budgets create \
  --billing-account=BILLING_ACCOUNT_ID \
  --display-name=railway-demo \
  --budget-amount=500INR \
  --filter-projects=projects/$PROJECT \
  --threshold-rule=percent=0.5 \
  --threshold-rule=percent=1.0
```

**What you should see:** a message that the budget was created.

## Step 7: Give the app its own identity (done)

**What it is:** the app should not run with your account, because you can do everything in the project. A service account is an account for the app alone. You then give it only the roles it needs.

Create the account, and store its address under the short name `SA`.

```bash
gcloud iam service-accounts create railway-app
export SA=railway-app@$PROJECT.iam.gserviceaccount.com
```

Then give it three roles: use Gemini, write traces, and use the project’s services.

```bash
for R in aiplatform.user telemetry.tracesWriter serviceusage.serviceUsageConsumer; do
  gcloud projects add-iam-policy-binding $PROJECT \
    --member=serviceAccount:$SA --role=roles/$R \
    --condition=None --format='value(etag)'
done
```

**What you should see:** one short line of letters for each role, so three lines. That is Google’s version mark for the new permissions.

## Step 8: Put the app on Cloud Run, privately (done)

**What it is:** one command sends the code to Google, packs it into a container and starts it. The app goes up under the name `railway-staging`. Staging means a test copy, before the real release.

First, store the app’s settings. They pick the Gemini model, switch on tracing and name the project.

```bash
export ENVS=RAILWAY_MODEL=gemini-3.5-flash-lite,RAILWAY_TRACE=cloud,GOOGLE_GENAI_USE_ENTERPRISE=TRUE,GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=global
```

Then deploy from inside the `railway-agent-gcp` folder.

```bash
gcloud run deploy railway-staging --source . --region $REGION \
  --no-allow-unauthenticated --service-account $SA \
  --max-instances 1 --concurrency 20 --timeout 60 --memory 1Gi \
  --set-env-vars $ENVS --quiet
```

Three parts matter most:

- `--no-allow-unauthenticated` **keeps it private:** only people with permission can open it.
- `--service-account` **sets the identity:** the app runs with the account from step 7.
- `--max-instances 1` **keeps it small:** only one copy runs, which also holds the cost down.

**What you should see:** the word Done, and a service address that ends in `run.app`.

## Step 9: Check that it is private and that it answers (done)

Store the service address under the short name `URL`.

```bash
export URL=$(gcloud run services describe railway-staging --region $REGION --format='value(status.url)')
```

**Check 1, strangers are kept out:** open the address without signing in.

```bash
curl -s -o /dev/null -w '%{http_code}\n' $URL
```

**What you should see:** `403`, which means that Google refused the visit. That is what we want.

**Check 2, the app answers you:** the same address, now with a short-lived pass that proves who you are.

```bash
curl -s -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H 'Content-Type: application/json' \
  -d '{"text":"PNR status for 2342"}' $URL/api/ask
```

**What we saw:** “The PNR status for 2342 is CONFIRMED for the 12301 Rajdhani Express on 2027-01-20”. The ticket is made up, but the answer came from the real Gemini model.

The supervisor agent read the question and passed it to the PNR agent. That agent looked the ticket up with its `check_pnr_status` tool.

## What comes next

- [Go live](go-live.md): Google sign-in, daily limits, the public MCP server, and the live checks.
- [Change it from VS Code](change-from-vs-code.md): one small change, from your PC to the released app.
- [Automatic deploy](automatic-deploy.md): how each change goes live by itself.
- [Our own models](machine-learning.md): training, MLflow, the registry, and how a version goes live.
- [LLM gateway](llm-gateway.md): one door in front of Gemini, with a budget, a log and a switch of models.
- [Dashboard](dashboard.md): an OpenTelemetry collector and Grafana on your PC.
- [Railway database](railway-data.md): the made-up data, and how a real system would take its place.
- [Terraform and Kubernetes](terraform-and-kubernetes.md): the same setup from files, and when GKE makes sense.

## Words to know

| Word | Meaning |
| --- | --- |
| Service or API | One Google Cloud feature that you switch on for a project |
| Region | The place where the app runs, here Mumbai |
| Service account | An account for a program instead of a person |
| Role | A set of permissions given to an account |
| Container | The app packed with everything it needs to run |
| Cloud Run | The Google service that runs a container and gives it a web address |

## Sources

- Google’s pages: [how Cloud Shell works](https://docs.cloud.google.com/shell/docs/how-cloud-shell-works), [Cloud Shell limits](https://docs.cloud.google.com/shell/docs/quotas-limits), [changing a project’s billing](https://docs.cloud.google.com/billing/docs/how-to/modify-project)
- The demo code: [railway-agent-gcp on GitHub](https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp)
