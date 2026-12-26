"""Plays the workflow ai-dev.yml on one computer, with stand-ins for Jira, GitHub and the paid AI model.

It runs the real steps of the real file. Nothing leaves the computer and nothing costs money.
See it work, on Linux: python tests/ai_dev_rehearsal.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
FLOW = yaml.safe_load((ROOT / ".github/workflows/ai-dev.yml").read_text(encoding="utf8"))
READY = {
    "summary": "Say a long delay in hours and minutes",
    "description": """As a traveller I want to read a long delay as hours and minutes. Now the app says "95 minutes late".

Acceptance criteria
- 95 minutes reads as 1 h 35 min
- 25 minutes stays 25 min
- Each of these has a test""",
}
TAGGED = "@ai-dev please also keep a delay of exactly 60 minutes as 1 h 0 min"
UNCLEAR = {"summary": "Fix delay", "description": "It looks bad. Make it nicer, TBD."}

# These programs come first on the PATH, so the steps use them in place of the real ones.
CLAUDE = """
import json, os, sys
from pathlib import Path
assert not [name for name in os.environ if name.startswith(("JIRA_", "GH_"))], "the agent can see a key that is not its own"
asked = sys.stdin.read()
with open(os.environ["WORLD"] + "/claude.jsonl", "a") as log:
    log.write(json.dumps({"arguments": sys.argv[1:], "asked": asked}) + "\\n")
if "Read,Edit,Write,Glob,Grep" in sys.argv:
    for name, words in json.loads(Path(os.environ["WORLD"], "change.json").read_text()).items():
        Path(name).parent.mkdir(exist_ok=True)
        Path(name).write_text(words)
    answer = {"done": True, "title": "Say long delays in hours and minutes", "question": "",
              "summary": "Adds `in_words`, with a test for a short and a long delay."}
else:
    answer = {"ok": True, "summary": "The change meets each criterion and has a test for it.", "problems": []}
print(json.dumps({"structured_output": answer, "num_turns": 1, "total_cost_usd": 0}))
"""
GH = """
import json, os, subprocess, sys
from pathlib import Path
pulls = Path(os.environ["WORLD"], "pulls.json")
known = json.loads(pulls.read_text()) if pulls.exists() else []
words = sys.argv[1:]
value = lambda name: words[words.index(name) + 1]
if words[0] == "api":
    asked = words[1].split("/git/matching-refs/")[1]
    refs = subprocess.run(["git", "-C", os.environ["WORLD"] + "/github.git", "for-each-ref", "--format=%(refname)"],
                          capture_output=True, text=True, check=True).stdout.split()
    print(json.dumps([{"ref": ref} for ref in refs if ref.startswith("refs/" + asked)]))
elif words[:2] == ["pr", "list"]:
    print(json.dumps([{"state": "OPEN", "isCrossRepository": False} for p in known if p["branch"] == value("--head")]))
elif words[:2] == ["pr", "create"]:
    known.append({"branch": value("--head"), "title": value("--title"), "draft": "--draft" in words,
                  "body": Path(value("--body-file")).read_text(encoding="utf8")})
    pulls.write_text(json.dumps(known))
    print(f"https://github.example/pull/{len(known)}")
"""
PYTHON = """
import subprocess, sys
if sys.argv[2] == "pytest":  # only the new test, because the pipeline runs all of them anyway
    sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", "--noconftest", "tests/test_sample_delay.py"]))
"""
CHANGE = {
    "railway/sample_delay.py": '''"""How a delay reads."""


def in_words(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
''',
    "tests/test_sample_delay.py": '''from railway.sample_delay import in_words


def test_a_long_delay_reads_in_hours():
    assert (in_words(95), in_words(25)) == ("1 h 35 min", "25 min")
''',
}


BOT, LEAD, GUEST = "the-flow", "the-lead", "a-guest"  # who writes comments. Only the lead may start the agent


class World:
    """One Jira, one GitHub and one AI model, all of them made up."""

    def __init__(self, folder: Path, change: dict[str, str] = CHANGE):
        self.folder, self.tickets, self.comments, self.log = folder, {}, {}, ""
        (folder / "change.json").write_text(json.dumps(change), encoding="utf8")
        (folder / "bin").mkdir()
        for name, code in {"claude": CLAUDE, "gh": GH, "python": PYTHON, "npm": "", "docker": ""}.items():
            program = folder / "bin" / name
            program.write_text(f"#!{sys.executable}\n{code}", encoding="utf8")
            program.chmod(0o755)
        main = folder / "main"
        for name in self.git("ls-files", "--cached", "--others", "--exclude-standard", cwd=ROOT).splitlines():
            (main / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, main / name)
        self.git("init", "--quiet", "--initial-branch=main", cwd=main)
        self.git("add", "--all", cwd=main)
        self.git("commit", "--quiet", "--message=start", cwd=main)
        self.git("clone", "--quiet", "--bare", str(main), str(folder / "github.git"), cwd=folder)
        self.jira = ThreadingHTTPServer(("127.0.0.1", 0), self._jira())
        threading.Thread(target=self.jira.serve_forever, daemon=True).start()

    def git(self, *words: str, cwd: Path) -> str:
        who = ["-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.com"]
        return subprocess.run(["git", *who, *words], cwd=cwd, check=True, capture_output=True, encoding="utf8").stdout  # noqa: S603, S607

    def add(self, key: str, summary: str, description: str, **other) -> None:
        self.tickets[key] = {"type": "Story", "status": "To Do", "labels": ["ai-dev"]} | other | {
            "summary": summary, "description": description}
        self.comments[key] = []

    def say(self, key: str, author: str, words: str) -> str:
        """Someone writes a comment. The answer is its number, as Jira's rule would send it."""
        body = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": line}] if line else []}
                                           for line in words.splitlines()]}
        self.comments[key].append({"id": str(10000 + len(self.comments[key])), "author": {"accountId": author}, "body": body})
        return self.comments[key][-1]["id"]

    def answers(self, key: str) -> list[str]:
        """What the flow itself wrote on the ticket."""
        return [words_of(c["body"]) for c in self.comments[key] if c["author"]["accountId"] == BOT]

    def branches(self) -> list[str]:
        return self.git("branch", "--format=%(refname:short)", cwd=self.folder / "github.git").split()

    def pulls(self) -> list[dict]:
        file = self.folder / "pulls.json"
        return json.loads(file.read_text(encoding="utf8")) if file.exists() else []

    def asked(self) -> list[dict]:
        file = self.folder / "claude.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()] if file.exists() else []

    def _jira(self) -> type[BaseHTTPRequestHandler]:
        world = self

        class Jira(BaseHTTPRequestHandler):
            def do_GET(self):
                key, *rest = self.path.split("?")[0].split("/")[5:]
                if len(rest) == 2:
                    return self.answer(next(c for c in world.comments[key] if c["id"] == rest[1]))
                if rest:
                    return self.answer({"comments": world.comments[key][-1:]})
                ticket = world.tickets[key]
                lines = [{"type": "paragraph", "content": [{"type": "text", "text": line}] if line else []}
                         for line in ticket["description"].splitlines()]
                self.answer({"fields": {
                    "issuetype": {"name": ticket["type"]}, "labels": ticket["labels"],
                    "status": {"name": ticket["status"],
                               "statusCategory": {"key": "done" if ticket["status"] == "Done" else "new"}},
                    "summary": ticket["summary"], "description": {"type": "doc", "content": lines},
                    "assignee": None, "issuelinks": []}})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["body"]
                key = self.path.split("/")[5]
                number = str(10000 + len(world.comments[key]))
                world.comments[key].append({"id": number, "author": {"accountId": BOT}, "body": body})
                self.answer({})

            def answer(self, content):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(content).encode())

            def log_message(self, *_):
                pass

        return Jira

    def run(self, key: str, comment: str = "") -> dict[str, str]:
        """Plays every job in order, as GitHub would. The answer says how each one ended."""
        known = {
            "inputs": {"key": key, "comment": comment}, "vars": {}, "needs": {}, "github": {
                "ref": "refs/heads/main", "token": "stand-in", "repository": "demo/railway", "run_id": "1",
                "server_url": "https://github.example"},
            "secrets": {"JIRA_URL": f"http://127.0.0.1:{self.jira.server_port}", "JIRA_EMAIL": "bot@example.com",
                        "JIRA_TOKEN": "stand-in", "JIRA_STARTERS": f"someone, {LEAD}", "CLAUDE_CODE_OAUTH_TOKEN": "stand-in"}}
        for name, job in FLOW["jobs"].items():
            needs = [job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])
            fine = "cancelled()" in job["if"] or all(known["needs"][n]["result"] == "success" for n in needs)
            result = self._job(name, job, known) if fine and look_up(job["if"], known) else {"result": "skipped", "outputs": {}}
            known["needs"][name] = result
        return {name: job["result"] for name, job in known["needs"].items()}

    def _job(self, name: str, job: dict, known: dict) -> dict:
        temp = Path(tempfile.mkdtemp(dir=self.folder))
        here = temp / "code"
        known = known | {"steps": {}, "runner": {"temp": str(temp)}}
        more = {}
        for step in job["steps"]:
            if not look_up(step.get("if", "true"), known):
                continue
            uses, store = step.get("uses", ""), self.folder / "artifact"
            if uses.startswith("actions/checkout"):
                self.git("clone", "--quiet", str(self.folder / "github.git"), str(here), cwd=temp)
            elif uses.startswith("actions/upload-artifact"):
                shutil.copytree(fill(step["with"]["path"], known), store, dirs_exist_ok=True)
            elif uses.startswith("actions/download-artifact"):
                shutil.copytree(store, fill(step["with"]["path"], known))
            elif "run" in step:
                files = {"GITHUB_OUTPUT": temp / "output", "GITHUB_ENV": temp / "env"}
                for file in files.values():
                    file.write_text("", encoding="utf8")
                shown = {k: fill(v, known) for k, v in (FLOW["env"] | step.get("env", {})).items()}
                basic = {"PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}", "HOME": str(temp), "RUNNER_TEMP": str(temp),
                         "WORLD": str(self.folder), "PYTHONDONTWRITEBYTECODE": "1"}
                done = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=here, capture_output=True,  # noqa: S603, S607
                                      encoding="utf8", env=basic | shown | more | {k: str(v) for k, v in files.items()})
                # GitHub shows the settings of a step in its log too, with the secrets hidden.
                self.log += f"[{name}] {step.get('name', step['run'].splitlines()[0])}\n{shown}\n{done.stdout}{done.stderr}"
                outputs, new = (dict(line.split("=", 1) for line in f.read_text(encoding="utf8").splitlines())
                                for f in files.values())
                more |= new
                known["steps"][step.get("id", "")] = {"outputs": outputs}
                if done.returncode:
                    return {"result": "failure", "outputs": {}}
        return {"result": "success", "outputs": {k: fill(v, known) for k, v in job.get("outputs", {}).items()}}


def words_of(node: dict) -> str:
    """The plain words of a comment."""
    return node.get("text", "") + "\n".join(words_of(child) for child in node.get("content", []))


def look_up(words: str, known: dict) -> object:
    """Works out one GitHub expression, as far as our own workflow uses them."""
    def value(match: re.Match) -> str:
        found = known
        for part in match[0].split("."):
            found = found.get(part, "") if isinstance(found, dict) else ""
        return repr(found)

    words = re.sub(r"^\$\{\{|\}\}$", "", words.strip()).replace("!cancelled()", "True").replace("true", "True") \
        .replace("'True'", "'true'").replace("&&", " and ").replace("||", " or ")
    return eval(re.sub(r"\b(?:inputs|vars|needs|github|secrets|steps|runner)(?:\.[\w-]+)+", value, words).strip())  # noqa: S307, our own file


def fill(words: str, known: dict) -> str:
    return re.sub(r"\$\{\{.*?\}\}", lambda match: str(look_up(match[0], known)), str(words))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        world = World(Path(folder))
        world.add("KAN-1", **READY)
        world.add("KAN-2", **UNCLEAR)
        world.add("KAN-3", READY["summary"], READY["description"], labels=[])
        for story, key, words in (("A ready ticket", "KAN-1", ""), ("The same ticket again", "KAN-1", ""),
                                  ("An unclear ticket", "KAN-2", ""), ("A comment that tags the agent", "KAN-3", TAGGED)):
            print(f"\n== {story}, {key}")
            before = len(world.answers(key))
            for name, result in world.run(key, world.say(key, LEAD, words) if words else "").items():
                print(f"{result:8} {FLOW['jobs'][name]['name']}")
            for answer in world.answers(key)[before:]:
                print(f"Jira now says:\n{answer}")
        print(f"\nBranches: {', '.join(world.branches())}\nPull requests: {[p['title'] for p in world.pulls()]}")
        print(f"\n{world.pulls()[0]['body']}")
