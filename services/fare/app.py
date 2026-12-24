"""The fare model as a small web service. Cloud Run lets only the railway app's own account in."""
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from . import model

app = FastAPI(title="Fare model", docs_url=None, redoc_url=None, openapi_url=None)
trained = model.load()


class Trip(BaseModel):
    km: float = Field(gt=0, le=5000)
    travel_class: Literal["sleeper", "3A", "2A", "1A"]
    days_before: int = Field(ge=0, le=365)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": trained["version"], "test": trained["test"]}


@app.post("/predict")
def predict(trip: Trip) -> dict:
    return {"fare": model.predict(trained, trip.km, trip.travel_class, trip.days_before), "model": trained["version"]}
