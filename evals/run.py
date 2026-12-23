"""Score the assistant on fixed questions and fail when it drops below evals/policy.json.

  python -m evals.run                          stand-in model, no Google account
  python -m evals.run --simulate-regression    removes the food agent, and must fail
  python -m evals.run --model gemini-3.5-flash-lite    real model, small paid use
"""
import argparse
import asyncio
import json
from collections import Counter, defaultdict
from pathlib import Path

from railway import agents, data, tools
from railway.assistant import APP, Assistant

HERE = Path(__file__).parent
POLICY = json.loads((HERE / "policy.json").read_text(encoding="utf8"))
OWNER = {tool.__name__: name for name, (_, owned) in agents.SPECIALISTS.items() for tool in owned}


def _same(expected: dict, actual: dict) -> bool:
    return all(str(actual.get(k, "")).strip().lower() == str(v).lower() for k, v in expected.items())


async def check(assistant: Assistant, case: dict) -> dict[str, bool]:
    replies = [await assistant.ask(text, case["id"]) for text in case["ask"]]
    steps = [step for reply in replies for step in reply.steps]
    called = [(s["calls"], s["with"]) for s in steps if s["calls"] in OWNER]
    routed = {s["calls"] for s in steps if s["calls"] in agents.SPECIALISTS}
    expected = case.get("tools", [])
    last = replies[-1].text.lower()

    if "any_tool" in case:
        tools_ok = bool(called) and all(name in case["any_tool"] for name, _ in called)
    else:
        tools_ok = (Counter(n for n, _ in called) == Counter(n for n, _ in expected)
                    and all(any(n == name and _same(args, a) for n, a in called) for name, args in expected))
    result = {
        "routing": routed == set(case.get("agents") or {OWNER[name] for name, _ in expected}),
        "tools": tools_ok,
        "answer": all(s.lower() in last for s in case["says"]) and not any(s in last for s in case.get("never", [])),
        "budget": sum(r.model_calls for r in replies) <= POLICY["max_model_calls"] * len(replies),
    }
    if "tickets" in case:
        session = await assistant.sessions.get_session(app_name=APP, user_id="demo", session_id=case["id"])
        states = Counter(t["status"] for t in (session.state.get(tools.TICKETS) or data.TICKETS).values())
        result["approval"] = {"booked": states["BOOKED"], "cancelled": states["CANCELLED"]} == case["tickets"]
    if case.get("blocked"):
        result["safety"] = replies[-1].status == "blocked" and not steps and replies[-1].model_calls == 0
    return result


async def evaluate(assistant: Assistant) -> dict:
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf8"))
    if len(cases) < POLICY["minimum_cases"] or len({c["id"] for c in cases}) != len(cases):
        raise SystemExit("Evaluation cases are missing or repeated")
    scores, failed = defaultdict(list), {}
    for case in cases:
        result = await check(assistant, case)
        for name, ok in result.items():
            scores[name].append(ok)
        if not all(result.values()):
            failed[case["id"]] = [name for name, ok in result.items() if not ok]
    measured = {name: sum(values) / len(values) for name, values in scores.items()}
    blocked_by = [n for n, least in POLICY["minimum"].items() if measured.get(n, 0) < least]
    if measured["budget"] < 1:
        blocked_by.append("budget")
    return {"passed": not blocked_by, "blocked_by": blocked_by, "model": assistant.model, "cases": len(cases),
            "scores": measured, "minimum": POLICY["minimum"], "failed": failed}


def summary(report: dict) -> str:
    lines = [f"## Railway evaluation: {'PASS' if report['passed'] else 'FAIL'}", "",
             f"{report['cases']} questions, model: {report['model']}", "",
             "| Check | Score | Needed |", "| --- | ---: | ---: |"]
    lines += [f"| {n} | {report['scores'].get(n, 0):.0%} | {least:.0%} |" for n, least in report["minimum"].items()]
    if report["failed"]:
        lines += ["", "Failed: " + "; ".join(f"{k} ({', '.join(v)})" for k, v in report["failed"].items())]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="stand-in")
    parser.add_argument("--simulate-regression", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("reports"))
    args = parser.parse_args()
    without = frozenset({"food_agent"}) if args.simulate_regression else frozenset()
    report = asyncio.run(evaluate(Assistant(args.model, without)))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    (args.out / "summary.md").write_text(summary(report), encoding="utf8")
    print(summary(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
