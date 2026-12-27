import json
import re
from datetime import date, datetime, time, timedelta

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import AcademicRecord, AnomalyAlert, AuditLog
from routes.decorators import role_required
from services.ai_analytics import build_demo_signals

alerts_blueprint = Blueprint("alerts", __name__)


@alerts_blueprint.route("/alerts")
@login_required
@role_required("administrator")
def alerts_page():
    return render_template("alerts.html")


@alerts_blueprint.route("/api/alerts")
@login_required
@role_required("administrator")
def alerts_list():
    try:
        query = db.session.query(AnomalyAlert)
        start = _filter_date(request.args.get("from"), "from")
        end = _filter_date(request.args.get("to"), "to", end=True)
        if start is not None and end is not None and start >= end:
            return jsonify(error="The start date must be on or before the end date."), 400
        if start is not None:
            query = query.filter(AnomalyAlert.detected_at >= start)
        if end is not None:
            query = query.filter(AnomalyAlert.detected_at < end)
        alerts = query.order_by(
            AnomalyAlert.detected_at.desc(),
            AnomalyAlert.alert_id.desc(),
        ).all()
        signals, _ = build_demo_signals()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load anomaly alerts (%s).",
            type(error).__name__,
        )
        return jsonify(error="Alerts could not be loaded."), 500

    risk_filter = request.args.get("risk_level", "").strip().upper()
    if risk_filter and risk_filter not in {"LOW", "MEDIUM", "HIGH"}:
        return jsonify(error="risk_level must be LOW, MEDIUM, or HIGH."), 400

    results = []

    for alert in alerts:
        status = alert.status.casefold()
        event_type = alert.event_type.upper()
        event_signal = signals.get((event_type, alert.event_id), {})
        reason = alert.description
        risk_score = event_signal.get("risk_score", 0.0)
        risk_level = _risk_level(risk_score)
        try:
            details = json.loads(alert.description)
        except (TypeError, json.JSONDecodeError):
            details = None
        if isinstance(details, dict) and details.get("source") == "IsolationForest":
            reason = details["reason"]
            risk_score = details["risk_score"]
            risk_level = details["risk_level"]
        if risk_filter and risk_level != risk_filter:
            continue
        results.append(
            {
                "alert_id": alert.alert_id,
                "detected_at": alert.detected_at.isoformat(timespec="seconds"),
                "type": alert.anomaly_type,
                "event_type": event_type,
                "event_id": alert.event_id,
                "record_id": alert.event_id if event_type == "RECORD" else None,
                "risk_score": round(risk_score, 2),
                "risk_level": risk_level,
                "reason": reason,
                "status": status,
            }
        )

    status_counts = {"open": 0, "reviewed": 0, "dismissed": 0}
    for alert in results:
        if alert["status"] in status_counts:
            status_counts[alert["status"]] += 1
    return jsonify(stats=status_counts, alerts=results)


def _filter_date(value, field_name, end=False):
    if value is None or value == "":
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.")
    parsed = date.fromisoformat(value)
    boundary = datetime.combine(parsed, time.min)
    return boundary + timedelta(days=1) if end else boundary


def _risk_level(score):
    if score >= 0.75:
        return "HIGH"
    if score >= 0.55:
        return "MEDIUM"
    return "LOW"


def _update_alert(alert_id, status):
    try:
        alert = (
            db.session.query(AnomalyAlert)
            .filter_by(alert_id=alert_id)
            .with_for_update()
            .one_or_none()
        )
        if alert is None:
            db.session.rollback()
            return jsonify(error="Alert not found."), 404
        if alert.status.casefold() != "open":
            db.session.rollback()
            return jsonify(error="Only open alerts can be updated."), 409

        alert.status = status
        alert.reviewed_by = current_user.user_id
        record_id = (
            alert.event_id
            if alert.event_type.upper() == "RECORD"
            and db.session.get(AcademicRecord, alert.event_id) is not None
            else None
        )
        db.session.add(
            AuditLog(
                user_id=current_user.user_id,
                record_id=record_id,
                action=(
                    "AI_ALERT_REVIEWED"
                    if status == "reviewed"
                    else "AI_ALERT_DISMISSED"
                ),
                outcome="SUCCESS",
                details=json.dumps(
                    {
                        "alert_id": alert.alert_id,
                        "event_type": alert.event_type,
                        "event_id": alert.event_id,
                        "anomaly_type": alert.anomaly_type,
                    },
                    sort_keys=True,
                ),
            )
        )
        db.session.commit()
        return jsonify(alert_id=alert.alert_id, status=status)
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not update anomaly alert (%s).",
            type(error).__name__,
        )
        return jsonify(error="The alert could not be updated."), 500


@alerts_blueprint.route("/api/alerts/<int:alert_id>/review", methods=["POST"])
@login_required
@role_required("administrator")
def review_alert(alert_id):
    return _update_alert(alert_id, "reviewed")


@alerts_blueprint.route("/api/alerts/<int:alert_id>/dismiss", methods=["POST"])
@login_required
@role_required("administrator")
def dismiss_alert(alert_id):
    return _update_alert(alert_id, "dismissed")
