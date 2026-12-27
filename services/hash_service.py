import hashlib
from datetime import date, datetime

from extensions import db
from models import AcademicRecord

GENESIS_HASH = "0" * 64


def canonical_record(record):
    issue_date = record.issue_date
    if isinstance(issue_date, datetime):
        issue_date = issue_date.date()
    if not isinstance(issue_date, date):
        raise ValueError("issue_date is not a date")
    if not isinstance(record.record_type, str):
        raise ValueError("record_type is not text")

    correction_id = (
        "" if record.corrects_record_id is None
        else str(int(record.corrects_record_id))
    )
    return (
        f"{int(record.record_id)}|"
        f"{int(record.student_id)}|"
        f"{record.record_type}|"
        f"{int(record.marks_or_result)}|"
        f"{issue_date.strftime('%Y-%m-%d')}|"
        f"{correction_id}"
    )


def calculate_record_hash(record):
    if not isinstance(record.prev_hash, str):
        raise ValueError("prev_hash is not text")
    message = f"{canonical_record(record)}|{record.prev_hash}"
    return hashlib.sha256(message.encode("utf-8")).hexdigest()


def _verify_record(record, previous_record):
    reasons = []
    failures = []
    expected_previous_hash = (
        GENESIS_HASH if previous_record is None else previous_record.curr_hash
    )

    if record.prev_hash != expected_previous_hash:
        if previous_record is None:
            detail = "Genesis record prev_hash must be 64 zero characters."
            failure_type = "GENESIS_PREV_HASH_MISMATCH"
        else:
            detail = (
                "prev_hash does not match curr_hash of preceding record "
                f"{previous_record.record_id}; a chain link may be missing "
                "or broken."
            )
            failure_type = "PREV_HASH_LINK_MISMATCH"
        reasons.append(detail)
        failures.append({"failure_type": failure_type, "detail": detail})

    try:
        expected_hash = calculate_record_hash(record)
    except (AttributeError, TypeError, ValueError, OverflowError):
        detail = "Record fields cannot be converted to the canonical hash format."
        reasons.append(detail)
        failures.append(
            {
                "failure_type": "RECORD_CONTENT_INVALID",
                "detail": detail,
            }
        )
    else:
        if record.curr_hash != expected_hash:
            detail = (
                "curr_hash does not match the SHA-256 hash of the record "
                "content and its stored prev_hash."
            )
            reasons.append(detail)
            failures.append(
                {
                    "failure_type": "CURR_HASH_MISMATCH",
                    "detail": detail,
                }
            )

    return {
        "record_id": record.record_id,
        "valid": not reasons,
        "expected_previous_record_id": (
            previous_record.record_id if previous_record is not None else None
        ),
        "reasons": reasons,
        "failure_type": failures[0]["failure_type"] if failures else None,
        "detail": failures[0]["detail"] if failures else None,
        "failures": failures,
    }


def _summarize(entries, scope):
    valid_records = sum(1 for entry in entries if entry["valid"])
    invalid_records = len(entries) - valid_records
    first_invalid = next(
        (entry["record_id"] for entry in entries if not entry["valid"]),
        None,
    )
    return {
        "scope": scope,
        "valid": invalid_records == 0,
        "total_records_checked": len(entries),
        "valid_records": valid_records,
        "invalid_records": invalid_records,
        "first_invalid_record_id": first_invalid,
        "records": entries,
    }


def _ordered_records():
    return (
        db.session.query(AcademicRecord)
        .order_by(AcademicRecord.created_at, AcademicRecord.record_id)
        .all()
    )


def verify_all_records():
    records = _ordered_records()
    entries = [
        _verify_record(
            record,
            records[index - 1] if index > 0 else None,
        )
        for index, record in enumerate(records)
    ]
    return _summarize(entries, "all")


def verify_record(record_id):
    records = _ordered_records()
    for index, record in enumerate(records):
        if record.record_id == record_id:
            entry = _verify_record(
                record,
                records[index - 1] if index > 0 else None,
            )
            result = _summarize([entry], "record")
            result["record_found"] = True
            return result

    return {
        "scope": "record",
        "valid": False,
        "record_found": False,
        "requested_record_id": record_id,
        "total_records_checked": 0,
        "valid_records": 0,
        "invalid_records": 0,
        "first_invalid_record_id": None,
        "records": [],
    }
