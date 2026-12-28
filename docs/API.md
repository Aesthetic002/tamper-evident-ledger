# HTTP Routes and Session Behavior

## Application entry point

`app/main.py` does not exist in this workspace (`UNCLEAR` whether it exists in
another checkout). The active Flask entry point inspected here is `app.py`.
It creates the application, registers the `auth`, `dashboards`, `integrity`,
`issuance`, `ledger`, `verification`, `alerts`, `ai_results`, `admin_tools`,
`ai_anomaly`, and `ocr` blueprints, and defines the home and health routes.

The routes below are the ones registered by
`python -m flask --app app routes`. Flask's built-in static-file route is
included.

## Routes

“Required role” refers to the role stored for the authenticated account.
Routes marked “None” do not require a particular role.

| Method | URL | Required role / authentication | Request body, query, form, or path fields | Response |
|---|---|---|---|---|
| GET | `/` | None | None | Redirects unauthenticated users to `/auth/login`; redirects authenticated Administrators, Faculty, and Verifiers to their respective dashboards. |
| GET | `/health` | None | None | `200`, JSON: `{"status": "ok"}`. |
| GET, POST | `/auth/login` | None | GET: none. POST form: `email` (required, maximum 255 characters), `password` (required, maximum 255 characters), `csrf_token` (required by CSRF protection), and optional submit button field `submit`. | GET renders `login.html`. Successful POST redirects (`302`) to the dashboard for the user's role. Invalid or inactive credentials render the login page with a generic error. Not JSON. |
| POST | `/auth/logout` | No role required; authentication is not required by the route | Form field `csrf_token` (required by CSRF protection). | Logs out an authenticated user, flashes a message, then redirects (`302`) to `/auth/login`. Not JSON. Other methods are not registered. |
| GET | `/admin/dashboard` | Authenticated Administrator | None | Renders `dashboard.html` with the signed-in user and `stats` values `students`, `academic_records`, and `certificates`, the live hash-chain status (read-only, not written to the audit log), and the open alert count and newest open alerts. Not JSON. |
| GET | `/faculty/dashboard` | Authenticated Faculty | None | Renders `dashboard.html` with the signed-in user and `stats` values `students`, `academic_records`, and `certificates`, the live hash-chain status (read-only, not written to the audit log), and the records this user issued most recently. Not JSON. |
| GET | `/verifier/dashboard` | Authenticated Verifier | None | Renders `dashboard.html` with the signed-in user and `stats` values `students`, `academic_records`, and `certificates`, the live hash-chain status (read-only, not written to the audit log), and the certificates this user checked most recently. Not JSON. |
| GET | `/ledger` | Authenticated Administrator, Faculty, or Verifier | Optional query fields `page` (positive integer) and `record_id` (positive integer; selects one record). | Renders `ledger.html`. |
| GET | `/api/ledger/records` | Authenticated Administrator, Faculty, or Verifier | Query fields: `page` (positive integer, default `1`); optional `record_id` (positive integer). Page size is fixed at 20. | JSON: `{"records":[{"record_id":1,"marks_or_result":85,"prev_hash":"...","curr_hash":"...","corrects_record_id":null}],"page":1,"per_page":20,"total_records":1,"total_pages":1}`. Records are ordered by `created_at`, then `record_id`. |
| GET | `/issue` | Authenticated Administrator or Faculty | None | Renders `issue.html`. |
| GET | `/api/issue/students` | Authenticated Administrator or Faculty | Query field `q`: at least 2 characters of a roll number. | JSON: `{"students":[{"student_id":1,"roll_no":"...","name":"..."}]}`; up to 10 prefix matches. |
| POST | `/api/issue` | Authenticated Administrator or Faculty | Form fields: `csrf_token`, `student_id` (positive integer from lookup), `record_type` (required, max 100 characters), `marks_or_result` (integer, 0-100), optional `corrects_record_id` (positive integer). | On success, `201` JSON: `{"certificate_no":"CERT-<year>-<record_id padded to 6 digits>","record_id":1,"curr_hash":"<64 lowercase hex characters>"}`. Errors return JSON `{"error":"..."}` with an appropriate 400, 404, 409, 500, or 503 status. Each pre-issuance full-chain check appends `HASH_CHAIN_VERIFICATION` before issuance continues. |
| GET | `/verify` | Authenticated Verifier | None | Renders `verify.html`. |
| GET | `/api/verify-certificate` | Authenticated Verifier | Query field `certificate_no` (required; maximum 64 characters). | Valid response: `{"status":"VALID","name":"...","branch":"...","type":"...","marks":85,"issue_date":"2026-06-01","superseded":false}`. A failure returns only `{"status":"INTEGRITY_FAILURE","message":"We could not verify this certificate."}` or `{"status":"NOT_FOUND","message":"Certificate not found."}`. Missing input returns `400` JSON `{"error":"Enter a certificate number."}`. Attempts append to `VerificationLog` and `AuditLog`; when an academic record is checked, a `HASH_CHAIN_VERIFICATION` audit is appended as well. |
| GET | `/alerts` | Authenticated Administrator | None | Renders the administrator alert dashboard (`alerts.html`). |
| GET | `/api/alerts` | Authenticated Administrator | Optional query fields `risk_level` (`LOW`, `MEDIUM`, or `HIGH`), `from`, and `to` (`YYYY-MM-DD`, inclusive). | JSON: `{"stats":{"open":0,"reviewed":0,"dismissed":0},"alerts":[{"alert_id":1,"detected_at":"2026-06-01T10:00:00","type":"odd_hours","event_type":"RECORD","event_id":1,"record_id":1,"risk_score":0.78,"risk_level":"HIGH","reason":"...","status":"open"}]}`. `record_id` is `null` for non-record alerts. Older imported alerts use demo risk signals; Isolation Forest alerts carry their own advisory score. |
| POST | `/api/alerts/<int:alert_id>/review` | Authenticated Administrator | Path field `alert_id`; form field `csrf_token` (required by CSRF protection). Only open alerts can be updated. | Success: `200` JSON `{"alert_id":1,"status":"reviewed"}`. Appends `AI_ALERT_REVIEWED` to `AuditLog`. |
| POST | `/api/alerts/<int:alert_id>/dismiss` | Authenticated Administrator | Path field `alert_id`; form field `csrf_token` (required by CSRF protection). Only open alerts can be updated. | Success: `200` JSON `{"alert_id":1,"status":"dismissed"}`. Appends `AI_ALERT_DISMISSED` to `AuditLog`. |
| GET | `/ai/results` | Authenticated Administrator | None | Renders the administrator model evaluation dashboard (`ai_results.html`). |
| GET | `/api/ai/results` | Authenticated Administrator | None | JSON fields: `kpis` (`records`, `anomalies`, `precision`, `recall`, `f1`; the last three are the saved models' scores, or `null` when unavailable); `model_status` (`trained`, `has_labels`); `model_breakdown` (array of `{model,trained,events,flagged,precision,recall,f1}`); `chain_tests` (array of `{name,status,detail}`); `metric_comparison` (array of `{method,precision,recall,f1}` for Rules, Model, Combined; empty when unavailable); `anomalies_by_type` (array of `{type,caught,missed}`); `risk_histogram` (`bins`, `normal`, `anomalous` arrays); `confusion_matrix` (`true_positive`, `false_positive`, `true_negative`, `false_negative` for the models, or `null`); `verifier_windows` (array of `{verifier,window_start,lookups,is_abuse}`). The response appends a full-chain `HASH_CHAIN_VERIFICATION` audit entry. |
| GET | `/ai/dashboard` | Authenticated Administrator | None | Renders `ai_dashboard.html` for the Isolation Forest model and OCR statistics. |
| GET | `/anomaly-alerts` | Authenticated Administrator or Faculty | None | Renders `anomaly_alerts.html`; Faculty are limited to alerts for records they created. |
| GET | `/api/ai/anomalies` | Authenticated Administrator or Faculty | None | JSON: `{"alerts":[{"alert_id":1,"event_type":"RECORD","event_id":1,"record_id":1,"anomaly_type":"UNUSUAL_MARKS","risk_score":0.8,"risk_level":"HIGH","reason":"...","detected_at":"...","status":"open"}],"total_alerts":1,"records_analyzed":10,"risk_levels":{"HIGH":1,"MEDIUM":0,"LOW":0},"model_status":"TRAINED","last_training_time":"...","verifier_model_status":"TRAINED","verifier_last_training_time":"..."}`. Verifier-activity alerts have `record_id: null`. For Faculty, model status/time fields are `null`; results are scoped to records they created. |
| POST | `/api/ai/anomalies/detect` | Authenticated Administrator | Form field `csrf_token` (required). | JSON includes `total_records_analyzed`, `anomalies_detected`, `new_alerts`, `model_trained_at`, `model`, and `alerts`. With an empty ledger, returns zero counts and no `alerts` key. Appends AI detection and, when first trained automatically, model training audit events. |
| POST | `/api/ai/model/retrain` | Authenticated Administrator | Form field `csrf_token` (required). | JSON: `{"models":{"records":{"feature_count":12,"training_rows":10,"trained_at":"..."},"verifications":{"feature_count":3,"training_rows":10,"trained_at":"..."}},"total_records":10,"verification_windows":10,"model":"IsolationForest"}`. A model is trained only for a data type with available rows. |
| GET | `/document-check` | Authenticated Verifier | None | Renders `document_check.html` and the verifier's recent document-check history. |
| POST | `/api/document-check` | Authenticated Verifier | Multipart form: `csrf_token`, `document` (PDF/PNG/JPG/JPEG, at most 5 MB). | JSON fields: `status`, `message`, `confidence`, `extracted`, `ledger`, `comparisons`, `mismatched_fields`, `integrity`, `document_check_id`. Status is `VERIFIED`, `MISMATCH`, `NOT FOUND`, `REVIEW REQUIRED`, or `INTEGRITY FAILURE`. Comparison fields are `certificate_no`, `student_id`, `name`, `roll_no`, `subject`, `marks`, and `issue_date`. Unsupported/invalid uploads return `400 {"error":"..."}`; oversized uploads return `413`; unreadable documents return `REVIEW REQUIRED`. |
| GET | `/api/document-check/history` | Authenticated Administrator or Verifier | None | JSON: `{"items":[{"document_check_id":1,"verified_at":"...","user_id":1,"user_name":"...","file_name":"...","certificate_no":"...","status":"VERIFIED","scan_quality":"HIGH","mismatched_fields":[]}],"total":1}`. Verifiers see only their own uploads; administrators see all. |
| GET | `/api/document-check/stats` | Authenticated Administrator | None | JSON: `{"total":1,"verified":1,"mismatches":0,"not_found":0,"review_required":0,"integrity_failures":0}`. |
| GET | `/api/audit-log` | Authenticated Administrator | Query fields: `page` (default 1), `page_size` (default 50, maximum 200), `action`, `outcome`, `user_id`, `record_id`, `from`, and `to` (inclusive `YYYY-MM-DD`). | JSON fields `items`, `page`, `page_size`, `total`, `total_pages`. Each item: `log_id`, `action_time`, `user_id`, `user_name`, `role_name`, `action`, `outcome`, `record_id`, `details`. |
| GET | `/api/verification-log` | Authenticated Administrator | Query fields: `page`, `page_size`, `result`, `verified_by`, `from`, and `to`; pagination/date behavior matches `/api/audit-log`. | JSON fields `items`, `page`, `page_size`, `total`, `total_pages`. Each item: `verification_id`, `verification_time`, `verified_by`, `verifier_name`, `certificate_id`, `attempted_certificate_no`, `result`, `remarks`. |
| GET | `/assistant` | Authenticated Administrator | None | Renders the audit assistant chat page (`assistant.html`). |
| GET | `/logs` | Authenticated Administrator | None | Renders the audit and verification log browser (`logs.html`). |
| GET | `/integrity/` | Authenticated Administrator, Faculty, or Verifier | Optional query field `record_id`: a positive integer. If omitted, verifies the full ledger; if present, verifies that record. No request body. | Renders `integrity_dashboard.html`. Appends a `HASH_CHAIN_VERIFICATION` audit entry. Not JSON. |
| GET | `/integrity/records/<int:record_id>` | Authenticated Administrator, Faculty, or Verifier | Path field `record_id`: integer. No request body or query fields. | Renders `integrity_dashboard.html` for the requested record and appends an audit entry. Not JSON. |
| GET | `/integrity/api/verify` | Authenticated Administrator, Faculty, or Verifier | None. Verifies the complete chain and appends a `HASH_CHAIN_VERIFICATION` audit entry. | JSON: `{"valid":true,"total_records_checked":1,"first_invalid_record_id":null,"verified_at":"...","records":[{"record_id":1,"valid":true,"failure_type":null,"detail":null,"failures":[]}]}`. Failure entries include `failure_type`, `detail`, and `failures` (`failure_type` + `detail` objects). |
| GET | `/static/<path:filename>` | None | Path field `filename`: requested static asset path. | Static asset bytes with Flask's selected content type. Not JSON. |

The chain verification API uses these `failure_type` values:
`GENESIS_PREV_HASH_MISMATCH`, `PREV_HASH_LINK_MISMATCH`,
`RECORD_CONTENT_INVALID`, and `CURR_HASH_MISMATCH`. `detail` contains the
human-readable reason. A record with multiple failures has each one in its
`failures` array; `failure_type` and `detail` contain the first failure.

Record issuance assigns the current UTC date as `issue_date` and the current
UTC time as `certificate.issued_at`. It appends to the existing hash chain using the
existing SHA-256 canonicalization and refuses to issue if the current chain is
invalid. A correction target must exist and belong to the selected student.
The operation creates the academic record, certificate, and
`ACADEMIC_RECORD_ISSUED` audit row in one transaction. Student search and issue
operations are restricted to Administrators and Faculty. The POST form sends
the CSRF token as `csrf_token`.

Certificate verification is restricted to authenticated Verifier accounts.
`VALID` responses include only `name`, `branch`, `type`, `marks`, `issue_date`,
and `superseded` in addition to `status`. A correction linked to that record
sets `superseded` to `true`. `INTEGRITY_FAILURE` and `NOT_FOUND` responses
intentionally contain no record fields or technical failure details.

### Authentication and authorization responses

- An unauthenticated request to a `login_required` route redirects to
  `/auth/login` (with Flask-Login's `next` query parameter).
- The root URL (`/`) redirects unauthenticated users to `/auth/login` and
  authenticated users to the dashboard for their role.
- A logged-in user with the wrong role receives `403` and the access-denied
  dashboard page.
- Invalid login submissions use the same generic message for unknown, inactive,
  or incorrect credentials.
- A non-integer `record_id` in the `/integrity/` query returns `400`. A
  non-positive integer also returns `400`. A record that is not found is shown
  as a failed individual verification; it is not returned as JSON.
- Non-integer or non-positive `page` and `record_id` values supplied to
  `/api/ledger/records` return `400`.
- Flask's integer path converter applies to
  `/integrity/records/<int:record_id>`; a path that does not match that route
  returns `404`.
- Flask may automatically handle `HEAD` and `OPTIONS` for routes declared with
  `GET`; the registered route listing reports the declared methods above.

## Integrity report data

Integrity routes render HTML, not a JSON response. The report object passed to
the template has these exact field names:

- Full-ledger result: `scope`, `valid`, `total_records_checked`,
  `valid_records`, `invalid_records`, `first_invalid_record_id`, `records`,
  `verified_at`.
- Found individual-record result: the full-ledger fields above, with
  `scope` set to `"record"` and an additional `record_found`.
- Not-found individual-record result: `scope`, `valid`, `record_found`,
  `requested_record_id`, `total_records_checked`, `valid_records`,
  `invalid_records`, `first_invalid_record_id`, `records`, `verified_at`.
- Each item in `records`: `record_id`, `valid`,
  `expected_previous_record_id`, `reasons`, `failure_type`, `detail`, and
  `failures`. `failure_type` and `detail` are `null` for valid records.

The audit row's `details` column stores a JSON string containing `scope`,
`total_records_checked`, `valid_records`, `invalid_records`,
`first_invalid_record_id`, `failure_reasons`, and `verified_at`. Each item in
`failure_reasons` contains `record_id` and `reasons`. Individual checks also
include `requested_record_id` when available.

Each audit row uses `action = "HASH_CHAIN_VERIFICATION"`, `outcome = "SUCCESS"`
or `"FAILURE"`, and the authenticated user's ID. A full-ledger audit row has
`record_id = NULL`; a found individual record uses its `record_id`. A request
for a record that does not exist uses `NULL` for that foreign key and keeps the
requested ID in `details`.

## Session, login, and CSRF

- Flask-Login authenticates users and manages the Flask session. The user ID
  comes from `UserAccount.get_id()`; the user loader parses it as an integer
  and loads the account from the database.
- Successful login clears the prior session, logs in the account without a
  remember cookie, and marks the session permanent. Session protection is set
  to `"strong"`.
- Session lifetime is 30 minutes. The session cookie is `HttpOnly`, has
  `SameSite=Lax`, and its `Secure` setting comes from `SESSION_COOKIE_SECURE`
  (defaulting to the inverse of `DEBUG`).
- `SECRET_KEY` is loaded from configuration; its value is not documented here.
- Global Flask-WTF CSRF protection is enabled with a one-hour token time limit.
  The login form sends its hidden CSRF field, and logout sends `csrf_token`.
  The issue-record, alert review/dismiss, AI detection/retraining, and document
  upload POSTs send `csrf_token`; listing and history endpoints use GET.
  Unsafe requests without a valid token are rejected by CSRF protection.

### AI alerts and evaluation results

Alert listing, filtering, and status changes are Administrator-only. Review and
dismiss actions update only an open alert's `status` and `reviewed_by` and append
a separate audit event; they do not change academic records.

`/api/ai/results` scores the saved Isolation Forest models against generated
ground-truth alerts. It returns `500` if a saved model is unreadable or altered.
Its precision, recall, and F1 are in-sample and are not real-world accuracy
estimates. The separate `/api/ai/anomalies` and `/api/ai/anomalies/detect`
features train and run Scikit-learn Isolation Forest models on academic-record
features and ten-minute verifier-activity windows; these are advisory alerts,
not a model-performance evaluation. Hash-chain status is independently
calculated by the existing read-only integrity verifier; viewing this
dashboard appends a `HASH_CHAIN_VERIFICATION` audit entry.

Model artifacts are written to `ANOMALY_MODEL_PATH` (default
`ai/model_artifacts/academic_isolation_forest.joblib`) with a keyed HMAC
signature checked before deserialization. Do not copy model artifacts from
untrusted sources. No database migration is needed. The model is trained on the
available ledger records and no accuracy score is reported from that training
data.

### OCR behavior and limits

PDF files use PyMuPDF embedded-text extraction first and Tesseract for scanned
pages; images use Tesseract. OCR confidence below 60%, or missing required
fields, yields `REVIEW REQUIRED`. Available database fields are compared
field-by-field. The existing schema has no academic-year field, so academic year
is not compared. `DocumentCheck.is_tampered` remains unset: a mismatch is not
proof of forgery. All document processing is in memory; uploaded files are not
stored by the application. Set `TESSERACT_CMD` to the Windows executable path
when Tesseract is not on `PATH`.

The audit-assistant page is not connected to a registered `/api/audit-assistant`
route. It remains optional and was not implemented as part of the AI/OCR core.
