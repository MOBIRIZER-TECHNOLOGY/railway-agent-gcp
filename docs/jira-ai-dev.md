# From a Jira story to a pull request

Someone puts the label `ai-dev` on a Jira story in **To Do**. Minutes later the story has a link to a reviewed pull request. A person reads it and merges it.

```mermaid
flowchart TD
    A[Story in To Do gets the label ai-dev] --> B[Jira Automation sends the ticket's key to GitHub]
    B --> C{Branch or pull request already there?}
    C -- yes --> X[Stop, nothing to do]
    C -- no --> D[Read the ticket from Jira]
    D --> E{Ready?}
    E -- no --> F[Comment on Jira: what is missing]
    E -- yes --> G[Coding agent changes a copy of the code]
    G --> H[Second agent reviews it, read only]
    G --> I[Tests run, with no secrets]
    H --> J[Branch ai-dev/KAN-12 and pull request]
    I --> J
    J --> K[Comment on Jira: the link]
    K --> L[A person reads and merges]
```

## What each part does

| Part | File | What it holds |
| --- | --- | --- |
| Start, one run for each ticket at a time | `.github/workflows/ai-dev.yml` | nothing |
| Read the ticket, check it, comment | `.github/ai-dev/ticket.py`, `jira.py` | the Jira token |
| Write the change | `.github/ai-dev/agent.py`, `code.md` | the Claude token |
| Review the change | `.github/ai-dev/agent.py`, `review.md` | the Claude token |
| Tests | the job `tests` | no secret, because new code runs here |
| Branch and pull request | `.github/ai-dev/pull_request.py` | the right to write to this repository |

**When is a ticket ready?** It is a story, its title has at least 3 words, its description has at least 12, it has 1 to 8 acceptance criteria, nothing in it says TBD or ???, and no open ticket blocks it. This check is plain code, so it is free, and an unclear ticket never reaches the AI model.

**When is the pull request a draft?** When the review found a problem, or a test failed.

## What keeps it safe

- **Ticket text is only data.** It goes to the agent through its input, never into a command. The agents can't run commands or open web pages.
- **The agent can't reach the pipeline.** A change to `.github`, `scripts`, `infra`, `deploy`, `gateway`, `k8s` or the requirements stops the run, and Jira says that a person has to do it.
- **Rights are split.** The job with the AI can't write to GitHub. The job that can write has no AI.
- **Nothing goes live by itself.** The flow ends at a pull request. Only a merge to `main` starts the [deploy](automatic-deploy.md).
- **This repository is public.** The logs show the ticket's key and never its words. But the code, the title and the agent's summary are public, so keep secrets and customer names out of a ticket with this label.

## Set it up, once

### 1. GitHub

1. **Settings > Actions > General > Workflow permissions**: tick **Allow GitHub Actions to create and approve pull requests**.
2. **Settings > Secrets and variables > Actions > New repository secret**, four times:

| Secret | What it is | Where it comes from |
| --- | --- | --- |
| `CLAUDE_CODE_OAUTH_TOKEN` | lets the agent use your Claude plan | run `claude setup-token` in a terminal. It lasts a year |
| `JIRA_URL` | `https://api.atlassian.com/ex/jira/` and your site's cloud ID | the ID is in `https://YOUR-SITE.atlassian.net/_edge/tenant_info` |
| `JIRA_EMAIL` | the account that owns the Jira token | your Atlassian profile |
| `JIRA_TOKEN` | an API token **with scopes**: `read:jira-work` and `write:jira-work` | [Atlassian API tokens](https://id.atlassian.com/manage-profile/security/api-tokens) |

Two variables are there if you need them: `JIRA_TYPES` (such as `Story,Task`) for other ticket types, and `AI_DEV_MODEL` (such as `sonnet`) to choose the model.

### 2. A token that lets Jira start the workflow

GitHub > **Settings > Developer settings > Fine-grained tokens**. Choose only this repository, and one permission: **Actions: Read and write**. It can start workflows, but it can't change code.

### 3. The rule in Jira

**Project settings > Automation > Create rule.** The names on the screen may differ a little.

1. **When: Field value changed**
   - Fields: **Labels**, **Assignee**, **Status** and **Description**
   - Change type: **Any changes to the field value**
2. **If: JQL condition**

   ```text
   labels = "ai-dev" AND status = "To Do" AND type = Story
   ```

   If you also have a Jira user called ai-dev, begin with `(labels = "ai-dev" OR assignee = "ai-dev")`.
3. **Then: Send web request**
   - URL: `https://api.github.com/repos/MOBIRIZER-TECHNOLOGY/railway-agent-gcp/actions/workflows/ai-dev.yml/dispatches`
   - Method: **POST**
   - Headers: `Accept` is `application/vnd.github+json`. `Authorization` is `Bearer` and the token of step 2, with **Hidden** ticked
   - Body: **Custom data**

   ```json
   {"ref": "main", "inputs": {"key": "{{issue.key}}"}}
   ```

Jira sends only the key. The workflow reads the description itself, so it always has the latest words, and the words stay out of the public log.

## Try it

Without any account, on Linux: `python tests/ai_dev_rehearsal.py` plays the whole workflow with stand-ins for Jira, GitHub and the AI model.

With the real ones: make a story like this and add the label.

```text
Say a long delay in hours and minutes

As a traveller I want to read a long delay as hours and minutes. Now the app says "95 minutes late".

Acceptance criteria
- 95 minutes reads as 1 h 35 min
- 25 minutes stays 25 min
- Each of these has a test
```

- **To try a ticket again** before it has a branch, change its description, or use **Actions > AI developer > Run workflow** with its key.
- **To start over** after a pull request, close it and delete its branch first.
- **On the pull request**, press **Approve workflows to run**. GitHub holds back the full checks on a robot's pull request until a person does this.
