from datetime import datetime

from extensions import db
from flask_login import UserMixin


class Role(db.Model):
    __tablename__ = "role"

    role_id = db.Column(db.Integer, primary_key=True)
    role_name = db.Column(db.String(50), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)

    accounts = db.relationship("UserAccount", back_populates="role")


class UserAccount(UserMixin, db.Model):
    __tablename__ = "user_account"

    user_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role_id = db.Column(
        db.Integer, db.ForeignKey("role.role_id"), nullable=False
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    role = db.relationship("Role", back_populates="accounts")
    academic_records = db.relationship(
        "AcademicRecord",
        foreign_keys="AcademicRecord.created_by",
        back_populates="creator",
    )
    audit_logs = db.relationship("AuditLog", back_populates="user")
    verification_logs = db.relationship(
        "VerificationLog", back_populates="verifier"
    )
    reviewed_alerts = db.relationship(
        "AnomalyAlert", back_populates="reviewer"
    )

    def get_id(self):
        return str(self.user_id)


class Student(db.Model):
    __tablename__ = "student"

    student_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    roll_no = db.Column(db.String(32), nullable=False, unique=True)
    email = db.Column(db.String(255), nullable=False, unique=True)
    branch = db.Column(db.String(50), nullable=False)
    year_of_admission = db.Column(db.Integer, nullable=False)

    academic_records = db.relationship(
        "AcademicRecord", back_populates="student"
    )


class AcademicRecord(db.Model):
    __tablename__ = "academic_record"

    record_id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.student_id"), nullable=False
    )
    record_type = db.Column(db.String(100), nullable=False)
    marks_or_result = db.Column(db.Integer, nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    prev_hash = db.Column(db.String(64), nullable=False)
    curr_hash = db.Column(db.String(64), nullable=False, unique=True)
    created_by = db.Column(
        db.Integer, db.ForeignKey("user_account.user_id"), nullable=False
    )
    created_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow
    )
    corrects_record_id = db.Column(
        db.Integer, db.ForeignKey("academic_record.record_id"), nullable=True
    )

    student = db.relationship("Student", back_populates="academic_records")
    creator = db.relationship(
        "UserAccount",
        foreign_keys=[created_by],
        back_populates="academic_records",
    )
    corrects_record = db.relationship(
        "AcademicRecord",
        remote_side=[record_id],
        foreign_keys=[corrects_record_id],
        back_populates="correction_records",
    )
    correction_records = db.relationship(
        "AcademicRecord",
        foreign_keys=[corrects_record_id],
        back_populates="corrects_record",
    )
    certificate = db.relationship(
        "Certificate", back_populates="record", uselist=False
    )
    audit_logs = db.relationship("AuditLog", back_populates="record")


class Certificate(db.Model):
    __tablename__ = "certificate"

    certificate_id = db.Column(db.Integer, primary_key=True)
    certificate_no = db.Column(db.String(64), nullable=False, unique=True)
    record_id = db.Column(
        db.Integer,
        db.ForeignKey("academic_record.record_id"),
        nullable=False,
        unique=True,
    )
    certificate_type = db.Column(db.String(100), nullable=False)
    issued_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow
    )
    is_revoked = db.Column(db.Boolean, nullable=False, default=False)

    record = db.relationship("AcademicRecord", back_populates="certificate")
    verification_logs = db.relationship(
        "VerificationLog", back_populates="certificate"
    )
    document_checks = db.relationship(
        "DocumentCheck", back_populates="certificate"
    )


class AuditLog(db.Model):
    __tablename__ = "audit_log"

    log_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("user_account.user_id"), nullable=False
    )
    record_id = db.Column(
        db.Integer, db.ForeignKey("academic_record.record_id"), nullable=True
    )
    action = db.Column(db.String(50), nullable=False)
    outcome = db.Column(db.String(50), nullable=False)
    action_time = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow
    )
    details = db.Column(db.Text, nullable=False)

    user = db.relationship("UserAccount", back_populates="audit_logs")
    record = db.relationship("AcademicRecord", back_populates="audit_logs")


class VerificationLog(db.Model):
    __tablename__ = "verification_log"

    verification_id = db.Column(db.Integer, primary_key=True)
    certificate_id = db.Column(
        db.Integer, db.ForeignKey("certificate.certificate_id"), nullable=True
    )
    attempted_certificate_no = db.Column(db.String(64), nullable=False)
    verified_by = db.Column(
        db.Integer, db.ForeignKey("user_account.user_id"), nullable=False
    )
    verification_time = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow
    )
    result = db.Column(db.String(30), nullable=False)
    remarks = db.Column(db.Text, nullable=True)

    certificate = db.relationship(
        "Certificate", back_populates="verification_logs"
    )
    verifier = db.relationship(
        "UserAccount", back_populates="verification_logs"
    )


class AnomalyAlert(db.Model):
    __tablename__ = "anomaly_alert"

    alert_id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(20), nullable=False)
    event_id = db.Column(db.Integer, nullable=False)
    anomaly_type = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    detected_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow
    )
    status = db.Column(db.String(20), nullable=False, default="open")
    reviewed_by = db.Column(
        db.Integer, db.ForeignKey("user_account.user_id"), nullable=True
    )

    reviewer = db.relationship("UserAccount", back_populates="reviewed_alerts")


class DocumentCheck(db.Model):
    __tablename__ = "document_check"

    doc_id = db.Column(db.Integer, primary_key=True)
    file_name = db.Column(db.String(255), nullable=False)
    certificate_no = db.Column(db.String(64), nullable=True)
    certificate_id = db.Column(
        db.Integer, db.ForeignKey("certificate.certificate_id"), nullable=True
    )
    name_on_doc = db.Column(db.String(120), nullable=True)
    roll_no_on_doc = db.Column(db.String(32), nullable=True)
    marks_on_doc = db.Column(db.Integer, nullable=True)
    ledger_name = db.Column(db.String(120), nullable=True)
    ledger_roll_no = db.Column(db.String(32), nullable=True)
    ledger_marks = db.Column(db.Integer, nullable=True)
    is_tampered = db.Column(db.Boolean, nullable=True)
    tampered_field = db.Column(db.String(50), nullable=True)
    scan_quality = db.Column(db.String(32), nullable=True)
    expected_result = db.Column(db.String(20), nullable=True)

    certificate = db.relationship(
        "Certificate", back_populates="document_checks"
    )
