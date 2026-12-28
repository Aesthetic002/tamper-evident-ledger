from datetime import date, datetime

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AcademicRecord, Role, Student, UserAccount
from services.chain_view import WINDOW_SIZE, chain_window
from services.hash_service import (
    GENESIS_HASH,
    calculate_record_hash,
    verify_all_records,
)


@pytest.fixture
def app():
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "chain-view-secret-key-that-is-only-for-tests",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": False,
        }
    )
    with test_app.app_context():
        db.create_all()
        role = Role(role_name="Faculty")
        account = UserAccount(
            name="Chain Faculty",
            email="faculty@chain.test",
            password_hash=generate_password_hash("test-password"),
            role=role,
        )
        student = Student(
            name="Chain Student",
            roll_no="CHAIN-1",
            email="student@chain.test",
            branch="CS",
            year_of_admission=2024,
        )
        db.session.add_all([account, student])
        db.session.flush()
        previous_hash = GENESIS_HASH
        for record_id in range(1, 11):
            record = AcademicRecord(
                record_id=record_id,
                student_id=student.student_id,
                record_type="Semester 1 Marksheet",
                marks_or_result=60 + record_id,
                issue_date=date(2024, 6, 1),
                prev_hash=previous_hash,
                created_by=account.user_id,
                created_at=datetime(2024, 6, 1, 9, record_id),
            )
            record.curr_hash = calculate_record_hash(record)
            previous_hash = record.curr_hash
            db.session.add(record)
        db.session.commit()
        yield test_app
        db.session.remove()
        db.drop_all()


def _labels():
    return {
        block["record_id"]: block["label"]
        for block in chain_window(verify_all_records())
    }


def _dashboard(app):
    client = app.test_client()
    client.post(
        "/auth/login",
        data={"email": "faculty@chain.test", "password": "test-password"},
    )
    return client.get("/faculty/dashboard").get_data(as_text=True)


def test_valid_chain_shows_the_newest_records(app):
    labels = _labels()

    assert list(labels) == list(range(11 - WINDOW_SIZE, 11))
    assert set(labels.values()) == {"Valid"}
    assert "The chain is intact" in _dashboard(app)


def test_edited_record_is_marked_changed(app):
    db.session.get(AcademicRecord, 4).marks_or_result = 99
    db.session.commit()

    labels = _labels()
    assert labels[3] == "Valid"
    assert labels[4] == "Changed"
    assert labels[5] == "After the break"
    assert "Record 4 was changed" in _dashboard(app)


def test_removed_record_is_not_reported_as_an_edit(app):
    db.session.delete(db.session.get(AcademicRecord, 4))
    db.session.commit()

    assert _labels()[5] == "Link broken"
    html = _dashboard(app)
    assert "The chain breaks at record 5" in html
    assert "was changed" not in html


def test_empty_ledger_has_no_blocks(app):
    db.session.query(AcademicRecord).delete()
    db.session.commit()

    assert chain_window(verify_all_records()) == []
    assert "The ledger is empty" in _dashboard(app)
