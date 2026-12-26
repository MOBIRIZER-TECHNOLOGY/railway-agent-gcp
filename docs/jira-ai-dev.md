# From a Jira story to a pull request

Someone puts the label `ai-dev` on a Jira story in **To Do**, or writes a comment that begins with `@ai-dev`. Minutes later the story has a link to a reviewed pull request. A person reads it and merges it.

```mermaid
flowchart TD
    A[Story in To Do gets the label ai-dev] --> B[Jira Automation sends the ticket's key to GitHub]
    A2["A comment begins with @ai-dev"] --> B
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

## Start it with a comment

```text
@ai-dev please also keep a delay of exactly 60 minutes as 1 h 0 min
```

- **What it does:** it starts the same flow without the label, on any ticket that isn't done. The words after `@ai-dev` go to the agent with the ticket, and count more than the older description.
- **The readiness check stays.** The comment may bring what the ticket lacks, such as acceptance criteria.
- **Who may start it:** only the people on the list `JIRA_STARTERS`. With an empty list nobody can, because more people can comment on a ticket than should start an agent.
- **It can't start itself.** A comment must begin with the tag, and the flow breaks every @ in its own comments. This holds even when it writes with your own account.
- **The words stay private.** Jira sends only the comment's number. The workflow reads the words from Jira and prints neither them nor the author's name.
- **One pull request for each ticket.** If there is a branch already, the flow answers so on the ticket and starts nothing.

**Why a word and not a Jira user?** It works at once, and it needs no extra account. If you add a Jira user called ai-dev later, a real mention of that user passes the workflow's check too. The rule then needs that user's mention in its condition.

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

For starting with a comment, add a fifth secret, `JIRA_STARTERS`: the Atlassian account IDs of the people who may do it, with commas between them. Your own ID is the last part of the address when you open your Jira profile.

Two variables are there if you need them: `JIRA_TYPES` (such as `Story,Task`) for other ticket types, and `AI_DEV_MODEL` (such as `sonnet`) to choose the model.

### 2. A token that lets Jira start the workflow

GitHub > **Settings > Developer settings > Fine-grained tokens**. Choose only this repository, and one permission: **Actions: Read and write**. It can start workflows, but it can't change code.

### 3. The rules in Jira

**Project settings > Automation > Create rule.** The names on the screen may differ a little.

#### The label rule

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

#### The comment rule

1. **When: Work item commented**
   - Comment type: **Comment is the main action**
2. **If: Smart values condition**
   - First value: `{{comment.body}}`
   - Condition: **Starts with**
   - Second value: `@ai-dev`
3. **Then: Send web request**, with the same URL, method and headers as above, and this body:

   ```json
   {"ref": "main", "inputs": {"key": "{{issue.key}}", "comment": "{{comment.id}}"}}
   ```

Jira sends only the key, and for a comment its number. The workflow reads the description itself, so it always has the latest words, and the words stay out of the public log.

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

- **To try a ticket again** before it has a branch, change its description, tag the agent in a new comment, or use **Actions > AI developer > Run workflow** with its key.
- **To start over** after a pull request, close it and delete its branch first.
- **On the pull request**, press **Approve workflows to run**. GitHub holds back the full checks on a robot's pull request until a person does this.
