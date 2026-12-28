from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from extensions import db
from models import (
    AcademicRecord,
    AnomalyAlert,
    Certificate,
    Student,
    VerificationLog,
)
from routes.decorators import role_required
from services.chain_view import chain_window, content_changed
from services.hash_service import verify_all_records

dashboard_blueprint = Blueprint("dashboards", __name__)
RECENT_LIMIT = 6


def _render_dashboard(**activity):
    stats = {
        "students": db.session.query(Student).count(),
        "academic_records": db.session.query(AcademicRecord).count(),
        "certificates": db.session.query(Certificate).count(),
    }
    # Read-only status display. The audited check is the integrity page.
    chain = verify_all_records()
    first_failure = next(
        (entry for entry in chain["records"] if not entry["valid"]), None
    )
    return render_template(
        "dashboard.html",
        stats=stats,
        chain=chain,
        chain_blocks=chain_window(chain),
        record_changed=bool(first_failure and content_changed(first_failure)),
        access_denied=False,
        user=current_user,
        **activity,
    )


@dashboard_blueprint.route("/admin/dashboard")
@login_required
@role_required("administrator")
def administrator_dashboard():
    open_alerts = db.session.query(AnomalyAlert).filter(
        db.func.lower(AnomalyAlert.status) == "open"
    )
    return _render_dashboard(
        open_alert_count=open_alerts.count(),
        recent_alerts=open_alerts.order_by(
            AnomalyAlert.detected_at.desc(), AnomalyAlert.alert_id.desc()
        )
        .limit(RECENT_LIMIT)
        .all(),
    )


@dashboard_blueprint.route("/faculty/dashboard")
@login_required
@role_required("faculty")
def faculty_dashboard():
    return _render_dashboard(
        recent_records=db.session.query(AcademicRecord)
        .options(
            joinedload(AcademicRecord.student),
            joinedload(AcademicRecord.certificate),
        )
        .filter(AcademicRecord.created_by == current_user.user_id)
        .order_by(
            AcademicRecord.created_at.desc(), AcademicRecord.record_id.desc()
        )
        .limit(RECENT_LIMIT)
        .all(),
    )


@dashboard_blueprint.route("/verifier/dashboard")
@login_required
@role_required("verifier")
def verifier_dashboard():
    return _render_dashboard(
        recent_checks=db.session.query(VerificationLog)
        .filter(VerificationLog.verified_by == current_user.user_id)
        .order_by(
            VerificationLog.verification_time.desc(),
            VerificationLog.verification_id.desc(),
        )
        .limit(RECENT_LIMIT)
        .all(),
    )
