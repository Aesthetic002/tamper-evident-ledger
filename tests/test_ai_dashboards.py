from datetime import date, datetime, timedelta
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from ai.anomaly_detector import retrain_model
from ai.model_training import load_model_artifact, model_artifact_path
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
from services.ai_analytics import build_demo_signals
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
            "SECRET_KEY": "ai-dashboard-test-secret-key-that-is-not-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": True,
            "ANOMALY_MODEL_PATH": str(tmp_path / "isolation_forest.joblib"),
        }
    )
    with test_app.app_context():
        db.create_all()
        roles = {
            name: Role(role_name=name.title(), description="Test role")
            for name in ("administrator", "faculty", "verifier")
        }
        db.session.add_all(roles.values())
        db.session.flush()
        accounts = {
            name: UserAccount(
                name=f"Test {name.title()}",
                email=f"{name}@analytics.test",
                password_hash=generate_password_hash("test-password"),
                role=role,
                is_active=True,
            )
            for name, role in roles.items()
        }
        db.session.add_all(accounts.values())
        student = Student(
            name="Analytics Test Student",
            roll_no="ANALYTICS-001",
            email="student@analytics.test",
            branch="CS",
            year_of_admission=2024,
        )
        db.session.add(student)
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
    token = _token(client, "/auth/login")
    response = client.post(
        "/auth/login",
        data={
            "email": email,
            "password": "test-password",
            "csrf_token": token,
        },
    )
    assert response.status_code == 302


def _add_record():
    student_id = db.session.query(Student.student_id).one()[0]
    creator_id = (
        db.session.query(UserAccount.user_id)
        .filter_by(email="faculty@analytics.test")
        .one()[0]
    )
    record = AcademicRecord(
        student_id=student_id,
        record_type="Semester 1 Marksheet",
        marks_or_result=82,
        issue_date=date(2024, 6, 1),
        prev_hash=GENESIS_HASH,
        curr_hash="0" * 64,
        created_by=creator_id,
        created_at=datetime(2024, 6, 1, 10, 0),
    )
    db.session.add(record)
    db.session.flush()
    record.curr_hash = calculate_record_hash(record)
    return record


def _add_verification(user_id, verification_id, timestamp, result):
    db.session.add(
        VerificationLog(
            verification_id=verification_id,
            certificate_id=None,
            attempted_certificate_no=f"TEST-{verification_id}",
            verified_by=user_id,
            verification_time=timestamp,
            result=result,
            remarks="Synthetic test event",
        )
    )


def test_admin_pages_render_and_other_roles_are_forbidden(client):
    _login(client, "administrator@analytics.test")
    assert client.get("/alerts").status_code == 200
    assert client.get("/ai/results").status_code == 200
    assistant_page = client.get("/assistant")
    logs_page = client.get("/logs")
    assert assistant_page.status_code == 200
    assert b"Read-only - views only - logged" in assistant_page.data
    assert b'id="presentation-toggle"' in assistant_page.data
    assert b'data-scene="ledger"' in assistant_page.data
    assert b'data-scene="assistant"' in assistant_page.data
    assert b'data-scene="document-check"' not in assistant_page.data
    assert logs_page.status_code == 200
    assert b"Audit log" in logs_page.data
    assert b"Verification log" in logs_page.data

    client.post(
        "/auth/logout",
        data={"csrf_token": _token(client, "/alerts")},
    )
    _login(client, "faculty@analytics.test")
    assert client.get("/alerts").status_code == 403
    assert client.get("/ai/results").status_code == 403
    assert client.get("/assistant").status_code == 403
    assert client.get("/logs").status_code == 403


def test_alert_api_lists_status_totals_and_demo_risk(app, client):
    with app.app_context():
        record = _add_record()
        db.session.add(
            AnomalyAlert(
                event_type="RECORD",
                event_id=record.record_id,
                anomaly_type="odd_hours",
                description="Synthetic advisory alert",
                detected_at=datetime(2024, 6, 1, 10, 5),
                status="open",
            )
        )
        db.session.commit()

    _login(client, "administrator@analytics.test")
    response = client.get("/api/alerts")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["stats"] == {"open": 1, "reviewed": 0, "dismissed": 0}
    alert = payload["alerts"][0]
    assert alert["type"] == "odd_hours"
    assert alert["event_id"] == 1
    assert alert["record_id"] == 1
    assert alert["reason"] == "Synthetic advisory alert"
    assert 0 <= alert["risk_score"] <= 1


def test_alert_filters_and_review_actions_are_audited(app, client):
    with app.app_context():
        record = _add_record()
        db.session.add(
            AnomalyAlert(
                event_type="RECORD",
                event_id=record.record_id,
                anomaly_type="UNUSUAL_MARKS",
                description=(
                    '{"source":"IsolationForest","risk_score":0.91,'
                    '"risk_level":"HIGH","reason":"Synthetic alert."}'
                ),
                detected_at=datetime(2026, 6, 2, 10, 0),
                status="open",
            )
        )
        db.session.commit()

    _login(client, "administrator@analytics.test")
    response = client.get(
        "/api/alerts?risk_level=HIGH&from=2026-06-02&to=2026-06-02"
    )
    assert response.status_code == 200
    assert len(response.get_json()["alerts"]) == 1
    assert response.get_json()["alerts"][0]["risk_score"] == 0.91
    assert client.get("/api/alerts?risk_level=UNKNOWN").status_code == 400

    alert_id = response.get_json()["alerts"][0]["alert_id"]
    action_response = client.post(
        f"/api/alerts/{alert_id}/review",
        data={"csrf_token": _token(client, "/alerts")},
    )
    assert action_response.status_code == 200
    with app.app_context():
        audit = db.session.query(AuditLog).filter_by(
            action="AI_ALERT_REVIEWED"
        ).one()
        assert audit.outcome == "SUCCESS"


@pytest.mark.parametrize(
    ("action", "expected_status"),
    [("review", "reviewed"), ("dismiss", "dismissed")],
)
def test_alert_action_appends_status_and_requires_csrf(
    app,
    client,
    action,
    expected_status,
):
    with app.app_context():
        record = _add_record()
        alert = AnomalyAlert(
            event_type="RECORD",
            event_id=record.record_id,
            anomaly_type="odd_hours",
            description="Review this synthetic alert",
            detected_at=datetime(2024, 6, 1, 10, 5),
            status="open",
        )
        db.session.add(alert)
        db.session.commit()
        alert_id = alert.alert_id

    _login(client, "administrator@analytics.test")
    path = f"/api/alerts/{alert_id}/{action}"
    assert client.post(path).status_code == 400
    token = _token(client, "/alerts")
    response = client.post(path, data={"csrf_token": token})

    assert response.status_code == 200
    assert response.get_json() == {
        "alert_id": alert_id,
        "status": expected_status,
    }
    with app.app_context():
        alert = db.session.get(AnomalyAlert, alert_id)
        admin_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@analytics.test")
            .one()[0]
        )
        assert alert.status == expected_status
        assert alert.reviewed_by == admin_id


def test_unauthenticated_alert_api_redirects_to_login(client):
    response = client.get("/api/alerts")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/auth/login")


def test_rule_signals_score_failed_lookup_burst_above_single_lookup(app):
    with app.app_context():
        verifier_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="verifier@analytics.test")
            .one()[0]
        )
        _add_verification(
            verifier_id,
            1,
            datetime(2024, 6, 1, 10, 0),
            "NOT_FOUND",
        )
        burst_start = datetime(2024, 6, 1, 10, 20)
        for verification_id in range(2, 12):
            _add_verification(
                verifier_id,
                verification_id,
                burst_start + timedelta(seconds=verification_id),
                "NOT_FOUND",
            )
        db.session.commit()
        signals, windows = build_demo_signals()

    one_lookup = signals[("VERIFICATION", 1)]
    burst_lookup = signals[("VERIFICATION", 2)]
    assert one_lookup["risk_score"] < 0.65
    assert burst_lookup["risk_score"] == 0.69
    assert "model_prediction" not in burst_lookup
    assert sorted(window["lookups"] for window in windows) == [1, 10]


def test_ai_results_api_shape_and_empty_charts(app, client):
    with app.app_context():
        db.session.commit()
    _login(client, "administrator@analytics.test")

    response = client.get("/api/ai/results")

    assert response.status_code == 200
    result = response.get_json()
    assert result["kpis"]["records"] == 0
    assert result["kpis"]["anomalies"] == 0
    assert len(result["risk_histogram"]["bins"]) == 10
    assert len(result["risk_histogram"]["normal"]) == 10
    assert len(result["chain_tests"]) == 4
    assert {
        "true_positive",
        "false_positive",
        "true_negative",
        "false_negative",
    } == set(result["confusion_matrix"])


def _user_id(email):
    return db.session.query(UserAccount.user_id).filter_by(email=email).one()[0]


def _add_labelled_activity():
    """Add one record and a labelled burst among quiet verifier windows."""
    _add_record()
    verifier_id = _user_id("verifier@analytics.test")
    start = datetime(2024, 6, 3, 9, 0)
    for verification_id in range(1, 41):
        _add_verification(
            verifier_id,
            verification_id,
            start + timedelta(minutes=10 * verification_id),
            "VALID",
        )
    burst_start = datetime(2024, 6, 4, 12, 0)
    for verification_id in range(101, 151):
        _add_verification(
            verifier_id,
            verification_id,
            burst_start + timedelta(seconds=verification_id),
            "NOT_FOUND",
        )
        db.session.add(
            AnomalyAlert(
                event_type="VERIFICATION",
                event_id=verification_id,
                anomaly_type="lookup_abuse",
                description="Synthetic label",
            )
        )
    db.session.commit()


def test_ai_results_are_unavailable_until_a_model_is_trained(app, client):
    with app.app_context():
        _add_labelled_activity()
    _login(client, "administrator@analytics.test")

    response = client.get("/api/ai/results")

    assert response.status_code == 200
    result = response.get_json()
    assert result["model_status"] == {"trained": False, "has_labels": False}
    assert result["kpis"]["anomalies"] == 50
    assert result["kpis"]["precision"] is None
    assert result["kpis"]["recall"] is None
    assert result["kpis"]["f1"] is None
    assert result["metric_comparison"] == []
    assert set(result["confusion_matrix"].values()) == {None}
    assert [row["trained"] for row in result["model_breakdown"]] == [False, False]
    with app.app_context():
        assert load_model_artifact("records") is None
        assert load_model_artifact("verifications") is None


def test_ai_results_match_the_saved_models(app, client):
    with app.app_context():
        _add_labelled_activity()
        retrain_model(_user_id("administrator@analytics.test"))
    _login(client, "administrator@analytics.test")
    result = client.get("/api/ai/results").get_json()

    token = _token(client, "/alerts")
    detection = client.post(
        "/api/ai/anomalies/detect",
        data={"csrf_token": token},
    ).get_json()
    flagged = {
        (alert["event_type"], alert["event_id"]) for alert in detection["alerts"]
    }
    labelled = {("VERIFICATION", event_id) for event_id in range(101, 151)}
    matrix = result["confusion_matrix"]

    assert result["model_status"] == {"trained": True, "has_labels": True}
    assert matrix["true_positive"] == len(flagged & labelled) == 50
    assert matrix["false_positive"] == len(flagged - labelled)
    assert matrix["false_negative"] == len(labelled - flagged)
    assert sum(matrix.values()) == 91
    assert result["kpis"]["precision"] == pytest.approx(
        len(flagged & labelled) / len(flagged)
    )
    model_row = next(
        row for row in result["metric_comparison"] if row["method"] == "Model"
    )
    assert model_row["precision"] == result["kpis"]["precision"]
    records, verifications = result["model_breakdown"]
    assert records["events"] == 1
    assert records["precision"] is None
    assert verifications["events"] == 90
    assert verifications["recall"] == 1.0
    assert sum(result["risk_histogram"]["anomalous"]) == 50

    # Alerts raised by the model must never be reused as its own labels.
    after = client.get("/api/ai/results").get_json()
    assert after["kpis"] == result["kpis"]


def test_ai_results_report_missing_labels(app, client):
    with app.app_context():
        _add_record()
        db.session.commit()
        retrain_model(_user_id("administrator@analytics.test"))
    _login(client, "administrator@analytics.test")

    result = client.get("/api/ai/results").get_json()

    assert result["model_status"] == {"trained": True, "has_labels": False}
    assert result["kpis"]["f1"] is None
    assert [row["trained"] for row in result["model_breakdown"]] == [True, False]


def test_ai_results_reject_an_altered_model(app, client):
    with app.app_context():
        _add_record()
        db.session.commit()
        retrain_model(_user_id("administrator@analytics.test"))
        with open(model_artifact_path("records"), "ab") as artifact_file:
            artifact_file.write(b"altered")
    _login(client, "administrator@analytics.test")

    response = client.get("/api/ai/results")

    assert response.status_code == 500
    assert "Retrain it" in response.get_json()["error"]
