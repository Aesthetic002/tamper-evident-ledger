import hashlib
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AcademicRecord, AuditLog, Certificate, Role, Student, UserAccount
from services.hash_service import GENESIS_HASH, verify_all_records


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
            "SECRET_KEY": "issue-test-secret-key-that-is-never-used-outside-tests",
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
                    email=f"{name}@issue.test",
                    password_hash=generate_password_hash("test-password"),
                    role=role,
                    is_active=True,
                )
            )
        db.session.add_all(
            [
                Student(
                    name="Issue Student",
                    roll_no="ROLL-001",
                    email="student1@issue.test",
                    branch="CS",
                    year_of_admission=2024,
                ),
                Student(
                    name="Other Student",
                    roll_no="ROLL-002",
                    email="student2@issue.test",
                    branch="IT",
                    year_of_admission=2024,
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


def _csrf_token(client):
    response = client.get("/issue")
    parser = CsrfTokenParser()
    parser.feed(response.get_data(as_text=True))
    assert parser.token
    return parser.token


def _add_original_record(app, student_id=1):
    with app.app_context():
        faculty_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="faculty@issue.test")
            .one()[0]
        )
        canonical = f"1|{student_id}|Semester 1 Marksheet|80|2024-06-01|"
        curr_hash = hashlib.sha256(
            f"{canonical}|{GENESIS_HASH}".encode("utf-8")
        ).hexdigest()
        db.session.add(
            AcademicRecord(
                record_id=1,
                student_id=student_id,
                record_type="Semester 1 Marksheet",
                marks_or_result=80,
                issue_date=date(2024, 6, 1),
                prev_hash=GENESIS_HASH,
                curr_hash=curr_hash,
                created_by=faculty_id,
                created_at=datetime(2024, 6, 1, 12, 0, 0),
            )
        )
        db.session.commit()


def _issue_data(client, **overrides):
    data = {
        "csrf_token": _csrf_token(client),
        "student_id": "1",
        "record_type": "Semester 2 Marksheet",
        "marks_or_result": "88",
    }
    data.update(overrides)
    return data


def test_student_search_returns_roll_number_matches(client):
    _login(client, "faculty@issue.test")

    response = client.get("/api/issue/students?q=ROLL-00")

    assert response.status_code == 200
    assert response.get_json()["students"] == [
        {"student_id": 1, "roll_no": "ROLL-001", "name": "Issue Student"},
        {"student_id": 2, "roll_no": "ROLL-002", "name": "Other Student"},
    ]


def test_issue_page_and_student_search_are_role_protected(client):
    _login(client, "verifier@issue.test")

    assert client.get("/issue").status_code == 403
    assert client.get("/api/issue/students?q=ROLL").status_code == 403


def test_issue_record_creates_chain_record_certificate_and_audit(client, app):
    _login(client, "faculty@issue.test")

    response = client.post("/api/issue", data=_issue_data(client))

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["certificate_no"] == (
        f"CERT-{datetime.now(timezone.utc).year}-000001"
    )
    assert payload["record_id"] == 1
    assert re.fullmatch(r"[0-9a-f]{64}", payload["curr_hash"])

    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        certificate = db.session.query(Certificate).one()
        audit = db.session.query(AuditLog).filter_by(
            action="ACADEMIC_RECORD_ISSUED"
        ).one()
        integrity_audit = db.session.query(AuditLog).filter_by(
            action="HASH_CHAIN_VERIFICATION"
        ).one()
        result = verify_all_records()

    assert record.prev_hash == GENESIS_HASH
    assert record.marks_or_result == 88
    assert certificate.certificate_no == payload["certificate_no"]
    assert certificate.record_id == record.record_id
    assert audit.action == "ACADEMIC_RECORD_ISSUED"
    assert audit.record_id == record.record_id
    assert integrity_audit.outcome == "SUCCESS"
    assert result["valid"] is True


@pytest.mark.parametrize("marks", ["-1", "101", "not-a-number", "80.5"])
def test_issue_rejects_marks_outside_integer_range(client, app, marks):
    _login(client, "faculty@issue.test")

    response = client.post(
        "/api/issue",
        data=_issue_data(client, marks_or_result=marks),
    )

    assert response.status_code == 400
    assert "0 to 100" in response.get_json()["error"]
    with app.app_context():
        assert db.session.query(AcademicRecord).count() == 0
        assert db.session.query(Certificate).count() == 0


def test_correction_must_belong_to_selected_student(client, app):
    _add_original_record(app, student_id=1)
    _login(client, "administrator@issue.test")

    response = client.post(
        "/api/issue",
        data=_issue_data(
            client,
            student_id="2",
            corrects_record_id="1",
        ),
    )

    assert response.status_code == 400
    assert "must belong to the selected student" in response.get_json()["error"]
    with app.app_context():
        assert db.session.query(AcademicRecord).count() == 1
        assert db.session.query(Certificate).count() == 0
        assert db.session.query(AuditLog).filter_by(
            action="HASH_CHAIN_VERIFICATION"
        ).count() == 0


def test_same_student_correction_is_added_to_the_hash_chain(client, app):
    _add_original_record(app)
    _login(client, "faculty@issue.test")

    response = client.post(
        "/api/issue",
        data=_issue_data(client, corrects_record_id="1"),
    )

    assert response.status_code == 201
    with app.app_context():
        corrected = db.session.get(AcademicRecord, 2)
        result = verify_all_records()

    assert corrected.corrects_record_id == 1
    assert result["valid"] is True
    assert result["total_records_checked"] == 2


def test_issue_refuses_to_append_to_an_invalid_chain(client, app):
    _add_original_record(app)
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.marks_or_result = 1
        db.session.commit()
    _login(client, "faculty@issue.test")

    response = client.post("/api/issue", data=_issue_data(client))

    assert response.status_code == 409
    assert "existing ledger chain is invalid" in response.get_json()["error"]
    with app.app_context():
        assert db.session.query(AcademicRecord).count() == 1
        assert db.session.query(Certificate).count() == 0
