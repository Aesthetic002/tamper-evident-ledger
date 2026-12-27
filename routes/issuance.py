import json
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import AcademicRecord, AuditLog, Certificate, Student
from routes.decorators import role_required
from services.hash_service import GENESIS_HASH, calculate_record_hash, verify_all_records
from services.integrity_audit import build_hash_verification_audit

issuance_blueprint = Blueprint("issuance", __name__)
LEDGER_LOCK_NAME = "tamper_ledger_record_issue"


class LedgerLockUnavailable(Exception):
    pass


@contextmanager
def _ledger_write_lock():
    if db.engine.dialect.name != "mysql":
        yield
        return

    with db.engine.connect() as connection:
        acquired = connection.execute(
            text("SELECT GET_LOCK(:lock_name, :timeout)"),
            {"lock_name": LEDGER_LOCK_NAME, "timeout": 10},
        ).scalar_one()
        connection.commit()
        if acquired != 1:
            raise LedgerLockUnavailable

        try:
            yield
        finally:
            try:
                released = connection.execute(
                    text("SELECT RELEASE_LOCK(:lock_name)"),
                    {"lock_name": LEDGER_LOCK_NAME},
                ).scalar_one()
                connection.commit()
                if released != 1:
                    current_app.logger.error(
                        "Could not release the academic ledger write lock."
                    )
                    connection.invalidate()
            except SQLAlchemyError as error:
                current_app.logger.error(
                    "Could not release the academic ledger write lock (%s).",
                    type(error).__name__,
                )
                connection.invalidate()


def _error(message, status_code):
    return jsonify(error=message), status_code


def _positive_integer(value):
    if value is None or re.fullmatch(r"[0-9]+", value) is None:
        return None
    parsed = int(value)
    return parsed if parsed > 0 else None


@issuance_blueprint.route("/issue")
@login_required
@role_required("administrator", "faculty")
def issue_page():
    return render_template("issue.html")


@issuance_blueprint.route("/api/issue/students")
@login_required
@role_required("administrator", "faculty")
def search_students():
    search_term = request.args.get("q", "").strip()
    if len(search_term) < 2:
        return _error("Enter at least 2 characters of a roll number.", 400)

    escaped_term = (
        search_term.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    students = (
        db.session.query(Student)
        .filter(Student.roll_no.ilike(f"{escaped_term}%", escape="\\"))
        .order_by(Student.roll_no)
        .limit(10)
        .all()
    )
    return jsonify(
        students=[
            {
                "student_id": student.student_id,
                "roll_no": student.roll_no,
                "name": student.name,
            }
            for student in students
        ]
    )


@issuance_blueprint.route("/api/issue", methods=["POST"])
@login_required
@role_required("administrator", "faculty")
def issue_record():
    student_id = _positive_integer(request.form.get("student_id"))
    if student_id is None:
        return _error("Select a valid student.", 400)

    record_type = request.form.get("record_type", "").strip()
    if not record_type:
        return _error("Record type is required.", 400)
    if len(record_type) > 100:
        return _error("Record type must be 100 characters or fewer.", 400)

    marks_text = request.form.get("marks_or_result")
    if marks_text is None or re.fullmatch(r"[0-9]+", marks_text) is None:
        return _error("Marks must be a whole number from 0 to 100.", 400)
    marks = int(marks_text)
    if marks > 100:
        return _error("Marks must be a whole number from 0 to 100.", 400)

    correction_value = request.form.get("corrects_record_id", "").strip()
    corrects_record_id = None
    if correction_value:
        corrects_record_id = _positive_integer(correction_value)
        if corrects_record_id is None:
            return _error("Original record ID must be a positive integer.", 400)

    try:
        with _ledger_write_lock():
            db.session.rollback()
            student = db.session.get(Student, student_id)
            if student is None:
                db.session.rollback()
                return _error("The selected student was not found.", 404)

            if corrects_record_id is not None:
                original_record = db.session.get(
                    AcademicRecord, corrects_record_id
                )
                if original_record is None:
                    db.session.rollback()
                    return _error("The original record was not found.", 404)
                if original_record.student_id != student_id:
                    db.session.rollback()
                    return _error(
                        "The original record must belong to the selected student.",
                        400,
                    )

            integrity = verify_all_records()
            db.session.add(
                build_hash_verification_audit(
                    current_user.user_id,
                    integrity,
                )
            )
            db.session.commit()
            if not integrity["valid"]:
                return _error(
                    "Cannot issue a record while the existing ledger chain "
                    f"is invalid. First failing record: "
                    f"{integrity['first_invalid_record_id']}.",
                    409,
                )

            latest_record = (
                db.session.query(AcademicRecord)
                .order_by(
                    AcademicRecord.created_at.desc(),
                    AcademicRecord.record_id.desc(),
                )
                .with_for_update()
                .first()
            )
            issued_at = datetime.now(timezone.utc)
            created_at = issued_at.replace(tzinfo=None)
            if latest_record and created_at <= latest_record.created_at:
                created_at = latest_record.created_at + timedelta(
                    microseconds=1
                )

            record = AcademicRecord(
                student_id=student_id,
                record_type=record_type,
                marks_or_result=marks,
                issue_date=issued_at.date(),
                prev_hash=(
                    latest_record.curr_hash
                    if latest_record is not None
                    else GENESIS_HASH
                ),
                curr_hash=secrets.token_hex(32),
                created_by=current_user.user_id,
                created_at=created_at,
                corrects_record_id=corrects_record_id,
            )
            db.session.add(record)
            db.session.flush()
            record.curr_hash = calculate_record_hash(record)

            certificate_no = (
                f"CERT-{issued_at.year}-{record.record_id:06d}"
            )
            certificate = Certificate(
                certificate_no=certificate_no,
                record=record,
                certificate_type=record_type,
                issued_at=issued_at.replace(tzinfo=None),
                is_revoked=False,
            )
            db.session.add(certificate)
            db.session.flush()

            db.session.add(
                AuditLog(
                    user_id=current_user.user_id,
                    record_id=record.record_id,
                    action="ACADEMIC_RECORD_ISSUED",
                    outcome="SUCCESS",
                    action_time=issued_at.replace(tzinfo=None),
                    details=json.dumps(
                        {
                            "certificate_no": certificate_no,
                            "student_id": student_id,
                            "record_type": record_type,
                        },
                        sort_keys=True,
                    ),
                )
            )
            response_data = {
                "certificate_no": certificate_no,
                "record_id": record.record_id,
                "curr_hash": record.curr_hash,
            }
            db.session.commit()
            return jsonify(response_data), 201
    except LedgerLockUnavailable:
        db.session.rollback()
        return _error(
            "The ledger is busy. Please try issuing the record again.",
            503,
        )
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not issue academic record (%s).",
            type(error).__name__,
        )
        return _error("The record could not be issued. Please try again.", 500)
