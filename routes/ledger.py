from math import ceil

from flask import Blueprint, abort, jsonify, render_template, request
from flask_login import login_required

from extensions import db
from models import AcademicRecord
from routes.decorators import role_required

ledger_blueprint = Blueprint("ledger", __name__)
PAGE_SIZE = 20


@ledger_blueprint.route("/ledger")
@login_required
@role_required("administrator", "faculty", "verifier")
def ledger_page():
    return render_template("ledger.html")


@ledger_blueprint.route("/api/ledger/records")
@login_required
@role_required("administrator", "faculty", "verifier")
def ledger_records():
    page_value = request.args.get("page", "1")
    record_id_value = request.args.get("record_id")

    try:
        page = int(page_value)
    except ValueError:
        abort(400, description="Page must be a positive integer.")
    if page < 1:
        abort(400, description="Page must be a positive integer.")

    query = db.session.query(AcademicRecord)
    if record_id_value is not None:
        try:
            record_id = int(record_id_value)
        except ValueError:
            abort(400, description="Record ID must be a positive integer.")
        if record_id < 1:
            abort(400, description="Record ID must be a positive integer.")
        query = query.filter(AcademicRecord.record_id == record_id)

    total_records = query.count()
    total_pages = ceil(total_records / PAGE_SIZE) if total_records else 0
    records = (
        query.order_by(AcademicRecord.created_at, AcademicRecord.record_id)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
        .all()
    )

    return jsonify(
        records=[
            {
                "record_id": record.record_id,
                "marks_or_result": record.marks_or_result,
                "prev_hash": record.prev_hash,
                "curr_hash": record.curr_hash,
                "corrects_record_id": record.corrects_record_id,
            }
            for record in records
        ],
        page=page,
        per_page=PAGE_SIZE,
        total_records=total_records,
        total_pages=total_pages,
    )
