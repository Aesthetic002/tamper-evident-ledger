
import hashlib
import pandas as pd

from app import app
from extensions import db
from models import (
    Role, UserAccount, Student, AcademicRecord,
    Certificate, AuditLog, VerificationLog,
    AnomalyAlert, DocumentCheck
)

FILE = "dataset/Tamper_Evident_Ledger_Dataset.xlsx"


def value(row, key):
    v = row.get(key)
    return None if pd.isna(v) else v


def integer(v):
    return None if v is None else int(v)


def boolean(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes")
    return bool(v)


def date_value(v):
    return pd.to_datetime(v).date()


def datetime_value(v):
    return pd.to_datetime(v).to_pydatetime()


def read_sheet(name):
    return pd.read_excel(FILE, sheet_name=name).to_dict("records")


def validate_hash_chain(rows):
    rows = sorted(
        rows,
        key=lambda r: (
            pd.to_datetime(value(r, "created_at")),
            integer(value(r, "record_id"))
        )
    )

    previous = "0" * 64

    for r in rows:
        rid = integer(value(r, "record_id"))
        student_id = integer(value(r, "student_id"))
        marks = integer(value(r, "marks_or_result"))
        record_type = value(r, "record_type")
        created_at = datetime_value(value(r, "created_at"))
        correction = integer(value(r, "corrects_record_id"))

        issue = created_at.date().isoformat()
        correction_text = str(correction) if correction is not None else ""

        canon = (
            f"{rid}|{student_id}|{record_type}|"
            f"{marks}|{issue}|{correction_text}"
        )

        expected = hashlib.sha256(
            (canon + "|" + previous).encode("utf-8")
        ).hexdigest()

        actual_previous = str(value(r, "prev_hash"))
        actual_hash = str(value(r, "curr_hash"))

        if actual_previous != previous:
            raise ValueError(
                f"Previous hash mismatch at record {rid}"
            )

        if actual_hash != expected:
            raise ValueError(
                f"Current hash mismatch at record {rid}"
            )

        previous = actual_hash

    print(f"Hash-chain validation passed: {len(rows)} records")


def import_data():
    with app.app_context():

        # Read all sheets
        roles = read_sheet("ROLE")
        users = read_sheet("USER_ACCOUNT")
        students = read_sheet("STUDENT")
        records = read_sheet("ACADEMIC_RECORD")
        certificates = read_sheet("CERTIFICATE")
        audits = read_sheet("AUDIT_LOG")
        verifications = read_sheet("VERIFICATION_LOG")
        anomalies = read_sheet("ANOMALY_GROUND_TRUTH")
        documents = read_sheet("OCR_TEST_SET")

        # Validate hashes before inserting anything
        validate_hash_chain(records)

        # Check that target tables are empty
        models = [
            Role, UserAccount, Student, AcademicRecord,
            Certificate, AuditLog, VerificationLog,
            AnomalyAlert, DocumentCheck
        ]

        for model in models:
            count = db.session.query(model).count()
            if count != 0:
                raise RuntimeError(
                    f"{model.__tablename__} already contains "
                    f"{count} records. Import cancelled."
                )

        try:
            # 1. Roles
            db.session.add_all([
                Role(
                    role_id=integer(value(r, "role_id")),
                    role_name=value(r, "role_name"),
                    description=value(r, "description")
                )
                for r in roles
            ])
            db.session.flush()

            # 2. User accounts
            db.session.add_all([
                UserAccount(
                    user_id=integer(value(r, "user_id")),
                    name=value(r, "name"),
                    email=value(r, "email"),
                    password_hash=value(r, "password_hash"),
                    role_id=integer(value(r, "role_id")),
                    is_active=boolean(value(r, "is_active"))
                )
                for r in users
            ])
            db.session.flush()

            # 3. Students
            db.session.add_all([
                Student(
                    student_id=integer(value(r, "student_id")),
                    name=value(r, "name"),
                    roll_no=value(r, "roll_no"),
                    email=value(r, "email"),
                    branch=value(r, "branch"),
                    year_of_admission=integer(
                        value(r, "year_of_admission")
                    )
                )
                for r in students
            ])
            db.session.flush()

            # 4. Academic records
            db.session.add_all([
                AcademicRecord(
                    record_id=integer(value(r, "record_id")),
                    student_id=integer(value(r, "student_id")),
                    record_type=value(r, "record_type"),
                    marks_or_result=integer(
                        value(r, "marks_or_result")
                    ),
                    issue_date=date_value(value(r, "issue_date")),
                    prev_hash=value(r, "prev_hash"),
                    curr_hash=value(r, "curr_hash"),
                    created_by=integer(value(r, "created_by")),
                    created_at=datetime_value(value(r, "created_at")),
                    corrects_record_id=integer(
                        value(r, "corrects_record_id")
                    )
                )
                for r in records
            ])
            db.session.flush()

            # 5. Certificates
            db.session.add_all([
                Certificate(
                    certificate_id=integer(
                        value(r, "certificate_id")
                    ),
                    certificate_no=value(r, "certificate_no"),
                    record_id=integer(value(r, "record_id")),
                    certificate_type=value(r, "certificate_type"),
                    issued_at=datetime_value(value(r, "issued_at")),
                    is_revoked=boolean(value(r, "is_revoked"))
                )
                for r in certificates
            ])
            db.session.flush()

            # 6. Audit logs
            db.session.add_all([
                AuditLog(
                    log_id=integer(value(r, "log_id")),
                    user_id=integer(value(r, "user_id")),
                    record_id=integer(value(r, "record_id")),
                    action=value(r, "action"),
                    outcome=value(r, "outcome"),
                    action_time=datetime_value(value(r, "action_time")),
                    details=value(r, "details")
                )
                for r in audits
            ])
            db.session.flush()

            # 7. Verification logs
            db.session.add_all([
                VerificationLog(
                    verification_id=integer(
                        value(r, "verification_id")
                    ),
                    certificate_id=integer(
                        value(r, "certificate_id")
                    ),
                    attempted_certificate_no=value(
                        r, "attempted_certificate_no"
                    ),
                    verified_by=integer(value(r, "verified_by")),
                    verification_time=datetime_value(
                        value(r, "verification_time")
                    ),
                    result=value(r, "result"),
                    remarks=value(r, "remarks")
                )
                for r in verifications
            ])
            db.session.flush()

            # 8. Anomaly alerts from ground-truth data
            db.session.add_all([
                AnomalyAlert(
                    event_type=value(r, "event_type"),
                    event_id=integer(value(r, "event_id")),
                    anomaly_type=value(r, "anomaly_type"),
                    description=value(r, "description")
                )
                for r in anomalies
            ])
            db.session.flush()

            # 9. OCR test documents
            db.session.add_all([
                DocumentCheck(
                    doc_id=integer(value(r, "doc_id")),
                    file_name=value(r, "file_name"),
                    certificate_no=value(r, "certificate_no"),
                    certificate_id=None,
                    name_on_doc=value(r, "name_on_doc"),
                    roll_no_on_doc=value(r, "roll_no_on_doc"),
                    marks_on_doc=integer(value(r, "marks_on_doc")),
                    ledger_name=value(r, "ledger_name"),
                    ledger_roll_no=value(r, "ledger_roll_no"),
                    ledger_marks=integer(value(r, "ledger_marks")),
                    is_tampered=boolean(value(r, "is_tampered")),
                    tampered_field=value(r, "tampered_field"),
                    scan_quality=value(r, "scan_quality"),
                    expected_result=value(r, "expected_result")
                )
                for r in documents
            ])
            db.session.flush()

            db.session.commit()
            print("\nDATASET IMPORT SUCCESSFUL!")

            for model in models:
                print(
                    f"{model.__tablename__}: "
                    f"{db.session.query(model).count()} records"
                )

        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    import_data()
