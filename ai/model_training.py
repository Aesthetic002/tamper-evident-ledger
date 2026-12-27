import hashlib
import hmac
import io
import os
import tempfile
from datetime import datetime, timezone

import joblib
from flask import current_app
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ai.feature_engineering import (
    FEATURE_COLUMNS,
    VERIFIER_FEATURE_COLUMNS,
)

_MODEL_FEATURES = {
    "records": FEATURE_COLUMNS,
    "verifications": VERIFIER_FEATURE_COLUMNS,
}
# An event is flagged when its Isolation Forest anomaly score (0 to 1) is above
# the threshold. A fixed score is used instead of a fixed share of events
# (``contamination``) because a share always flags that many events, however
# normal they are. Verifier windows are nearly all identical, so that model
# trains on every window.
_MODEL_SETTINGS = {
    "records": {"max_samples": "auto", "score_threshold": 0.54},
    "verifications": {"max_samples": 1.0, "score_threshold": 0.70},
}
# Increase when features or settings change, so older saved models are retrained.
MODEL_VERSION = 2
MAX_MODEL_ARTIFACT_BYTES = 100 * 1024 * 1024


def model_artifact_path(model_name="records"):
    if model_name not in _MODEL_FEATURES:
        raise ValueError("Unsupported Isolation Forest model type.")
    configured_path = current_app.config.get("ANOMALY_MODEL_PATH")
    if configured_path:
        if model_name == "verifications":
            root, extension = os.path.splitext(configured_path)
            configured_path = f"{root}.verifications{extension}"
        if not os.path.isabs(configured_path):
            configured_path = os.path.join(current_app.root_path, configured_path)
        return os.path.abspath(configured_path)
    artifact_name = (
        "academic_isolation_forest.joblib"
        if model_name == "records"
        else "verifier_isolation_forest.joblib"
    )
    return os.path.join(
        current_app.root_path,
        "ai",
        "model_artifacts",
        artifact_name,
    )


def _signature_path(path):
    return f"{path}.sig"


def _artifact_signature(payload):
    secret_key = current_app.config.get("SECRET_KEY")
    if not isinstance(secret_key, str) or not secret_key:
        raise RuntimeError("A configured application secret is required.")
    return hmac.new(
        secret_key.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()


def save_model_artifact(artifact, model_name="records"):
    """Atomically save a model with a secret-key signature before loading."""
    path = model_artifact_path(model_name)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    payload_buffer = io.BytesIO()
    joblib.dump(artifact, payload_buffer)
    payload = payload_buffer.getvalue()
    signature = _artifact_signature(payload).encode("ascii")
    temp_paths = []
    try:
        for data in (payload, signature):
            with tempfile.NamedTemporaryFile(
                dir=directory,
                prefix=".model-",
                delete=False,
            ) as temp_file:
                temp_file.write(data)
                temp_paths.append(temp_file.name)
        os.replace(temp_paths[0], path)
        os.replace(temp_paths[1], _signature_path(path))
    finally:
        for temp_path in temp_paths:
            if os.path.exists(temp_path):
                os.remove(temp_path)
    return path


def load_model_artifact(model_name="records"):
    path = model_artifact_path(model_name)
    signature_path = _signature_path(path)
    if not os.path.isfile(path) or not os.path.isfile(signature_path):
        return None
    if os.path.getsize(path) > MAX_MODEL_ARTIFACT_BYTES:
        raise ValueError("The saved AI model exceeds the supported size.")

    with open(path, "rb") as artifact_file:
        payload = artifact_file.read()
    with open(signature_path, "rb") as signature_file:
        stored_signature = signature_file.read(129).strip()
    expected_signature = _artifact_signature(payload).encode("ascii")
    if not hmac.compare_digest(stored_signature, expected_signature):
        raise ValueError("The saved AI model signature is invalid.")

    artifact = joblib.load(io.BytesIO(payload))
    if not isinstance(artifact, dict) or artifact.get("model_name") != model_name:
        raise ValueError("The saved AI model has an unsupported format.")
    if artifact.get("model_version") != MODEL_VERSION:
        return None
    if (
        artifact.get("feature_columns") != _MODEL_FEATURES[model_name]
        or "pipeline" not in artifact
    ):
        raise ValueError("The saved AI model has an unsupported format.")
    return artifact


def train_model(
    feature_frame,
    feature_columns=FEATURE_COLUMNS,
    model_name="records",
):
    if model_name not in _MODEL_FEATURES or list(feature_columns) != _MODEL_FEATURES[model_name]:
        raise ValueError("Feature columns do not match the selected model type.")
    if feature_frame.empty:
        raise ValueError("At least one academic record is required for training.")

    settings = _MODEL_SETTINGS[model_name]
    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "isolation_forest",
                IsolationForest(
                    n_estimators=200,
                    max_samples=settings["max_samples"],
                    contamination="auto",
                    random_state=42,
                    n_jobs=1,
                ),
            ),
        ]
    )
    pipeline.fit(feature_frame[list(feature_columns)])
    pipeline.named_steps["isolation_forest"].offset_ = -settings["score_threshold"]
    trained_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    artifact = {
        "pipeline": pipeline,
        "model_name": model_name,
        "model_version": MODEL_VERSION,
        "feature_columns": list(feature_columns),
        "trained_at": trained_at,
        "training_rows": int(len(feature_frame)),
    }
    save_model_artifact(artifact, model_name)
    return artifact
