import hashlib
import json
from datetime import date, datetime, timedelta
from html.parser import HTMLParser

import pandas as pd
import pytest
from werkzeug.security import generate_password_hash

from ai.anomaly_detector import detect_anomalies
from ai.feature_engineering import (
    FEATURE_COLUMNS,
    VERIFIER_FEATURE_COLUMNS,
    build_record_features,
    build_verification_features,
)
from ai.model_training import (
    load_model_artifact,
    save_model_artifact,
    train_model,
)
from ai.prediction import predict_anomalies
from app import create_app
from extensions import db
from models import (
    AcademicRecord,
    AnomalyAlert,
    AuditLog,
    Role,
    Student,
    UserAccount,
    VerificationLog,
)
from services.hash_service import GENESIS_HASH, calculate_record_hash


class CsrfTokenParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.token = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "input" and attributes.get("name") == "csrf_token":
            self.token = attributes.get("value")
        elif tag == "meta" and attributes.get("name") == "csrf-token":
            self.token = attributes.get("content")


@pytest.fixture
def app(tmp_path):
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "ai-anomaly-test-secret-key-that-is-not-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": True,
            "ANOMALY_MODEL_PATH": str(tmp_path / "isolation_forest.joblib"),
        }
    )
    with test_app.app_context():
        db.create_all()
        roles = {
            name: Role(role_name=name.title(), description="Synthetic test role")
            for name in ("administrator", "faculty", "verifier")
        }
        db.session.add_all(roles.values())
        db.session.flush()
        for name, role in roles.items():
            db.session.add(
                UserAccount(
                    name=f"Test {name.title()}",
                    email=f"{name}@anomaly.test",
                    password_hash=generate_password_hash("test-password"),
                    role=role,
                    is_active=True,
                )
            )
        db.session.add(
            Student(
                name="Synthetic Anomaly Student",
                roll_no="ANOM-001",
                email="student@anomaly.test",
                branch="CS",
                year_of_admission=2024,
            )
        )
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _token(client, path):
    response = client.get(path)
    parser = CsrfTokenParser()
    parser.feed(response.get_data(as_text=True))
    assert parser.token
    return parser.token


def _login(client, email):
    response = client.post(
        "/auth/login",
        data={
            "email": email,
            "password": "test-password",
            "csrf_token": _token(client, "/auth/login"),
        },
    )
    assert response.status_code == 302


def _add_records(app, count=32):
    with app.app_context():
        student = db.session.query(Student).one()
        faculty_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="faculty@anomaly.test")
            .one()[0]
        )
        previous_hash = GENESIS_HASH
        start = datetime(2026, 6, 1, 10, 0)
        records = []
        for index in range(1, count + 1):
            is_outlier = index == count
            timestamp = (
                start + timedelta(days=index)
                if not is_outlier
                else start + timedelta(days=index, hours=-8)
            )
            marks = 70 + index % 5 if not is_outlier else 100
            record = AcademicRecord(
                record_id=index,
                student_id=student.student_id,
                record_type="Semester 1 Marksheet",
                marks_or_result=marks,
                issue_date=timestamp.date(),
                prev_hash=previous_hash,
                curr_hash="0" * 64,
                created_by=faculty_id,
                created_at=timestamp,
                corrects_record_id=1 if is_outlier else None,
            )
            db.session.add(record)
            db.session.flush()
            record.curr_hash = calculate_record_hash(record)
            previous_hash = record.curr_hash
            records.append(record)
        db.session.commit()
        return [record.record_id for record in records]


def test_feature_engineering_tracks_record_behavior(app):
    _add_records(app)
    with app.app_context():
        records = (
            db.session.query(AcademicRecord)
            .order_by(AcademicRecord.created_at, AcademicRecord.record_id)
            .all()
        )
        frame = build_record_features(records)

    assert len(frame) == 32
    assert list(frame.columns) == ["record_id", *FEATURE_COLUMNS]
    assert frame.iloc[-1]["is_correction"] == 1
    assert frame.iloc[-1]["hour_of_day"] == 2
    assert frame.iloc[-1]["correction_delta"] >= 25
    assert frame.iloc[-1]["hours_outside_working_day"] == 6
    assert frame.iloc[0]["hours_outside_working_day"] == 0


def test_model_training_prediction_and_missing_values_are_supported(app):
    _add_records(app)
    with app.app_context():
        records = db.session.query(AcademicRecord).all()
        frame = build_record_features(records)
        frame.loc[0, "marks_delta"] = float("nan")
        artifact = train_model(frame)
        predictions = predict_anomalies(frame, artifact)

        assert artifact["training_rows"] == 32
        assert len(predictions) == 32
        assert all(0 <= result["risk_score"] <= 1 for result in predictions)
        assert {result["risk_level"] for result in predictions} <= {
            "LOW",
            "MEDIUM",
            "HIGH",
        }
        assert load_model_artifact()["feature_columns"] == FEATURE_COLUMNS


def test_model_flags_artificially_unusual_record(app):
    _add_records(app)
    with app.app_context():
        records = db.session.query(AcademicRecord).all()
        frame = build_record_features(records)
        artifact = train_model(frame)
        predictions = predict_anomalies(frame, artifact)

    assert predictions[-1]["record_id"] == 32
    assert predictions[-1]["is_anomaly"] is True


def test_model_artifact_tampering_is_rejected(app):
    _add_records(app)
    with app.app_context():
        frame = build_record_features(db.session.query(AcademicRecord).all())
        train_model(frame)
        with open(app.config["ANOMALY_MODEL_PATH"], "ab") as artifact_file:
            artifact_file.write(b"tampered")

        with pytest.raises(ValueError, match="signature"):
            load_model_artifact()


def test_detection_appends_advisory_alerts_and_audit_without_changing_records(app):
    _add_records(app)
    with app.app_context():
        admin_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@anomaly.test")
            .one()[0]
        )
        before = [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
        ]
        result = detect_anomalies(admin_id)

        after = [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
        ]
        audit = (
            db.session.query(AuditLog)
            .filter_by(action="AI_ANOMALY_DETECTION")
            .one()
        )
        alerts = db.session.query(AnomalyAlert).all()

    assert before == after
    assert result["total_records_analyzed"] == 32
    assert result["anomalies_detected"] >= 1
    assert audit.outcome == "SUCCESS"
    assert json.loads(audit.details)["model"] == "IsolationForest"
    assert alerts
    assert all(
        "not proof of fraud or tampering" in json.loads(alert.description)["reason"]
        for alert in alerts
    )


def test_unusual_verifier_activity_is_flagged_and_audited(app):
    _add_records(app)
    with app.app_context():
        verifier_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="verifier@anomaly.test")
            .one()[0]
        )
        verification_id = 1
        start = datetime(2026, 8, 1, 10, 0)
        for window_index in range(8):
            for attempt in range(2):
                db.session.add(
                    VerificationLog(
                        verification_id=verification_id,
                        attempted_certificate_no=f"TEST-{verification_id}",
                        verified_by=verifier_id,
                        verification_time=(
                            start
                            + timedelta(minutes=10 * window_index, seconds=attempt)
                        ),
                        result="VALID",
                        remarks="Synthetic event",
                    )
                )
                verification_id += 1
        for attempt in range(50):
            db.session.add(
                VerificationLog(
                    verification_id=verification_id,
                    attempted_certificate_no=f"UNKNOWN-{attempt}",
                    verified_by=verifier_id,
                    verification_time=(
                        start + timedelta(minutes=90, seconds=attempt)
                    ),
                    result="NOT_FOUND",
                    remarks="Synthetic event",
                )
            )
            verification_id += 1
        db.session.commit()
        admin_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@anomaly.test")
            .one()[0]
        )

        result = detect_anomalies(admin_id)
        verifier_alerts = (
            db.session.query(AnomalyAlert)
            .filter_by(event_type="VERIFICATION")
            .all()
        )
        training_audit_count = db.session.query(AuditLog).filter_by(
            action="AI_MODEL_TRAINING",
            outcome="SUCCESS",
        ).count()

    assert result["verification_windows_analyzed"] == 9
    assert verifier_alerts
    assert training_audit_count == 2
    assert all(
        alert.anomaly_type == "UNUSUAL_VERIFIER_ACTIVITY"
        for alert in verifier_alerts
    )


def test_admin_only_detection_endpoint_and_faculty_alert_scope(client, app):
    _add_records(app)
    _login(client, "faculty@anomaly.test")
    response = client.post(
        "/api/ai/anomalies/detect",
        data={"csrf_token": _token(client, "/anomaly-alerts")},
    )
    assert response.status_code == 403

    with app.app_context():
        record = db.session.query(AcademicRecord).first()
        db.session.add(
            AnomalyAlert(
                event_type="RECORD",
                event_id=record.record_id,
                anomaly_type="UNUSUAL_MARKS",
                description=json.dumps(
                    {
                        "source": "IsolationForest",
                        "risk_score": 0.9,
                        "risk_level": "HIGH",
                        "reason": "Synthetic advisory.",
                    }
                ),
            )
        )
        db.session.commit()
    response = client.get("/api/ai/anomalies")
    assert response.status_code == 200
    assert response.get_json()["total_alerts"] == 1


@pytest.mark.parametrize(
    ("hour", "expected"),
    [(0, 8), (7, 1), (8, 0), (19, 0), (20, 1), (23, 4)],
)
def test_working_day_boundaries(app, hour, expected):
    _add_records(app, count=1)
    with app.app_context():
        record = db.session.query(AcademicRecord).one()
        record.created_at = record.created_at.replace(hour=hour)
        frame = build_record_features([record])

    assert frame.iloc[0]["hours_outside_working_day"] == expected


def test_single_record_is_not_an_anomaly(app):
    _add_records(app, count=2)
    with app.app_context():
        frame = build_record_features(db.session.query(AcademicRecord).all()[:1])
        predictions = predict_anomalies(frame, train_model(frame))

    assert predictions[0]["is_anomaly"] is False


def _verifier_windows(bursts):
    """Build 400 ordinary windows, a few with one failed lookup, plus bursts."""
    events = []
    start = datetime(2026, 1, 5, 9, 0)

    def add(window_start, lookups, failed):
        for attempt in range(lookups):
            events.append(
                VerificationLog(
                    verification_id=len(events) + 1,
                    attempted_certificate_no=f"TEST-{len(events) + 1}",
                    verified_by=1,
                    verification_time=window_start + timedelta(seconds=attempt),
                    result="NOT_FOUND" if attempt < failed else "VALID",
                )
            )

    for index in range(400):
        add(
            start + timedelta(minutes=10 * index),
            lookups=2 if index % 80 == 1 else 1,
            failed=1 if index % 40 == 0 else 0,
        )
    for index, (lookups, failed) in enumerate(bursts):
        add(
            start + timedelta(days=30, minutes=10 * index),
            lookups=lookups,
            failed=failed,
        )
    return build_verification_features(events)


@pytest.mark.parametrize(
    "bursts",
    [[(50, 50)], [(10, 10)], [(20, 0)], [(50, 50)] * 10],
)
def test_verifier_model_flags_bursts_with_few_false_alarms(app, bursts):
    frame = _verifier_windows(bursts)
    with app.app_context():
        artifact = train_model(
            frame,
            feature_columns=VERIFIER_FEATURE_COLUMNS,
            model_name="verifications",
        )
        predictions = predict_anomalies(frame, artifact)

    flags = [result["is_anomaly"] for result in predictions]
    single_valid = (frame["lookups"] == 1) & (frame["failed_lookups"] == 0)
    assert all(flags[400:])
    assert not any(flag for flag, plain in zip(flags, single_valid) if plain)
    # A short log makes rare but harmless windows look unusual, so a few false
    # alarms are expected. They must stay below 5% of ordinary windows.
    assert sum(flags[:400]) < 20


def test_model_saved_by_an_older_version_is_retrained(app):
    _add_records(app)
    with app.app_context():
        frame = build_record_features(db.session.query(AcademicRecord).all())
        artifact = train_model(frame)
        artifact.pop("model_version")
        save_model_artifact(artifact)
        assert load_model_artifact() is None

        admin_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@anomaly.test")
            .one()[0]
        )
        detect_anomalies(admin_id)
        assert load_model_artifact()["feature_columns"] == FEATURE_COLUMNS
