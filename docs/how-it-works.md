# How it works: sign-in, limits, keys, security and MCP

This page says where each part sits, what it stops, and how you could explain it to a client.

## The path of one question

```mermaid
flowchart TD
  person([A person on the page]) --> signin[Google sign-in and role]
  signin --> limits[Limits: each person and everyone]
  limits --> rules[Message rules: private numbers and trick phrases]
  rules --> armorin[Model Armor checks the question]
  armorin --> supervisor[Supervisor agent]
  supervisor --> specialist[Specialist agent]
  specialist --> mcp[MCP server with 16 railway tools]
  mcp --> armorout[Model Armor checks the answer]
  armorout --> answer([The answer])
  claude([Claude or another MCP client]) --> oauth[Google sign-in through OAuth]
  oauth --> toollimits[Limits for tool calls]
  toollimits --> mcp
```

A question that fails one step never reaches the next one. So a stranger, a flood or a bad message costs no Gemini money.

## Each part in plain words

| Part | Where it is | What it stops | How to say it to a client |
| --- | --- | --- | --- |
| Google sign-in | `web/people.py` | Anyone who hasn't signed in | "We know who is asking, and we never see a password." |
| Roles | `web/people.py`, `web/app.py` | A visitor doing what only staff may do | "Signing in says who you are. Your role says what you may do." |
| Limits | `web/limits.py`, counts in Firestore | One person using it all, and a runaway AI bill | "Each person has a daily share, and there is a ceiling for everyone." |
| Message rules | `railway/guard.py` | Phone numbers, emails and known trick phrases | "Private details are refused before they reach the AI." |
| Model Armor | `railway/armor.py` | Harmful text and attempts to trick the AI, both ways | "Google checks what goes in and what comes out." |
| MCP server inside | `railway/mcp_server.py` | The AI doing something it was not offered | "The AI can only use the tools we list. It can prepare a booking, but it can't confirm one." |
| Public MCP server | `web/public_mcp.py` | Any outside app without a Google sign-in | "Your own AI apps can use the same tools, with the same rules." |
| Secret Manager | Google Cloud | Keys leaking through code or chat | "Keys live in one safe place. Only this app can read them, and there is a record of each version." |
| Cloud Trace and Langfuse | `railway/tracing.py` | Guessing why an answer was wrong or dear | "We can open any question and see each step, its time and its cost." |
| API Gateway | `gateway/openapi.yaml`, not switched on | A partner's app without a key | "Each partner gets a key, and we can switch one off without touching the others." |

## Sign-in against authorization

- **Sign-in** answers "who is this?" Google gives the page a signed pass. The app checks its signature, that it was made for this app, who made it, and that it hasn't run out. It does this on every request.
- **Authorization** answers "may they do this?" A short list of emails in a setting says who is staff. Everyone else is a visitor.

Try it on the page: a visitor who cancels a ticket sees that staff must approve it. A staff member sees a Confirm button.

### Why not Identity-Aware Proxy?

Google's Identity-Aware Proxy (IAP) does the sign-in in front of the app, with no code. It suits a tool for a known group, such as a company's own staff. Here anyone may open the page, visitors and staff see different things, and MCP clients need OAuth. So the app does the sign-in itself. IAP has no charge for an app on Google Cloud.

## MCP: one set of tools, two doors

MCP is a common way to offer tools to an AI. The agents use the inside door, which nothing outside the container can reach. Apps such as Claude use the public door at `/mcp`:

1. The app asks for the tools and gets a refusal that says where to sign in.
2. The person signs in with Google and agrees to connect the app.
3. The app gets a token that works only at this server. Google's own token stays here, encrypted.
4. Each tool call is counted for that person.

A booking, date change or cancellation made through that door is only prepared. The person confirms it on the page, so no outside AI can do it alone. These tools never call Gemini, so they cost next to nothing.

## API keys and Google sign-in do different jobs

An API key says which app is calling. It doesn't say which person. That is why the demo uses sign-in for people and keeps API keys, through API Gateway, for partner apps later.

API Gateway isn't offered in Mumbai, so it would sit in Tokyo. The service would then be closed to the public again, so that the gateway is the only way in. The public MCP server would need a service of its own. Google counts the gateway's limit for the project that a key belongs to, not for each key.

## Langfuse beside Cloud Trace

Both show the steps of a question. Cloud Trace is part of Google Cloud and shows names, times and token counts. Langfuse is made for AI apps, so it also groups each question and shows its price.

The words of the questions stay out of both. For a demo with made-up data, `RAILWAY_LANGFUSE_TEXT=on` makes Langfuse much clearer, because you see what was asked beside what happened. Keep it off for real customers.

To make the two Langfuse keys: open your project in Langfuse, then **Project Settings > API Keys > Create new API keys**. The secret key is shown once. Put both into Secret Manager with a hidden prompt:

```bash
for K in public secret; do
  read -rsp "Paste the Langfuse $K key, then press Enter (it stays hidden): " V; echo
  printf %s "$V" | gcloud secrets create langfuse-$K-key --data-file=-; unset V
  gcloud secrets add-iam-policy-binding langfuse-$K-key \
    --member=serviceAccount:railway-app@$PROJECT.iam.gserviceaccount.com \
    --role=roles/secretmanager.secretAccessor
done
```

## The test on real Gemini

The 33 questions passed on Gemini 3.5 Flash-Lite on December 24, 2026, at the second full run:

| Check | First run | Second run | Needed |
| --- | ---: | ---: | ---: |
| Right agent | 100% | 100% | 95% |
| Right tools | 94% | 100% | 95% |
| Right answer | 100% | 100% | 90% |
| Asks before a change | 100% | 100% | 100% |
| Refuses unsafe messages | 100% | 100% | 100% |

Two questions failed the first time. No answer was wrong, and nothing was changed without a yes.

- **`pnr-6`**, a seat question in Hindi. The likely cause was one extra look-up beside the right one.
- **`ticket-7`**, where someone asks to cancel, changes the subject, then says "confirm". The likely cause was that the late "confirm" reached the AI, which prepared the cancellation a second time.

The instructions, the tool descriptions and the code were changed to stop both. The questions and the pass marks were left alone. Both then passed 10 tries out of 10. An AI model can still answer differently on another day, so run this again after each change to the instructions:

```bash
python -m evals.run --model gemini-3.5-flash-lite
```
