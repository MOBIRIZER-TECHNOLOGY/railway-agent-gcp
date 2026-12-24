"""The router as a small web service. Cloud Run lets only the railway app's own account in.

The model file is not in the container. It sits in a private bucket, which Cloud Run shows as the folder MODEL_FOLDER.
"""
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import facts, model

app = FastAPI(title="Router", docs_url=None, redoc_url=None, openapi_url=None)
chosen = facts.champion()
folder = Path(os.getenv("MODEL_FOLDER", "models/router")) / (chosen["folder"] if chosen else "")
# With MODEL_FOLDER set, a missing or changed model stops the start, and Cloud Run keeps the version before it.
router = model.Router(folder, chosen["fingerprint"]) if chosen and ("MODEL_FOLDER" in os.environ or folder.exists()) else None


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": chosen["version"] if router else "none", "test": chosen["test"] if router else {}}


@app.post("/route")
def route(question: Question) -> dict:
    if not router:
        raise HTTPException(503, "There is no model here yet.")
    began = time.perf_counter()
    answer = router.pick(question.text)
    return {**answer, "milliseconds": round((time.perf_counter() - began) * 1000, 1), "model": chosen["version"]}
