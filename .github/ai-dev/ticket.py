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
COMMENT = os.getenv("COMMENT", "")  # the number of the Jira comment that started this run, if one did
TEMP = Path(os.getenv("RUNNER_TEMP", "."))
MARK = "ai-dev"  # the label, or the name of the person it is assigned to
TAG = re.compile(r"\s*@ai-dev(?![\w-])[\s,:]*", re.IGNORECASE)  # a comment for the agent begins with this
MOST_CRITERIA = 8
UNFINISHED = re.compile(r"\b(tbd|tbc|todo|to be decided)\b|\?\?+|lorem ipsum", re.IGNORECASE)
POINT = re.compile(r"\s*([-*•]|\d+[.)]|given\b|when\b|then\b)\s*\S", re.IGNORECASE)


def is_for_the_agent(ticket: jira.Ticket) -> bool:
    """The ticket may have moved on since Jira sent the request."""
    if COMMENT:
        return not ticket.done
    return ticket.status.lower() == "to do" and MARK in [*ticket.labels, ticket.assignee.lower()]


def request(words: str, author: str, starters: str) -> str | None:
    """What the comment asks for, without the tag. None if it isn't for the agent, or its author may not start one."""
    tag = TAG.match(words)
    allowed = author in [person.strip() for person in starters.split(",")]
    return words[tag.end():].strip() if tag and allowed else None


def load() -> jira.Ticket | None:
    """The ticket with the request from the comment, or None if the agent should not start on it."""
    ticket = jira.read(KEY)
    if COMMENT:
        author, words = jira.read_comment(KEY, COMMENT)
        ticket.request = request(words, author, os.getenv("JIRA_STARTERS", ""))
        if ticket.request is None:
            print("The comment does not begin with the tag, or its author is not on the list JIRA_STARTERS.")
            return None
    if not is_for_the_agent(ticket):
        print(f"{KEY} is done, or no longer marked for the agent.")
        return None
    return ticket


def missing(ticket: jira.Ticket) -> list[str]:
    """What a person has to add before the agent can start. An empty list means that the ticket is ready."""
    everything = f"{ticket.description}\n{ticket.request}"
    before, _, after = _split(everything)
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
            bool(UNFINISHED.search(f"{ticket.summary}\n{everything}")),
        f"It waits for {', '.join(ticket.blocked_by)}. Finish that first.": bool(ticket.blocked_by),
    }
    return [words for words, wrong in checks.items() if wrong]


def _split(description: str) -> tuple[str, str, str]:
    heading = re.search(r"^\W*acceptance criteria\W*$", description, re.IGNORECASE | re.MULTILINE)
    return (description[:heading.start()], heading[0], description[heading.end():]) if heading else (description, "", "")


def check() -> None:
    ticket = load()
    if not ticket:
        return
    problems = missing(ticket)
    if problems:
        jira.comment(KEY, "The AI developer has not started, because the ticket is not ready yet:", problems, again())
        print(f"{KEY} is not ready: {len(problems)} to fix. The list is on the ticket.")
        return
    print(f"{KEY} is ready.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
        out.write("go=true\n")


def again() -> str:
    if COMMENT:
        return "Change the ticket, then tag the agent again in a new comment."
    return f"Change the description and it is checked again. For another field, take the label {MARK} off and put it back."


def read() -> None:
    ticket = load()
    if not ticket:
        sys.exit("The ticket changed after it was checked.")
    words = f"{ticket.summary}\n\n{ticket.description}\n"
    if ticket.request:
        words += f"\nA comment on the ticket asks for this now:\n{ticket.request}\n"
    (TEMP / "ticket.txt").write_text(words, encoding="utf8")
    print(f"Read {KEY}.")


def say_exists() -> None:
    if load():
        jira.comment(KEY, "Nothing new was started, because this ticket already has a branch or a pull request. "
                          "To start over, close the pull request, delete its branch, and tag the agent again.")


def say_no_change() -> None:
    note = json.loads((TEMP / "change/note.json").read_text(encoding="utf8"))
    jira.comment(KEY, "The AI developer made no change:", [note["question"]], again())


def say_opened() -> None:
    jira.comment(KEY, f"The pull request is open: {os.environ['PR_URL']}",
                 "Read the review in it, press Approve workflows to run, and merge it if you agree. "
                 "Nothing goes live before that.")


def say_error() -> None:
    jira.comment(KEY, "The AI developer stopped because of an error, not because of the ticket. "
                      f"The run is here: {os.environ['RUN_URL']}")


STEPS = {"check": check, "read": read, "say-exists": say_exists, "say-no-change": say_no_change,
         "say-opened": say_opened, "say-error": say_error}

if __name__ == "__main__":
    STEPS[sys.argv[1]]()
