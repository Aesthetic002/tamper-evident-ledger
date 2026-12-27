import json
from datetime import datetime, timezone

from models import AuditLog


def build_hash_verification_audit(user_id, result, record_id=None):
    failure_reasons = [
        {
            "record_id": entry["record_id"],
            "reasons": entry["reasons"],
        }
        for entry in result.get("records", [])
        if not entry["valid"]
    ]
    details = {
        "scope": result.get("scope", "record"),
        "total_records_checked": result.get("total_records_checked", 0),
        "valid_records": result.get("valid_records", 0),
        "invalid_records": result.get("invalid_records", 0),
        "first_invalid_record_id": result.get("first_invalid_record_id"),
        "failure_reasons": failure_reasons,
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return AuditLog(
        user_id=user_id,
        record_id=record_id,
        action="HASH_CHAIN_VERIFICATION",
        outcome="SUCCESS" if result.get("valid", False) else "FAILURE",
        action_time=datetime.now(timezone.utc).replace(tzinfo=None),
        details=json.dumps(details, sort_keys=True),
    )
