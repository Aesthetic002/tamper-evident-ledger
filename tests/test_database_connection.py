from app import create_app
from extensions import db


def test_database_connection():
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-that-is-not-used-outside-tests",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SESSION_COOKIE_SECURE": False,
        }
    )
    with app.app_context():
        db.create_all()
        try:
            with db.engine.connect() as connection:
                result = connection.exec_driver_sql("SELECT 1")
                assert result.scalar_one() == 1
        finally:
            db.drop_all()

