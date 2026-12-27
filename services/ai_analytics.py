import re
import json
from collections import Counter, defaultdict
from statistics import median

from ai.anomaly_detector import score_with_saved_models
from extensions import db
from models import AcademicRecord, AnomalyAlert, UserAccount, VerificationLog
from services.hash_service import verify_all_records

_SEMESTER_PATTERN = re.compile(r"^Semester\s+(\d+)\b", re.IGNORECASE)


def _verification_window(timestamp):
    return timestamp.replace(
        minute=(timestamp.minute // 10) * 10,
        second=0,
        microsecond=0,
    )


def _record_signals(records):
    records_by_id = {record.record_id: record for record in records}
    corrections_per_day = Counter(
        (record.created_by, record.issue_date)
        for record in records
        if record.corrects_record_id is not None
    )
    records_per_hour = Counter(
        (
            record.created_by,
            record.created_at.date(),
            record.created_at.hour,
        )
        for record in records
    )
    history_by_student = defaultdict(list)
    signals = {}

    for record in records:
        semester_match = _SEMESTER_PATTERN.match(record.record_type)
        semester = int(semester_match.group(1)) if semester_match else 0
        history = history_by_student[record.student_id]
        previous_median = median(history) if history else 70.0
        marks_delta = record.marks_or_result - previous_median
        correction = records_by_id.get(record.corrects_record_id)
        correction_delta = (
            abs(record.marks_or_result - correction.marks_or_result)
            if correction is not None
            else 0
        )
        correction_count = corrections_per_day[
            (record.created_by, record.issue_date)
        ]
        hourly_count = records_per_hour[
            (
                record.created_by,
                record.created_at.date(),
                record.created_at.hour,
            )
        ]

        odd_hours = 1 <= record.created_at.hour <= 3
        marks_spike = (
            record.corrects_record_id is None
            and semester >= 2
            and previous_median < 62
            and record.marks_or_result >= 95
        )
        large_correction = correction_delta >= 30
        excessive_corrections = correction_count >= 12
        bulk_issuance = hourly_count >= 30
        rules_prediction = any(
            (
                odd_hours,
                marks_spike,
                large_correction,
                excessive_corrections,
                bulk_issuance,
            )
        )

        risk_score = 0.05
        if odd_hours:
            risk_score = max(risk_score, 0.78)
        if marks_spike:
            risk_score = max(risk_score, 0.92)
        elif record.marks_or_result >= 95 and marks_delta >= 20:
            risk_score = max(risk_score, 0.69)
        if correction_delta >= 30:
            risk_score = max(risk_score, 0.91)
        elif correction_delta >= 25:
            risk_score = max(risk_score, 0.69)
        if correction_count >= 12:
            risk_score = max(risk_score, 0.94)
        elif correction_count >= 10:
            risk_score = max(risk_score, 0.69)
        if hourly_count >= 30:
            risk_score = max(risk_score, 0.95)
        elif hourly_count >= 25:
            risk_score = max(risk_score, 0.70)

        signals[("RECORD", record.record_id)] = {
            "risk_score": risk_score,
            "rules_prediction": rules_prediction,
        }

        if (
            record.corrects_record_id is None
            and semester > 0
        ):
            history.append(record.marks_or_result)

    return signals


def _verification_signals(verifications):
    groups = defaultdict(list)
    for verification in verifications:
        groups[
            (
                verification.verified_by,
                _verification_window(verification.verification_time),
            )
        ].append(verification)

    users = dict(
        db.session.query(UserAccount.user_id, UserAccount.name).all()
    )
    signals = {}
    windows = []

    for (verifier_id, window_start), events in groups.items():
        failed_lookups = sum(
            1 for event in events if event.result.upper() == "NOT_FOUND"
        )
        lookups = len(events)
        fail_ratio = failed_lookups / lookups
        abuse_rule = lookups >= 50 and fail_ratio >= 0.9

        risk_score = min(
            0.99,
            0.05
            + min(0.55, lookups / 50 * 0.55) * fail_ratio
            + min(0.25, failed_lookups / 50 * 0.25),
        )
        if lookups >= 10 and fail_ratio >= 0.7:
            risk_score = max(risk_score, 0.69)
        if abuse_rule:
            risk_score = max(risk_score, 0.98)

        event_ids = []
        for event in events:
            event_key = ("VERIFICATION", event.verification_id)
            event_ids.append(event_key)
            signals[event_key] = {
                "risk_score": risk_score,
                "rules_prediction": abuse_rule,
            }

        windows.append(
            {
                "verifier_id": verifier_id,
                "verifier": users.get(verifier_id, "Unknown verifier"),
                "window_start": window_start,
                "lookups": lookups,
                "failed_lookups": failed_lookups,
                "event_ids": event_ids,
            }
        )

    return signals, windows


def _load_events():
    records = (
        db.session.query(AcademicRecord)
        .order_by(AcademicRecord.created_at, AcademicRecord.record_id)
        .all()
    )
    verifications = (
        db.session.query(VerificationLog)
        .order_by(
            VerificationLog.verification_time,
            VerificationLog.verification_id,
        )
        .all()
    )
    return records, verifications


def _build_signals(records, verifications):
    record_signals = _record_signals(records)
    verification_signals, windows = _verification_signals(verifications)
    return {**record_signals, **verification_signals}, windows


def build_demo_signals():
    """Return rule-based signals. These are not machine-learning output."""
    return _build_signals(*_load_events())


def _confusion_matrix(events, truth, prediction_name):
    values = Counter()
    for event_key, signal in events.items():
        predicted = signal[prediction_name]
        actual = event_key in truth
        if predicted and actual:
            values["true_positive"] += 1
        elif predicted and not actual:
            values["false_positive"] += 1
        elif not predicted and actual:
            values["false_negative"] += 1
        else:
            values["true_negative"] += 1

    true_positive = values["true_positive"]
    false_positive = values["false_positive"]
    false_negative = values["false_negative"]
    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "true_negative": values["true_negative"],
        "false_negative": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _chain_tests():
    result = verify_all_records()
    failures = [
        failure["failure_type"]
        for record in result["records"]
        for failure in record["failures"]
    ]
    tests = [
        (
            "Complete hash chain",
            result["valid"],
            f"{result['valid_records']} of {result['total_records_checked']} "
            "records passed full verification.",
        ),
        (
            "Genesis previous hash",
            "GENESIS_PREV_HASH_MISMATCH" not in failures,
            "The first record uses the expected genesis hash."
            if "GENESIS_PREV_HASH_MISMATCH" not in failures
            else "The first record does not use the expected genesis hash.",
        ),
        (
            "Previous-hash links",
            "PREV_HASH_LINK_MISMATCH" not in failures,
            "Record links match the preceding record."
            if "PREV_HASH_LINK_MISMATCH" not in failures
            else "One or more previous-hash links do not match.",
        ),
        (
            "Record content hashes",
            not any(
                failure in failures
                for failure in (
                    "CURR_HASH_MISMATCH",
                    "RECORD_CONTENT_INVALID",
                )
            ),
            "Record content hashes match."
            if not any(
                failure in failures
                for failure in (
                    "CURR_HASH_MISMATCH",
                    "RECORD_CONTENT_INVALID",
                )
            )
            else "One or more record content hashes do not match.",
        ),
    ]
    tests = [
        {
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "detail": detail,
        }
        for name, passed, detail in tests
    ]
    return tests, result


def _available_metrics(matrix):
    return {name: matrix[name] for name in ("precision", "recall", "f1")}


def build_ai_results():
    records, verifications = _load_events()
    rule_signals, verifier_windows = _build_signals(records, verifications)
    model_scores = score_with_saved_models(records, verifications)
    alerts = db.session.query(AnomalyAlert).all()
    ground_truth = {}
    for alert in alerts:
        try:
            details = json.loads(alert.description)
        except (TypeError, json.JSONDecodeError):
            details = None
        if isinstance(details, dict) and details.get("source") == "IsolationForest":
            continue
        event_key = (alert.event_type.upper(), alert.event_id)
        ground_truth[event_key] = alert.anomaly_type

    # Only events a trained model has scored are compared, so every method is
    # measured on the same events.
    scored_events = {}
    for scores in model_scores.values():
        for event_key, score in (scores or {}).items():
            rules_prediction = rule_signals[event_key]["rules_prediction"]
            scored_events[event_key] = {
                "risk_score": score["risk_score"],
                "rules_prediction": rules_prediction,
                "model_prediction": score["is_anomaly"],
                "combined_prediction": rules_prediction or score["is_anomaly"],
            }
    scored_truth = {
        event_key: anomaly_type
        for event_key, anomaly_type in ground_truth.items()
        if event_key in scored_events
    }
    # Without both model scores and labels there is nothing to measure. Report
    # that as unavailable rather than as a score of zero.
    model_matrix = None
    metric_comparison = []
    if scored_truth:
        for method, prediction_name in (
            ("Rules", "rules_prediction"),
            ("Model", "model_prediction"),
            ("Combined", "combined_prediction"),
        ):
            matrix = _confusion_matrix(scored_events, scored_truth, prediction_name)
            metric_comparison.append(
                {"method": method, **_available_metrics(matrix)}
            )
            if method == "Model":
                model_matrix = matrix

    model_breakdown = []
    for model_name, label, event_type in (
        ("records", "Academic records", "RECORD"),
        ("verifications", "Verifier activity", "VERIFICATION"),
    ):
        scores = model_scores[model_name]
        row = {
            "model": label,
            "trained": scores is not None,
            "events": len(scores or {}),
            "flagged": sum(
                1 for score in (scores or {}).values() if score["is_anomaly"]
            ),
            "precision": None,
            "recall": None,
            "f1": None,
        }
        truth = {key for key in scored_truth if key[0] == event_type}
        if truth:
            events = {key: scored_events[key] for key in scores}
            row.update(
                _available_metrics(
                    _confusion_matrix(events, truth, "model_prediction")
                )
            )
        model_breakdown.append(row)

    anomaly_counts = defaultdict(lambda: {"caught": 0, "missed": 0})
    for event_key, anomaly_type in scored_truth.items():
        key = anomaly_type or "Unspecified"
        if scored_events[event_key]["model_prediction"]:
            anomaly_counts[key]["caught"] += 1
        else:
            anomaly_counts[key]["missed"] += 1

    histogram_bins = [f"{index / 10:.1f}-{(index + 1) / 10:.1f}" for index in range(10)]
    normal_counts = [0] * 10
    anomalous_counts = [0] * 10
    for event_key, event in scored_events.items():
        bucket = min(int(event["risk_score"] * 10), 9)
        target = anomalous_counts if event_key in scored_truth else normal_counts
        target[bucket] += 1

    windows_with_labels = [
        {
            "verifier": window["verifier"],
            "window_start": window["window_start"].isoformat(timespec="minutes"),
            "lookups": window["lookups"],
            "is_abuse": any(
                event_key in ground_truth
                for event_key in window["event_ids"]
            ),
        }
        for window in verifier_windows
    ]
    busiest_windows = sorted(
        windows_with_labels,
        key=lambda window: (
            -window["lookups"],
            window["window_start"],
            window["verifier"],
        ),
    )[:15]

    chain_tests, integrity_result = _chain_tests()
    return {
        "kpis": {
            "records": db.session.query(AcademicRecord).count(),
            "anomalies": len(ground_truth),
            "precision": model_matrix["precision"] if model_matrix else None,
            "recall": model_matrix["recall"] if model_matrix else None,
            "f1": model_matrix["f1"] if model_matrix else None,
        },
        "model_status": {
            "trained": any(row["trained"] for row in model_breakdown),
            "has_labels": bool(scored_truth),
        },
        "model_breakdown": model_breakdown,
        "chain_tests": chain_tests,
        "metric_comparison": metric_comparison,
        "anomalies_by_type": [
            {
                "type": anomaly_type,
                "caught": counts["caught"],
                "missed": counts["missed"],
            }
            for anomaly_type, counts in sorted(anomaly_counts.items())
        ],
        "risk_histogram": {
            "bins": histogram_bins,
            "normal": normal_counts,
            "anomalous": anomalous_counts,
        },
        "confusion_matrix": {
            name: model_matrix[name] if model_matrix else None
            for name in (
                "true_positive",
                "false_positive",
                "true_negative",
                "false_negative",
            )
        },
        "verifier_windows": busiest_windows,
        "_integrity_result": integrity_result,
    }
