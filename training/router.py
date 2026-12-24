"""Fine-tune a small BERT model that picks the right agent for a question, and promote it if it is better.

  pip install -r training/requirements.txt && python -m training.router          a few minutes on a normal processor
  python -m training.router --tiny     a toy model with no download, only to try the steps. It is never promoted

  python -m training.router --out FOLDER         train somewhere else, such as on Google, and only write the files
  python -m training.router --register FOLDER    take over a model that was trained there

A promoted model is written to models/router/v1, v2 and so on. That folder stays out of Git, because the file
is large and goes to a private bucket. Git keeps services/router/champion.json: the version, its scores and
its fingerprint.
"""
import argparse
import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from random import Random

from services.router import facts

NAME = "railway-router"
BASE = "distilbert/distilbert-base-multilingual-cased"  # Apache 2.0, reads Hindi and English
DATA = Path(__file__).with_name("data")
HINDI = {"Delhi": "दिल्ली", "Mumbai": "मुंबई", "Kolkata": "कोलकाता", "Chennai": "चेन्नई", "Patna": "पटना", "Lucknow": "लखनऊ",
         "Kanpur": "कानपुर", "Varanasi": "वाराणसी", "Jaipur": "जयपुर", "Bhopal": "भोपाल", "Nagpur": "नागपुर", "Pune": "पुणे"}
LEAST_ACCURACY = 0.85


def read(name: str) -> list[tuple[str, str]]:
    """The questions as they were written, each with its label."""
    rows, label = [], ""
    for line in (DATA / name).read_text(encoding="utf8").splitlines():
        if line.startswith("["):
            label = line.strip("[]")
        elif line and not line.startswith("#"):
            rows.append((label, line))
    return rows


def fill(text: str, rnd: Random) -> str:
    """Put made-up numbers, places and dates in the places left open."""
    a, b = rnd.sample(list(HINDI), 2)
    if re.search(r"[\u0900-\u097f]", text) and rnd.random() < 0.8:
        a, b = HINDI[a], HINDI[b]
    kind = rnd.choice(["sleeper", "3A", "2A", "1A", "AC 3 tier", "first class"])
    return (text.replace("{pnr}", str(rnd.randint(2000, 9999))).replace("{train}", str(rnd.randint(12001, 19999)))
            .replace("{ticket}", str(rnd.randint(10001, 99999))).replace("{complaint}", f"C{rnd.randint(1001, 2999)}")
            .replace("{date}", f"2027-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}")
            .replace("{from}", a).replace("{to}", b).replace("{class}", kind))


def questions(name: str, times: int, seed: int) -> list[tuple[str, str]]:
    rnd = Random(seed)  # noqa: S311  the same questions each time, nothing secret
    return [(label, fill(text, rnd)) for _ in range(times) for label, text in read(name)]


def train(base: str, rows: list[tuple[str, str]], rounds: int, tiny: bool):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

    torch.manual_seed(2027)
    if tiny:
        tokenizer, network = _toy([text for _, text in rows])
    else:
        tokenizer = AutoTokenizer.from_pretrained(base)
        network = AutoModelForSequenceClassification.from_pretrained(base, num_labels=len(facts.LABELS))
    speed = 3e-3 if tiny else 5e-5
    steps = rounds * -(-len(rows) // 16)
    optimizer = torch.optim.AdamW(network.parameters(), lr=speed, weight_decay=0.01)
    schedule = get_linear_schedule_with_warmup(optimizer, steps // 10, steps)
    network.train()
    for turn in range(rounds):
        order, total = torch.randperm(len(rows)).tolist(), 0.0
        for start in range(0, len(rows), 16):
            batch = [rows[i] for i in order[start:start + 16]]
            given = tokenizer([t for _, t in batch], padding=True, truncation=True, max_length=facts.MAX_TOKENS,
                              return_tensors="pt", return_token_type_ids=False)
            loss = network(**given, labels=torch.tensor([facts.LABELS.index(label) for label, _ in batch])).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(network.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad()
            total += loss.item() * len(batch)
        print(f"round {turn + 1} of {rounds}: loss {total / len(rows):.3f}", flush=True)
    return tokenizer, network.eval()


def _toy(texts: list[str]):
    from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, trainers
    from transformers import DistilBertConfig, DistilBertForSequenceClassification, PreTrainedTokenizerFast

    unknown, filler = "[UNK]", "[PAD]"
    words = Tokenizer(models.WordPiece(unk_token=unknown))
    words.normalizer, words.pre_tokenizer = normalizers.Lowercase(), pre_tokenizers.BertPreTokenizer()
    words.train_from_iterator(texts, trainers.WordPieceTrainer(vocab_size=1500, special_tokens=[filler, unknown]))
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=words, pad_token=filler, unk_token=unknown)
    config = DistilBertConfig(vocab_size=words.get_vocab_size(), dim=64, hidden_dim=128, n_layers=2, n_heads=4,
                              max_position_embeddings=facts.MAX_TOKENS, num_labels=len(facts.LABELS))
    return tokenizer, DistilBertForSequenceClassification(config)


def export(tokenizer, network, folder: Path) -> None:
    """Write the model in a form that runs without PyTorch, with small whole numbers in place of long ones."""
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic

    given = tokenizer(["PNR 2342", "a longer question here"], padding=True, return_tensors="pt", return_token_type_ids=False)
    network.config.return_dict = False
    with tempfile.TemporaryDirectory() as large:
        whole = Path(large, "whole.onnx")
        torch.onnx.export(network, (given["input_ids"], given["attention_mask"]), whole, dynamo=False, opset_version=17,
                          input_names=["input_ids", "attention_mask"], output_names=["scores"],
                          dynamic_axes={n: {0: "questions", 1: "words"} for n in ("input_ids", "attention_mask")})
        quantize_dynamic(whole, folder / "model.onnx", weight_type=QuantType.QInt8)
    tokenizer.backend_tokenizer.save(str(folder / "tokenizer.json"))


def scores(folder: Path, rows: list[tuple[str, str]]) -> dict[str, float]:
    """Test the finished file exactly as the service runs it."""
    from services.router.model import Router

    router = Router(folder)
    began, answers = time.perf_counter(), [router.pick(text) for _, text in rows]
    spent = (time.perf_counter() - began) / len(rows) * 1000
    right = [a["agent"] == label for a, (label, _) in zip(answers, rows, strict=True)]
    sure = [a["sure"] for a in answers]
    acted = [ok for ok, s, a in zip(right, sure, answers, strict=True) if s and a["agent"] != facts.GEMINI]
    return {"accuracy": round(sum(right) / len(right), 3), "questions": len(rows),
            "decides_itself": round(len(acted) / len(rows), 3),
            "right_when_it_decides": round(sum(acted) / len(acted), 3) if acted else 0.0,
            "milliseconds": round(spent, 1), "megabytes": round((folder / "model.onnx").stat().st_size / 1e6)}


def fingerprint(folder: Path) -> dict[str, str]:
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in facts.FILES}


def copy(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in (*facts.FILES, "settings.json"):
        shutil.copyfile(source / name, target / name)


def register(folder: Path, least: float = LEAST_ACCURACY, name: str = NAME) -> None:
    """Test the model once more here, keep it in MLflow, and promote it when it beats the one in use."""
    from . import registry

    measured = scores(folder, questions("router_test.txt", 1, 2))
    settings = json.loads((folder / "settings.json").read_text(encoding="utf8"))
    print(json.dumps(measured, indent=2))
    version, promoted = registry.record(name, settings, measured, folder, "accuracy", least)
    if promoted:
        copy(folder, Path("models/router") / f"v{version}")
        facts.CHAMPION.write_text(json.dumps({
            "version": f"{name} v{version}", "folder": f"v{version}", "base": settings["base"], "test": measured,
            "fingerprint": fingerprint(folder)}, indent=2) + "\n", encoding="utf8")
    print(f"{name} v{version}: {f'promoted, and written to models/router/v{version}' if promoted else 'kept, but not promoted'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--tiny", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--register", type=Path)
    args = parser.parse_args()
    if args.register:
        return register(args.register)
    seen = questions("router_train.txt", 4, 1)
    began = time.perf_counter()
    tokenizer, network = train(args.base, seen, args.rounds, args.tiny)
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        export(tokenizer, network, folder)
        (folder / "settings.json").write_text(json.dumps({
            "base": "toy" if args.tiny else args.base, "rounds": args.rounds, "trained_on": len(seen),
            "written_questions": len(read("router_train.txt")),
            "training_minutes": round((time.perf_counter() - began) / 60, 1)}, indent=2), encoding="utf8")
        if args.out:
            copy(folder, args.out)
            print(json.dumps(scores(folder, questions("router_test.txt", 1, 2)), indent=2))
        elif args.tiny:
            register(folder, least=2, name=f"{NAME}-toy")  # more than any score, so a toy never wins
        else:
            register(folder)
    return None


if __name__ == "__main__":
    main()
