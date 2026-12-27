import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import AcademicRecord, AuditLog, Certificate, VerificationLog
from routes.decorators import role_required
from services.hash_service import verify_record
from services.integrity_audit import build_hash_verification_audit

verification_blueprint = Blueprint("verification", __name__)


@verification_blueprint.route("/verify")
@login_required
@role_required("verifier")
def verify_page():
    return render_template("verify.html")


@verification_blueprint.route("/api/verify-certificate")
@login_required
@role_required("verifier")
def verify_certificate():
    certificate_no = request.args.get("certificate_no", "").strip()
    if not certificate_no:
        return jsonify(error="Enter a certificate number."), 400

    if len(certificate_no) > 64:
        return jsonify(status="NOT_FOUND", message="Certificate not found.")

    try:
        certificate = (
            db.session.query(Certificate)
            .filter_by(certificate_no=certificate_no)
            .one_or_none()
        )
        if certificate is None:
            _append_certificate_logs(
                certificate_no,
                "NOT_FOUND",
                "Certificate was not found.",
            )
            return jsonify(
                status="NOT_FOUND",
                message="Certificate not found.",
            )

        record = db.session.get(AcademicRecord, certificate.record_id)
        integrity_result = (
            verify_record(record.record_id) if record is not None else None
        )
        if record is None or not integrity_result["valid"]:
            if integrity_result is not None:
                db.session.add(
                    build_hash_verification_audit(
                        current_user.user_id,
                        integrity_result,
                        record_id=record.record_id,
                    )
                )
            _append_certificate_logs(
                certificate_no,
                "INTEGRITY_FAILURE",
                "The certificate could not be verified.",
                certificate.certificate_id,
            )
            return jsonify(
                status="INTEGRITY_FAILURE",
                message="We could not verify this certificate.",
            )

        db.session.add(
            build_hash_verification_audit(
                current_user.user_id,
                integrity_result,
                record_id=record.record_id,
            )
        )
        is_superseded = (
            db.session.query(AcademicRecord.record_id)
            .filter(
                AcademicRecord.corrects_record_id == record.record_id
            )
            .first()
            is not None
        )
        _append_certificate_logs(
            certificate_no,
            "VALID",
            "Certificate fields and cryptographic integrity verified.",
            certificate.certificate_id,
        )
        return jsonify(
            status="VALID",
            name=record.student.name,
            branch=record.student.branch,
            type=certificate.certificate_type,
            marks=record.marks_or_result,
            issue_date=record.issue_date.isoformat(),
            superseded=is_superseded,
        )
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Certificate verification query failed (%s).",
            type(error).__name__,
        )
        return jsonify(
            error="Verification could not be completed. Please try again."
        ), 500


def _append_certificate_logs(certificate_no, outcome, remarks, certificate_id=None):
    verification_time = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.add(
        VerificationLog(
            certificate_id=certificate_id,
            attempted_certificate_no=certificate_no,
            verified_by=current_user.user_id,
            verification_time=verification_time,
            result=outcome,
            remarks=remarks,
        )
    )
    db.session.add(
        AuditLog(
            user_id=current_user.user_id,
            record_id=None,
            action="CERTIFICATE_VERIFICATION",
            outcome="SUCCESS" if outcome == "VALID" else "FAILURE",
            action_time=verification_time,
            details=json.dumps(
                {
                    "certificate_id": certificate_id,
                    "result": outcome,
                },
                sort_keys=True,
            ),
        )
    )
    db.session.commit()
