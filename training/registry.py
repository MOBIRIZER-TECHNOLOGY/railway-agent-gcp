"""Remembers each training run and each model version in MLflow, and decides which version may be used.

It writes to one file on your own computer, mlflow.db. Look at it with:
  mlflow ui --backend-store-uri sqlite:///mlflow.db     then open http://localhost:5000
MLFLOW_TRACKING_URI sends the same records to a shared MLflow server, such as the one inside Databricks.
"""
import contextlib
import os
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")  # nothing about your runs leaves the computer

import mlflow
from mlflow.exceptions import MlflowException

CHAMPION = "champion"  # the name tag of the version in use


def record(name: str, params: dict, scores: dict, files: Path, decides: str, least: float) -> tuple[str, bool]:
    """Keep this run, register its model, and make it the champion when it scores better than the present one.

    `decides` is the score to compare, where more is better. Below `least`, no model is ever promoted.
    """
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment(name)
    client = mlflow.MlflowClient()
    with mlflow.start_run() as run:
        mlflow.log_params(params)
        mlflow.log_metrics(scores)
        mlflow.log_artifacts(str(files), "model")
    with contextlib.suppress(MlflowException):  # it may exist already
        client.create_registered_model(name)
    version = client.create_model_version(name, f"{run.info.artifact_uri}/model", run.info.run_id).version
    try:
        present = client.get_model_version_by_alias(name, CHAMPION)
        to_beat = client.get_run(present.run_id).data.metrics[decides]
    except MlflowException:
        to_beat = float("-inf")
    promoted = scores[decides] >= least and scores[decides] > to_beat
    if promoted:
        client.set_registered_model_alias(name, CHAMPION, version)
    client.set_model_version_tag(name, version, "decision", "promoted" if promoted else "not better")
    return str(version), promoted
