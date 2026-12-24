# Go live: Google sign-in, daily limits and the public MCP server

These commands put the new version on Cloud Run and open it to anyone. They were first run on December 24, 2026, and the app has been live since then. Run them in Cloud Shell, in the `railway-agent-gcp` folder, after `git pull`. After this first time, [each change goes live by itself](automatic-deploy.md).

## Before you start

The project owner makes the Google sign-in once, in the console, because it means accepting Google's policy:

1. Open **Google Auth platform** and click **Get started**. Choose **External** users.
2. Open **Clients**, click **Create client** and pick **Web application**.
3. Add these JavaScript origins: the app's address, `http://localhost:8080` and `http://localhost`.
4. Add these redirect addresses: the app's address followed by `/auth/callback`, and `http://localhost:8080/auth/callback`.
5. Open **Branding** and fill in the app's address as the home page, and the same address followed by `/privacy` as the privacy policy. The Publish button stays grey without them.
6. Open **Audience** and click **Publish app**, so that any Google account can sign in.

One client covers the page and the MCP server. Google shows its secret once, so keep the window open until step 2 below.

## 1. Names

`URL` must be the same address as in the Google client, letter for letter.

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
export SA=railway-app@$PROJECT.iam.gserviceaccount.com
export URL=https://railway-staging-40546043912.asia-south1.run.app
read -rp "Google client ID: " CLIENT_ID
read -rp "Staff emails, with spaces between them: " STAFF
```

## 2. Keys

The first key is made here and goes straight into Secret Manager, so nobody sees it. The second is the client secret from Google.

```bash
openssl rand -base64 32 | tr -d '\n' | gcloud secrets create railway-signing-key --data-file=-
read -rsp "Paste the Google client secret, then press Enter (it stays hidden): " V; echo
printf %s "$V" | gcloud secrets create google-oauth-client-secret --data-file=-; unset V
for S in railway-signing-key google-oauth-client-secret; do
  gcloud secrets add-iam-policy-binding $S --member=serviceAccount:$SA \
    --role=roles/secretmanager.secretAccessor --format='value(etag)'
done
```

Skip a `create` line if that secret exists already.

## 3. Firestore, for the daily counts and the sign-ins of MCP clients

```bash
gcloud services enable firestore.googleapis.com
gcloud firestore databases create --location=$REGION
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA \
  --role=roles/datastore.user --condition=None --format='value(etag)'
gcloud firestore fields ttls update delete_after --collection-group=daily-counts --enable-ttl --async
```

The last line lets Google delete old counts by itself. If the role line fails with “concurrent policy changes”, run it again. That happened to us once, and the second try worked.

## 4. Model Armor (you can leave it out)

```bash
gcloud services enable modelarmor.googleapis.com
gcloud config set api_endpoint_overrides/modelarmor "https://modelarmor.$REGION.rep.googleapis.com/"
gcloud model-armor templates create railway --location=$REGION \
  --rai-settings-filters='[{"filterType":"HATE_SPEECH","confidenceLevel":"MEDIUM_AND_ABOVE"},{"filterType":"HARASSMENT","confidenceLevel":"MEDIUM_AND_ABOVE"},{"filterType":"SEXUALLY_EXPLICIT","confidenceLevel":"MEDIUM_AND_ABOVE"}]' \
  --basic-config-filter-enforcement=enabled \
  --pi-and-jailbreak-filter-settings-enforcement=enabled \
  --pi-and-jailbreak-filter-settings-confidence-level=medium-and-above
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA \
  --role=roles/modelarmor.user --condition=None --format='value(etag)'
export ARMOR=projects/$PROJECT/locations/$REGION/templates/railway
```

Leave `ARMOR` empty to keep it off.

## 5. Test on the real model

This is a small paid use. It needs Python 3.12.

```bash
python3.12 -m venv .venv && source .venv/bin/activate && pip install -q -r requirements.txt
export GOOGLE_GENAI_USE_ENTERPRISE=TRUE GOOGLE_CLOUD_PROJECT=$PROJECT GOOGLE_CLOUD_LOCATION=global
python -m evals.run --model gemini-3.5-flash-lite --only pnr-6 ticket-7 --repeat 5
python -m evals.run --model gemini-3.5-flash-lite
```

Go on only if the second run says PASS. On December 24, 2026 it did, with 100% on every check. The first run is a close look at the two questions that failed before, and all 10 tries passed.

## 6. Put it on Cloud Run, still private

```bash
gcloud run deploy railway-staging --source . --region $REGION \
  --no-allow-unauthenticated --service-account $SA \
  --max-instances 1 --concurrency 20 --timeout 60 --memory 1Gi \
  --set-env-vars "RAILWAY_MODEL=gemini-3.5-flash-lite,RAILWAY_TRACE=cloud,GOOGLE_GENAI_USE_ENTERPRISE=TRUE,GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=global,RAILWAY_ARMOR=${ARMOR:-},RAILWAY_GOOGLE_CLIENT_ID=$CLIENT_ID,RAILWAY_URL=$URL,RAILWAY_STAFF=$STAFF" \
  --set-secrets "/secrets/railway-signing-key/value=railway-signing-key:latest,/secrets/google-oauth-client-secret/value=google-oauth-client-secret:latest,/secrets/langfuse-public-key/value=langfuse-public-key:latest,/secrets/langfuse-secret-key/value=langfuse-secret-key:latest" \
  --quiet
```

## 7. Open it to everyone, and close it again

Open:

```bash
gcloud run services add-iam-policy-binding railway-staging --region=$REGION \
  --member=allUsers --role=roles/run.invoker
```

Close:

```bash
gcloud run services remove-iam-policy-binding railway-staging --region=$REGION \
  --member=allUsers --role=roles/run.invoker
```

## 8. Check it live

Without signing in:

```bash
c() { curl -s -o /dev/null -w "%{http_code}  $1\n" "${@:2}"; }
c "page, want 200" $URL/
c "privacy page, want 200" $URL/privacy
c "question without sign-in, want 401" -H 'Content-Type: application/json' -d '{"text":"PNR status for 2342"}' $URL/api/ask
c "staff part without sign-in, want 401" $URL/api/parts
c "MCP without sign-in, want 401" -X POST $URL/mcp
curl -si -X POST $URL/mcp | grep -i www-authenticate
curl -s $URL/.well-known/oauth-protected-resource/mcp; echo
curl -s $URL/api/start; echo
```

The `www-authenticate` line must point to the address in the line after it. The last line must show the client ID and the MCP address, and `"stand_in":false`.

With your own Google account, in the browser:

1. Open the page and sign in. It should say that your role is staff.
2. Ask `PNR status for 2342`. The answer should say CONFIRMED, with 19 questions left today.
3. Look at the staff part. Every key should be loaded, and the counts should be in Firestore.
4. Sign in with a second account that isn't on the staff list. The staff part must stay closed.
5. With that account, ask to cancel ticket 12345 and type `confirm`. It must wait for staff.
6. In Claude, open **Customize > Connectors > Add custom connector** and paste the app's address followed by `/mcp`. Sign in, then ask for PNR 2342.
7. Ask Claude to book Patna to Delhi. It must not go through until you press Confirm on the page.

## What it costs, and what the limits do

Prices are Google's, in US dollars, read in December 2026. The demo should stay inside the free amounts, apart from Gemini.

| Part | Free amount | After that |
| --- | --- | --- |
| Gemini | None | About $12 a month if all 300 questions are used every day. This is an estimate, at 2,500 tokens in and 250 out for each question |
| Firestore | 50,000 reads and 20,000 writes a day, 1 GiB | $0.03 for 100,000 reads, $0.09 for 100,000 writes |
| Secret Manager | 6 active versions, 10,000 reads a month | About $0.06 a month for each extra version |
| Model Armor | 2 million tokens a month | $0.10 for a million tokens |
| Google sign-in | Free | Free |
| Langfuse | 50,000 units a month | It stops there on the free plan |
| Cloud Run | 180,000 CPU-seconds and 2 million requests a month | At most about $64 a month, if someone kept the one copy busy day and night |

The daily limit caps the Gemini bill. It doesn't stop someone from flooding the page, which only costs Cloud Run time, and one copy at most ever runs. The budget sends emails and stops nothing. If the page is flooded, close it with the command above.

**Not part of this:** API Gateway needs its own yes. It is free for the first 2 million calls a month, then $3 for a million.
