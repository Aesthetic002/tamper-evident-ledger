from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, url_for
from flask_login import current_user, logout_user

load_dotenv()

from config import Config
from extensions import csrf, db, login_manager, migrate


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    if config_overrides:
        app.config.update(config_overrides)

    secret_key = app.config.get("SECRET_KEY")
    if not secret_key or len(secret_key) < 32:
        raise RuntimeError(
            "SECRET_KEY must be at least 32 characters. Generate a secure "
            "key and add it to your .env file."
        )
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError(
            "DATABASE_URL is not set. Configure the MySQL connection in .env."
        )

    db.init_app(app)
    migrate.init_app(app, db)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "warning"
    login_manager.session_protection = "strong"
    login_manager.init_app(app)
    csrf.init_app(app)

    from models import (
        AcademicRecord,
        AnomalyAlert,
        AuditLog,
        Certificate,
        DocumentCheck,
        Role,
        Student,
        UserAccount,
        VerificationLog,
    )
    from routes import register_blueprints

    @login_manager.user_loader
    def load_user(user_id):
        try:
            account_id = int(user_id)
        except (TypeError, ValueError):
            return None

        return db.session.get(UserAccount, account_id)

    register_blueprints(app)

    @app.errorhandler(403)
    def access_denied(_error):
        from flask import render_template

        return (
            render_template(
                "dashboard.html",
                stats=None,
                access_denied=True,
            ),
            403,
        )

    @app.route("/")
    def home():
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))

        from routes.auth import dashboard_endpoint_for

        endpoint = dashboard_endpoint_for(current_user)
        if endpoint:
            return redirect(url_for(endpoint))

        logout_user()
        return redirect(url_for("auth.login"))

    @app.route("/health")
    def health_check():
        return jsonify(status="ok")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=app.config["DEBUG"])