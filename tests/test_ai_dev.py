"""The flow from a Jira story to a pull request, played with stand-ins, and the rules that keep it safe."""
import sys

import pytest
from ai_dev_rehearsal import CHANGE, FLOW, GUEST, LEAD, READY, ROOT, TAGGED, UNCLEAR, World

sys.path.insert(0, str(ROOT / ".github/ai-dev"))
import jira
import pull_request
import ticket

linux = pytest.mark.skipif(sys.platform == "win32", reason="the steps are written for GitHub's Linux machines")


@linux
def test_a_ready_ticket_becomes_one_pull_request_however_often_it_fires(tmp_path):
    world = World(tmp_path)
    world.add("KAN-1", **READY)
    assert world.run("KAN-1") == {"ticket": "success", "change": "success", "tests": "success",
                                  "pull-request": "success", "error": "skipped"}, world.log
    assert world.run("KAN-1")["change"] == "skipped"
    pull, = world.pulls()
    assert pull["title"] == "KAN-1: Say long delays in hours and minutes" and not pull["draft"]
    assert world.branches() == ["ai-dev/KAN-1", "main"]
    changed = world.git("diff", "--name-only", "main", "ai-dev/KAN-1", cwd=tmp_path / "github.git").split()
    assert changed == list(CHANGE)
    note, = world.answers("KAN-1")
    assert "/pull/1" in note
    writer, reviewer = world.asked()
    assert "95 minutes reads as" in writer["asked"] and "+def in_words" in reviewer["asked"]
    assert "Read,Glob,Grep" in reviewer["arguments"] and not any("Bash" in a for a in writer["arguments"])
    assert "95 minutes" not in world.log  # the logs are public


@linux
def test_an_unclear_ticket_stops_before_the_agent_and_says_what_is_missing(tmp_path):
    world = World(tmp_path)
    world.add("KAN-2", **UNCLEAR)
    for _ in range(2):
        assert world.run("KAN-2") == {"ticket": "success", "change": "skipped", "tests": "skipped",
                                      "pull-request": "skipped", "error": "skipped"}, world.log
    note, = world.answers("KAN-2")  # one comment, though it fired twice
    for words in ("title is too short", "description is too short", "Acceptance criteria are missing", "undecided"):
        assert words in note
    assert not world.asked() and not world.pulls() and world.branches() == ["main"]


@linux
def test_a_ticket_cannot_run_a_command_or_change_the_pipeline(tmp_path):
    world = World(tmp_path, change={".github/workflows/deploy.yml": "name: Mine now\n"})
    trap = f"$(touch {tmp_path}/trapped) `touch {tmp_path}/trapped`"
    world.add("KAN-3", READY["summary"] + trap, trap + READY["description"])
    assert world.run("KAN-3")["pull-request"] == "skipped", world.log
    assert not (tmp_path / "trapped").exists() and world.branches() == ["main"]
    assert "A person has to change .github/workflows/deploy.yml" in world.answers("KAN-3")[0]
    assert world.run("KAN-4; echo hello")["ticket"] == "failure"


@linux
def test_tests_that_fail_make_it_a_draft_and_an_error_is_told(tmp_path):
    world = World(tmp_path, change=CHANGE | {"railway/sample_delay.py": "def in_words(minutes):\n    return ''\n"})
    world.add("KAN-5", **READY)
    assert world.run("KAN-5")["tests"] == "failure" and world.pulls()[0]["draft"], world.log
    world.add("KAN-6", **READY)
    (tmp_path / "bin/claude").write_text("#!/bin/sh\necho broken\n", encoding="utf8")
    assert world.run("KAN-6")["error"] == "success", world.log
    assert "stopped because of an error" in world.answers("KAN-6")[0]


@linux
def test_a_comment_that_tags_the_agent_starts_the_same_flow(tmp_path):
    world = World(tmp_path)
    world.add("KAN-7", **READY, labels=[], status="In Progress")  # no label is needed
    assert world.run("KAN-7", world.say("KAN-7", LEAD, TAGGED))["pull-request"] == "success", world.log
    writer, reviewer = world.asked()
    assert all("exactly 60 minutes" in run["asked"] and LEAD not in run["asked"] for run in (writer, reviewer))
    assert "exactly 60 minutes" not in world.log and LEAD not in str(world.pulls())  # both are public
    opened, = world.answers("KAN-7")
    assert world.run("KAN-7", world.say("KAN-7", LEAD, "@ai-dev again"))["change"] == "skipped"
    assert world.answers("KAN-7")[0] == opened and "already has a branch" in world.answers("KAN-7")[1]
    assert len(world.pulls()) == 1


@linux
def test_a_comment_starts_nothing_if_it_is_from_a_stranger_or_from_the_flow_itself(tmp_path):
    world = World(tmp_path)
    world.add("KAN-8", **READY, labels=[])
    world.add("KAN-9", **UNCLEAR, labels=[])
    for author, words in ((GUEST, TAGGED), (LEAD, "I told @ai-dev yesterday"), (LEAD, "@ai-developers, hello")):
        assert world.run("KAN-8", world.say("KAN-8", author, words))["change"] == "skipped", world.log
    assert not world.answers("KAN-8") and "exactly 60" not in world.log
    assert world.run("KAN-9", world.say("KAN-9", LEAD, "@ai-dev"))["change"] == "skipped"
    assert "tag the agent again" in world.answers("KAN-9")[0]
    own = world.comments["KAN-9"][-1]["id"]  # Jira's rule could send the flow's own comment back
    world.run("KAN-9", own)
    assert len(world.answers("KAN-9")) == 1 and not world.asked()
    assert world.run("KAN-8", "1; echo hello")["ticket"] == "failure"


def test_no_comment_of_the_flow_can_begin_with_the_tag(monkeypatch):
    sent = []
    monkeypatch.setattr(jira, "_call", lambda path, body=None: sent.append(body) or {"comments": []})
    jira.comment("KAN-1", "@ai-dev start again", ["@ai-dev"])
    words = jira.text(sent[-1]["body"])
    assert "ai-dev start again" in words and "@ai-dev" not in words
    assert ticket.request(words, LEAD, LEAD) is None
    assert ticket.request("@ai-dev: go", LEAD, LEAD) == "go"
    assert ticket.request("@ai-dev go", LEAD, "") is None  # with no list, nobody may start it


def test_each_reason_to_wait_is_found():
    def problems(**other):
        return ticket.missing(jira.Ticket(**{"key": "KAN-1", "type": "Story", "status": "To Do", **READY, **other}))

    assert not problems()
    assert "It is Bug now" in problems(type="Bug")[0]
    assert "waits for KAN-9" in problems(blocked_by=["KAN-9"])[0]
    assert "Split the story" in problems(description=READY["description"] + "\n- one more" * 9)[0]
    story = jira.Ticket(key="KAN-1", type="Story", status="To Do", **READY)
    assert not ticket.is_for_the_agent(story)
    story.assignee = "AI-Dev"
    assert ticket.is_for_the_agent(story)
    story.status = "In Progress"
    assert not ticket.is_for_the_agent(story)


def test_a_review_that_finds_something_makes_it_a_draft():
    note = {"title": "Do\nit", "summary": "Thanks @someone"}
    review = {"ok": False, "summary": "No.", "problems": ["a.py:1 is wrong"]}
    title, body, draft = pull_request.write("KAN-1", note, review, "success")
    assert title == "KAN-1: Do it" and draft and "- a.py:1 is wrong" in body and "@someone" not in body


def test_the_agent_holds_no_right_to_write_and_new_code_meets_no_secret():
    jobs = FLOW["jobs"]
    assert FLOW["permissions"] == {} and jobs["change"]["permissions"] == jobs["tests"]["permissions"] == {"contents": "read"}
    assert "secrets." not in str(jobs["tests"]) and "CLAUDE" not in str(jobs["pull-request"])
    for job in jobs.values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")  # nothing from outside is ever part of a command
