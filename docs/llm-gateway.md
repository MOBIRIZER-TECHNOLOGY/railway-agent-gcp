# The LLM gateway: one door in front of Gemini

An LLM gateway stands between our apps and the AI model. Every call goes through it, so limits, cost and the choice of model sit in one place. Without it, each app has its own rules, and nobody sees the whole bill.

**Where it stands:** live since December 24, 2026. The app's calls to Gemini go through it.

## What it does

| Job | How |
| --- | --- |
| Lets only our apps in | It is a private Cloud Run service. Google checks who is calling |
| Limits each app | 60 calls a minute |
| Stops at a daily budget | 1 dollar a day for all apps together, then it refuses until the next day |
| Keeps a log | App, model, tokens, cost and time of each call. Never the words |
| Switches the model | One setting, with no change to any app |
| Uses a backup | If the first model is overloaded or down, it asks another one once |
| Keeps the right to use Gemini | Only the gateway's account needs it. The apps can lose theirs |

**How to say it to a client:** "Your apps ask for a model, and the gateway decides which one answers and what it may cost. When a better or cheaper model comes out, you change one setting."

## Isn't that the same as the other limits?

No, each one guards something else:

- **The app's limits** are for people: 20 questions a day for each person.
- **API Gateway** is for partners who call our app from outside, each with a key.
- **The LLM gateway** is for the calls from our apps to the AI model.

## Why our own, and not a known package?

Ours is one short file, `services/gateway/app.py`, because this demo needs only a few rules. The well-known packages had a hard year:

- **LiteLLM** was tampered with twice in 2026, in March and in October. Whoever installed those versions could lose their keys ([the maker on March](https://docs.litellm.ai/blog/security-update-march-2026)).
- **Bifrost** had a hole that let a stranger run commands on it, if it was open to the internet ([report](https://thehackernews.com/2026/09/critical-bifrost-ai-gateway-flaw-lets.html)).

A gateway holds the way to every model, so it is worth this care. A client with many teams and models would compare Apigee, Google's own paid gateway product, with an open source one that is kept up to date.

## Put it on Google Cloud, once

**Done on December 24, 2026.** It costs nothing at demo use. In Cloud Shell, in the `railway-agent-gcp` folder, after `git pull`:

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
export SA=railway-app@$PROJECT.iam.gserviceaccount.com LIVE=railway-live-deploy@$PROJECT.iam.gserviceaccount.com
export DOOR=railway-gateway@$PROJECT.iam.gserviceaccount.com IMAGE=$REGION-docker.pkg.dev/$PROJECT/railway-live/gateway:first
gcloud config set project $PROJECT
gcloud iam service-accounts create railway-gateway
gcloud projects add-iam-policy-binding $PROJECT --condition=None \
  --member=serviceAccount:$DOOR --role=roles/aiplatform.user --format='value(etag)'
gcloud auth configure-docker $REGION-docker.pkg.dev --quiet
docker build -t $IMAGE -f services/gateway/Dockerfile . && docker push $IMAGE
gcloud run deploy railway-gateway --image $IMAGE --region $REGION --no-allow-unauthenticated \
  --service-account $DOOR --max-instances 1 --memory 512Mi --timeout 60 --quiet \
  --set-env-vars=GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=global,GATEWAY_DAY_DOLLARS=1
gcloud run services add-iam-policy-binding railway-gateway --region=$REGION \
  --member=serviceAccount:$SA --role=roles/run.invoker --format='value(etag)'
gcloud run services add-iam-policy-binding railway-gateway --region=$REGION \
  --member=serviceAccount:$LIVE --role=roles/run.developer --format='value(etag)'
gcloud iam service-accounts add-iam-policy-binding $DOOR \
  --member=serviceAccount:$LIVE --role=roles/iam.serviceAccountUser --format='value(etag)'
```

Then send the app's calls through it:

```bash
export GATEWAY=$(gcloud run services describe railway-gateway --region=$REGION --format='value(status.url)')
gcloud run services update railway-staging --region=$REGION --update-env-vars=RAILWAY_GATEWAY_URL=$GATEWAY
```

**What we saw:** eight test questions made 32 calls and cost $0.0063 together. One call from the live app took 0.8 seconds. Its line in the log held the app's name, the tokens and the cost, and no word of the question.

**If `docker push` fails in Cloud Shell** with "connection refused", let [Cloud Build](machine-learning.md#put-the-router-on-cloud-run) make the image instead. We had to.

Ask one question on the page, then look at the day's numbers:

```bash
curl -s -H "Authorization: Bearer $(gcloud auth print-identity-token)" $GATEWAY/health
```

`calls` and `dollars` should have gone up. If the page doesn't answer, go back with `--remove-env-vars=RAILWAY_GATEWAY_URL`.

On GitHub, add `"gateway"` to the variable `GCP_MODELS`, such as `["fare", "router", "gateway"]`, so its changes go live by themselves too.

## Switch the model

```bash
gcloud run services update railway-gateway --region=$REGION \
  --update-env-vars='^@^GATEWAY_SWAP={"gemini-3.5-flash-lite": "gemini-3.6-flash"}'
```

The app still asks for Flash-Lite, and Gemini 3.6 Flash answers. It costs three to five times as much, so watch the budget. Run the 37 questions on a new model before real users get it. A new model must first be on the list with its price, in `services/gateway/app.py`.

## What it doesn't do

- The counts are in memory, so they start again at zero when the service sleeps or gets a new version. The daily limit of 300 questions in the app is kept in Firestore and still holds.
- It answers whole replies only, not word by word.
