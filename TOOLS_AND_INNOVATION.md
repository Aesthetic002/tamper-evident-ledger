# Tools Used and Innovation

**Project:** AI-Assisted Tamper-Evident Ledger for college certificate and marks verification

---

## 1. Tools used

| Purpose | Tool | Version | What it does in this project |
|---|---|---|---|
| Website | HTML, CSS, JavaScript | – | Forms and pages |
| Charts | Our own JavaScript (`static/js/charts.js`) | - | Graphs on the AI and alert pages, without internet |
| Backend | Python, Flask | 3.12, 3.1.3 | Runs the application |
| Database | SQLite (demo), MySQL (optional) | – | Stores records, users and logs |
| Database access | Flask-SQLAlchemy, SQLAlchemy | 3.1.1, 2.1.9 | Connects Python to the database; bound parameters prevent SQL injection |
| MySQL connection | PyMySQL | 1.2.4 | Used only when MySQL is chosen |
| Table setup | Flask-Migrate (Alembic) | 4.1.0 | Creates the database tables |
| Login | Flask-Login | 0.6.3 | Sessions and signed-in users |
| Form security | Flask-WTF | 1.3.0 | CSRF protection and the login form |
| Password security | Werkzeug | 3.1.9 | Password hashing and checking |
| Tamper detection | SHA-256 (Python `hashlib`) | – | Makes and checks the record hashes |
| AI | Scikit-learn (Isolation Forest) | 1.9.1 | Finds unusual activity |
| AI data handling | Pandas, NumPy | 3.1.1, 2.5.5 | Prepares the numbers for the model |
| Saving the AI model | joblib | 1.6.0 | Stores the trained models |
| PDF reading | PyMuPDF | 2.1 | Reads text from PDF certificates |
| Scanned documents | Tesseract (pytesseract), Pillow | 0.3.13, 13.0.0 | Reads text from images; Tesseract must be installed separately |
| Testing | Pytest | 9.2.0 | 131 automated tests |

**DBMS concepts used:** primary and foreign keys, unique and not-null constraints, normalization to 3NF, transactions with rollback, locking when issuing on MySQL, audit logging, migrations.

---

## 2. What each main tool does, in simple words

| Tool | Simple explanation |
|---|---|
| **SHA-256** | Makes a fingerprint of a record. If one mark changes, the fingerprint changes. |
| **Hash chain** | Each record also keeps the fingerprint of the record before it, like links in a chain. |
| **Isolation Forest** | Asks random questions to separate a record from the rest. If it separates quickly, it is unusual. |
| **OCR** | Reads the text in a picture of a certificate. |
| **CSRF token** | A secret in each form, so another website cannot submit it for you. |
| **Role-based access** | Faculty, Verifier and Admin can each do only their own tasks. |

---

## 3. How is it innovative?

The individual tools already exist. The innovation is **how they are combined** for college certificates. Each layer catches something the others cannot:

| Problem | What catches it |
|---|---|
| Someone changes a mark in the database | **Hash chain** |
| A suspicious entry made through a valid login | **AI** |
| The details on a certificate were edited | **Document check** |
| "Who did this, and when?" | **Audit log** |

### Point 1: Hash and AI work together

Record 146 is a correction that raised a mark from **55 to 94**.

| Check | Result | Why |
|---|---|---|
| Hash chain | **Valid** | Nobody changed the record after it was issued |
| AI | **Flagged, HIGH risk** | A change of 39 marks is unusual |

The hash proves the record was not changed. The AI says a person should still look at it.

### Point 2: Corrections without erasing

| | Authorised correction | Cheating |
|---|---|---|
| Old record | Kept | Overwritten |
| New record | Added, pointing to the old one | None |
| Chain | Stays valid | Breaks |
| Result | VALID, superseded by a correction | INTEGRITY FAILURE |

### Point 3: Blockchain-style linking without a blockchain

| | Public blockchain | This project |
|---|---|---|
| Linked hashes | Yes | Yes |
| Network of computers | Needed | Not needed |
| Fees | Often | None |
| Speed | Slower | Ordinary database speed |
| Who controls it | Many parties | The college |

### Point 4: AI advises, people decide

- The AI never changes a record and never calls anyone a cheater.
- Every alert has a risk level and a reason. Some reasons are general.
- An administrator marks each alert as reviewed or dismissed.

### Point 5: A safe verification result

When a check fails, the student's details are hidden, so nobody relies on a false mark.

---

## 4. AI results on the sample data

Measured with the running application against 192 planted suspicious events. The numbers move slightly as the app is used.

| Measure | Meaning | Result |
|---|---|---|
| Recall | Of all suspicious events, how many were caught | About 96% (184 of 192) |
| Precision | How often an alarm was right | About 82% |
| F1 | Both combined | About 87-88% |

This is **synthetic data**, so it is not real-world accuracy.

---

## 5. What to say

> "The individual technologies exist already. Our contribution is combining a hash chain, AI anomaly detection, document checking and audit logs in one certificate system, so each covers what the others miss."

---

## 6. Limitations (be honest)

- Someone with full write access to the database could recalculate the whole chain. A signed copy of the latest hash kept outside the database would prevent this.
- The hash shows that a record was not changed after issue. It does not prove the original mark was true.
- The AI gives false alarms and was tested only on synthetic data.
- There are no database triggers or CHECK constraint on marks yet.
- Scanned images need Tesseract installed.

## 7. Future improvements

- Signed checkpoints of the latest hash, stored outside the database
- Approval of corrections by a second person
- Triggers that block updates and deletes
- Alerts by email
- Testing the AI on real, labelled data

---

## 8. Do not say

| Avoid | Say instead |
|---|---|
| "Tamper-proof" or "tamper-resisting" | "Tamper-evident" |
| "It is a blockchain" | "It uses linked hashes in a centralized database" |
| "First ever" | "A combination of existing methods for this problem" |
| "The AI detects fraud" | "The AI flags unusual activity for review" |
| "88% accurate" | "F1 of about 87-88% on synthetic data" |
| "We used Bootstrap" | "We wrote our own CSS" |

**For the demo:** no internet is needed. Only the first run on a new computer needs it, to install the Python packages.
