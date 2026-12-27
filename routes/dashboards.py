from flask import Blueprint, render_template
from flask_login import current_user, login_required

from extensions import db
from models import AcademicRecord, Certificate, Student
from routes.decorators import role_required

dashboard_blueprint = Blueprint("dashboards", __name__)


def _render_dashboard():
    stats = {
        "students": db.session.query(Student).count(),
        "academic_records": db.session.query(AcademicRecord).count(),
        "certificates": db.session.query(Certificate).count(),
    }
    return render_template(
        "dashboard.html",
        stats=stats,
        access_denied=False,
        user=current_user,
    )


@dashboard_blueprint.route("/admin/dashboard")
@login_required
@role_required("administrator")
def administrator_dashboard():
    return _render_dashboard()


@dashboard_blueprint.route("/faculty/dashboard")
@login_required
@role_required("faculty")
def faculty_dashboard():
    return _render_dashboard()


@dashboard_blueprint.route("/verifier/dashboard")
@login_required
@role_required("verifier")
def verifier_dashboard():
    return _render_dashboard()
