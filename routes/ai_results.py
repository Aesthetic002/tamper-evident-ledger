from flask import Blueprint, current_app, jsonify, render_template
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from routes.decorators import role_required
from extensions import db
from services.integrity_audit import build_hash_verification_audit
from services.ai_analytics import build_ai_results

ai_results_blueprint = Blueprint("ai_results", __name__)


@ai_results_blueprint.route("/ai/results")
@login_required
@role_required("administrator")
def ai_results_page():
    return render_template("ai_results.html")


@ai_results_blueprint.route("/api/ai/results")
@login_required
@role_required("administrator")
def ai_results_api():
    try:
        result = build_ai_results()
        integrity_result = result.pop("_integrity_result")
        db.session.add(
            build_hash_verification_audit(
                current_user.user_id,
                integrity_result,
            )
        )
        db.session.commit()
        return jsonify(result)
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not build AI results (%s).",
            type(error).__name__,
        )
        return jsonify(error="AI results could not be loaded."), 500
    except (OSError, RuntimeError, ValueError) as error:
        db.session.rollback()
        current_app.logger.error(
            "Could not score AI results with the saved model (%s).",
            type(error).__name__,
        )
        return jsonify(
            error=(
                "The saved AI model could not be used. "
                "Retrain it from the AI dashboard."
            )
        ), 500
