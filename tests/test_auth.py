from datetime import date
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import AcademicRecord, Certificate, Role, Student, UserAccount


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
            "SECRET_KEY": "test-secret-key-that-is-never-used-outside-tests",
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

        accounts = {
            "admin": UserAccount(
                name="Test Administrator",
                email="admin@example.test",
                password_hash=generate_password_hash(
                    "admin-test-password",
                    method="pbkdf2:sha256:1000000",
                ),
                role=roles["administrator"],
                is_active=True,
            ),
            "faculty": UserAccount(
                name="Test Faculty",
                email="faculty@example.test",
                password_hash=generate_password_hash("faculty-test-password"),
                role=roles["faculty"],
                is_active=True,
            ),
            "verifier": UserAccount(
                name="Test Verifier",
                email="verifier@example.test",
                password_hash=generate_password_hash("verifier-test-password"),
                role=roles["verifier"],
                is_active=True,
            ),
            "inactive": UserAccount(
                name="Inactive Test Account",
                email="inactive@example.test",
                password_hash=generate_password_hash("inactive-test-password"),
                role=roles["faculty"],
                is_active=False,
            ),
        }
        db.session.add_all(accounts.values())
        db.session.flush()

        student = Student(
            name="Test Student",
            roll_no="TEST-001",
            email="student@example.test",
            branch="CS",
            year_of_admission=2025,
        )
        db.session.add(student)
        db.session.flush()
        record = AcademicRecord(
            student=student,
            record_type="Test Marksheet",
            marks_or_result=85,
            issue_date=date(2025, 6, 1),
            prev_hash="0" * 64,
            curr_hash="1" * 64,
            creator=accounts["faculty"],
        )
        db.session.add(record)
        db.session.flush()
        db.session.add(
            Certificate(
                certificate_no="TEST-CERT-001",
                record=record,
                certificate_type="Test Marksheet",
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


def csrf_token(client, path="/auth/login"):
    response = client.get(path)
    parser = CsrfTokenParser()
    parser.feed(response.get_data(as_text=True))
    assert parser.token
    return parser.token


def login(client, email, password):
    token = csrf_token(client)
    return client.post(
        "/auth/login",
        data={"email": email, "password": password, "csrf_token": token},
    )


def test_login_page_loads(client):
    response = client.get("/auth/login")

    assert response.status_code == 200
    assert b"Sign in" in response.data
    assert b'id="login-form"' in response.data
    assert b'class="sidebar"' not in response.data
    assert b'name="csrf_token"' in response.data


def test_root_redirects_unauthenticated_users_to_login(client):
    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/auth/login"


def test_login_requires_csrf_token(client):
    response = client.post(
        "/auth/login",
        data={"email": "admin@example.test", "password": "admin-test-password"},
    )

    assert response.status_code == 400


def test_session_and_csrf_security_configuration(app):
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["WTF_CSRF_ENABLED"] is True


@pytest.mark.parametrize(
    ("email", "password", "dashboard_path", "user_name"),
    [
        (
            "admin@example.test",
            "admin-test-password",
            "/admin/dashboard",
            "Test Administrator",
        ),
        (
            "faculty@example.test",
            "faculty-test-password",
            "/faculty/dashboard",
            "Test Faculty",
        ),
        (
            "verifier@example.test",
            "verifier-test-password",
            "/verifier/dashboard",
            "Test Verifier",
        ),
    ],
)
def test_valid_login_redirects_to_role_dashboard(
    client, email, password, dashboard_path, user_name
):
    response = login(client, email, password)
    assert response.status_code == 302
    assert response.headers["Location"].endswith(dashboard_path)

    dashboard = client.get(dashboard_path)
    assert dashboard.status_code == 200
    assert user_name.encode() in dashboard.data
    assert b"Total students" in dashboard.data
    assert b"Academic records" in dashboard.data
    assert b"Certificates" in dashboard.data
    assert b">1</strong>" in dashboard.data
    assert b"password_hash" not in dashboard.data
    assert b"test-secret-key" not in dashboard.data


def test_invalid_login_uses_generic_error(client):
    response = login(client, "missing@example.test", "wrong-password")
    unknown_account_response = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Invalid email or password." in unknown_account_response
    assert "wrong-password" not in unknown_account_response

    response = login(client, "faculty@example.test", "wrong-password")
    assert "Invalid email or password." in response.get_data(as_text=True)


def test_inactive_account_is_rejected_with_generic_error(client):
    response = login(client, "inactive@example.test", "inactive-test-password")

    assert response.status_code == 200
    assert b"Invalid email or password." in response.data
    assert client.get("/faculty/dashboard").status_code == 302


@pytest.mark.parametrize(
    ("email", "password", "dashboard_path"),
    [
        ("admin@example.test", "admin-test-password", "/admin/dashboard"),
        ("faculty@example.test", "faculty-test-password", "/faculty/dashboard"),
        (
            "verifier@example.test",
            "verifier-test-password",
            "/verifier/dashboard",
        ),
    ],
)
def test_logout_requires_csrf_and_ends_session(
    client, email, password, dashboard_path
):
    login_response = login(client, email, password)
    assert login_response.status_code == 302
    assert client.post("/auth/logout").status_code == 400

    token = csrf_token(client, dashboard_path)
    response = client.post("/auth/logout", data={"csrf_token": token})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/auth/login")
    assert client.get(dashboard_path).status_code == 302


@pytest.mark.parametrize(
    "path",
    [
        "/admin/dashboard",
        "/faculty/dashboard",
        "/verifier/dashboard",
    ],
)
def test_unauthenticated_users_are_redirected_to_login(client, path):
    response = client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/auth/login")


def test_administrator_can_access_administrator_dashboard(client):
    login(client, "admin@example.test", "admin-test-password")

    response = client.get("/admin/dashboard")

    assert response.status_code == 200
    assert b"Administrator dashboard" in response.data


def test_faculty_cannot_access_administrator_dashboard(client):
    login(client, "faculty@example.test", "faculty-test-password")

    response = client.get("/admin/dashboard")

    assert response.status_code == 403
    assert b"You are not authorized" in response.data


def test_verifier_cannot_access_faculty_dashboard(client):
    login(client, "verifier@example.test", "verifier-test-password")

    response = client.get("/faculty/dashboard")

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("email", "password", "dashboard_path"),
    [
        ("admin@example.test", "admin-test-password", "/admin/dashboard"),
        ("faculty@example.test", "faculty-test-password", "/faculty/dashboard"),
        (
            "verifier@example.test",
            "verifier-test-password",
            "/verifier/dashboard",
        ),
    ],
)
def test_authenticated_user_is_redirected_to_role_dashboard(
    client, email, password, dashboard_path
):
    login(client, email, password)

    response = client.get("/auth/login")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(dashboard_path)


@pytest.mark.parametrize(
    ("email", "password", "dashboard_path"),
    [
        ("admin@example.test", "admin-test-password", "/admin/dashboard"),
        ("faculty@example.test", "faculty-test-password", "/faculty/dashboard"),
        (
            "verifier@example.test",
            "verifier-test-password",
            "/verifier/dashboard",
        ),
    ],
)
def test_root_redirects_authenticated_users_to_their_role_dashboard(
    client, email, password, dashboard_path
):
    login(client, email, password)

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(dashboard_path)


ROLE_ACCOUNTS = {
    "administrator": ("admin@example.test", "admin-test-password"),
    "faculty": ("faculty@example.test", "faculty-test-password"),
    "verifier": ("verifier@example.test", "verifier-test-password"),
}

ROLE_PROTECTED_GET_ROUTES = [
    ("/admin/dashboard", {"administrator"}),
    ("/faculty/dashboard", {"faculty"}),
    ("/verifier/dashboard", {"verifier"}),
    ("/ledger", {"administrator", "faculty", "verifier"}),
    ("/api/ledger/records", {"administrator", "faculty", "verifier"}),
    ("/integrity/", {"administrator", "faculty", "verifier"}),
    ("/integrity/records/1", {"administrator", "faculty", "verifier"}),
    ("/integrity/api/verify", {"administrator", "faculty", "verifier"}),
    ("/issue", {"administrator", "faculty"}),
    ("/api/issue/students?q=TE", {"administrator", "faculty"}),
    ("/anomaly-alerts", {"administrator", "faculty"}),
    ("/api/ai/anomalies", {"administrator", "faculty"}),
    ("/verify", {"verifier"}),
    ("/api/document-check/history", {"administrator", "verifier"}),
    ("/api/verify-certificate?certificate_no=UNKNOWN", {"verifier"}),
    ("/document-check", {"verifier"}),
    ("/api/document-check/stats", {"administrator"}),
    ("/alerts", {"administrator"}),
    ("/api/alerts", {"administrator"}),
    ("/ai/dashboard", {"administrator"}),
    ("/ai/results", {"administrator"}),
    ("/api/ai/results", {"administrator"}),
    ("/assistant", {"administrator"}),
    ("/logs", {"administrator"}),
    ("/api/audit-log", {"administrator"}),
    ("/api/verification-log", {"administrator"}),
]


def test_role_access_matrix_for_pages_and_apis(app):
    clients = {}
    for role, (email, password) in ROLE_ACCOUNTS.items():
        role_client = app.test_client()
        response = login(role_client, email, password)
        assert response.status_code == 302
        clients[role] = role_client

    for path, allowed_roles in ROLE_PROTECTED_GET_ROUTES:
        for role, role_client in clients.items():
            response = role_client.get(path)
            if role in allowed_roles:
                assert response.status_code not in (302, 403), (role, path)
            else:
                assert response.status_code == 403, (role, path)


def test_role_access_matrix_for_write_apis(app, monkeypatch):
    monkeypatch.setattr(
        "routes.ai_anomaly.detect_anomalies",
        lambda _user_id: {"anomalies_detected": 0},
    )
    monkeypatch.setattr(
        "routes.ai_anomaly.retrain_model",
        lambda _user_id: {"models": {}},
    )

    dashboard_paths = {
        "administrator": "/admin/dashboard",
        "faculty": "/faculty/dashboard",
        "verifier": "/verifier/dashboard",
    }
    clients = {}
    for role, (email, password) in ROLE_ACCOUNTS.items():
        role_client = app.test_client()
        assert login(role_client, email, password).status_code == 302
        token = csrf_token(role_client, dashboard_paths[role])
        clients[role] = (role_client, token)

    post_routes = [
        (
            "/api/issue",
            {"administrator", "faculty"},
            {"student_id": "0", "record_type": "Test", "marks_or_result": "85"},
            400,
        ),
        ("/api/document-check", {"verifier"}, {}, 400),
        ("/api/alerts/999/review", {"administrator"}, {}, 404),
        ("/api/alerts/999/dismiss", {"administrator"}, {}, 404),
        (
            "/api/ai/anomalies/detect",
            {"administrator"},
            {},
            200,
        ),
        (
            "/api/ai/model/retrain",
            {"administrator"},
            {},
            200,
        ),
    ]

    for path, allowed_roles, form_data, allowed_status in post_routes:
        for role, (role_client, token) in clients.items():
            response = role_client.post(
                path,
                data={"csrf_token": token, **form_data},
            )
            if role in allowed_roles:
                assert response.status_code == allowed_status, (role, path)
            else:
                assert response.status_code == 403, (role, path)


@pytest.mark.parametrize(
    ("role", "dashboard_path", "visible_links", "hidden_links"),
    [
        (
            "administrator",
            "/admin/dashboard",
            (
                "/admin/dashboard",
                "/alerts",
                "/ai/results",
                "/assistant",
                "/logs",
                "/issue",
            ),
            ("/verify", "/document-check"),
        ),
        (
            "faculty",
            "/faculty/dashboard",
            ("/faculty/dashboard", "/issue", "/anomaly-alerts"),
            ("/alerts", "/assistant", "/verify", "/document-check"),
        ),
        (
            "verifier",
            "/verifier/dashboard",
            ("/verifier/dashboard", "/verify", "/document-check"),
            ("/issue", "/alerts", "/assistant", "/logs"),
        ),
    ],
)
def test_dashboard_navigation_matches_role_permissions(
    client, role, dashboard_path, visible_links, hidden_links
):
    email, password = ROLE_ACCOUNTS[role]
    login(client, email, password)

    response = client.get(dashboard_path)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/auth/login">Sign in</a>' not in html
    for link in visible_links:
        assert f'href="{link}"' in html
    for link in hidden_links:
        assert f'href="{link}"' not in html


def test_logout_route_rejects_get(client):
    assert client.get("/auth/logout").status_code == 405
