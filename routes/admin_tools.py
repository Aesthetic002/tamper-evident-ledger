import math
import re
from datetime import date, datetime, time, timedelta

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import AuditLog, Role, UserAccount, VerificationLog
from routes.decorators import role_required

admin_tools_blueprint = Blueprint("admin_tools", __name__)


@admin_tools_blueprint.route("/assistant")
@login_required
@role_required("administrator")
def audit_assistant_page():
    return render_template("assistant.html")


@admin_tools_blueprint.route("/logs")
@login_required
@role_required("administrator")
def logs_page():
    return render_template("logs.html")


def _positive_integer(value, field_name):
    if value is None:
        return None
    if re.fullmatch(r"[0-9]+", value) is None or int(value) < 1:
        raise ValueError(f"{field_name} must be a positive integer.")
    return int(value)


def _date_bound(value, field_name, end=False):
    if value is None:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field_name} is not a valid date.") from error
    boundary = datetime.combine(parsed, time.min)
    return boundary + timedelta(days=1) if end else boundary


def _pagination():
    page = _positive_integer(request.args.get("page", "1"), "page")
    page_size = _positive_integer(
        request.args.get("page_size", "50"),
        "page_size",
    )
    if page_size > 200:
        raise ValueError("page_size must be 200 or fewer.")
    return page, page_size


def _date_filters(query, column):
    start = _date_bound(request.args.get("from"), "from")
    end = _date_bound(request.args.get("to"), "to", end=True)
    if start is not None and end is not None and start >= end:
        raise ValueError("The from date must be on or before the to date.")
    if start is not None:
        query = query.filter(column >= start)
    if end is not None:
        query = query.filter(column < end)
    return query


@admin_tools_blueprint.route("/api/audit-log")
@login_required
@role_required("administrator")
def audit_log_api():
    try:
        page, page_size = _pagination()
        query = (
            db.session.query(AuditLog, UserAccount, Role)
            .join(UserAccount, AuditLog.user_id == UserAccount.user_id)
            .join(Role, UserAccount.role_id == Role.role_id)
        )
        action = request.args.get("action", "").strip()
        outcome = request.args.get("outcome", "").strip()
        if action:
            query = query.filter(AuditLog.action == action)
        if outcome:
            query = query.filter(AuditLog.outcome == outcome)
        user_id = _positive_integer(request.args.get("user_id"), "user_id")
        record_id = _positive_integer(request.args.get("record_id"), "record_id")
        if user_id is not None:
            query = query.filter(AuditLog.user_id == user_id)
        if record_id is not None:
            query = query.filter(AuditLog.record_id == record_id)
        query = _date_filters(query, AuditLog.action_time)
        total = query.count()
        rows = (
            query.order_by(AuditLog.action_time.desc(), AuditLog.log_id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load audit log entries (%s).",
            type(error).__name__,
        )
        return jsonify(error="Audit log entries could not be loaded."), 500

    return jsonify(
        items=[
            {
                "log_id": log.log_id,
                "action_time": log.action_time.isoformat(timespec="seconds"),
                "user_id": log.user_id,
                "user_name": user.name,
                "role_name": role.role_name,
                "action": log.action,
                "outcome": log.outcome,
                "record_id": log.record_id,
                "details": log.details,
            }
            for log, user, role in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@admin_tools_blueprint.route("/api/verification-log")
@login_required
@role_required("administrator")
def verification_log_api():
    try:
        page, page_size = _pagination()
        query = (
            db.session.query(VerificationLog, UserAccount)
            .join(
                UserAccount,
                VerificationLog.verified_by == UserAccount.user_id,
            )
        )
        result = request.args.get("result", "").strip()
        if result:
            query = query.filter(VerificationLog.result == result)
        verifier_id = _positive_integer(
            request.args.get("verified_by"),
            "verified_by",
        )
        if verifier_id is not None:
            query = query.filter(VerificationLog.verified_by == verifier_id)
        query = _date_filters(query, VerificationLog.verification_time)
        total = query.count()
        rows = (
            query.order_by(
                VerificationLog.verification_time.desc(),
                VerificationLog.verification_id.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load verification log entries (%s).",
            type(error).__name__,
        )
        return jsonify(
            error="Verification log entries could not be loaded."
        ), 500

    return jsonify(
        items=[
            {
                "verification_id": log.verification_id,
                "verification_time": log.verification_time.isoformat(
                    timespec="seconds"
                ),
                "verified_by": log.verified_by,
                "verifier_name": user.name,
                "certificate_id": log.certificate_id,
                "attempted_certificate_no": log.attempted_certificate_no,
                "result": log.result,
                "remarks": log.remarks,
            }
            for log, user in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
        total_pages=max(1, math.ceil(total / page_size)),
    )
