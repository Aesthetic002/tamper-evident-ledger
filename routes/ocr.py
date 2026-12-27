import json
import os
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from models import AuditLog, DocumentCheck, UserAccount
from ocr.document_verification import verify_extracted_certificate
from ocr.extractor import (
    MAX_DOCUMENT_BYTES,
    DocumentExtractionError,
    DocumentValidationError,
    extract_certificate_fields,
    extract_document,
)
from extensions import db
from routes.decorators import role_required
from services.integrity_audit import build_hash_verification_audit

ocr_blueprint = Blueprint("ocr", __name__)
UPLOAD_FIELD = "document"


def _audit(action, outcome, details, record_id=None):
    db.session.add(
        AuditLog(
            user_id=current_user.user_id,
            record_id=record_id,
            action=action,
            outcome=outcome,
            action_time=datetime.now(timezone.utc).replace(tzinfo=None),
            details=json.dumps(details, sort_keys=True),
        )
    )


def _document_row(filename, result, scan_quality):
    certificate = result.get("certificate")
    record = result.get("record")
    extracted = result.get("extracted") or {}
    ledger = result.get("ledger") or {}
    return DocumentCheck(
        file_name=filename[:255],
        certificate_no=extracted.get("certificate_no"),
        certificate_id=certificate.certificate_id if certificate else None,
        name_on_doc=extracted.get("name"),
        roll_no_on_doc=extracted.get("roll_no"),
        marks_on_doc=extracted.get("marks"),
        ledger_name=ledger.get("name"),
        ledger_roll_no=ledger.get("roll_no"),
        ledger_marks=ledger.get("marks"),
        is_tampered=None,
        tampered_field=None,
        scan_quality=scan_quality,
        expected_result=result["status"],
    ), record.record_id if record else None


@ocr_blueprint.route("/document-check")
@login_required
@role_required("verifier")
def document_check_page():
    return render_template("document_check.html")


@ocr_blueprint.route("/api/document-check", methods=["POST"])
@login_required
@role_required("verifier")
def check_document():
    uploaded_file = request.files.get(UPLOAD_FIELD)
    if uploaded_file is None or not uploaded_file.filename:
        return jsonify(error="Choose a certificate document to upload."), 400

    filename = secure_filename(os.path.basename(uploaded_file.filename))
    payload = uploaded_file.stream.read(MAX_DOCUMENT_BYTES + 1)
    if len(payload) > MAX_DOCUMENT_BYTES:
        _audit(
            "CERTIFICATE_UPLOAD",
            "FAILURE",
            {"file_name": filename[:255], "error": "FILE_TOO_LARGE"},
        )
        try:
            db.session.commit()
        except SQLAlchemyError as error:
            db.session.rollback()
            current_app.logger.error(
                "Could not save rejected document upload audit (%s).",
                type(error).__name__,
            )
        return jsonify(error="Files must be 5 MB or smaller."), 413

    upload_details = {
        "file_name": filename[:255],
        "size_bytes": len(payload),
    }
    _audit("CERTIFICATE_UPLOAD", "SUCCESS", upload_details)

    try:
        extraction = extract_document(
            payload,
            filename,
            uploaded_file.mimetype,
        )
        extracted = extract_certificate_fields(extraction["text"])
        result = verify_extracted_certificate(
            extracted,
            extraction["confidence"],
        )
        scan_quality = (
            "HIGH" if result["confidence"] >= 80
            else "MEDIUM" if result["confidence"] >= 60
            else "LOW"
        )
        document_check, record_id = _document_row(
            filename,
            result,
            scan_quality,
        )
        db.session.add(document_check)
        db.session.flush()
        if result["integrity"] is not None:
            db.session.add(
                build_hash_verification_audit(
                    current_user.user_id,
                    result["integrity"],
                    record_id=record_id,
                )
            )
        _audit(
            "OCR_EXTRACTION",
            "SUCCESS",
            {
                "document_check_id": document_check.doc_id,
                "engine": extraction["engine"],
                "confidence": result["confidence"],
                "fields_found": [
                    field
                    for field, value in extracted.items()
                    if value is not None
                ],
            },
            record_id,
        )
        _audit(
            "CERTIFICATE_VERIFICATION",
            "SUCCESS" if result["status"] == "VERIFIED" else "FAILURE",
            {
                "document_check_id": document_check.doc_id,
                "status": result["status"],
                "mismatched_fields": result["mismatched_fields"],
                "cryptographic_integrity": (
                    result["integrity"]["valid"]
                    if result["integrity"] is not None
                    else None
                ),
            },
            record_id,
        )
        db.session.commit()
        return jsonify(
            {
                "status": result["status"],
                "message": result["message"],
                "confidence": result["confidence"],
                "extracted": result["extracted"],
                "ledger": result["ledger"],
                "comparisons": result["comparisons"],
                "mismatched_fields": result["mismatched_fields"],
                "integrity": (
                    {
                        "valid": result["integrity"]["valid"],
                        "first_invalid_record_id": result["integrity"].get(
                            "first_invalid_record_id"
                        ),
                    }
                    if result["integrity"] is not None
                    else None
                ),
                "document_check_id": document_check.doc_id,
            }
        )
    except DocumentExtractionError as error:
        db.session.rollback()
        validation_failed = isinstance(error, DocumentValidationError)
        document_check = DocumentCheck(
            file_name=filename[:255],
            scan_quality="LOW",
            expected_result="REVIEW REQUIRED",
            is_tampered=None,
        )
        db.session.add(document_check)
        db.session.flush()
        _audit(
            "CERTIFICATE_UPLOAD",
            "FAILURE" if validation_failed else "SUCCESS",
            {
                **upload_details,
                "document_check_id": document_check.doc_id,
                "error_type": type(error).__name__,
            },
        )
        _audit(
            "OCR_EXTRACTION",
            "FAILURE",
            {
                "document_check_id": document_check.doc_id,
                "error_type": type(error).__name__,
            },
        )
        _audit(
            "CERTIFICATE_VERIFICATION",
            "FAILURE",
            {
                "document_check_id": document_check.doc_id,
                "status": "REVIEW REQUIRED",
            },
        )
        try:
            db.session.commit()
        except SQLAlchemyError as audit_error:
            db.session.rollback()
            current_app.logger.error(
                "Could not save failed OCR audit rows (%s).",
                type(audit_error).__name__,
            )
        if validation_failed:
            return jsonify(error=str(error)), 400
        return jsonify(
            status="REVIEW REQUIRED",
            message=str(error),
            confidence=0,
            extracted={
                "certificate_no": None,
                "name": None,
                "roll_no": None,
                "marks": None,
            },
            ledger=None,
            comparisons=[],
            mismatched_fields=[],
            integrity=None,
            document_check_id=document_check.doc_id,
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as error:
        db.session.rollback()
        current_app.logger.error(
            "Document verification failed (%s).",
            type(error).__name__,
        )
        try:
            _audit(
                "CERTIFICATE_VERIFICATION",
                "FAILURE",
                {"error_type": type(error).__name__},
            )
            db.session.commit()
        except SQLAlchemyError as audit_error:
            db.session.rollback()
            current_app.logger.error(
                "Could not save document verification failure audit (%s).",
                type(audit_error).__name__,
            )
        return jsonify(error="Document verification could not be completed."), 500


@ocr_blueprint.route("/api/document-check/history")
@login_required
@role_required("administrator", "verifier")
def document_check_history():
    query = (
        db.session.query(AuditLog, UserAccount)
        .join(UserAccount, AuditLog.user_id == UserAccount.user_id)
        .filter(AuditLog.action == "CERTIFICATE_VERIFICATION")
    )
    if current_user.role.role_name.strip().casefold() == "verifier":
        query = query.filter(AuditLog.user_id == current_user.user_id)
    try:
        rows = (
            query.order_by(AuditLog.action_time.desc(), AuditLog.log_id.desc())
            .limit(50)
            .all()
        )
        history = []
        for audit, user in rows:
            details = json.loads(audit.details)
            if not isinstance(details, dict):
                continue
            document_check_id = details.get("document_check_id")
            if isinstance(document_check_id, bool):
                continue
            if isinstance(document_check_id, str):
                if not document_check_id.isascii() or not document_check_id.isdecimal():
                    continue
                try:
                    document_check_id = int(document_check_id)
                except ValueError:
                    continue
            if not isinstance(document_check_id, int) or document_check_id < 1:
                continue
            document_check = db.session.get(DocumentCheck, document_check_id)
            if document_check is None:
                continue
            history.append(
                {
                    "document_check_id": document_check.doc_id,
                    "verified_at": audit.action_time.isoformat(timespec="seconds"),
                    "user_id": audit.user_id,
                    "user_name": user.name,
                    "file_name": document_check.file_name,
                    "certificate_no": document_check.certificate_no,
                    "status": details.get(
                        "status",
                        document_check.expected_result,
                    ),
                    "scan_quality": document_check.scan_quality,
                    "mismatched_fields": details.get(
                        "mismatched_fields",
                        [],
                    ),
                }
            )
    except (SQLAlchemyError, TypeError, json.JSONDecodeError) as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load document verification history (%s).",
            type(error).__name__,
        )
        return jsonify(error="Document verification history could not be loaded."), 500
    return jsonify(items=history, total=len(history))


@ocr_blueprint.route("/api/document-check/stats")
@login_required
@role_required("administrator")
def document_check_stats():
    try:
        counts = dict(
            db.session.query(
                DocumentCheck.expected_result,
                func.count(DocumentCheck.doc_id),
            )
            .group_by(DocumentCheck.expected_result)
            .all()
        )
        total = db.session.query(DocumentCheck).count()
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not load document verification statistics (%s).",
            type(error).__name__,
        )
        return jsonify(error="Document verification statistics could not be loaded."), 500
    normalized_counts = {
        str(status or "").upper(): count
        for status, count in counts.items()
    }
    return jsonify(
        total=total,
        verified=normalized_counts.get("VERIFIED", 0)
        + normalized_counts.get("MATCH", 0),
        mismatches=normalized_counts.get("MISMATCH", 0)
        + normalized_counts.get("MISMATCHED", 0),
        not_found=normalized_counts.get("NOT FOUND", 0),
        review_required=normalized_counts.get("REVIEW REQUIRED", 0)
        + normalized_counts.get("UNREADABLE", 0),
        integrity_failures=normalized_counts.get("INTEGRITY FAILURE", 0),
    )
