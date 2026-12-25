"""Runs the coding agent and the reviewer. Run it as: python3 agent.py code, or: python3 agent.py review

Both get the ticket on their input, so its text never becomes part of a command or a log.
Neither can run commands or open web pages. The first can edit the copy of the code, the second only reads it.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
TEMP = Path(os.getenv("RUNNER_TEMP", "."))
# Files that decide what runs with rights, or what gets installed. A person changes these.
PROTECTED = (".github/", ".claude/", "deploy/", "gateway/", "infra/", "k8s/", "scripts/", ".gitleaks.toml", "requirements")
WORDS = {"type": "string"}
NOTE = {"type": "object", "additionalProperties": False, "required": ["done", "title", "summary", "question"],
        "properties": {"done": {"type": "boolean"}, "title": WORDS, "summary": WORDS, "question": WORDS}}
REVIEW = {"type": "object", "additionalProperties": False, "required": ["ok", "summary", "problems"],
          "properties": {"ok": {"type": "boolean"}, "summary": WORDS, "problems": {"type": "array", "items": WORDS}}}


def ask(task: str, tools: str, answer: dict, **parts: str) -> dict:
    """One run of Claude Code without a person. It answers in the given form or the workflow stops."""
    command = ["claude", "-p", "--restricted", "--tools", tools, "--permission-mode", "acceptEdits",
               "--permission-prompts", "none", "--strict-mcp-config", "--no-session-persistence",
               "--max-turns", "60", "--output-format", "json", "--json-schema", json.dumps(answer)]
    if os.getenv("MODEL"):
        command += ["--model", os.environ["MODEL"]]
    words = (HERE / task).read_text(encoding="utf8")
    words += "".join(f"\n<{name}>\n{part}\n</{name}>\n" for name, part in parts.items())
    run = subprocess.run(command, input=words, cwd=TEMP / "work", capture_output=True, encoding="utf8")  # noqa: S603
    try:
        said = json.loads(run.stdout)
    except ValueError:
        said = {}
    if not said.get("structured_output"):
        sys.exit("The agent gave no usable answer. Check the token, the plan's limits and the model's name.")
    print(f"{said.get('num_turns')} turns, worth about ${said.get('total_cost_usd', 0):.2f} at API prices")
    return said["structured_output"]


def code() -> None:
    note = ask("code.md", "Read,Edit,Write,Glob,Grep", NOTE, ticket=ticket())
    git("--git-dir", str(Path(".git").resolve()), "--work-tree", ".", "add", "--all", cwd=TEMP / "work")
    changed = git("diff", "--cached", "--name-only", "-z").split("\0")[:-1]
    not_allowed = [name for name in changed if name.startswith(PROTECTED)]
    if not_allowed:
        note |= {"done": False, "question": f"A person has to change {', '.join(not_allowed)}. The agent may not."}
    elif not changed:
        note |= {"done": False, "question": note["question"] or "The agent found nothing to change."}
    (TEMP / "change/change.patch").write_text(git("diff", "--cached", "--binary"), encoding="utf8", newline="")
    save("note.json", note)
    print(f"{len(changed)} files changed" if note["done"] else "No change to offer")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
        out.write(f"done={str(note['done']).lower()}\n")


def review() -> None:
    patch = (TEMP / "change/change.patch").read_text(encoding="utf8")
    save("review.json", ask("review.md", "Read,Glob,Grep", REVIEW, ticket=ticket(), change=patch))


def git(*words: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *words], cwd=cwd, check=True, capture_output=True, encoding="utf8").stdout  # noqa: S603, S607


def ticket() -> str:
    return (TEMP / "ticket.txt").read_text(encoding="utf8")


def save(name: str, content: dict) -> None:
    (TEMP / "change" / name).write_text(json.dumps(content, indent=2), encoding="utf8")


if __name__ == "__main__":
    {"code": code, "review": review}[sys.argv[1]]()
