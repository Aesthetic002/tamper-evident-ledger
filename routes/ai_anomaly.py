import json

from flask import Blueprint, current_app, jsonify, render_template
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from ai.anomaly_detector import detect_anomalies, retrain_model
from ai.model_training import load_model_artifact
from extensions import db
from models import AcademicRecord, AnomalyAlert, AuditLog
from routes.decorators import role_required

ai_anomaly_blueprint = Blueprint("ai_anomaly", __name__)


@ai_anomaly_blueprint.route("/ai/dashboard")
@login_required
@role_required("administrator")
def ai_dashboard_page():
    return render_template("ai_dashboard.html")


@ai_anomaly_blueprint.route("/anomaly-alerts")
@login_required
@role_required("administrator", "faculty")
def anomaly_alerts_page():
    return render_template("anomaly_alerts.html")


@ai_anomaly_blueprint.route("/api/ai/anomalies")
@login_required
@role_required("administrator", "faculty")
def list_ai_anomalies():
    role_name = current_user.role.role_name.strip().casefold()
    query = (
        db.session.query(AnomalyAlert)
        .order_by(AnomalyAlert.detected_at.desc(), AnomalyAlert.alert_id.desc())
    )
    if role_name == "faculty":
        query = query.join(
            AcademicRecord,
            AcademicRecord.record_id == AnomalyAlert.event_id,
        ).filter(
            AnomalyAlert.event_type == "RECORD",
            AcademicRecord.created_by == current_user.user_id,
        )

    try:
        alerts = query.all()
        record_query = db.session.query(AcademicRecord)
        if role_name == "faculty":
            record_query = record_query.filter_by(created_by=current_user.user_id)
        records_analyzed = record_query.count()
        artifact = load_model_artifact() if role_name == "administrator" else None
        verifier_artifact = (
            load_model_artifact("verifications")
            if role_name == "administrator"
            else None
        )
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load AI anomaly dashboard data (%s).",
            type(error).__name__,
        )
        return jsonify(error="AI anomaly dashboard data could not be loaded."), 500

    results = []
    for alert in alerts:
        try:
            details = json.loads(alert.description)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(details, dict) or details.get("source") != "IsolationForest":
            continue
        results.append(
            {
                "alert_id": alert.alert_id,
                "event_type": alert.event_type.upper(),
                "event_id": alert.event_id,
                "record_id": (
                    alert.event_id
                    if alert.event_type.upper() == "RECORD"
                    else None
                ),
                "anomaly_type": alert.anomaly_type,
                "risk_score": details["risk_score"],
                "risk_level": details["risk_level"],
                "reason": details["reason"],
                "detected_at": alert.detected_at.isoformat(timespec="seconds"),
                "status": alert.status,
            }
        )

    return jsonify(
        alerts=results,
        total_alerts=len(results),
        records_analyzed=records_analyzed,
        risk_levels={
            level: sum(1 for alert in results if alert["risk_level"] == level)
            for level in ("HIGH", "MEDIUM", "LOW")
        },
        model_status=(
            "TRAINED" if artifact is not None else "NOT TRAINED"
        ) if role_name == "administrator" else None,
        last_training_time=artifact["trained_at"] if artifact else None,
        verifier_model_status=(
            "TRAINED" if verifier_artifact is not None else "NOT TRAINED"
        ) if role_name == "administrator" else None,
        verifier_last_training_time=(
            verifier_artifact["trained_at"] if verifier_artifact else None
        ),
    )


def _record_failure(action, error):
    db.session.rollback()
    try:
        db.session.add(
            AuditLog(
                user_id=current_user.user_id,
                record_id=None,
                action=action,
                outcome="FAILURE",
                details=json.dumps(
                    {"error_type": type(error).__name__},
                    sort_keys=True,
                ),
            )
        )
        db.session.commit()
    except SQLAlchemyError as audit_error:
        db.session.rollback()
        current_app.logger.error(
            "Could not append %s failure audit (%s); original error was %s.",
            action,
            type(audit_error).__name__,
            type(error).__name__,
        )


@ai_anomaly_blueprint.route(
    "/api/ai/anomalies/detect",
    methods=["POST"],
)
@login_required
@role_required("administrator")
def run_ai_detection():
    try:
        result = detect_anomalies(current_user.user_id)
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        _record_failure("AI_ANOMALY_DETECTION", error)
        current_app.logger.error(
            "AI anomaly detection failed (%s).",
            type(error).__name__,
        )
        return jsonify(error="AI anomaly detection could not be completed."), 500
    return jsonify(result)


@ai_anomaly_blueprint.route(
    "/api/ai/model/retrain",
    methods=["POST"],
)
@login_required
@role_required("administrator")
def retrain_ai_model():
    try:
        result = retrain_model(current_user.user_id)
    except (OSError, RuntimeError, ValueError, SQLAlchemyError) as error:
        _record_failure("AI_MODEL_TRAINING", error)
        current_app.logger.error(
            "AI model training failed (%s).",
            type(error).__name__,
        )
        return jsonify(error="AI model training could not be completed."), 500
    return jsonify(result)
