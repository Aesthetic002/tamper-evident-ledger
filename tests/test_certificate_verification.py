import hashlib
from datetime import date, datetime
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AcademicRecord, Certificate, Role, Student, UserAccount
from services.hash_service import GENESIS_HASH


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
            "SECRET_KEY": "certificate-test-secret-key-not-used-outside-tests",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": True,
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
        for name, role in roles.items():
            db.session.add(
                UserAccount(
                    name=f"Test {name.title()}",
                    email=f"{name}@verify.test",
                    password_hash=generate_password_hash("test-password"),
                    role=role,
                    is_active=True,
                )
            )
        db.session.add(
            Student(
                name="Verify Test Student",
                roll_no="VERIFY-001",
                email="student@verify.test",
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


def _login(client, email="verifier@verify.test"):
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


def _add_certificate(app, certificate_no="CERT-2026-000001"):
    with app.app_context():
        student = db.session.query(Student).one()
        creator_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="faculty@verify.test")
            .one()[0]
        )
        issue_date = date(2026, 6, 1)
        canonical = (
            f"1|{student.student_id}|Semester 1 Marksheet|85|"
            f"{issue_date.isoformat()}|"
        )
        curr_hash = hashlib.sha256(
            f"{canonical}|{GENESIS_HASH}".encode("utf-8")
        ).hexdigest()
        record = AcademicRecord(
            record_id=1,
            student=student,
            record_type="Semester 1 Marksheet",
            marks_or_result=85,
            issue_date=issue_date,
            prev_hash=GENESIS_HASH,
            curr_hash=curr_hash,
            created_by=creator_id,
            created_at=datetime(2026, 6, 1, 12, 0, 0),
        )
        db.session.add(record)
        db.session.add(
            Certificate(
                certificate_no=certificate_no,
                record=record,
                certificate_type="Semester Marksheet",
                issued_at=datetime(2026, 6, 1, 12, 0, 0),
                is_revoked=False,
            )
        )
        db.session.commit()


def test_verification_page_is_only_available_to_verifier(client):
    _login(client, "verifier@verify.test")

    response = client.get("/verify")

    assert response.status_code == 200
    assert b"certificate-verify-form" in response.data
    assert b"static/js/verify.js" in response.data


def test_non_verifier_cannot_access_verification_api(client):
    _login(client, "faculty@verify.test")

    assert client.get(
        "/api/verify-certificate?certificate_no=CERT-1"
    ).status_code == 403


def test_valid_certificate_returns_only_allowed_fields(client, app):
    _add_certificate(app)
    _login(client)

    response = client.get(
        "/api/verify-certificate?certificate_no=CERT-2026-000001"
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {
        "status": "VALID",
        "name": "Verify Test Student",
        "branch": "CS",
        "type": "Semester Marksheet",
        "marks": 85,
        "issue_date": "2026-06-01",
        "superseded": False,
    }


def test_not_found_response_contains_only_generic_status_and_message(client):
    _login(client)

    response = client.get(
        "/api/verify-certificate?certificate_no=UNKNOWN-CERTIFICATE"
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "NOT_FOUND",
        "message": "Certificate not found.",
    }


def test_integrity_failure_hides_record_fields_and_technical_details(
    client, app
):
    _add_certificate(app)
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.marks_or_result = 1
        db.session.commit()
    _login(client)

    response = client.get(
        "/api/verify-certificate?certificate_no=CERT-2026-000001"
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "INTEGRITY_FAILURE",
        "message": "We could not verify this certificate.",
    }


def test_valid_certificate_shows_superseded_flag_for_correction(client, app):
    _add_certificate(app)
    with app.app_context():
        student = db.session.query(Student).one()
        creator_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="faculty@verify.test")
            .one()[0]
        )
        previous = db.session.get(AcademicRecord, 1)
        issue_date = date(2026, 6, 2)
        canonical = (
            f"2|{student.student_id}|Corrected Marksheet|90|"
            f"{issue_date.isoformat()}|1"
        )
        curr_hash = hashlib.sha256(
            f"{canonical}|{previous.curr_hash}".encode("utf-8")
        ).hexdigest()
        correction = AcademicRecord(
            record_id=2,
            student=student,
            record_type="Corrected Marksheet",
            marks_or_result=90,
            issue_date=issue_date,
            prev_hash=previous.curr_hash,
            curr_hash=curr_hash,
            created_by=creator_id,
            created_at=datetime(2026, 6, 2, 12, 0, 0),
            corrects_record_id=1,
        )
        db.session.add(correction)
        db.session.add(
            Certificate(
                certificate_no="CERT-2026-000002",
                record=correction,
                certificate_type="Corrected Marksheet",
                issued_at=datetime(2026, 6, 2, 12, 0, 0),
                is_revoked=False,
            )
        )
        db.session.commit()
    _login(client)

    response = client.get(
        "/api/verify-certificate?certificate_no=CERT-2026-000001"
    )

    assert response.get_json()["status"] == "VALID"
    assert response.get_json()["superseded"] is True
