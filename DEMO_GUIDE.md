# Demo Guide: AI-Assisted Tamper-Evident Ledger

Total time: about 10 minutes. Follow the parts in order.

**Contents:** [Accounts](#accounts) · [Before the demo](#before-the-demo) · [Part 1 Introduction](#part-1-introduction-30-seconds) · [Part 2 Login](#part-2-login-30-seconds) · [Part 3 Issue](#part-3-issue-a-record-as-faculty-2-minutes) · [Part 4 Correction](#part-4-authorised-correction-1-minute) · [Part 5 Verify](#part-5-verify-as-a-company-1-minute) · [Part 6 Tamper test](#part-6-tamper-test-2-minutes) · [Part 7 AI and logs](#part-7-ai-and-logs-as-admin-1-minute) · [Closing](#closing-20-seconds) · [Questions](#likely-questions) · [Problems](#if-something-goes-wrong)

---

## Accounts

All accounts use the **same password**.

| Role | Email |
|---|---|
| Faculty | `faculty1@college.example` |
| Verifier (company) | `verifier11@company.example` |
| Admin | `admin9@college.example` |

> Verifier emails end in **company.example**. Do not use `verifier15`; it is deliberately inactive.

The password is on line 41 of `dataset/generate_data.py`. To print it:

```powershell
(Select-String -Path D:\Downloads\DBMS\DBMS\dataset\generate_data.py -Pattern 'pwh = pw_hash\("(.*)"\)').Matches[0].Groups[1].Value
```

Learn it before the demo, so you do not print it in front of the examiner.

---

## Before the demo

### 1. Start the app

Double-click `run.bat` in `D:\Downloads\DBMS\DBMS`. Wait for this line; the browser opens by itself:

```text
>> Running at http://127.0.0.1:5000
```

**Keep this black window open.** Closing it stops the app.

### 2. Open a second window for commands

Open the Start menu, type `PowerShell` and press Enter. Then run:

```powershell
cd D:\Downloads\DBMS\DBMS
```

Run every later command in **this** window, not in the black one.

### 3. Check that the sample mark is 65

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; print(sqlite3.connect('instance/tamper_ledger.db').execute('SELECT marks_or_result FROM academic_record WHERE record_id=100').fetchone()[0])"
```

It must print `65`. If it prints `99`, run the restore command in [Part 6, step 5](#step-5-restore-the-mark-do-not-skip).

### 4. Check that the AI is trained

1. Sign in as Admin and open **AI results**.
2. If the scores show "—", open **AI dashboard**, click **Retrain model**, wait, then click **Run anomaly detection**.
3. Click **Log out**.

### 5. Optional: make a backup

Only copy while the app is idle:

```powershell
Copy-Item instance\tamper_ledger.db instance\backup.db
```

---

## Part 1: Introduction (30 seconds)

> "Colleges store marks in a database, but if someone secretly changes a mark, a normal database does not show it. Our system gives every record a SHA-256 hash and links it to the record before it, so a change is detected. It is a centralized ledger, not a blockchain."

---

## Part 2: Login (30 seconds)

1. Enter `faculty1@college.example` with a **wrong** password. Expected: **Invalid email or password.**
2. Sign in with the correct password.

> "The same error appears whether the email or the password is wrong, so nobody can find out which accounts exist. Passwords are stored only as hashes."

---

## Part 3: Issue a record as Faculty (2 minutes)

1. Click **Issue record**.
2. Type `1RV23EC001` and **click the student in the list**.
3. Enter:

| Field | Value |
|---|---|
| Record type | `Semester 6 Marksheet` |
| Marks | `101` |

4. Click **Issue record**. Expected: it is **refused**.
5. Change marks to `78` and click **Issue record**. Expected: **Record issued successfully**.
6. Write down the two values shown:

| | Write here |
|---|---|
| Certificate number (A) | `CERT-2026-________` |
| Record ID (A) | `________` |

7. Click **Ledger**. Show that Record #1's `curr_hash` is the same as Record #2's `prev_hash`.

> "Each record has its own code, and it keeps the code of the record before it, like links in a chain. The server makes the hash and certificate number, so the user cannot forge them."

To show your new record, type its Record ID in **Search by record ID** and click **Search**.

---

## Part 4: Authorised correction (1 minute)

1. Click **Issue record** and choose `1RV23EC001` again.
2. Record type: `Semester 6 Marksheet`. Marks: `80`.
3. Tick **Correct an existing record** and enter **Record ID (A)**.
4. Click **Issue record** and write down the new certificate number:

| | Write here |
|---|---|
| Certificate number (B) | `CERT-2026-________` |

5. Click **Log out** (top right).

> "An authorised person never edits the old record. They add a new one that points to it. The old record stays, so the history is clear and the chain stays valid."

---

## Part 5: Verify as a company (1 minute)

Sign in as `verifier11@company.example` and click **Verify certificate**.

| # | Enter | Expected result |
|---|---|---|
| 1 | Certificate (A) | **VALID**, marks 78, **Superseded by a correction** |
| 2 | Certificate (B) | **VALID**, marks 80 |
| 3 | `CERT-2024-000100` | **VALID**, marks **65** |
| 4 | `CERT-2026-999999` | **NOT FOUND** |

Then type this in the browser's address bar. Expected: **Access denied**.

```text
http://127.0.0.1:5000/issue
```

> "A verifier cannot issue marks, even by typing the address. The server checks the role."

Click **Verify certificate** to go back. **Stay signed in.**

---

## Part 6: Tamper test (2 minutes)

### Step 1: Show the correct mark

Verify `CERT-2024-000100`. Expected: **VALID**, marks **65**.

> "The mark is 65. Now I will act as a cheater who changes it directly in the database, without using our website."

### Step 2: Cheat (65 to 99)

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('instance/tamper_ledger.db'); c.execute('UPDATE academic_record SET marks_or_result=99 WHERE record_id=100'); c.commit()"
```

It prints nothing. That means it worked.

### Step 3: Get caught

Verify `CERT-2024-000100` again. Expected: **INTEGRITY FAILURE**, with no marks shown.

> "The stored code was made from 65, but the mark is now 99. The codes do not match, so the system caught it. It also hides the details, so nobody relies on a false mark."

### Step 4: Find the changed record

Click **Integrity verification**. Expected: **Invalid records: 1** and **First invalid record: 100**.

The linked blocks show record 100 in red as **Changed**, with a broken link after it. The **Dashboard** shows the same.

> "Out of more than 2,000 records, it found exactly which one was changed."

### Step 5: Restore the mark (do not skip)

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('instance/tamper_ledger.db'); c.execute('UPDATE academic_record SET marks_or_result=65 WHERE record_id=100'); c.commit()"
```

If you forget this, the app refuses to issue new records.

### Step 6: Show it is valid again

Verify `CERT-2024-000100`. Expected: **VALID**, marks **65**. Then click **Log out**.

> "Authorised changes are added as new records. Cheating changes an old record. Adding keeps the chain valid; changing breaks it."

---

## Part 7: AI and logs as Admin (1 minute)

1. Sign in as `admin9@college.example`.
2. Open **AI results** and show the scores and charts. The F1 is about 87-88%. It moves a little each time you use the app, because your own demo lookups are scored too.
3. Open **Alerts** and show one alert and its reason.
4. Open **Logs**. Show the record you issued and the failed verification.

> "Two Isolation Forest models look for unusual activity: one for records, such as entries made at odd hours, and one for verifiers, such as many failed lookups. The AI only advises. The hash chain decides integrity, and a person reviews alerts. These scores are on synthetic data, so they are not real-world accuracy."

---

## Closing (20 seconds)

> "Our system issues records with linked hashes, keeps corrections as new records, controls access by role, detects changes made directly in the database, and uses AI to highlight unusual activity for review."

---

## Likely questions

| Question | Answer |
|---|---|
| Is it a blockchain? | No. It is a centralized database that uses hash linking. |
| Can an attacker recalculate every hash? | Yes, with full write access to the database. The fix is to keep a signed copy of the latest hash outside the database. |
| How do you separate a correction from cheating? | A correction is a new record made by a signed-in user and logged. Cheating changes an old record and breaks its hash. |
| What if faculty enter a wrong mark on purpose? | The hash cannot detect that. The audit log shows who did it, and the AI may flag it. Second-person approval would be an improvement. |
| Why AI, if hashes detect tampering? | Hashes find changes after issue. AI flags suspicious activity even when the hash is valid. |
| Why does the rule-based method score higher than the AI? | The rules nearly match how the test anomalies were created. Isolation Forest needs no labels to train. |
| Why SQLite? | It needs no installation for the demo. SQLAlchemy also supports MySQL. |
| Do you use triggers? | Not yet. The app has no edit or delete form, and triggers are a planned improvement. |
| Which normal form? | Third normal form: students, roles, users, records, certificates and logs are in separate tables. |
| What is the genesis value? | 64 zeros, used as `prev_hash` of the first record. |

---

## If something goes wrong

| Problem | Fix |
|---|---|
| The page does not load | Double-click `run.bat` and wait for `Running at`. |
| Cannot issue a record (chain is invalid) | Run the restore command in Part 6, step 5. |
| `not recognized` or `unable to open database file` | Run the `cd` command again, in the second window. |
| `database is locked` | Wait a few seconds and run the command again. |
| Asked to sign in again | The session ended after 30 minutes. Sign in again. |
| Still VALID after cheating | Click **Verify** again and check the command gave no error. |
| A copied command fails | Use straight quotes (`"` and `'`) and paste it as one line. |
| AI scores show "—" | Retrain from **AI dashboard**. |

### Reset everything to the original data

**This deletes every record you added.** Close the black window first, then run:

```powershell
Remove-Item D:\Downloads\DBMS\DBMS\instance\tamper_ledger.db
```

Double-click `run.bat` to load the original dataset again.

---

## Avoid during the demo

- **Audit assistant:** it has no backend.
- **Scanned images in Document check**, unless Tesseract is installed. PDFs with selectable text work.
- **`run_mysql.bat`** with the tamper commands: they work only with SQLite (`run.bat`).

---

## One-page summary

| Part | Sign in as | Do | Expected |
|---|---|---|---|
| 2 | Faculty | Wrong password, then correct | Error, then dashboard |
| 3 | Faculty | Marks 101, then 78 | Refused, then issued |
| 4 | Faculty | Correct record (A) to 80 | New record added |
| 5 | Verifier | (A), (B), `CERT-2024-000100`, `CERT-2026-999999` | Valid, Valid, Valid, Not found |
| 6 | Verifier | Cheat, verify, **restore**, verify | Failure, then Valid |
| 7 | Admin | AI results, Alerts, Logs | Scores and history |
