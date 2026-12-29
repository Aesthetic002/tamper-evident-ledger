# AI-Assisted Tamper-Evident Ledger for Certificate Verification

## 1. Problem Statement

Colleges store marks and certificates in ordinary databases. Anyone with direct database access can change a mark without leaving a visible trace, and checking a certificate by hand is slow. The aim is to build a database system that issues academic records, makes any later change detectable, and lets verifiers check a certificate quickly.

## 2. Objectives

1. To design a normalized relational database for students, records, certificates and users.
2. To link records with SHA-256 hashes so that tampering is detected and located.
3. To store corrections as new records, without overwriting the original.
4. To give Faculty, Verifier and Administrator separate access, and log important actions.
5. To verify certificates by number or by uploaded document.
6. To use AI (Isolation Forest) to flag unusual activity for human review.

## 3. ER Diagram

```text
   STUDENT                                    ROLE
      | 1                                       | 1
    <Has>                                 <Assigned to>
      | N                                       | N
ACADEMIC_RECORD  N ------<Creates>------ 1  USER_ACCOUNT
      | 1
  <Issued as>
      | 1
 CERTIFICATE  1 ------<Checked by>------ N  VERIFICATION_LOG
```

**Add these relationships to the same diagram:**

| Entity | Relationship | Entity | Ratio |
|---|---|---|---|
| ACADEMIC_RECORD | Corrects | ACADEMIC_RECORD (itself) | 1:N |
| USER_ACCOUNT | Performs | VERIFICATION_LOG | 1:N |
| USER_ACCOUNT | Generates | AUDIT_LOG | 1:N |
| ACADEMIC_RECORD | Refers to | AUDIT_LOG | 1:N |
| USER_ACCOUNT | Reviews | ANOMALY_ALERT | 1:N |
| CERTIFICATE | Compared in | DOCUMENT_CHECK | 1:N |

## 4. Tables / Relations

Primary keys are in **bold** (underline them when writing). FK = foreign key.

1. ROLE (**role_id**, role_name, description)
2. USER_ACCOUNT (**user_id**, name, email, password_hash, role_id FK, is_active)
3. STUDENT (**student_id**, name, roll_no, email, branch, year_of_admission)
4. ACADEMIC_RECORD (**record_id**, student_id FK, record_type, marks_or_result, issue_date, prev_hash, curr_hash, created_by FK, created_at, corrects_record_id FK)
5. CERTIFICATE (**certificate_id**, certificate_no, record_id FK, certificate_type, issued_at, is_revoked)
6. VERIFICATION_LOG (**verification_id**, certificate_id FK, attempted_certificate_no, verified_by FK, verification_time, result, remarks)
7. AUDIT_LOG (**log_id**, user_id FK, record_id FK, action, outcome, action_time, details)
8. ANOMALY_ALERT (**alert_id**, event_type, event_id, anomaly_type, description, detected_at, status, reviewed_by FK)
9. DOCUMENT_CHECK (**doc_id**, file_name, certificate_id FK, certificate_no, marks_on_doc, ledger_marks, is_tampered, expected_result, ...)

**Hash rule:** curr_hash = SHA-256(record data + prev_hash). Each prev_hash equals the curr_hash of the record before it.

## 5. Conclusions / Outcomes

- A database of nine related tables was built, designed using normalization up to 3NF.
- Changing a stored mark breaks the hash check, and the system shows which record failed.
- Corrections keep the original record, so the full history is available.
- All 40 sample certificates were classified correctly, including 12 altered ones.
- The AI caught 184 of 192 planted unusual events in synthetic data. It only advises; a person decides.
- The system is tamper-evident, not tamper-proof. Storing a signed copy of the latest hash outside the database is a future improvement.
