from .auth import auth_blueprint
from .dashboards import dashboard_blueprint
from .integrity import integrity_blueprint
from .ledger import ledger_blueprint
from .issuance import issuance_blueprint
from .verification import verification_blueprint
from .alerts import alerts_blueprint
from .ai_results import ai_results_blueprint
from .admin_tools import admin_tools_blueprint
from .ai_anomaly import ai_anomaly_blueprint
from .ocr import ocr_blueprint


def register_blueprints(app):
    app.register_blueprint(auth_blueprint)
    app.register_blueprint(dashboard_blueprint)
    app.register_blueprint(integrity_blueprint)
    app.register_blueprint(ledger_blueprint)
    app.register_blueprint(issuance_blueprint)
    app.register_blueprint(verification_blueprint)
    app.register_blueprint(alerts_blueprint)
    app.register_blueprint(ai_results_blueprint)
    app.register_blueprint(admin_tools_blueprint)
    app.register_blueprint(ai_anomaly_blueprint)
    app.register_blueprint(ocr_blueprint)
