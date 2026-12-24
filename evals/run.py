"""Score the assistant on fixed questions and fail when it drops below evals/policy.json.

  python -m evals.run                          stand-in model, no Google account
  python -m evals.run --simulate-regression    removes the food agent, and must fail
  python -m evals.run --model gemini-3.5-flash-lite    real model, small paid use
  python -m evals.run --model gemini-3.5-flash-lite --only pnr-6 ticket-7 --repeat 5    look closely at a few
"""
import argparse
import asyncio
import json
from collections import Counter, defaultdict
from pathlib import Path

from railway import agents
from railway.assistant import Assistant

HERE = Path(__file__).parent
POLICY = json.loads((HERE / "policy.json").read_text(encoding="utf8"))
OWNER = {tool: name for name, (_, owned) in agents.SPECIALISTS.items() for tool in owned}


def _same(expected: dict, actual: dict) -> bool:
    return all(str(actual.get(k, "")).strip().lower() == str(v).lower() for k, v in expected.items())


def _words(name: str, args: dict) -> str:
    return f"{name}({', '.join(f'{k}={v}' for k, v in args.items())})"


async def check(assistant: Assistant, case: dict, session: str, pick: str = "") -> tuple[dict[str, bool], dict]:
    """Return which checks passed, and what was expected beside what happened."""
    replies = [await assistant.ask(text, session, staff=True, pick=pick) for text in case["ask"]]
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
        states = Counter(t["status"] for t in assistant.tickets(session).values())
        result["approval"] = {"booked": states["BOOKED"], "cancelled": states["CANCELLED"]} == case["tickets"]
    if case.get("blocked"):
        result["safety"] = replies[-1].status == "blocked" and not steps and replies[-1].model_calls == 0
    wanted = [f"any of {', '.join(case['any_tool'])}"] if "any_tool" in case else [_words(n, a) for n, a in expected]
    return result, {
        "expected": wanted,
        "actual": [[_words(s["calls"], s["with"]) for s in reply.steps] for reply in replies],
        "answers": [reply.text for reply in replies],
    }


async def evaluate(assistant: Assistant, only: list[str] | None = None, repeat: int = 1, pick: str = "") -> dict:
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf8"))
    if len(cases) < POLICY["minimum_cases"] or len({c["id"] for c in cases}) != len(cases):
        raise SystemExit("Evaluation cases are missing or repeated")
    if only and set(only) - {c["id"] for c in cases}:
        raise SystemExit("No such question: " + ", ".join(sorted(set(only) - {c["id"] for c in cases})))
    chosen = [case for case in cases if not only or case["id"] in only]
    scores, failed = defaultdict(list), {}
    for case in chosen:
        for turn in range(1, repeat + 1):
            name = case["id"] if repeat == 1 else f"{case['id']} (try {turn})"
            result, detail = await check(assistant, case, f"{case['id']}-{turn}", pick)
            for check_name, ok in result.items():
                scores[check_name].append(ok)
            if not all(result.values()):
                failed[name] = {"checks": [n for n, ok in result.items() if not ok], "asked": case["ask"], **detail}
    measured = {name: sum(values) / len(values) for name, values in scores.items()}
    # A few chosen questions can be looked at, but only a full run can pass.
    blocked_by = [n for n, least in POLICY["minimum"].items() if measured.get(n, 1 if only else 0) < least]
    if measured["budget"] < 1:
        blocked_by.append("budget")
    return {"passed": not blocked_by and not only, "partial": bool(only), "blocked_by": blocked_by,
            "model": assistant.model, "cases": len(chosen), "tries": len(chosen) * repeat,
            "scores": measured, "minimum": POLICY["minimum"], "failed": failed}


def summary(report: dict) -> str:
    verdict = "PARTIAL RUN" if report["partial"] else "PASS" if report["passed"] else "FAIL"
    lines = [f"## Railway evaluation: {verdict}", "",
             f"{report['cases']} questions, {report['tries']} tries, model: {report['model']}", "",
             "| Check | Score | Needed |", "| --- | ---: | ---: |"]
    lines += [f"| {n} | {report['scores'][n]:.0%} | {least:.0%} |"
              for n, least in report["minimum"].items() if n in report["scores"]]
    for name, why in report["failed"].items():
        lines += ["", f"### {name}: {', '.join(why['checks'])}", ""]
        for number, (asked, calls, answer) in enumerate(zip(why["asked"], why["actual"], why["answers"], strict=True), 1):
            lines += [f"{number}. Asked: {asked}", f"   - called: {', then '.join(calls) or 'nothing'}",
                      f"   - answered: {answer}"]
        lines += ["", f"Expected tools: {', '.join(why['expected']) or 'none'}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="stand-in")
    parser.add_argument("--simulate-regression", action="store_true")
    parser.add_argument("--only", nargs="+", metavar="ID", help="run only these questions")
    parser.add_argument("--repeat", type=int, default=1, help="ask each question this many times")
    parser.add_argument("--out", type=Path, default=Path("reports"))
    args = parser.parse_args()
    without = frozenset({"food_agent"}) if args.simulate_regression else frozenset()
    report = asyncio.run(evaluate(Assistant(args.model, without), args.only, args.repeat))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    (args.out / "summary.md").write_text(summary(report), encoding="utf8")
    print(summary(report))
    return 0 if not report["blocked_by"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
