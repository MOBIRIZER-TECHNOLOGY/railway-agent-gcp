# Terraform and Kubernetes

Nothing on this page has run on Google Cloud yet. The files pass their offline checks.

## Terraform: the same setup, from files

The setup guide uses `gcloud`, one command for each part. Terraform does the same from the files in `infra/`: you describe what you want, and it makes the difference between that and what exists. It also adds two parts that the guide doesn't make: the link from GitHub to Google with no stored key, and the Cloud Deploy pipeline with its approval.

Some parts exist already. The two import settings below make Terraform take them over instead of making them twice.

1. Make a private bucket. It keeps Terraform's record of what exists:

```bash
gcloud storage buckets create gs://$PROJECT-tfstate --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://$PROJECT-tfstate --versioning
```

2. Find two numbers that the settings ask for:

```bash
gh api repos/MOBIRIZER-TECHNOLOGY/railway-agent-gcp --jq .id
gcloud billing budgets list --billing-account=BILLING_ACCOUNT_ID --format='table(displayName,name)'
```

3. Copy the example settings, then fill them in. Git ignores this file, so your details stay out of the repository:

```bash
cp infra/terraform.tfvars.example infra/terraform.tfvars
```

Set `app_account_exists = true`, and set `existing_budget_id` to the last part of the budget's name.

4. Look at the plan:

```bash
terraform -chdir=infra init -backend-config="bucket=$PROJECT-tfstate"
terraform -chdir=infra plan -out=railway.tfplan
```

5. Read the last line. It should say **2 to import** and **0 to destroy**. Stop if it would destroy or replace anything.
6. Apply it:

```bash
terraform -chdir=infra apply railway.tfplan
```

Terraform leaves some parts alone, because `gcloud` made them: the staging service, the Firestore database, the secrets, the Model Armor template and API Gateway.

**Cost:** the first Cloud Deploy pipeline is free, then $5 a month for each.

## Kubernetes: when would a client choose it?

Cloud Run and Google Kubernetes Engine (GKE) run the same container. Cloud Run needs no servers to look after and drops to zero when nobody uses it. That suits this demo.

| Choose Cloud Run when | Choose GKE when |
| --- | --- |
| Use comes and goes | The app is busy all day |
| A small team runs it | A platform team already runs Kubernetes |
| Each service is a web address | You need many services that talk to each other, or special hardware |
| You want to pay for use only | You want full control of networking and scaling |

**Cost each month:** the cluster fee is $0.10 an hour, about $73. Google gives each billing account $74.40 of credit a month, which covers the fee of one Autopilot cluster. This app's own container would add about $12. So a first cluster costs about $12, and about $85 without the credit. Those are Google's default rates, and Mumbai's may differ.

The files are in `k8s/`. The keys for Google sign-in are not wired up there yet, so the page would open and refuse questions. To try it, and to delete it again:

```bash
gcloud services enable container.googleapis.com
gcloud container clusters create-auto railway --region=$REGION
gcloud container clusters get-credentials railway --region=$REGION
gcloud iam service-accounts add-iam-policy-binding railway-app@$PROJECT.iam.gserviceaccount.com \
  --role=roles/iam.workloadIdentityUser \
  --member="serviceAccount:$PROJECT.svc.id.goog[railway/railway-app]"
sed "s|PROJECT_ID|$PROJECT|" k8s/identity.yaml | kubectl apply -f -
sed "s|PROJECT_ID|$PROJECT|; s|IMAGE|YOUR_IMAGE_ADDRESS|" k8s/app.yaml | kubectl apply -f -
kubectl -n railway rollout status deployment/railway
kubectl -n railway port-forward service/railway 8080:80
gcloud container clusters delete railway --region=$REGION
```

The last line matters, because a cluster costs money until you delete it.

## Microservices, later

Today it is one app in one container, which is the right start. When it grows, split it where the work differs: the page, the agents and the MCP server could each be a Cloud Run service. They would then need a shared store for conversations and tickets, because those live in memory now.

## Sources

- [Cloud Deploy prices](https://cloud.google.com/deploy/pricing)
- [GKE prices](https://cloud.google.com/kubernetes-engine/pricing)
