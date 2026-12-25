"""The steps of the workflow that talk to Jira. Run it as: python3 ticket.py <one of the names in STEPS>

The logs are public, so this prints the ticket's key and never its words.
"""
import json
import os
import re
import sys
from pathlib import Path

import jira

KEY = os.getenv("KEY", "")
TEMP = Path(os.getenv("RUNNER_TEMP", "."))
MARK = "ai-dev"  # the label, or the name of the person it is assigned to
MOST_CRITERIA = 8
UNFINISHED = re.compile(r"\b(tbd|tbc|todo|to be decided)\b|\?\?+|lorem ipsum", re.IGNORECASE)
POINT = re.compile(r"\s*([-*•]|\d+[.)]|given\b|when\b|then\b)\s*\S", re.IGNORECASE)


def is_for_the_agent(ticket: jira.Ticket) -> bool:
    """The ticket may have moved on since Jira sent the request."""
    return ticket.status.lower() == "to do" and MARK in [*ticket.labels, ticket.assignee.lower()]


def missing(ticket: jira.Ticket) -> list[str]:
    """What a person has to add before the agent can start. An empty list means that the ticket is ready."""
    before, _, after = _split(ticket.description)
    points = [line for line in after.splitlines() if POINT.match(line)]
    types = [t.strip() for t in (os.getenv("JIRA_TYPES") or "Story").split(",")]
    checks = {
        f"The type should be {' or '.join(types)}. It is {ticket.type} now.": ticket.type not in types,
        "The title is too short. Say what should change, in at least 3 words.": len(ticket.summary.split()) < 3,
        "The description is too short. Say who needs the change, what happens now and what should happen, "
        "in at least 12 words.": len(before.split()) < 12,
        'Acceptance criteria are missing. Add a line "Acceptance criteria" and under it a list of results '
        "that a person can check.": not points,
        f"There are {len(points)} acceptance criteria. Split the story, so that each part has at most {MOST_CRITERIA}.":
            len(points) > MOST_CRITERIA,
        "Something is still undecided, such as TBD or ???. Decide it, or take it out.":
            bool(UNFINISHED.search(f"{ticket.summary}\n{ticket.description}")),
        f"It waits for {', '.join(ticket.blocked_by)}. Finish that first.": bool(ticket.blocked_by),
    }
    return [words for words, wrong in checks.items() if wrong]


def _split(description: str) -> tuple[str, str, str]:
    heading = re.search(r"^\W*acceptance criteria\W*$", description, re.IGNORECASE | re.MULTILINE)
    return (description[:heading.start()], heading[0], description[heading.end():]) if heading else (description, "", "")


def check() -> None:
    ticket = jira.read(KEY)
    problems = missing(ticket) if is_for_the_agent(ticket) else []
    if problems:
        jira.comment(KEY, "The AI developer has not started, because the ticket is not ready yet:", problems,
                     "Change the description and it is checked again. For another field, take the label "
                     f"{MARK} off and put it back.")
        print(f"{KEY} is not ready: {len(problems)} to fix. The list is on the ticket.")
    elif not is_for_the_agent(ticket):
        print(f"{KEY} is no longer both To Do and marked {MARK}, so there is nothing to do.")
    else:
        print(f"{KEY} is ready.")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
            out.write("go=true\n")


def read() -> None:
    ticket = jira.read(KEY)
    (TEMP / "ticket.txt").write_text(f"{ticket.summary}\n\n{ticket.description}\n", encoding="utf8")
    print(f"Read {KEY}.")


def say_no_change() -> None:
    note = json.loads((TEMP / "change/note.json").read_text(encoding="utf8"))
    jira.comment(KEY, "The AI developer made no change:", [note["question"]],
                 "Change the description and it tries again.")


def say_opened() -> None:
    jira.comment(KEY, f"The pull request is open: {os.environ['PR_URL']}",
                 "Read the review in it, press Approve workflows to run, and merge it if you agree. "
                 "Nothing goes live before that.")


def say_error() -> None:
    jira.comment(KEY, "The AI developer stopped because of an error, not because of the ticket. "
                      f"The run is here: {os.environ['RUN_URL']}")


STEPS = {"check": check, "read": read, "say-no-change": say_no_change, "say-opened": say_opened, "say-error": say_error}

if __name__ == "__main__":
    STEPS[sys.argv[1]]()
