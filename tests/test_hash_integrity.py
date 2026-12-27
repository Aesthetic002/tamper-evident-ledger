import hashlib
import json
from datetime import date, datetime
from html.parser import HTMLParser

import pytest
from sqlalchemy import event
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AcademicRecord, AuditLog, Role, Student, UserAccount
from services.hash_service import GENESIS_HASH, verify_all_records, verify_record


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
            "SECRET_KEY": "hash-integrity-test-secret-key-not-used-in-production",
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
                    email=f"{name}@integrity.test",
                    password_hash=generate_password_hash("test-password"),
                    role=role,
                    is_active=True,
                )
            )
        db.session.add(
            Student(
                name="Integrity Test Student",
                roll_no="INTEGRITY-001",
                email="student@integrity.test",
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


def _reference_hash(
    record_id,
    student_id,
    record_type,
    marks,
    issue_date,
    correction_id,
    previous_hash,
):
    correction = "" if correction_id is None else str(int(correction_id))
    canonical = (
        f"{int(record_id)}|{int(student_id)}|{record_type}|"
        f"{int(marks)}|{issue_date.strftime('%Y-%m-%d')}|{correction}"
    )
    return hashlib.sha256(
        f"{canonical}|{previous_hash}".encode("utf-8")
    ).hexdigest()


def add_chain(app, record_ids=(1, 2, 3)):
    with app.app_context():
        student_id = db.session.query(Student.student_id).one()[0]
        creator_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="faculty@integrity.test")
            .one()[0]
        )
        previous_hash = GENESIS_HASH
        issue_date = date(2024, 2, 12)

        for position, record_id in enumerate(record_ids):
            record_type = f"Semester {position + 1} Marksheet"
            marks = 70 + position
            current_hash = _reference_hash(
                record_id,
                student_id,
                record_type,
                marks,
                issue_date,
                None,
                previous_hash,
            )
            db.session.add(
                AcademicRecord(
                    record_id=record_id,
                    student_id=student_id,
                    record_type=record_type,
                    marks_or_result=marks,
                    issue_date=issue_date,
                    prev_hash=previous_hash,
                    curr_hash=current_hash,
                    created_by=creator_id,
                    created_at=datetime(2024, 2, 12, 9, position, 0),
                    corrects_record_id=None,
                )
            )
            previous_hash = current_hash

        db.session.commit()


def _record_result(result, record_id):
    return next(
        item for item in result["records"] if item["record_id"] == record_id
    )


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


def test_valid_hash_chain_and_multiple_records(app):
    add_chain(app, record_ids=(9, 3, 7))

    with app.app_context():
        result = verify_all_records()

    assert result["valid"] is True
    assert result["total_records_checked"] == 3
    assert result["valid_records"] == 3
    assert result["invalid_records"] == 0
    assert result["first_invalid_record_id"] is None
    assert [entry["record_id"] for entry in result["records"]] == [9, 3, 7]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("marks_or_result", 95),
        ("student_id", 999),
        ("record_type", "Changed record type"),
        ("curr_hash", "f" * 64),
    ],
)
def test_modified_record_content_is_detected(app, field, value):
    add_chain(app)

    with app.app_context():
        record = db.session.get(AcademicRecord, 2)
        setattr(record, field, value)
        result = verify_all_records()

    changed = _record_result(result, 2)
    expected_invalid_records = 2 if field == "curr_hash" else 1
    assert result["invalid_records"] == expected_invalid_records
    assert result["first_invalid_record_id"] == 2
    assert any("curr_hash" in reason for reason in changed["reasons"])


def test_modified_previous_hash_is_detected(app):
    add_chain(app)

    with app.app_context():
        record = db.session.get(AcademicRecord, 2)
        record.prev_hash = "f" * 64
        result = verify_all_records()

    changed = _record_result(result, 2)
    assert changed["valid"] is False
    assert any("preceding record 1" in reason for reason in changed["reasons"])


def test_incorrect_genesis_previous_hash_is_detected(app):
    add_chain(app)

    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.prev_hash = "f" * 64
        result = verify_all_records()

    genesis = _record_result(result, 1)
    assert genesis["valid"] is False
    assert any("Genesis" in reason for reason in genesis["reasons"])
    assert any("curr_hash" in reason for reason in genesis["reasons"])


def test_genesis_record_uses_64_zeroes(app):
    add_chain(app, record_ids=(1,))

    with app.app_context():
        result = verify_record(1)

    assert result["valid"] is True
    assert result["records"][0]["expected_previous_record_id"] is None


def test_broken_previous_hash_link_is_detected(app):
    add_chain(app, record_ids=(1, 2))

    with app.app_context():
        record = db.session.get(AcademicRecord, 2)
        record.prev_hash = "f" * 64
        record.curr_hash = _reference_hash(
            record.record_id,
            record.student_id,
            record.record_type,
            record.marks_or_result,
            record.issue_date,
            record.corrects_record_id,
            record.prev_hash,
        )
        result = verify_all_records()

    broken_link = _record_result(result, 2)
    assert broken_link["valid"] is False
    assert broken_link["expected_previous_record_id"] == 1
    assert any("preceding record 1" in reason for reason in broken_link["reasons"])


def test_missing_record_is_detected_by_the_following_link(app, monkeypatch):
    add_chain(app)

    with app.app_context():
        records = (
            db.session.query(AcademicRecord)
            .order_by(AcademicRecord.created_at, AcademicRecord.record_id)
            .all()
        )
        monkeypatch.setattr(
            "services.hash_service._ordered_records",
            lambda: [records[0], records[2]],
        )
        result = verify_all_records()

    following_record = _record_result(result, 3)
    assert following_record["valid"] is False
    assert any("preceding record 1" in reason for reason in following_record["reasons"])


def test_empty_database_returns_zero_counts(app):
    with app.app_context():
        result = verify_all_records()

    assert result["valid"] is True
    assert result["total_records_checked"] == 0
    assert result["valid_records"] == 0
    assert result["invalid_records"] == 0
    assert result["records"] == []


def test_individual_record_verification(app):
    add_chain(app)

    with app.app_context():
        valid_result = verify_record(2)
        missing_result = verify_record(999)

    assert valid_result["record_found"] is True
    assert valid_result["valid"] is True
    assert valid_result["total_records_checked"] == 1
    assert valid_result["records"][0]["record_id"] == 2
    assert missing_result["record_found"] is False
    assert missing_result["requested_record_id"] == 999


def test_service_verification_is_read_only(app):
    add_chain(app)

    with app.app_context():
        record_state = [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]
        statements = []

        def capture_statement(
            _connection, _cursor, statement, _parameters, _context, _many
        ):
            statements.append(statement.lstrip().split(None, 1)[0].upper())

        event.listen(db.engine, "before_cursor_execute", capture_statement)
        try:
            result = verify_all_records()
        finally:
            event.remove(db.engine, "before_cursor_execute", capture_statement)

        assert result["valid"] is True
        assert statements
        assert all(statement == "SELECT" for statement in statements)
        assert not db.session.new
        assert not db.session.dirty
        assert not db.session.deleted
        assert record_state == [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]


@pytest.mark.parametrize(
    "email",
    [
        "administrator@integrity.test",
        "faculty@integrity.test",
        "verifier@integrity.test",
    ],
)
def test_all_project_roles_can_view_integrity_report(client, app, email):
    add_chain(app, record_ids=(1,))
    _login(client, email)

    response = client.get("/integrity/")

    assert response.status_code == 200
    assert b"Hash-chain integrity" in response.data
    assert b"Records checked" in response.data
    assert b"Valid records" in response.data
    assert b"Invalid records" in response.data


def test_integrity_report_requires_login(client):
    response = client.get("/integrity/")

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/auth/login")


def test_ledger_records_endpoint_requires_login(client):
    response = client.get("/api/ledger/records")

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/auth/login")


def test_ledger_page_renders_for_authorized_user(client):
    _login(client, "administrator@integrity.test")

    response = client.get("/ledger")

    assert response.status_code == 200
    assert b"Academic record chain" in response.data
    assert b"Verify chain" in response.data
    assert b"ledger.js" in response.data


def test_ledger_records_endpoint_paginates_and_includes_corrections(
    client, app
):
    add_chain(app, record_ids=tuple(range(1, 23)))
    with app.app_context():
        corrected = db.session.get(AcademicRecord, 2)
        corrected.corrects_record_id = 1
        corrected.curr_hash = _reference_hash(
            corrected.record_id,
            corrected.student_id,
            corrected.record_type,
            corrected.marks_or_result,
            corrected.issue_date,
            corrected.corrects_record_id,
            corrected.prev_hash,
        )
        db.session.commit()
    _login(client, "administrator@integrity.test")

    first_page = client.get("/api/ledger/records?page=1").get_json()
    second_page = client.get("/api/ledger/records?page=2").get_json()
    correction = client.get(
        "/api/ledger/records?record_id=2"
    ).get_json()

    assert first_page["page"] == 1
    assert first_page["per_page"] == 20
    assert first_page["total_records"] == 22
    assert len(first_page["records"]) == 20
    assert second_page["page"] == 2
    assert len(second_page["records"]) == 2
    assert correction["records"][0]["corrects_record_id"] == 1
    assert set(correction["records"][0]) == {
        "record_id",
        "marks_or_result",
        "prev_hash",
        "curr_hash",
        "corrects_record_id",
    }


def test_json_chain_verification_returns_failure_details_and_appends_audit(
    client, app
):
    add_chain(app, record_ids=(1, 2))
    with app.app_context():
        record = db.session.get(AcademicRecord, 2)
        record.marks_or_result = 99
        db.session.commit()
        original_hashes = [
            (item.record_id, item.prev_hash, item.curr_hash)
            for item in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]
    _login(client, "administrator@integrity.test")

    response = client.get("/integrity/api/verify")

    assert response.status_code == 200
    payload = response.get_json()
    failure = payload["records"][1]
    assert payload["valid"] is False
    assert payload["total_records_checked"] == 2
    assert payload["first_invalid_record_id"] == 2
    assert failure["failure_type"] == "CURR_HASH_MISMATCH"
    assert "curr_hash" in failure["detail"]
    assert failure["failures"][0]["failure_type"] == "CURR_HASH_MISMATCH"
    with app.app_context():
        records_after = [
            (item.record_id, item.prev_hash, item.curr_hash)
            for item in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]
        audit = db.session.query(AuditLog).one()

    assert records_after == original_hashes
    assert audit.action == "HASH_CHAIN_VERIFICATION"
    assert audit.outcome == "FAILURE"

def test_user_with_unauthorized_role_cannot_view_integrity_report(client, app):
    _login(client, "administrator@integrity.test")

    with app.app_context():
        role = db.session.query(Role).filter_by(
            role_name="Administrator"
        ).one()
        role.role_name = "Observer"
        db.session.commit()

    response = client.get("/integrity/")

    assert response.status_code == 403
    with app.app_context():
        assert db.session.query(AuditLog).count() == 0


def test_integrity_report_appends_audit_without_changing_records(
    client, app
):
    add_chain(app, record_ids=(1, 2))
    with app.app_context():
        admin_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@integrity.test")
            .one()[0]
        )
        existing_audit = AuditLog(
            user_id=admin_id,
            record_id=1,
            action="EXISTING_EVENT",
            outcome="SUCCESS",
            action_time=datetime(2024, 1, 1, 12, 0, 0),
            details="Preserve this existing audit entry.",
        )
        db.session.add(existing_audit)
        db.session.commit()
        existing_audit_snapshot = (
            existing_audit.log_id,
            existing_audit.user_id,
            existing_audit.record_id,
            existing_audit.action,
            existing_audit.outcome,
            existing_audit.action_time,
            existing_audit.details,
        )

    _login(client, "administrator@integrity.test")

    with app.app_context():
        before = [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]

    response = client.get("/integrity/")
    assert response.status_code == 200
    assert b"Verification time:" in response.data

    with app.app_context():
        after = [
            (record.record_id, record.prev_hash, record.curr_hash)
            for record in db.session.query(AcademicRecord)
            .order_by(AcademicRecord.record_id)
            .all()
        ]
        audit_rows = db.session.query(AuditLog).order_by(AuditLog.log_id).all()
        verification_audit = audit_rows[-1]
        details = json.loads(verification_audit.details)
        preserved_audit_snapshot = (
            audit_rows[0].log_id,
            audit_rows[0].user_id,
            audit_rows[0].record_id,
            audit_rows[0].action,
            audit_rows[0].outcome,
            audit_rows[0].action_time,
            audit_rows[0].details,
        )

    assert after == before
    assert len(audit_rows) == 2
    assert preserved_audit_snapshot == existing_audit_snapshot
    assert verification_audit.user_id == admin_id
    assert verification_audit.record_id is None
    assert verification_audit.action == "HASH_CHAIN_VERIFICATION"
    assert verification_audit.outcome == "SUCCESS"
    assert details["total_records_checked"] == 2
    assert details["valid_records"] == 2
    assert details["invalid_records"] == 0
    assert details["failure_reasons"] == []
    assert details["verified_at"].endswith("+00:00")
    assert verification_audit.action_time is not None


def test_corrupt_hashes_are_not_repaired_by_route(client, app):
    add_chain(app, record_ids=(1,))
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.prev_hash = "a" * 64
        record.curr_hash = "b" * 64
        db.session.commit()
        corrupted_hashes = (record.prev_hash, record.curr_hash)
    _login(client, "administrator@integrity.test")

    response = client.get("/integrity/")

    assert response.status_code == 200
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        assert (record.prev_hash, record.curr_hash) == corrupted_hashes


def test_failed_verification_audit_includes_failure_reasons(client, app):
    add_chain(app, record_ids=(1,))
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.marks_or_result = 99
        db.session.commit()
    _login(client, "administrator@integrity.test")

    response = client.get("/integrity/")

    assert response.status_code == 200
    with app.app_context():
        audit = db.session.query(AuditLog).one()
        details = json.loads(audit.details)

    assert audit.action == "HASH_CHAIN_VERIFICATION"
    assert audit.outcome == "FAILURE"
    assert audit.record_id is None
    assert details["total_records_checked"] == 1
    assert details["valid_records"] == 0
    assert details["invalid_records"] == 1
    assert details["failure_reasons"][0]["record_id"] == 1
    assert any("curr_hash" in reason for reason in details["failure_reasons"][0]["reasons"])
    assert "verified_at" in details


def test_individual_integrity_route_audits_the_selected_record(client, app):
    add_chain(app)
    _login(client, "administrator@integrity.test")

    response = client.get("/integrity/records/2")

    assert response.status_code == 200
    assert b"Records checked" in response.data
    with app.app_context():
        audit = db.session.query(AuditLog).one()
        user_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="administrator@integrity.test")
            .one()[0]
        )
        details = json.loads(audit.details)
        assert audit.user_id == user_id
        assert audit.record_id == 2
        assert audit.action == "HASH_CHAIN_VERIFICATION"
        assert audit.outcome == "SUCCESS"
        assert details["total_records_checked"] == 1
        assert details["valid_records"] == 1
        assert details["invalid_records"] == 0
        assert "verified_at" in details


def test_missing_record_audit_uses_null_foreign_key(client, app):
    _login(client, "administrator@integrity.test")

    response = client.get("/integrity/records/999")

    assert response.status_code == 200
    with app.app_context():
        audit = db.session.query(AuditLog).one()
        details = json.loads(audit.details)

    assert audit.record_id is None
    assert audit.outcome == "FAILURE"
    assert details["requested_record_id"] == 999
    assert details["failure_reasons"][0]["record_id"] == 999


def test_verification_exception_is_audited_and_reraised(client, app, monkeypatch):
    _login(client, "administrator@integrity.test")

    def fail_verification():
        raise RuntimeError("hash verification failed")

    monkeypatch.setattr(
        "routes.integrity.verify_all_records",
        fail_verification,
    )

    with pytest.raises(RuntimeError, match="hash verification failed"):
        client.get("/integrity/")

    with app.app_context():
        audit = db.session.query(AuditLog).one()
        details = json.loads(audit.details)

    assert audit.action == "HASH_CHAIN_VERIFICATION"
    assert audit.outcome == "FAILURE"
    assert details["failure_reasons"][0]["reasons"] == [
        "Verification could not complete because of RuntimeError."
    ]


def test_audit_failure_does_not_hide_verification_exception(
    client, monkeypatch
):
    from sqlalchemy.exc import SQLAlchemyError

    _login(client, "administrator@integrity.test")

    def fail_verification():
        raise RuntimeError("original hash verification error")

    def fail_audit(*_args, **_kwargs):
        raise SQLAlchemyError("audit storage unavailable")

    monkeypatch.setattr(
        "routes.integrity.verify_all_records",
        fail_verification,
    )
    monkeypatch.setattr("routes.integrity._append_audit", fail_audit)

    with pytest.raises(RuntimeError, match="original hash verification error"):
        client.get("/integrity/")
