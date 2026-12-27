import json
from datetime import datetime, timezone

from extensions import db
from models import AcademicRecord, AnomalyAlert, AuditLog, VerificationLog
from ai.feature_engineering import (
    FEATURE_COLUMNS,
    VERIFIER_FEATURE_COLUMNS,
    build_record_features,
    build_verification_features,
)
from ai.model_training import load_model_artifact, train_model
from ai.prediction import predict_anomalies


def _records():
    return (
        db.session.query(AcademicRecord)
        .order_by(AcademicRecord.created_at, AcademicRecord.record_id)
        .all()
    )


def _verifications():
    return (
        db.session.query(VerificationLog)
        .order_by(
            VerificationLog.verification_time,
            VerificationLog.verification_id,
        )
        .all()
    )


def _explanation(features):
    supporting_signals = []
    if features["hours_outside_working_day"] > 0:
        supporting_signals.append(
            f"created at an unusual hour ({int(features['hour_of_day']):02d}:00)"
        )
    if features["is_correction"] and features["correction_delta"] >= 25:
        supporting_signals.append(
            f"correction changed marks by {int(features['correction_delta'])} points"
        )
    if (
        features["marks"] >= 95
        and features["marks_delta"] >= 20
    ):
        supporting_signals.append(
            "marks are substantially above the student's prior median"
        )
    if features["faculty_records_last_60_minutes"] >= 20:
        supporting_signals.append(
            "many records were created by the same faculty account within 60 minutes"
        )
    if not supporting_signals:
        supporting_signals.append(
            "the combined record features differ from common training patterns"
        )
    return (
        "Isolation Forest advisory: "
        + "; ".join(supporting_signals)
        + ". This warning is not proof of fraud or tampering and requires human review."
    )


def _category(features):
    if features["faculty_records_last_60_minutes"] >= 20:
        return "BULK_RECORD_ACTIVITY"
    if features["is_correction"] and features["correction_delta"] >= 25:
        return "LARGE_MARKS_CORRECTION"
    if features["hours_outside_working_day"] > 0:
        return "UNUSUAL_RECORD_TIME"
    if features["marks"] >= 95 and features["marks_delta"] >= 20:
        return "UNUSUAL_MARKS"
    return "MULTIVARIATE_RECORD_ANOMALY"


def _append_model_training_audit(user_id, artifact, model_name, trigger=None):
    details = {
        "feature_count": len(artifact["feature_columns"]),
        "training_rows": artifact["training_rows"],
        "trained_at": artifact["trained_at"],
        "model": "IsolationForest",
        "model_name": model_name,
    }
    if trigger:
        details["trigger"] = trigger
    _append_audit(
        user_id,
        "AI_MODEL_TRAINING",
        "SUCCESS",
        details,
    )


def _append_audit(user_id, action, outcome, details):
    db.session.add(
        AuditLog(
            user_id=user_id,
            record_id=None,
            action=action,
            outcome=outcome,
            action_time=datetime.now(timezone.utc).replace(tzinfo=None),
            details=json.dumps(details, sort_keys=True),
        )
    )


def score_with_saved_models(records, verifications):
    """Score events with the saved models without training or writing anything.

    Each value is None when that model has not been trained. Otherwise it maps
    an (event_type, event_id) key to the model's risk score and prediction.
    """
    scores = {"records": None, "verifications": None}

    artifact = load_model_artifact("records")
    if artifact is not None:
        scores["records"] = {
            ("RECORD", prediction["event_id"]): {
                "risk_score": prediction["risk_score"],
                "is_anomaly": prediction["is_anomaly"],
            }
            for prediction in predict_anomalies(
                build_record_features(records),
                artifact,
            )
        }

    artifact = load_model_artifact("verifications")
    if artifact is not None:
        verifier_features = build_verification_features(verifications)
        event_ids_by_window = dict(
            zip(verifier_features["window_id"], verifier_features["event_ids"])
        )
        scores["verifications"] = {
            ("VERIFICATION", event_id): {
                "risk_score": prediction["risk_score"],
                "is_anomaly": prediction["is_anomaly"],
            }
            for prediction in predict_anomalies(verifier_features, artifact)
            for event_id in event_ids_by_window[prediction["event_id"]]
        }

    return scores


def retrain_model(user_id):
    records = _records()
    record_features = build_record_features(records)
    verifications = _verifications()
    verifier_features = build_verification_features(verifications)
    try:
        models = {}
        if not record_features.empty:
            artifact = train_model(record_features)
            models["records"] = {
                "feature_count": len(artifact["feature_columns"]),
                "training_rows": artifact["training_rows"],
                "trained_at": artifact["trained_at"],
            }
        if not verifier_features.empty:
            artifact = train_model(
                verifier_features,
                feature_columns=VERIFIER_FEATURE_COLUMNS,
                model_name="verifications",
            )
            models["verifications"] = {
                "feature_count": len(artifact["feature_columns"]),
                "training_rows": artifact["training_rows"],
                "trained_at": artifact["trained_at"],
            }
        if not models:
            raise ValueError("No academic or verification activity is available.")
    except (OSError, RuntimeError, ValueError):
        db.session.rollback()
        raise

    details = {
        "models": models,
        "total_records": len(records),
        "verification_windows": len(verifier_features),
        "model": "IsolationForest",
    }
    _append_audit(
        user_id,
        "AI_MODEL_TRAINING",
        "SUCCESS",
        details,
    )
    db.session.commit()
    return details


def detect_anomalies(user_id):
    records = _records()
    record_features = build_record_features(records)
    verifications = _verifications()
    verifier_features = build_verification_features(verifications)
    if record_features.empty and verifier_features.empty:
        details = {
            "total_records_analyzed": 0,
            "verification_windows_analyzed": 0,
            "anomalies_detected": 0,
            "new_alerts": 0,
        }
        _append_audit(user_id, "AI_ANOMALY_DETECTION", "SUCCESS", details)
        db.session.commit()
        return details

    prediction_sets = []
    for model_name, feature_frame, feature_columns in (
        ("records", record_features, FEATURE_COLUMNS),
        ("verifications", verifier_features, VERIFIER_FEATURE_COLUMNS),
    ):
        if feature_frame.empty:
            continue
        artifact = load_model_artifact(model_name)
        if artifact is None:
            try:
                artifact = train_model(
                    feature_frame,
                    feature_columns=feature_columns,
                    model_name=model_name,
                )
            except (OSError, RuntimeError, ValueError) as error:
                db.session.rollback()
                _append_audit(
                    user_id,
                    "AI_MODEL_TRAINING",
                    "FAILURE",
                    {
                        "model_name": model_name,
                        "error_type": type(error).__name__,
                    },
                )
                db.session.commit()
                raise
            _append_model_training_audit(
                user_id,
                artifact,
                model_name,
                trigger="initial anomaly detection",
            )
        prediction_sets.append(
            {
                "model_name": model_name,
                "artifact": artifact,
                "predictions": predict_anomalies(feature_frame, artifact),
            }
        )

    records_by_id = {record.record_id: record for record in records}
    verification_windows = {
        int(row["window_id"]): row
        for row in verifier_features.to_dict(orient="records")
    }
    existing = {
        (alert.event_type.upper(), alert.event_id, alert.anomaly_type)
        for alert in db.session.query(AnomalyAlert).all()
    }
    new_alerts = []
    anomalous_event_count = 0
    trained_at_values = []
    for prediction_set in prediction_sets:
        model_name = prediction_set["model_name"]
        artifact = prediction_set["artifact"]
        trained_at_values.append(artifact["trained_at"])
        for prediction in prediction_set["predictions"]:
            if not prediction["is_anomaly"]:
                continue
            anomalous_event_count += 1
            if model_name == "records":
                event_type = "RECORD"
                event_id = prediction["event_id"]
                category = _category(prediction["features"])
                record = records_by_id[event_id]
                explanation = _explanation(prediction["features"])
                alert_data = {
                    "record_id": event_id,
                    "student_id": record.student_id,
                }
            else:
                window = verification_windows[prediction["event_id"]]
                event_type = "VERIFICATION"
                category = "UNUSUAL_VERIFIER_ACTIVITY"
                explanation = (
                    "Isolation Forest advisory: "
                    f"{int(window['lookups'])} verification attempts, including "
                    f"{int(window['failed_lookups'])} non-valid results, occurred "
                    "for this verifier in a ten-minute window. Human review is required."
                )
                alert_data = {"record_id": None}

            for event_id in (
                [prediction["event_id"]]
                if model_name == "records"
                else window["event_ids"]
            ):
                if (event_type, event_id, category) in existing:
                    continue
                db.session.add(
                    AnomalyAlert(
                        event_type=event_type,
                        event_id=event_id,
                        anomaly_type=category,
                        description=json.dumps(
                            {
                                "source": "IsolationForest",
                                "risk_score": prediction["risk_score"],
                                "risk_level": prediction["risk_level"],
                                "reason": explanation,
                            },
                            sort_keys=True,
                        ),
                        detected_at=datetime.now(timezone.utc).replace(tzinfo=None),
                        status="open",
                    )
                )
                existing.add((event_type, event_id, category))
                new_alerts.append(
                    {
                        **alert_data,
                        "event_type": event_type,
                        "event_id": event_id,
                        "anomaly_type": category,
                        "risk_score": prediction["risk_score"],
                        "risk_level": prediction["risk_level"],
                        "reason": explanation,
                    }
                )

    details = {
        "total_records_analyzed": len(records),
        "verification_windows_analyzed": len(verifier_features),
        "anomalies_detected": anomalous_event_count,
        "new_alerts": len(new_alerts),
        "model_trained_at": max(trained_at_values) if trained_at_values else None,
        "model": "IsolationForest",
    }
    _append_audit(user_id, "AI_ANOMALY_DETECTION", "SUCCESS", details)
    db.session.commit()
    return {**details, "alerts": new_alerts}
