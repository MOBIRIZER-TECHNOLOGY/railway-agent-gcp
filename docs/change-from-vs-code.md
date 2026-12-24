# Change this project later from VS Code

This is the whole way of a change: from your Windows PC, through the checks, to the released app.

## Get ready, once

1. Install [Git](https://git-scm.com/downloads) and [VS Code](https://code.visualstudio.com/).
2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). It brings Python 3.12 with it.
3. In VS Code, press `Ctrl+Shift+P`, type `Git: Clone` and press Enter.
4. Paste `https://github.com/MOBIRIZER-TECHNOLOGY/railway-agent-gcp`.
5. Pick a folder, then click **Open**.
6. Open a terminal with **Terminal > New Terminal**.
7. Make the Python environment and install the packages:

```powershell
uv venv --python 3.12
uv pip install -r requirements-dev.txt
```

If Windows Smart App Control blocks the new Python the first time, run the command again. On our PC the second try worked.

## Run it on your PC

```powershell
.venv\Scripts\python -m uvicorn web.app:app --port 8080
```

1. Open <http://localhost:8080>.
2. Choose **Continue as visitor (stand-in)**.
3. Ask `PNR status for 2342`.
4. Press `Ctrl+C` in the terminal to stop it.

This copy is free. Simple rules take the place of Gemini, and a stand-in takes the place of Google sign-in.

## A small change, from start to finish

We add one more example question to the page.

1. Click the branch name at the bottom left of VS Code.
2. Choose **Create new branch** and call it `add-arrival-example`.
3. Open `web/index.html`.
4. Find the line that starts with `for (const idea of [`.
5. Add `'When does train 12301 reach New Delhi?', ` just after the `[`.
6. Save the file.
7. Run the app as above, and press your new button. The answer should say 10:30.
8. Stop the app, then run the tests and the 33 questions:

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m evals.run
```

9. Go on only if the tests pass and the second one says PASS.
10. Open **Source Control** on the left.
11. Type a message, such as `Add an arrival example`, and click **Commit**.
12. Click **Publish Branch**.
13. On GitHub, click **Compare & pull request**, then **Create pull request**.
14. Wait for the three checks on that page: the tests, the container and the setup files.
15. If one is red, open it, fix the cause on your PC, and commit again. The checks start again by themselves.
16. When all three are green, click **Merge pull request**.

## Put the change live

There are two ways. Today only the first one works.

**Now, from Cloud Shell:** run `git pull` in the project folder, then steps 1 and 6 of [go live](go-live.md). Step 6 closes the page, so open it again with step 7.

**Later, through the pipeline**, once Terraform has made the GitHub link and Cloud Deploy:

1. On GitHub, open **Actions > Release to Google Cloud**.
2. Click **Run workflow** and leave the branch at `main`.
3. The run repeats the checks and asks Gemini all 33 questions. It stops if the score is too low.
4. It then puts the new version in staging.
5. Open staging and try your change.
6. In Google Cloud, open **Cloud Deploy > railway**, and promote the release to production.
7. Click **Review**, then **Approve**. Nothing reaches production without this click.

If a release goes wrong, open the pipeline in Cloud Deploy and choose **Roll back**.

## Where to change what

| You want to change | Open |
| --- | --- |
| What an agent handles, or its instructions | `railway/agents.py` |
| A tool | `railway/mcp_server.py` |
| The made-up trains and tickets | `railway/data.py` |
| The page | `web/index.html` |
| The limits for a minute | `web/limits.py` |
| The daily limits and the staff list | The settings in step 6 of [go live](go-live.md) |
| A test question | `evals/cases.json` |
