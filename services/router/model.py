"""Runs the fine-tuned BERT model on a normal processor, without PyTorch."""
import hashlib
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from .facts import LABELS, MAX_TOKENS, SURE_FROM


class Router:
    def __init__(self, folder: Path, expected: dict[str, str] | None = None):
        """`expected` holds the fingerprints from champion.json, so no other file can take the model's place."""
        for name, wanted in (expected or {}).items():
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != wanted:
                raise ValueError(f"{name} is not the version in champion.json")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.network = onnxruntime.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])

    def pick(self, text: str) -> dict:
        read = self.tokenizer.encode(text)
        given = {"input_ids": np.array([read.ids], np.int64), "attention_mask": np.array([read.attention_mask], np.int64)}
        raw = self.network.run(None, given)[0][0]
        chances = np.exp(raw - raw.max())
        chances /= chances.sum()
        best = int(chances.argmax())
        return {"agent": LABELS[best], "chance": round(float(chances[best]), 3), "sure": bool(chances[best] >= SURE_FROM)}
