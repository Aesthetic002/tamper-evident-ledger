from datetime import datetime
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AuditLog, Role, UserAccount, VerificationLog


class CsrfTokenParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.token = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "input" and attributes.get("name") == "csrf_token":
            self.token = attributes.get("value")


@pytest.fixture
def app():
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "admin-log-test-secret-key-that-is-not-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": True,
        }
    )
    with test_app.app_context():
        db.create_all()
        admin_role = Role(role_name="Administrator")
        faculty_role = Role(role_name="Faculty")
        verifier_role = Role(role_name="Verifier")
        db.session.add_all([admin_role, faculty_role, verifier_role])
        db.session.flush()
        accounts = {
            "administrator": UserAccount(
                name="Synthetic Administrator",
                email="admin@logs.test",
                password_hash=generate_password_hash("test-password"),
                role=admin_role,
                is_active=True,
            ),
            "faculty": UserAccount(
                name="Synthetic Faculty",
                email="faculty@logs.test",
                password_hash=generate_password_hash("test-password"),
                role=faculty_role,
                is_active=True,
            ),
            "verifier": UserAccount(
                name="Synthetic Verifier",
                email="verifier@logs.test",
                password_hash=generate_password_hash("test-password"),
                role=verifier_role,
                is_active=True,
            ),
        }
        db.session.add_all(accounts.values())
        db.session.flush()
        db.session.add_all(
            [
                AuditLog(
                    user_id=accounts["faculty"].user_id,
                    action="ACADEMIC_RECORD_ISSUED",
                    outcome="SUCCESS",
                    action_time=datetime(2026, 6, 1, 10, 0),
                    details='{"synthetic": true}',
                ),
                AuditLog(
                    user_id=accounts["administrator"].user_id,
                    action="AI_MODEL_TRAINING",
                    outcome="SUCCESS",
                    action_time=datetime(2026, 6, 2, 10, 0),
                    details='{"model": "IsolationForest"}',
                ),
                VerificationLog(
                    attempted_certificate_no="CERT-TEST-1",
                    verified_by=accounts["verifier"].user_id,
                    verification_time=datetime(2026, 6, 1, 12, 0),
                    result="VALID",
                    remarks="Synthetic verification",
                ),
            ]
        )
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _login(client, email):
    response = client.get("/auth/login")
    parser = CsrfTokenParser()
    parser.feed(response.get_data(as_text=True))
    assert parser.token
    response = client.post(
        "/auth/login",
        data={
            "email": email,
            "password": "test-password",
            "csrf_token": parser.token,
        },
    )
    assert response.status_code == 302


def test_admin_audit_log_filters_and_paginates(client):
    _login(client, "admin@logs.test")

    response = client.get(
        "/api/audit-log?action=AI_MODEL_TRAINING&from=2026-06-02"
        "&to=2026-06-02&page_size=1"
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total"] == 1
    assert payload["page_size"] == 1
    assert payload["items"][0]["action"] == "AI_MODEL_TRAINING"
    assert payload["items"][0]["role_name"] == "Administrator"
    assert set(payload["items"][0]) == {
        "log_id",
        "action_time",
        "user_id",
        "user_name",
        "role_name",
        "action",
        "outcome",
        "record_id",
        "details",
    }


def test_admin_verification_log_shape_and_date_validation(client):
    _login(client, "admin@logs.test")

    response = client.get(
        "/api/verification-log?result=VALID&from=2026-06-01&to=2026-06-01"
    )

    assert response.status_code == 200
    item = response.get_json()["items"][0]
    assert item["attempted_certificate_no"] == "CERT-TEST-1"
    assert item["verifier_name"] == "Synthetic Verifier"
    assert client.get("/api/audit-log?from=not-a-date").status_code == 400
    assert client.get("/api/verification-log?page_size=201").status_code == 400


def test_non_administrator_cannot_read_logs(client):
    _login(client, "faculty@logs.test")

    assert client.get("/api/audit-log").status_code == 403
    assert client.get("/api/verification-log").status_code == 403
