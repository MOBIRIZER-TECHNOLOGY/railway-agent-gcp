# Railway assistant on Google Cloud: plan

December 24, 2026

Every Microsoft part of the railway assistant has a Google match, and a small demo should cost about $2 a month. Code and checks stay on GitHub. The assistant runs on Google Cloud, and nobody stores a Google key in GitHub.

This demo copies the method of an earlier version that ran on Microsoft's services. All data is made up.

## What replaces what

Google renamed Vertex AI this year. Its documentation now says Gemini platform, and older pages still say Vertex AI or Gemini Enterprise Agent Platform.

| Part | On Microsoft | On Google Cloud | Worth knowing |
| --- | --- | --- | --- |
| Agents | Foundry prompt agents, LangGraph | Agent Development Kit (ADK) | Open source. LangGraph also runs on Google if you prefer it. |
| Model | GPT-4.1 mini | Gemini 3.5 Flash-Lite | Generally available, and not retired before July 21, 2027. |
| Tools | Python functions, one MCP tool | One MCP server with 16 tools | Cloud Run hosts MCP over HTTP, not over stdio. |
| Tracing | Application Insights | Cloud Trace and Cloud Logging | Saving the text of chats is a separate switch. Keep it off for real passengers. |
| Evaluation | Own 35-question check | The same style of check, plus Gen AI evaluation | Google’s service scores answer quality, tool use and made-up facts. |
| Safety | Foundry guardrails, own rules | Own rules, plus Model Armor | Model Armor screens Gemini text requests that are not streamed. |
| Secrets | None stored in GitHub | Secret Manager | Gemini needs no key, because Cloud Run signs in with its own identity. Google sign-in and Langfuse need four secrets. |
| Identity | Microsoft Entra | IAM service accounts, one per job |  |
| Sign-in of people | None | Google sign-in, with two roles | Anyone may open the page. Questions need a sign-in. |
| Hosting | Azure App Service | Cloud Run | It drops to zero when idle. Agent runtime is the managed alternative. |
| Release approval | Azure DevOps | Cloud Deploy | It has a required approval and a separate approver role. |
| Setup files | Terraform on Azure | Terraform on Google Cloud | State moves to a Cloud Storage bucket. |
| Budget alert | Azure budget | Cloud Billing budget | Alerts do not stop spending. A separate spend cap can pause Gemini and Cloud Run. |

## Build order

1. **Agents and tools:** the supervisor and four specialists in ADK. Done when all 16 tools answer on a laptop.
2. **Checks:** tests, evaluation limits and a deliberate failure. Done when a broken agent blocks the build.
3. **Container and setup files:** one container, Terraform and GitHub workflows. Done when all of them pass validation offline.
4. **Google project:** billing, budget alert and the setup files applied. Done when the plan shows only the expected items.
5. **Real model:** the same evaluation on Gemini. Done when it passes the same limits.
6. **Staging and release:** Cloud Deploy puts it in staging, then waits for approval. Done when a rejected release stays out and an approved one goes live.
7. **Before real users:** saved chat history, load tests and a privacy review.

Steps 1 to 4 are done with `gcloud`, and the Terraform files wait for their first run. Step 5 ran once and hasn't passed yet. [The result is here](how-it-works.md#the-test-on-real-gemini-as-it-stands).

## How GitHub connects without a stored key

Google calls this Workload Identity Federation.

1. GitHub gives each workflow run a short-lived signed token.
2. Google checks that token against one rule: this repository’s ID number, on the main branch.
3. If the token passes, the run borrows a service account that can only upload the container and create a release.
4. That account cannot approve a release. The project's owner holds the approver role.

The rule uses the repository’s ID number because a deleted repository name can be claimed by someone else.

## Running cost

About $2 a month at 1,000 questions, in US dollars before tax. This assumes 2,500 input and 250 output tokens for each question. The page shows the real count for each question.

| Item | Google’s price | Demo, per month |
| --- | --- | --- |
| Gemini 3.5 Flash-Lite | $0.30 per million tokens in, $2.50 out | About $1.40 |
| Cloud Run | First 180,000 CPU-seconds and 2 million requests free | $0 |
| Cloud Deploy | First active pipeline free, then $5 each | $0 |
| Container storage | First 0.5 GB free, then about $0.10 per GB | Under $0.50 |
| Logs and traces | First 50 GiB of logs and 2.5 million trace spans free | $0 |
| Model Armor | First 2 million tokens free, then $0.10 per million | About $0.10 |

[Go live](go-live.md#what-it-costs-and-what-the-limits-do) has the most that a public page can cost.

Keeping one copy always warm would add about $13 a month. Container scanning, if switched on, costs $0.26 for each new image.

Don’t count on Google’s $300 free credit for this demo. It is one per customer, only for people who have never paid for Google Cloud, and it doesn’t pay for the Gemini platform on sign-ups from November 16, 2026.

## Choices, and why

1. **Agent framework:** ADK, not LangGraph, because it is Google’s own and its tracing and evaluation connect directly.
2. **Hosting:** Cloud Run, not Agent runtime, because the same container runs on a laptop and Cloud Deploy can release it.
3. **Where the model runs:** Pay-as-you-go Flash-Lite is offered on global, US and EU endpoints. In Mumbai it needs reserved capacity, which costs more. The demo uses the global one for made-up data. Decide this again before you use real data.
4. **Release approval:** Cloud Deploy, because GitHub allows required reviewers on private repositories only on some plans.
5. **Access:** anyone may open the page. Google sign-in and daily limits keep the model bill small.

## Ask this before you build one for a client

- What will the assistant do, and who will use it? The railway example only shows the method.
- Does the data have to stay in India?
- Is there already a Google Cloud organization with its own rules?
- Which systems should the tools connect to in place of the made-up ones?

## Sources

The prices were read on December 24, 2026. Some documentation pages came as copies from the past few days.

- Prices: [Gemini models](https://cloud.google.com/model-garden/pricing), [Cloud Run](https://cloud.google.com/run/pricing), [Cloud Deploy](https://cloud.google.com/deploy/pricing), [Artifact Registry](https://cloud.google.com/artifact-registry/pricing), [logs and traces](https://cloud.google.com/products/observability/pricing), [Model Armor](https://cloud.google.com/security-command-center/pricing), [container scanning](https://cloud.google.com/artifact-analysis/pricing) (copy from October)
- Names and models: [name changes](https://docs.cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes), [Gemini 3.5 Flash-Lite](https://docs.cloud.google.com/gemini/platform/models/gemini/3-5-flash-lite)
- Agents: [Agent runtime](https://docs.cloud.google.com/gemini-enterprise-agent-platform/build/runtime), [agents on Cloud Run](https://docs.cloud.google.com/run/docs/ai-agents), [MCP on Cloud Run](https://docs.cloud.google.com/run/docs/host-mcp-servers), [evaluation](https://docs.cloud.google.com/gemini/platform/models/evaluation/agents-client), [tracing](https://docs.cloud.google.com/stackdriver/docs/instrumentation/ai-agent-adk), [Model Armor](https://docs.cloud.google.com/model-armor/integrations)
- Release and identity: [approvals](https://docs.cloud.google.com/deploy/docs/promote-release), [GitHub without keys](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines), [secrets](https://docs.cloud.google.com/run/docs/configuring/services/secrets), [Terraform state](https://docs.cloud.google.com/docs/terraform/resource-management/store-state), [GitHub reviewers](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
- Billing: [budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets), [spend caps](https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps)
- Free credit: [free cloud features](https://docs.cloud.google.com/free/docs/free-cloud-features)
