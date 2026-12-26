"""Reads one Jira ticket and writes comments on it, with Python's own library only."""
import base64
import json
import os
import re
import urllib.request
from dataclasses import dataclass, field

KEY = re.compile(r"[A-Z][A-Z0-9_]+-[0-9]+")


@dataclass
class Ticket:
    key: str
    type: str
    status: str
    summary: str
    description: str
    labels: list[str] = field(default_factory=list)
    assignee: str = ""
    blocked_by: list[str] = field(default_factory=list)
    done: bool = False
    request: str = ""  # what a person asked for in the comment that started the run


def read(key: str) -> Ticket:
    row = _call(f"{key}?fields=issuetype,status,summary,description,labels,assignee,issuelinks")["fields"]
    waits_for = [link["inwardIssue"] for link in row["issuelinks"]
                 if link["type"]["inward"] == "is blocked by" and "inwardIssue" in link]
    return Ticket(
        key=key, type=row["issuetype"]["name"], status=row["status"]["name"], summary=row["summary"],
        description=text(row["description"] or {}).strip(), labels=row["labels"],
        assignee=(row["assignee"] or {}).get("displayName", ""),
        done=row["status"]["statusCategory"]["key"] == "done",
        blocked_by=[t["key"] for t in waits_for if t["fields"]["status"]["statusCategory"]["key"] != "done"])


def read_comment(key: str, number: str) -> tuple[str, str]:
    """The account ID of the person who wrote one comment, and its words."""
    row = _call(f"{key}/comment/{int(number)}")
    return row["author"]["accountId"], text(row["body"])


def comment(key: str, *parts: str | list[str]) -> None:
    """Writes text as paragraphs and lists as bullet points, but never the same comment twice in a row.

    An @ gets an invisible mark behind it, so that no comment of ours can start the flow again.
    """
    body = {"type": "doc", "version": 1, "content": [_bullets(p) if isinstance(p, list) else _paragraph(p) for p in parts]}
    newest = _call(f"{key}/comment?orderBy=-created&maxResults=1")["comments"]
    if newest and text(newest[0]["body"]) == text(body):
        return
    _call(f"{key}/comment", {"body": body})


def text(node: dict) -> str:
    """Jira keeps rich text as a tree. This gives its plain words, a line for each paragraph or point."""
    kind, inner = node.get("type"), "".join(text(child) for child in node.get("content", []))
    if kind == "text":
        return node["text"]
    if kind == "hardBreak":
        return "\n"
    if kind in ("listItem", "taskItem"):
        return f"- {inner.strip()}\n"
    if kind in ("paragraph", "heading", "codeBlock"):
        return f"{inner}\n"
    return inner or node.get("attrs", {}).get("text", "") or node.get("attrs", {}).get("url", "")


def _paragraph(words: str) -> dict:
    """A web address inside the words becomes a link."""
    pieces = [p for p in re.split(r"(https://\S+)", words.replace("@", "@\u200b")) if p]
    return {"type": "paragraph", "content": [
        {"type": "text", "text": p} | ({"marks": [{"type": "link", "attrs": {"href": p}}]} if p.startswith("https://") else {})
        for p in pieces]}


def _bullets(points: list[str]) -> dict:
    return {"type": "bulletList", "content": [{"type": "listItem", "content": [_paragraph(p)]} for p in points]}


def _call(path: str, body: dict | None = None) -> dict:
    site = os.environ["JIRA_URL"].rstrip("/")
    if not site.startswith(("https://", "http://127.0.0.1:")):  # the second one is for the tests
        raise ValueError("JIRA_URL must start with https://")
    if not KEY.match(path):
        raise ValueError("That is not a Jira key")
    login = base64.b64encode(f"{os.environ['JIRA_EMAIL']}:{os.environ['JIRA_TOKEN']}".encode()).decode()
    request = urllib.request.Request(  # noqa: S310, the address was checked above
        f"{site}/rest/api/3/issue/{path}", data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Basic {login}", "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
        return json.load(answer)
