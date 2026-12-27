import hashlib
import io
import warnings
from datetime import date, datetime
from html.parser import HTMLParser

import pymupdf as fitz
import pytest
from PIL import Image
from sqlalchemy.exc import SAWarning
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import (
    AcademicRecord,
    AuditLog,
    Certificate,
    DocumentCheck,
    Role,
    Student,
    UserAccount,
)
from ocr.extractor import (
    DocumentExtractionError,
    DocumentValidationError,
    _ocr_image,
    extract_certificate_fields,
    extract_document,
)
from services.hash_service import GENESIS_HASH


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
def app():
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "ocr-document-test-secret-key-that-is-not-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
            "WTF_CSRF_ENABLED": True,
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
        accounts = {
            name: UserAccount(
                name=f"Test {name.title()}",
                email=f"{name}@ocr.test",
                password_hash=generate_password_hash("test-password"),
                role=role,
                is_active=True,
            )
            for name, role in roles.items()
        }
        db.session.add_all(accounts.values())
        student = Student(
            name="Synthetic OCR Student",
            roll_no="OCR-TEST-001",
            email="student@ocr.test",
            branch="CS",
            year_of_admission=2024,
        )
        db.session.add(student)
        db.session.flush()
        record_id = 1
        issue_date = date(2026, 6, 1)
        canonical = (
            f"{record_id}|{student.student_id}|Semester 1 Marksheet|"
            f"82|{issue_date.isoformat()}|"
        )
        curr_hash = hashlib.sha256(
            f"{canonical}|{GENESIS_HASH}".encode("utf-8")
        ).hexdigest()
        record = AcademicRecord(
            record_id=record_id,
            student=student,
            record_type="Semester 1 Marksheet",
            marks_or_result=82,
            issue_date=issue_date,
            prev_hash=GENESIS_HASH,
            curr_hash=curr_hash,
            created_by=accounts["faculty"].user_id,
            created_at=datetime(2026, 6, 1, 10, 0),
        )
        db.session.add(record)
        db.session.add(
            Certificate(
                certificate_id=1,
                certificate_no="CERT-2026-000001",
                record=record,
                certificate_type="Semester Marksheet",
                issued_at=datetime(2026, 6, 1, 10, 0),
                is_revoked=False,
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


def _certificate_pdf(marks=82, student_id=1):
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            (
                "Certificate No: CERT-2026-000001",
                f"Student ID: {student_id}",
                "Student Name: Synthetic OCR Student",
                "Roll No: OCR-TEST-001",
                "Record Type: Semester 1 Marksheet",
                f"Marks: {marks}",
                "Issue Date: 2026-06-01",
            )
        ),
    )
    payload = document.tobytes()
    document.close()
    return payload


def _post_document(client, filename, payload, content_type=None):
    uploaded_file = (io.BytesIO(payload), filename)
    if content_type:
        uploaded_file = (*uploaded_file, content_type)
    return client.post(
        "/api/document-check",
        data={
            "csrf_token": _token(client, "/document-check"),
            "document": uploaded_file,
        },
        content_type="multipart/form-data",
    )


def _scanned_pdf():
    image = Image.new("RGB", (900, 420), color="white")
    image_buffer = io.BytesIO()
    image.save(image_buffer, format="PNG")

    document = fitz.open()
    page = document.new_page(width=450, height=210)
    page.insert_image(page.rect, stream=image_buffer.getvalue())
    payload = document.tobytes()
    document.close()
    return payload


def test_pdf_verification_appends_audit_and_preserves_existing_history(
    app,
    client,
):
    with app.app_context():
        verifier_id = (
            db.session.query(UserAccount.user_id)
            .filter_by(email="verifier@ocr.test")
            .one()[0]
        )
        db.session.add(
            AuditLog(
                user_id=verifier_id,
                action="EXISTING_HISTORY",
                outcome="SUCCESS",
                details="preserve",
            )
        )
        db.session.commit()
        record = db.session.get(AcademicRecord, 1)
        hash_snapshot = (record.marks_or_result, record.prev_hash, record.curr_hash)
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "certificate.pdf", _certificate_pdf())

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "VERIFIED"
    assert payload["integrity"]["valid"] is True
    assert all(item["match"] is True for item in payload["comparisons"])
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        assert (record.marks_or_result, record.prev_hash, record.curr_hash) == hash_snapshot
        assert db.session.query(DocumentCheck).one().expected_result == "VERIFIED"
        assert db.session.query(DocumentCheck).one().is_tampered is None
        existing = db.session.query(AuditLog).filter_by(
            action="EXISTING_HISTORY"
        ).one()
        assert existing.details == "preserve"
        actions = {
            audit.action
            for audit in db.session.query(AuditLog).all()
        }
        assert {
            "CERTIFICATE_UPLOAD",
            "OCR_EXTRACTION",
            "CERTIFICATE_VERIFICATION",
            "HASH_CHAIN_VERIFICATION",
        } <= actions


def test_embedded_text_pdf_does_not_require_tesseract(monkeypatch):
    def fail_if_called(_image):
        raise AssertionError("Tesseract should not run for embedded text.")

    monkeypatch.setattr("ocr.extractor._ocr_image", fail_if_called)

    extraction = extract_document(
        _certificate_pdf(),
        "certificate.pdf",
        "application/pdf",
    )

    assert extraction["engine"] == "PyMuPDF text"
    assert "Synthetic OCR Student" in extraction["text"]
    assert extract_certificate_fields(extraction["text"])["marks"] == 82


def test_scanned_pdf_uses_ocr_fallback_and_matches_ledger(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        "ocr.extractor._ocr_image",
        lambda _image: (
            "\n".join(
                (
                    "Certificate No: CERT-2026-000001",
                    "Student ID: 1",
                    "Student Name: Synthetic OCR Student",
                    "Register Number: OCR-TEST-001",
                    "Record Type: Semester 1 Marksheet",
                    "Marks: 82",
                    "Issue Date: 2026-06-01",
                )
            ),
            94.0,
        ),
    )

    extraction = extract_document(
        _scanned_pdf(),
        "scanned.pdf",
        "application/pdf",
    )
    fields = extract_certificate_fields(extraction["text"])
    _login(client, "verifier@ocr.test")
    response = _post_document(
        client,
        "scanned.pdf",
        _scanned_pdf(),
        "application/pdf",
    )

    assert extraction["engine"] == "PyMuPDF and Tesseract"
    assert fields["roll_no"] == "OCR-TEST-001"
    assert response.status_code == 200
    assert response.get_json()["status"] == "VERIFIED"


@pytest.mark.parametrize(
    ("image_format", "filename", "content_type"),
    [
        ("PNG", "certificate.png", "image/png"),
        ("JPEG", "certificate.jpg", "image/jpeg"),
        ("JPEG", "certificate.jpeg", "image/jpeg"),
    ],
)
def test_supported_images_are_sent_to_ocr(
    monkeypatch,
    image_format,
    filename,
    content_type,
):
    image = Image.new("RGB", (20, 20), color="white")
    image_buffer = io.BytesIO()
    image.save(image_buffer, format=image_format)
    ocr_calls = []
    monkeypatch.setattr(
        "ocr.extractor._ocr_image",
        lambda processed_image: (
            ocr_calls.append(processed_image.mode) or ("Marks: 82", 91.0)
        ),
    )

    extraction = extract_document(
        image_buffer.getvalue(),
        filename,
        content_type,
    )

    assert extraction["engine"] == "Tesseract"
    assert extraction["text"] == "Marks: 82"
    assert ocr_calls == ["RGB"]


def test_tesseract_receives_a_grayscale_pillow_image(monkeypatch, app):
    import pytesseract

    image_modes = []

    def inspect_image(image, **_kwargs):
        image_modes.append(image.mode)
        return {
            "text": [],
            "conf": [],
            "block_num": [],
            "par_num": [],
            "line_num": [],
        }

    monkeypatch.setattr(pytesseract, "image_to_data", inspect_image)
    with app.app_context():
        text, confidence = _ocr_image(
            Image.new("RGB", (20, 20), color="white")
        )

    assert image_modes == ["L"]
    assert text == ""
    assert confidence == 0


def test_mismatched_mime_type_is_rejected():
    with pytest.raises(DocumentValidationError, match="does not match"):
        extract_document(
            _certificate_pdf(),
            "certificate.pdf",
            "image/png",
        )


def test_empty_upload_is_rejected():
    with pytest.raises(DocumentValidationError, match="empty"):
        extract_document(b"", "certificate.pdf", "application/pdf")


def test_mismatched_upload_mime_is_rejected_by_route(client):
    _login(client, "verifier@ocr.test")

    response = _post_document(
        client,
        "certificate.pdf",
        _certificate_pdf(),
        "image/png",
    )

    assert response.status_code == 400
    assert "does not match" in response.get_json()["error"]


def test_missing_tesseract_has_a_clear_error(monkeypatch, app):
    import pytesseract
    from pytesseract.pytesseract import TesseractNotFoundError

    def missing_tesseract(*_args, **_kwargs):
        raise TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_data", missing_tesseract)
    with app.app_context():
        with pytest.raises(DocumentExtractionError, match="TESSERACT_CMD"):
            _ocr_image(Image.new("RGB", (20, 20), color="white"))


def test_missing_tesseract_message_is_returned_for_manual_review(
    client,
    monkeypatch,
):
    def missing_tesseract(_image):
        raise DocumentExtractionError(
            "Tesseract OCR was not found. Set TESSERACT_CMD to tesseract.exe."
        )

    monkeypatch.setattr("ocr.extractor._ocr_image", missing_tesseract)
    _login(client, "verifier@ocr.test")

    response = _post_document(
        client,
        "scanned.pdf",
        _scanned_pdf(),
        "application/pdf",
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["status"] == "REVIEW REQUIRED"
    assert "Tesseract OCR was not found" in result["message"]


def test_modified_marks_are_reported_as_mismatch_not_proof_of_tampering(
    app,
    client,
):
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "certificate.pdf", _certificate_pdf(99))

    assert response.status_code == 200
    result = response.get_json()
    assert result["status"] == "MISMATCH"
    assert result["mismatched_fields"] == ["marks"]
    with app.app_context():
        document_check = db.session.query(DocumentCheck).one()
        assert document_check.expected_result == "MISMATCH"
        assert document_check.is_tampered is None


def test_modified_student_id_is_reported_as_mismatch(client):
    _login(client, "verifier@ocr.test")

    response = _post_document(
        client,
        "certificate.pdf",
        _certificate_pdf(student_id=999),
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["status"] == "MISMATCH"
    assert result["mismatched_fields"] == ["student_id"]


def test_missing_document_fields_require_manual_review(client):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Certificate No: CERT-2026-000001")
    payload = document.tobytes()
    document.close()
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "partial.pdf", payload)

    assert response.status_code == 200
    result = response.get_json()
    assert result["status"] == "REVIEW REQUIRED"
    assert any(comparison["match"] is None for comparison in result["comparisons"])


def test_low_confidence_image_requires_manual_review(app, client, monkeypatch):
    import ocr.extractor

    image = Image.new("RGB", (4, 4), color="white")
    image_buffer = io.BytesIO()
    image.save(image_buffer, format="PNG")
    monkeypatch.setattr(
        ocr.extractor,
        "_ocr_image",
        lambda _image: (
            "Certificate No: CERT-2026-000001\n"
            "Student ID: 1\n"
            "Student Name: Synthetic OCR Student\n"
            "Roll No: OCR-TEST-001\n"
            "Record Type: Semester 1 Marksheet\n"
            "Issue Date: 2026-06-01\n"
            "Marks: 82",
            35.0,
        ),
    )
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "certificate.png", image_buffer.getvalue())

    assert response.status_code == 200
    assert response.get_json()["status"] == "REVIEW REQUIRED"
    with app.app_context():
        assert db.session.query(DocumentCheck).one().expected_result == "REVIEW REQUIRED"


def test_invalid_file_is_rejected_and_saved_for_review(app, client):
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "certificate.txt", b"not a certificate")

    assert response.status_code == 400
    with app.app_context():
        check = db.session.query(DocumentCheck).one()
        assert check.expected_result == "REVIEW REQUIRED"
        assert check.is_tampered is None
        assert db.session.query(AuditLog).filter_by(
            action="OCR_EXTRACTION",
            outcome="FAILURE",
        ).count() == 1


def test_oversized_file_is_rejected(client):
    _login(client, "verifier@ocr.test")

    response = _post_document(
        client,
        "certificate.pdf",
        b"%PDF-" + b"x" * (5 * 1024 * 1024 + 1),
    )

    assert response.status_code == 413


def test_integrity_failure_is_distinct_from_ocr_mismatch_and_read_only(
    app,
    client,
):
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        record.marks_or_result = 45
        db.session.commit()
        original_hashes = (record.prev_hash, record.curr_hash)
    _login(client, "verifier@ocr.test")

    response = _post_document(client, "certificate.pdf", _certificate_pdf())

    assert response.status_code == 200
    assert response.get_json()["status"] == "INTEGRITY FAILURE"
    with app.app_context():
        record = db.session.get(AcademicRecord, 1)
        assert (record.prev_hash, record.curr_hash) == original_hashes
        assert record.marks_or_result == 45


def test_document_verification_is_verifier_only(client):
    _login(client, "faculty@ocr.test")
    assert client.get("/document-check").status_code == 403
    response = client.post(
        "/api/document-check",
        data={"csrf_token": _token(client, "/faculty/dashboard")},
    )
    assert response.status_code == 403


def test_history_is_scoped_and_admin_stats_are_available(app):
    with app.app_context():
        verifier = db.session.query(UserAccount).filter_by(
            email="verifier@ocr.test"
        ).one()
        check = DocumentCheck(
            file_name="synthetic.pdf",
            certificate_no="CERT-2026-000001",
            expected_result="VERIFIED",
            scan_quality="HIGH",
            is_tampered=None,
        )
        db.session.add(check)
        db.session.flush()
        db.session.add(
            AuditLog(
                user_id=verifier.user_id,
                record_id=1,
                action="CERTIFICATE_VERIFICATION",
                outcome="SUCCESS",
                details=(
                    '{"document_check_id":'
                    f'{check.doc_id},"status":"VERIFIED",'
                    '"mismatched_fields":[]}'
                ),
            )
        )
        db.session.add_all(
            [
                AuditLog(
                    user_id=verifier.user_id,
                    action="CERTIFICATE_VERIFICATION",
                    outcome="FAILURE",
                    action_time=datetime(2026, 6, 2, 10, 0),
                    details='{"certificate_id":null,"result":"NOT_FOUND"}',
                ),
                AuditLog(
                    user_id=verifier.user_id,
                    action="CERTIFICATE_VERIFICATION",
                    outcome="FAILURE",
                    action_time=datetime(2026, 6, 3, 10, 0),
                    details=(
                        '{"document_check_id":"not-a-document-id",'
                        '"status":"REVIEW REQUIRED"}'
                    ),
                ),
            ]
        )
        db.session.commit()

    verifier_client = app.test_client()
    _login(verifier_client, "verifier@ocr.test")
    with warnings.catch_warnings(record=True) as caught_warnings:
        warnings.simplefilter("always", SAWarning)
        history = verifier_client.get("/api/document-check/history")
    assert not [
        warning
        for warning in caught_warnings
        if issubclass(warning.category, SAWarning)
    ]
    assert history.status_code == 200
    payload = history.get_json()
    assert payload["total"] == 1
    assert len(payload["items"]) == 1
    assert payload["items"][0]["document_check_id"] == 1
    assert payload["items"][0]["certificate_no"] == "CERT-2026-000001"

    admin_client = app.test_client()
    _login(admin_client, "administrator@ocr.test")
    stats = admin_client.get("/api/document-check/stats")
    assert stats.status_code == 200
    assert stats.get_json()["total"] == 1
    assert stats.get_json()["verified"] == 1
