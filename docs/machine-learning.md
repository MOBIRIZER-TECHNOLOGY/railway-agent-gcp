# Our own models: training, MLflow, the registry and going live

Not every job needs a large AI model. A fare is a number, so a small model of our own estimates it. It is faster, costs almost nothing, and its error can be measured.

| Model | Its job | Where it stands |
| --- | --- | --- |
| Fare model, a linear regression | Estimates a fare from the distance, the class and the days before the trip | Live since December 24, 2026, as a private service |
| BERT router, a small language model | Reads a question and picks the right agent, in place of Gemini | Trained on Google and registered as v1. 86% right on new questions, against 100% for Gemini. Not connected to the page yet |

## The path of a model, from data to users

1. **Data:** 600 made-up fares from the [railway database](railway-data.md). 480 train the model. The other 120 are kept aside for the test, and the model never sees them in training.
2. **Train:** `python -m training.fare` fits the regression on your own PC. It takes about a second.
3. **Track:** MLflow saves the run: the settings, the scores and the model file.
4. **Register:** MLflow gives the model the next version number, under the name `railway-fare`.
5. **Compare:** the new version is tested against the one in use. Only a better score gets the name tag `champion`.
6. **Promote:** the champion is written to `services/fare/model.json`. You commit that file, like any other change.
7. **Check:** the pipeline measures the error again. If the file claims a better error than the real one, the pipeline stops.
8. **Serve:** the pipeline builds a small container with exactly that file, scans it and puts it on Cloud Run.

## How good is the fare model?

On the 120 fares that it had never seen:

| | Average error |
| --- | --- |
| Fare model | ₹79, or 3.8% |
| Simple guess: the usual fare of that class | ₹639 |

It explains 99% of the difference between fares (R² 0.992). Real fares would be harder. These made-up ones follow a fixed rule with some chance added, so a straight-line model suits them well.

The assistant always says that the fare is an estimate from made-up data. If the AI model forgets that sentence, our code adds it.

## MLflow in plain words

| Word | What it means here |
| --- | --- |
| Experiment | A folder for one model, `railway-fare` |
| Run | One training: its settings, its scores and its files |
| Registered model | A name with numbered versions: v1, v2, v3 |
| Alias | A name tag on one version. `champion` is the one in use |

To see it on your PC:

    python -m venv .venv-train
    .venv-train/bin/pip install -r training/requirements.txt       # Windows: .venv-train\Scripts\pip
    .venv-train/bin/python -m training.fare                         # Windows: .venv-train\Scripts\python
    .venv-train/bin/mlflow ui --backend-store-uri sqlite:///mlflow.db

Then open `http://localhost:5000`. The first run on your PC becomes v1. Run the training twice, and v2 is kept but not promoted, because it is not better. MLflow keeps all of it in one file, `mlflow.db`, on your PC.

## How the running app picks a version

The app never asks the registry. The version is chosen once, at promotion, and its file is packed into the container. The service's `/health` page says which version runs, such as `railway-fare v1`.

- **Good:** no MLflow server has to run day and night. The model can't change without a commit, a check and a deploy.
- **To go back:** undo the commit. The pipeline puts the older file live.
- **The price:** a new version needs a deploy, which takes a few minutes.

## Which registry, and why

| | MLflow on your PC (used here) | Google's Model Registry | Databricks |
| --- | --- | --- | --- |
| Tracks runs | MLflow | Experiments | MLflow, built in |
| Versions and name tags | Yes | Yes | Yes, in Unity Catalog |
| Serving | Our own Cloud Run service | An endpoint, straight from the registry | Model Serving |
| Who can see it | You | Everyone with access to the project | Everyone in the workspace |
| Cost | Free | An endpoint keeps a machine on, from about $56 a month. The records of the runs cost $10 a month for each GB | A Databricks account |

**Why MLflow here:** it is free, it works on a laptop, and the same code writes to Databricks when `MLFLOW_TRACKING_URI` points there.

**What a client on Google Cloud may expect:** Google's own Model Registry and endpoints. Vertex AI is now called Gemini Enterprise Agent Platform, so both names appear in Google's pages. Choose it when several teams share models, or when a model needs a GPU or many copies.

**What an endpoint costs:** Google lists the small machine e2-standard-2 at about $0.077 an hour. Left on all month, that is about $56, even with no questions. The fare service on Cloud Run sleeps when nobody asks, so it should stay inside the free amount.

**How to say it to a client:** "We track every training run, and a new model goes live only if it beats the old one on data it has never seen. The tool for that can be MLflow or Google's own registry. The rule stays the same."

## Put the fare model on Google Cloud, once

**Done on December 24, 2026.** It needs the image store from [automatic deploy](automatic-deploy.md), and costs nothing at demo use. In Cloud Shell, in the `railway-agent-gcp` folder, after `git pull`:

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
export SA=railway-app@$PROJECT.iam.gserviceaccount.com
export LIVE=railway-live-deploy@$PROJECT.iam.gserviceaccount.com
export MODELS=railway-models@$PROJECT.iam.gserviceaccount.com
export IMAGE=$REGION-docker.pkg.dev/$PROJECT/railway-live/fare:first
gcloud config set project $PROJECT
```

An account with no rights at all, because the model needs none. Then the first version, private and with one copy at most:

```bash
gcloud iam service-accounts create railway-models
gcloud auth configure-docker $REGION-docker.pkg.dev --quiet
docker build -t $IMAGE -f services/fare/Dockerfile . && docker push $IMAGE
gcloud run deploy railway-fare --image $IMAGE --region $REGION --no-allow-unauthenticated \
  --service-account $MODELS --max-instances 1 --memory 512Mi --timeout 30 --quiet
```

Only the app may call it. The pipeline may update it:

```bash
gcloud run services add-iam-policy-binding railway-fare --region=$REGION \
  --member=serviceAccount:$SA --role=roles/run.invoker --format='value(etag)'
gcloud run services add-iam-policy-binding railway-fare --region=$REGION \
  --member=serviceAccount:$LIVE --role=roles/run.developer --format='value(etag)'
gcloud iam service-accounts add-iam-policy-binding $MODELS \
  --member=serviceAccount:$LIVE --role=roles/iam.serviceAccountUser --format='value(etag)'
```

Check that it is private, and that it answers its owner:

```bash
export FARE=$(gcloud run services describe railway-fare --region=$REGION --format='value(status.url)')
curl -s -o /dev/null -w "%{http_code}, want 403\n" $FARE/health
curl -s -H "Authorization: Bearer $(gcloud auth print-identity-token)" $FARE/health
```

Test the new fare agent on Gemini before anyone uses it. This costs a few cents:

```bash
source .venv/bin/activate
export GOOGLE_GENAI_USE_ENTERPRISE=TRUE GOOGLE_CLOUD_PROJECT=$PROJECT GOOGLE_CLOUD_LOCATION=global
python -m evals.run --model gemini-3.5-flash-lite
```

**What we saw:** PASS. The 37 questions scored 100% on every check.

After a PASS, switch the fare agent on. Until this line runs, the app has no fare agent:

```bash
gcloud run services update railway-staging --region=$REGION --update-env-vars=RAILWAY_FARE_URL=$FARE
```

On GitHub, add the variable `GCP_MODELS` with the value `["fare"]`. From then on, each promoted model goes live by itself.

## The BERT router

Gemini normally does two small jobs around each question: it picks the agent, and at the end it words the answer. For a simple question, a small model of our own can pick the agent. The chosen agent then answers the person directly. That saves two of the four Gemini calls.

**When Gemini still decides:** BERT is less than 80% sure, the message holds two requests, it is a greeting, or the router doesn't answer. So the router can make a question cheaper, but it can't block one.

**The switch:** the page has a choice, **Who picks the agent?** It shows only when the router is connected. Each answer then says who picked, how sure it was and how long it took. Gemini is the first choice until `RAILWAY_ROUTER=bert` is set.

### Is it better than Gemini?

No, not yet. Both got the same 72 questions, which BERT had never seen:

| | Gemini 3.5 Flash-Lite | Our BERT, v1 |
| --- | ---: | ---: |
| Right agent | 100% | 86% |
| Time for each question | 760 ms | 10 ms |
| Cost of 1,000 picks | $0.16 | Nothing for each. Its service sleeps when nobody asks |

BERT is sure enough to decide in 78% of the questions, and is right in 91% of those. So about 7 of 100 questions would go to the wrong agent. **Gemini therefore stays the first choice**, and BERT is there to show and compare.

**What would make it better:** more training questions. It learned from 192, and a real service would have thousands from its own log.

**How to say it to a client:** "A small model of your own is much faster and costs almost nothing, but only good data makes it as accurate. We measure both on the same questions, and switch only when the numbers say so."

### How it is trained

- **The start:** DistilBERT multilingual, a free model from Hugging Face that has read Wikipedia in 104 languages. We only teach it our six answers: five agents, and "leave it to Gemini".
- **The questions:** 192 written by hand in English, Hindi and Hinglish. Each is used four times with other made-up numbers and cities, which gives 768.
- **The test:** 72 other questions with other wordings. A test in the pipeline makes sure that none of them, and none of the evaluation questions, is in the training set.
- **The rule:** a version needs at least 85% on the test, and must beat the champion.
- **The file:** the finished model is made smaller and runs without PyTorch, on a normal processor.

The model file is too big for Git, so it goes into a private bucket. Git keeps `services/router/champion.json`, with the version, its scores and the file's fingerprint. The service checks the fingerprint when it starts. If the file is missing or changed, the start fails, and Cloud Run keeps the version before it.

### Train it on a PC

    .venv-train/bin/pip install -r training/requirements.txt       # Windows: .venv-train\Scripts\pip
    .venv-train/bin/python -m training.router                       # Windows: .venv-train\Scripts\python

It needs no graphics card. `--tiny` tries the same steps with a toy model, which is never promoted.

### Train it once on Google

**Done on December 24, 2026. It took 12 minutes.** This is what a team would use when a PC is too small, or when training must run on a schedule. The job rents one computer, trains, writes the files to the bucket and gives the computer back.

**What it costs:** Google lists the machine at about $0.15 an hour. The job is stopped after 40 minutes at the latest, so expect about 10 cents, with a little more for its disk.

```bash
export PROJECT=railway-agent-demo REGION=asia-south1
export BUCKET=$PROJECT-models TRAIN=railway-training@$PROJECT.iam.gserviceaccount.com
gcloud config set project $PROJECT
gcloud storage buckets create gs://$BUCKET --location=$REGION --uniform-bucket-level-access --public-access-prevention
gcloud iam service-accounts create railway-training
gcloud storage buckets add-iam-policy-binding gs://$BUCKET \
  --member=serviceAccount:$TRAIN --role=roles/storage.objectUser --format='value(etag)'
```

The job starts from the same Python image as the app, kept in our own store:

```bash
export PYTHON=$(grep -o 'python:3.12-slim@sha256:[0-9a-f]*' Dockerfile)
export COPY=$REGION-docker.pkg.dev/$PROJECT/railway-live/python:3.12
gcloud auth configure-docker $REGION-docker.pkg.dev --quiet
docker pull $PYTHON && docker tag $PYTHON $COPY && docker push $COPY
```

Start it, then follow its log:

```bash
export RUN=first COMMIT=$(git rev-parse HEAD)
sed "s/PROJECT/$PROJECT/g; s/REGION/$REGION/g; s/COMMIT/$COMMIT/g; s/RUN/$RUN/g" training/google-job.yaml > /tmp/job.yaml
gcloud ai custom-jobs create --region=$REGION --display-name=railway-router-$RUN \
  --config=/tmp/job.yaml --service-account=$TRAIN
gcloud ai custom-jobs list --region=$REGION --limit=1 --format='value(name,state)'
```

`gcloud ai custom-jobs stream-logs NAME` shows the log. The scores are its last lines.

### Compare, register and promote

This tests the finished file once more, keeps it in MLflow, and promotes it if it is good enough:

```bash
python3 -m venv .venv-train && .venv-train/bin/pip install -q mlflow onnxruntime 'tokenizers<0.24'
gcloud storage cp -r gs://$BUCKET/router/runs/$RUN /tmp/router
.venv-train/bin/python -m training.router --register /tmp/router
```

If it is promoted as v1, put the files where the service looks, and commit `services/router/champion.json`:

```bash
gcloud storage cp models/router/v1/* gs://$BUCKET/router/v1/
```

Then ask Gemini the same 72 questions, which costs a cent or two. It prints both models side by side:

```bash
source .venv/bin/activate
export GOOGLE_GENAI_USE_ENTERPRISE=TRUE GOOGLE_CLOUD_PROJECT=$PROJECT GOOGLE_CLOUD_LOCATION=global
python -m evals.router
```

To show it in Google's own Model Registry too, list it there. That starts no machine:

```bash
gcloud ai models upload --region=$REGION --display-name=railway-router --version-aliases=champion \
  --artifact-uri=gs://$BUCKET/router/v1 --container-image-uri=$REGION-docker.pkg.dev/$PROJECT/railway-live/router:first \
  --container-predict-route=/route --container-health-route=/health --container-ports=8080
```

### Put the router on Cloud Run

After `champion.json` is on `main`. The service reads the bucket and can't change it. Cloud Build makes the image, because `docker push` from Cloud Shell kept failing for us:

```bash
export ROUTER_SA=railway-router@$PROJECT.iam.gserviceaccount.com IMAGE=$REGION-docker.pkg.dev/$PROJECT/railway-live/router:first
export SA=railway-app@$PROJECT.iam.gserviceaccount.com LIVE=railway-live-deploy@$PROJECT.iam.gserviceaccount.com
gcloud iam service-accounts create railway-router
gcloud storage buckets add-iam-policy-binding gs://$BUCKET \
  --member=serviceAccount:$ROUTER_SA --role=roles/storage.objectViewer --format='value(etag)'
cat > /tmp/build.yaml <<END
steps: [{name: gcr.io/cloud-builders/docker, args: [build, -t, $IMAGE, -f, services/router/Dockerfile, .]}]
images: [$IMAGE]
END
gcloud builds submit . --config=/tmp/build.yaml --quiet
gcloud run deploy railway-router --image $IMAGE --region $REGION --no-allow-unauthenticated \
  --service-account $ROUTER_SA --max-instances 1 --memory 1Gi --timeout 30 \
  --add-volume=name=models,type=cloud-storage,bucket=$BUCKET,readonly=true \
  --add-volume-mount=volume=models,mount-path=/models --set-env-vars=MODEL_FOLDER=/models/router --quiet
gcloud run services add-iam-policy-binding railway-router --region=$REGION \
  --member=serviceAccount:$SA --role=roles/run.invoker --format='value(etag)'
gcloud run services add-iam-policy-binding railway-router --region=$REGION \
  --member=serviceAccount:$LIVE --role=roles/run.developer --format='value(etag)'
gcloud iam service-accounts add-iam-policy-binding $ROUTER_SA \
  --member=serviceAccount:$LIVE --role=roles/iam.serviceAccountUser --format='value(etag)'
gcloud run services update railway-staging --region=$REGION \
  --update-env-vars=RAILWAY_ROUTER_URL=$(gcloud run services describe railway-router --region=$REGION --format='value(status.url)')
```

On GitHub, set the variable `GCP_MODELS` to `["fare", "gateway", "router"]`.

**What it costs:** the service sleeps when nobody asks, so it should stay in Cloud Run's free amount. The model file is a fraction of a gigabyte, which is under a cent a month to store. After a sleep, the first question waits some seconds.

## Sources

- [Google: Model Registry](https://docs.cloud.google.com/gemini-enterprise-agent-platform/machine-learning/model-registry/introduction)
- [Google: model versions](https://docs.cloud.google.com/vertex-ai/docs/model-registry/versioning)
- [Google: Experiments](https://docs.cloud.google.com/vertex-ai/docs/experiments/intro-vertex-ai-experiments)
- [Hugging Face: DistilBERT multilingual](https://huggingface.co/distilbert/distilbert-base-multilingual-cased)
- [Google: prices for training and endpoints](https://cloud.google.com/vertex-ai/pricing)
