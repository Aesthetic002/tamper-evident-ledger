from flask import Blueprint, flash, redirect, render_template, session, url_for
from flask_login import current_user, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import InputRequired, Length
from werkzeug.security import check_password_hash

from extensions import db
from models import UserAccount

auth_blueprint = Blueprint("auth", __name__, url_prefix="/auth")

DASHBOARD_ENDPOINTS = {
    "administrator": "dashboards.administrator_dashboard",
    "faculty": "dashboards.faculty_dashboard",
    "verifier": "dashboards.verifier_dashboard",
}


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[InputRequired(), Length(max=255)],
    )
    password = PasswordField(
        "Password",
        validators=[InputRequired(), Length(max=255)],
    )
    submit = SubmitField("Log in")


def dashboard_endpoint_for(user):
    role_name = user.role.role_name.strip().casefold() if user.role else ""
    return DASHBOARD_ENDPOINTS.get(role_name)


@auth_blueprint.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        endpoint = dashboard_endpoint_for(current_user)
        if endpoint:
            return redirect(url_for(endpoint))
        logout_user()

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().casefold()
        account = (
            db.session.query(UserAccount)
            .filter(db.func.lower(UserAccount.email) == email)
            .first()
        )

        password_matches = account is not None and check_password_hash(
            account.password_hash, form.password.data
        )
        endpoint = dashboard_endpoint_for(account) if account else None
        if (
            account is not None
            and account.is_active
            and password_matches
            and endpoint
        ):
            session.clear()
            login_user(account, remember=False, fresh=True)
            session.permanent = True
            return redirect(url_for(endpoint))

        flash("Invalid email or password.", "error")

    return render_template("login.html", form=form)


@auth_blueprint.route("/logout", methods=["POST"])
def logout():
    if current_user.is_authenticated:
        logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
