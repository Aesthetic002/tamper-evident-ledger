import re

from extensions import db
from models import AcademicRecord, Certificate
from services.hash_service import verify_record

OCR_CONFIDENCE_THRESHOLD = 60.0
DOCUMENT_FIELDS = (
    "certificate_no",
    "student_id",
    "name",
    "roll_no",
    "subject",
    "marks",
    "issue_date",
)


def _normalize(value):
    if value is None:
        return None
    return re.sub(r"\s+", "", str(value)).casefold()


def _compare_fields(extracted, ledger):
    comparisons = []
    mismatches = []
    for field in DOCUMENT_FIELDS:
        uploaded_value = extracted.get(field)
        stored_value = ledger.get(field)
        comparable = uploaded_value is not None and stored_value is not None
        matches = (
            _normalize(uploaded_value) == _normalize(stored_value)
            if comparable
            else None
        )
        if matches is False:
            mismatches.append(field)
        comparisons.append(
            {
                "field": field,
                "uploaded": uploaded_value,
                "ledger": stored_value,
                "match": matches,
            }
        )
    return comparisons, mismatches


def verify_extracted_certificate(extracted, confidence):
    certificate_no = extracted.get("certificate_no")
    if not certificate_no:
        return {
            "status": "REVIEW REQUIRED",
            "message": "A certificate number could not be read; manual review is required.",
            "confidence": round(float(confidence), 2),
            "extracted": extracted,
            "ledger": None,
            "comparisons": [],
            "mismatched_fields": [],
            "integrity": None,
            "certificate": None,
            "record": None,
        }

    certificate = (
        db.session.query(Certificate)
        .filter(db.func.upper(Certificate.certificate_no) == certificate_no.upper())
        .one_or_none()
    )
    if certificate is None:
        return {
            "status": "NOT FOUND",
            "message": "No matching certificate was found in the ledger.",
            "confidence": round(float(confidence), 2),
            "extracted": extracted,
            "ledger": None,
            "comparisons": [],
            "mismatched_fields": [],
            "integrity": None,
            "certificate": None,
            "record": None,
        }

    record = db.session.get(AcademicRecord, certificate.record_id)
    if record is None:
        integrity = {"valid": False, "first_invalid_record_id": certificate.record_id}
        ledger = None
        comparisons = []
        mismatches = []
    else:
        integrity = verify_record(record.record_id)
        ledger = {
            "certificate_no": certificate.certificate_no,
            "student_id": record.student_id,
            "name": record.student.name,
            "roll_no": record.student.roll_no,
            "subject": record.record_type,
            "marks": record.marks_or_result,
            "issue_date": record.issue_date.isoformat(),
        }
        comparisons, mismatches = _compare_fields(extracted, ledger)

    if not integrity["valid"]:
        status = "INTEGRITY FAILURE"
        message = "The corresponding ledger record failed its cryptographic integrity check."
    elif confidence < OCR_CONFIDENCE_THRESHOLD or any(
        extracted.get(field) is None for field in DOCUMENT_FIELDS
    ):
        status = "REVIEW REQUIRED"
        message = "Some document fields are missing or uncertain; manual review is required."
    elif mismatches or certificate.is_revoked:
        status = "MISMATCH"
        message = (
            "One or more document fields do not match the ledger."
            if mismatches
            else "This certificate has been superseded; manual review is required."
        )
    else:
        status = "VERIFIED"
        message = "The extracted fields match the ledger and the record integrity check passed."

    return {
        "status": status,
        "message": message,
        "confidence": round(float(confidence), 2),
        "extracted": extracted,
        "ledger": ledger,
        "comparisons": comparisons,
        "mismatched_fields": mismatches,
        "integrity": integrity,
        "certificate": certificate,
        "record": record,
    }
