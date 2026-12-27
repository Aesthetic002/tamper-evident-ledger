import re
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from statistics import median

import numpy as np
import pandas as pd


FEATURE_COLUMNS = [
    "marks",
    "semester",
    "student_previous_median",
    "marks_delta",
    "hour_of_day",
    "is_weekend",
    "faculty_records_last_60_minutes",
    "is_correction",
    "correction_delta",
    "faculty_corrections_same_day",
    "marks_vs_record_type_average",
    "hours_outside_working_day",
]
VERIFIER_FEATURE_COLUMNS = [
    "lookups",
    "failed_lookups",
    "failure_ratio",
]
# Records are normally created from 08:00 up to 20:00.
WORKING_DAY_START_HOUR = 8
WORKING_DAY_END_HOUR = 20
_SEMESTER_PATTERN = re.compile(r"^Semester\s+(\d+)\b", re.IGNORECASE)


def _hours_outside_working_day(hour):
    if hour < WORKING_DAY_START_HOUR:
        return WORKING_DAY_START_HOUR - hour
    if hour >= WORKING_DAY_END_HOUR:
        return hour - WORKING_DAY_END_HOUR + 1
    return 0


def build_record_features(records):
    """Create chronological, database-derived features for ledger records."""
    ordered = sorted(
        records,
        key=lambda record: (record.created_at, record.record_id),
    )
    by_id = {record.record_id: record for record in ordered}
    corrections_per_day = Counter(
        (record.created_by, record.issue_date)
        for record in ordered
        if record.corrects_record_id is not None
    )
    marks_by_type = defaultdict(list)
    for record in ordered:
        marks_by_type[record.record_type].append(record.marks_or_result)
    type_averages = {
        record_type: float(np.mean(marks))
        for record_type, marks in marks_by_type.items()
    }

    history_by_student = defaultdict(list)
    faculty_events = defaultdict(deque)
    rows = []
    for record in ordered:
        timestamp = record.created_at
        if timestamp is None or record.issue_date is None:
            raise ValueError(
                f"Record {record.record_id} is missing a timestamp or issue date."
            )
        if timestamp.tzinfo is not None:
            timestamp = timestamp.replace(tzinfo=None)

        match = _SEMESTER_PATTERN.match(record.record_type or "")
        semester = int(match.group(1)) if match else 0
        history = history_by_student[record.student_id]
        previous_median = float(median(history)) if history else 70.0
        correction = by_id.get(record.corrects_record_id)
        correction_delta = (
            abs(record.marks_or_result - correction.marks_or_result)
            if correction is not None
            else 0
        )
        recent_events = faculty_events[record.created_by]
        cutoff = timestamp - timedelta(minutes=60)
        while recent_events and recent_events[0] < cutoff:
            recent_events.popleft()
        recent_events.append(timestamp)

        rows.append(
            {
                "record_id": record.record_id,
                "student_id": record.student_id,
                "record_type": record.record_type,
                "created_by": record.created_by,
                "created_at": timestamp,
                "is_correction": int(record.corrects_record_id is not None),
                "features": {
                    "marks": record.marks_or_result,
                    "semester": semester,
                    "student_previous_median": previous_median,
                    "marks_delta": record.marks_or_result - previous_median,
                    "hour_of_day": timestamp.hour,
                    "is_weekend": int(timestamp.weekday() >= 5),
                    "faculty_records_last_60_minutes": len(recent_events),
                    "is_correction": int(record.corrects_record_id is not None),
                    "correction_delta": correction_delta,
                    "faculty_corrections_same_day": corrections_per_day[
                        (record.created_by, record.issue_date)
                    ],
                    "marks_vs_record_type_average": (
                        record.marks_or_result
                        - type_averages[record.record_type]
                    ),
                    "hours_outside_working_day": _hours_outside_working_day(
                        timestamp.hour
                    ),
                },
            }
        )
        if record.corrects_record_id is None and semester > 0:
            history.append(record.marks_or_result)

    return pd.DataFrame(
        [
            {
                "record_id": row["record_id"],
                **row["features"],
            }
            for row in rows
        ],
        columns=["record_id", *FEATURE_COLUMNS],
    )


def build_verification_features(verifications):
    """Aggregate verifier activity into chronological ten-minute windows."""
    windows = defaultdict(list)
    for verification in verifications:
        timestamp = verification.verification_time
        if timestamp is None:
            raise ValueError(
                f"Verification {verification.verification_id} has no timestamp."
            )
        if timestamp.tzinfo is not None:
            timestamp = timestamp.replace(tzinfo=None)
        window_start = timestamp.replace(
            minute=(timestamp.minute // 10) * 10,
            second=0,
            microsecond=0,
        )
        windows[(verification.verified_by, window_start)].append(verification)

    rows = []
    for window_id, ((verifier_id, window_start), events) in enumerate(
        sorted(windows.items(), key=lambda item: (item[0][1], item[0][0])),
        start=1,
    ):
        lookups = len(events)
        failed_lookups = sum(
            1 for event in events if event.result.strip().upper() != "VALID"
        )
        rows.append(
            {
                "window_id": window_id,
                "verifier_id": verifier_id,
                "event_ids": [event.verification_id for event in events],
                "window_start": window_start,
                "lookups": lookups,
                "failed_lookups": failed_lookups,
                "failure_ratio": failed_lookups / lookups,
            }
        )

    return pd.DataFrame(
        rows,
        columns=[
            "window_id",
            "verifier_id",
            "event_ids",
            "window_start",
            *VERIFIER_FEATURE_COLUMNS,
        ],
    )
