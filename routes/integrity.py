import json
from datetime import datetime, timezone

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import AcademicRecord, AuditLog
from routes.decorators import role_required
from services.chain_view import chain_window
from services.hash_service import verify_all_records, verify_record

integrity_blueprint = Blueprint(
    "integrity",
    __name__,
    url_prefix="/integrity",
)


def _audit_details(result, verification_error=None):
    failure_reasons = [
        {
            "record_id": entry["record_id"],
            "reasons": entry["reasons"],
        }
        for entry in result["records"]
        if not entry["valid"]
    ]
    if not result.get("record_found", True):
        failure_reasons.append(
            {
                "record_id": result.get("requested_record_id"),
                "reasons": ["Requested academic record was not found."],
            }
        )
    if verification_error is not None:
        failure_reasons.append(
            {
                "record_id": result.get("requested_record_id"),
                "reasons": [
                    "Verification could not complete because of "
                    f"{type(verification_error).__name__}."
                ],
            }
        )

    details = {
        "scope": result["scope"],
        "total_records_checked": result["total_records_checked"],
        "valid_records": result["valid_records"],
        "invalid_records": result["invalid_records"],
        "first_invalid_record_id": result["first_invalid_record_id"],
        "failure_reasons": failure_reasons,
        "verified_at": result["verified_at"],
    }
    if "requested_record_id" in result:
        details["requested_record_id"] = result["requested_record_id"]
    return details


def _append_audit(
    result,
    verified_at,
    record_id=None,
    verification_error=None,
):
    outcome = (
        "SUCCESS"
        if result["valid"] and verification_error is None
        else "FAILURE"
    )
    db.session.add(
        AuditLog(
            user_id=current_user.user_id,
            record_id=record_id,
            action="HASH_CHAIN_VERIFICATION",
            outcome=outcome,
            action_time=verified_at.replace(tzinfo=None),
            details=json.dumps(
                _audit_details(result, verification_error),
                sort_keys=True,
            ),
        )
    )


def _record_audit(result, verified_at, record_id=None):
    try:
        _append_audit(
            result,
            verified_at=verified_at,
            record_id=record_id,
        )
        db.session.commit()
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not save hash-chain verification audit event (%s).",
            type(error).__name__,
        )
        abort(
            500,
            description="The hash-chain verification audit entry could not be saved.",
        )


def _render_report(result):
    return render_template(
        "integrity_dashboard.html",
        result=result,
        chain_blocks=chain_window(result),
    )


def _perform_verification(
    verification,
    scope,
    requested_record_id=None,
):
    try:
        result = verification()
    except Exception as verification_error:
        verified_at = datetime.now(timezone.utc)
        db.session.rollback()
        failure_result = {
            "scope": scope,
            "valid": False,
            "record_found": True,
            "total_records_checked": 0,
            "valid_records": 0,
            "invalid_records": 0,
            "first_invalid_record_id": None,
            "records": [],
            "verified_at": verified_at.isoformat(timespec="seconds"),
        }
        if requested_record_id is not None:
            failure_result["requested_record_id"] = requested_record_id
        try:
            _append_audit(
                failure_result,
                verified_at=verified_at,
                record_id=requested_record_id,
                verification_error=verification_error,
            )
            db.session.commit()
        except SQLAlchemyError as audit_error:
            db.session.rollback()
            current_app.logger.error(
                "Could not save failure audit event (%s); preserving "
                "verification error (%s).",
                type(audit_error).__name__,
                type(verification_error).__name__,
            )
        raise

    verified_at = datetime.now(timezone.utc)
    result["verified_at"] = verified_at.isoformat(timespec="seconds")
    audit_record_id = (
        requested_record_id
        if scope == "record" and result.get("record_found", False)
        else None
    )
    _record_audit(result, verified_at, record_id=audit_record_id)
    return result


def _run_verification(
    verification,
    scope,
    requested_record_id=None,
):
    result = _perform_verification(
        verification,
        scope,
        requested_record_id=requested_record_id,
    )
    return _render_report(result)


@integrity_blueprint.route("/")
@login_required
@role_required("administrator", "faculty", "verifier")
def integrity_dashboard():
    requested_record_id = request.args.get("record_id")
    if requested_record_id is not None:
        try:
            record_id = int(requested_record_id)
        except ValueError:
            abort(400, description="Record ID must be an integer.")
        if record_id < 1:
            abort(400, description="Record ID must be a positive integer.")
        return _run_verification(
            lambda: verify_record(record_id),
            "record",
            requested_record_id=record_id,
        )

    return _run_verification(verify_all_records, "all")


@integrity_blueprint.route("/records/<int:record_id>")
@login_required
@role_required("administrator", "faculty", "verifier")
def record_integrity(record_id):
    return _run_verification(
        lambda: verify_record(record_id),
        "record",
        requested_record_id=record_id,
    )


@integrity_blueprint.route("/api/verify")
@login_required
@role_required("administrator", "faculty", "verifier")
def verify_chain_api():
    result = _perform_verification(verify_all_records, "all")
    return jsonify(
        valid=result["valid"],
        total_records_checked=result["total_records_checked"],
        first_invalid_record_id=result["first_invalid_record_id"],
        verified_at=result["verified_at"],
        records=[
            {
                "record_id": entry["record_id"],
                "valid": entry["valid"],
                "failure_type": entry["failure_type"],
                "detail": entry["detail"],
                "failures": entry["failures"],
            }
            for entry in result["records"]
        ],
    )
