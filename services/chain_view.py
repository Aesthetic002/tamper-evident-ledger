from extensions import db
from models import AcademicRecord

WINDOW_SIZE = 6
LABELS = {
    "valid": "Valid",
    "changed": "Changed",
    "broken": "Link broken",
    "after": "After the break",
}


def content_changed(entry):
    """Tell an edited record from an intact one whose neighbour is missing."""
    return any(
        failure["failure_type"]
        in ("CURR_HASH_MISMATCH", "RECORD_CONTENT_INVALID")
        for failure in entry["failures"]
    )


def chain_window(result):
    """Pick the few linked blocks worth drawing for a verification result.

    Shows the records around the first failure, or the newest records when
    the checked chain is valid.
    """
    entries = result["records"]
    if not entries:
        return []

    first_invalid = next(
        (index for index, entry in enumerate(entries) if not entry["valid"]),
        None,
    )
    focus = len(entries) - 1 if first_invalid is None else first_invalid
    start = max(0, min(focus - 2, len(entries) - WINDOW_SIZE))
    window = entries[start:start + WINDOW_SIZE]

    hashes = dict(
        db.session.query(AcademicRecord.record_id, AcademicRecord.curr_hash)
        .filter(
            AcademicRecord.record_id.in_(
                [entry["record_id"] for entry in window]
            )
        )
    )
    blocks = []
    for index, entry in enumerate(window, start):
        if not entry["valid"]:
            state = "changed" if content_changed(entry) else "broken"
        elif first_invalid is not None and index > first_invalid:
            state = "after"
        else:
            state = "valid"
        blocks.append(
            {
                "record_id": entry["record_id"],
                "hash": (hashes.get(entry["record_id"]) or "")[:8],
                "state": state,
                "label": LABELS[state],
            }
        )
    return blocks
