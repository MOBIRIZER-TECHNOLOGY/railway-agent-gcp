"""How well does Gemini pick the agent, beside our own BERT model? The same 72 unseen questions for both.

  python -m evals.router --model gemini-3.5-flash-lite     72 short calls, well under five cents

BERT's scores come from services/router/champion.json, where the training wrote them.
"""
import argparse
import time

from google import genai
from google.genai import types

from railway import agents
from services.router import facts as bert
from training.router import questions

PRICE_IN, PRICE_OUT = 0.30, 2.50  # dollars for a million tokens, Gemini 3.5 Flash-Lite, December 2026


def tools() -> list[types.Tool]:
    """The specialists, described to Gemini as the supervisor describes them."""
    request = types.Schema(type=types.Type.OBJECT, properties={"request": types.Schema(type=types.Type.STRING)},
                           required=["request"])
    return [types.Tool(function_declarations=[
        types.FunctionDeclaration(name=name, description=handles, parameters=request)
        for name, (handles, _) in agents.SPECIALISTS.items()])]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    name = parser.parse_args().model
    client, asked = genai.Client(), questions("router_test.txt", 1, 2)
    config = types.GenerateContentConfig(
        system_instruction=agents.SUPERVISOR + agents.KEEP_ESTIMATE, tools=tools(),
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW), max_output_tokens=2048,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
    right, spent, cost = 0, 0.0, 0.0
    for label, text in asked:
        began = time.perf_counter()
        answer = client.models.generate_content(model=name, contents=text, config=config)
        spent += time.perf_counter() - began
        called = {call.name for call in answer.function_calls or []}
        picked = called.pop() if len(called) == 1 else bert.GEMINI  # none or several is right for the mixed questions
        right += picked == label
        if picked != label:
            print(f"Gemini: {text} -> {picked}, expected {label}")
        used = answer.usage_metadata
        cost += (used.prompt_token_count or 0) * PRICE_IN / 1e6
        cost += ((used.total_token_count or 0) - (used.prompt_token_count or 0)) * PRICE_OUT / 1e6
    ours = (bert.champion() or {}).get("test", {})
    print(f"\n| {len(asked)} unseen questions | Gemini | BERT |\n| --- | ---: | ---: |")
    print(f"| Right agent | {right / len(asked):.0%} | {ours.get('accuracy', 0):.0%} |")
    print(f"| Time for each | {spent / len(asked) * 1000:.0f} ms | {ours.get('milliseconds', 0)} ms |")
    print(f"| Cost of 1,000 picks | ${cost / len(asked) * 1000:.2f} | $0.00 for each, its service sleeps when idle |")


if __name__ == "__main__":
    main()
