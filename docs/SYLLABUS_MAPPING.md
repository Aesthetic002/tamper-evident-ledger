# How the Project Maps to the DBMS Syllabus (CD252IA)

**Project:** AI-Assisted Tamper-Evident Ledger for Certificate Verification

**Used** = in the project. **Partly** = only some of it is. **Concept** = not built, but the project gives a good example.

## Summary

| Unit | Main topics | Where it appears | Level |
|---|---|---|---|
| I | Database systems, ER model | Nine entities, three user roles | Used |
| II | ER-to-relational mapping, relational algebra | Nine tables, keys, joins | Used; division is Concept |
| III | SQL, normalization | Constraints, queries, 3NF design | Used |
| IV | Transactions, concurrency | Issuing a record, commit, rollback, locks | Used; lock tables are Concept |
| V | NoSQL, Big Data | JSON in the audit log, PDF uploads | Mostly Concept |

---

## Unit I: Database Systems and ER Model

| Syllabus topic | In our project | Level |
|---|---|---|
| Database users | Faculty issue records, Verifiers check certificates, Administrators audit | Used |
| Database approach | One shared database for all roles, with access control and constraints | Used |
| Schema and instance | Schema: nine tables. Instance: the rows at a given moment, e.g. 400 students | Used |
| Three-schema architecture | External: pages for each role. Conceptual: nine tables. Internal: storage managed by the DBMS | Used |
| Data independence | The code uses SQLAlchemy models, so it is written for SQLite or MySQL without changing the pages | Used |
| Entity types, attributes, keys | STUDENT has key `student_id`; `roll_no` and `email` are also unique | Used |
| Relationships and cardinality | STUDENT to ACADEMIC_RECORD is 1:N; ACADEMIC_RECORD to CERTIFICATE is 1:1 | Used |
| Roles (recursive relationship) | ACADEMIC_RECORD *corrects* ACADEMIC_RECORD: one is the original, the other the correction | Used |
| Structural constraints | Every record must have a student (total participation); a student may have no records (partial) | Used |
| Weak entity types | None. Every table has its own key. CERTIFICATE depends on a record but has `certificate_id` | Concept |

## Unit II: Relational Model and Relational Algebra

| Syllabus topic | In our project | Level |
|---|---|---|
| ER diagram, naming conventions | Singular entity names; keys such as `student_id` | Used |
| ER-to-relational mapping | 1:N becomes a foreign key on the N side. 1:1 becomes a UNIQUE foreign key (`certificate.record_id`). The recursive relationship becomes `corrects_record_id` | Used |
| Key constraint | `roll_no`, `email`, `certificate_no`, `curr_hash` are UNIQUE | Used |
| Entity integrity | Every table has a primary key | Used |
| Referential integrity | Foreign keys are declared in the tables | Partly* |
| Constraint violations | Duplicates and missing values are rejected; the transaction is rolled back | Used |
| SELECT, PROJECT, JOIN | Filters, chosen columns and joins in the log pages | Used |
| Union, difference, DIVISION | Not used by the app; example below | Concept |

*The SQLite demo does not enforce foreign keys because that setting is off. The app checks that the student exists before issuing. MySQL (InnoDB) enforces foreign keys.

**Relational algebra examples**

| Question | Expression |
|---|---|
| Records with marks above 90 | σ marks_or_result > 90 (ACADEMIC_RECORD) |
| Names and roll numbers of students | π name, roll_no (STUDENT) |
| Students with their records | STUDENT ⋈ student_id = student_id ACADEMIC_RECORD |
| Students who have no record | π student_id (STUDENT) − π student_id (ACADEMIC_RECORD) |
| Users who entered records for every branch | π created_by, branch (ACADEMIC_RECORD ⋈ STUDENT) ÷ π branch (STUDENT) |

## Unit III: SQL and Relational Database Design

| Syllabus topic | In our project | Level |
|---|---|---|
| Data definition | Tables are created by a migration (Flask-Migrate), which generates CREATE TABLE | Used |
| Constraints | PRIMARY KEY, FOREIGN KEY, UNIQUE, NOT NULL. No CHECK: the 0 to 100 marks limit is in the form and server code | Partly |
| INSERT | Issuing adds a record, a certificate and an audit entry | Used |
| UPDATE | Reviewing an alert changes its status. Issued marks are never updated by the app | Used |
| DELETE | The app offers no way to delete an issued record | Concept |
| Complex queries | Three-table join (audit log, user, role); COUNT with GROUP BY (document-check statistics) | Used |
| Normalization | Design taken from UNF to 3NF | Used |

SQLAlchemy generates the SQL. These are equivalent queries:

```sql
-- Audit log with user and role (three-table join)
SELECT a.action, a.outcome, u.name, r.role_name
FROM audit_log a
JOIN user_account u ON a.user_id = u.user_id
JOIN role r ON u.role_id = r.role_id
ORDER BY a.action_time DESC;

-- Document-check statistics (aggregate)
SELECT expected_result, COUNT(doc_id)
FROM document_check
GROUP BY expected_result;
```

This one is for explanation. The app does the same link check in Python:

```sql
-- Records whose prev_hash does not match the record before them
SELECT record_id
FROM (SELECT record_id, prev_hash,
             LAG(curr_hash) OVER (ORDER BY created_at, record_id) AS expected
      FROM academic_record) AS chain
WHERE expected IS NOT NULL AND prev_hash <> expected;
```

It finds broken links only. To find a changed mark, the record's hash must also be recalculated.

**Functional dependencies**

- `student_id` → name, roll_no, email, branch, year_of_admission
- `role_id` → role_name, description
- `record_id` → student_id, record_type, marks_or_result, prev_hash, curr_hash, ...
- `certificate_no` → certificate_id, record_id, certificate_type, ...

**Normal forms**

| Form | What we did |
|---|---|
| 1NF | One value per column; a student's many records are separate rows |
| 2NF | No partial dependency: every table has a single-column primary key, and no composite candidate key |
| 3NF | `user_id → role_id → role_name` is transitive, so role_name was moved to ROLE |
| BCNF | Six of the nine tables satisfy it |

**Exceptions to mention if asked:** three tables keep one redundant value on purpose, so strictly they do not meet 3NF or BCNF.

| Table | Dependency | Why it is kept |
|---|---|---|
| ACADEMIC_RECORD | created_at → issue_date | The date is part of the data that is hashed |
| VERIFICATION_LOG | attempted_certificate_no → certificate_id | Shows exactly what was typed, even if not found |
| DOCUMENT_CHECK | certificate_no → certificate_id | Keeps the check as it happened |

## Unit IV: Transactions and Concurrency Control

**Main example: issuing one record.** The record, its certificate and the audit entry are saved together:

```text
BEGIN
  read curr_hash of the last record
  INSERT academic_record
  INSERT certificate
  INSERT audit_log
COMMIT      (if anything fails: ROLLBACK, and none are saved)
```

| Syllabus topic | In our project | Level |
|---|---|---|
| Atomicity | All three rows are saved, or none | Used |
| Consistency | The chain is checked first; if it is broken, issuing is refused | Used |
| Isolation | Locks are used on MySQL so issuers take turns | Partly* |
| Durability | Committed records remain after a restart | Used |
| Transaction states | Active while inserting, partially committed after the last step, then committed; or failed, then aborted | Used |
| Two-phase locking | `SELECT ... FOR UPDATE` locks the last record until commit (MySQL) | Partly* |
| Types of locks | FOR UPDATE takes an exclusive row lock. `GET_LOCK` is a named lock for issuing | Partly* |
| Lock tables | Managed inside the DBMS, not by our code | Concept |
| Conflict serializability | Example below | Concept |

*The lock code runs only on MySQL. The SQLite demo ignores `FOR UPDATE` and skips `GET_LOCK`, so it is meant for one issuer at a time.

**Why locking is needed.** H is the last hash in the chain:

| Step | T1 (Faculty A) | T2 (Faculty B) |
|---|---|---|
| 1 | read(H) | |
| 2 | | read(H) |
| 3 | write(H) | |
| 4 | | write(H) |

- r1(H) comes before w2(H), giving the edge T1 → T2.
- r2(H) comes before w1(H), giving the edge T2 → T1.
- The precedence graph has a **cycle**, so the schedule is **not conflict serializable**. Both new records would point to the same previous record and the chain would split.
- With the lock, T2 waits until T1 commits. The result is the serial schedule T1, T2.

## Unit V: NoSQL and Big Data

The project uses a relational database because it needs constraints, joins and transactions. It has **no NoSQL database, sharding, replication or Hadoop**.

| Syllabus topic | Connection to our project | Level |
|---|---|---|
| Structured data | The nine tables | Used |
| Semi-structured data | JSON text in `audit_log.details`; the fields differ by action | Used |
| Unstructured data | Uploaded certificate PDFs and scans; the app extracts text from them | Used |
| Key-value model | Could store `certificate_no` → status for fast lookup | Concept |
| Document model, aggregates | A record, its certificate and its checks could form one document | Concept |
| Sharding | Records could be split by college | Concept |
| Master-slave replication | Issue on the master, verify from read copies | Concept |
| Peer-to-peer replication | Not suitable here: two nodes could extend the chain at once and split it | Concept |
| Hadoop, MapReduce | Count results in a very large log. Map: emit (result, 1). Reduce: add the 1s for each result | Concept |

---

## If the examiner asks

**Which unit does your project use most?**
Units II, III and IV: relational tables and keys, normalization and SQL, and transactions when issuing records.

**Why not NoSQL?**
Records, certificates and users are closely related and need constraints and atomic transactions, which a relational database handles well.

**What is outside the syllabus?**
SHA-256 hash chaining, Isolation Forest, reading documents (OCR) and the Flask website.
