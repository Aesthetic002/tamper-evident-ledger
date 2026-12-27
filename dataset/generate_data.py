"""Synthetic dataset generator - AI-Assisted Tamper-Evident Ledger (fictional data only)."""
import random, hashlib, bisect, datetime as dt
import numpy as np, pandas as pd

SEED = 42
random.seed(SEED); np.random.seed(SEED)
GENESIS = "0" * 64
END = dt.datetime(2026, 11, 18, 20, 0, 0)

FIRST = ["Aarav","Vivaan","Aditya","Arjun","Rohan","Karthik","Siddharth","Pranav","Harsha","Varun","Nikhil","Rahul",
 "Manoj","Suraj","Tejas","Ishaan","Kiran","Deepak","Akash","Vinay","Ananya","Diya","Meera","Priya","Sneha","Kavya",
 "Divya","Pooja","Shreya","Nandini","Ritika","Aishwarya","Bhavana","Chaitra","Deepika","Lakshmi","Megha","Namrata",
 "Swathi","Tanvi","Yash","Mohan","Sagar","Naveen","Ganesh","Prashanth","Sandeep","Vikram","Anjali","Revathi"]
LAST = ["Sharma","Reddy","Nair","Iyer","Gowda","Rao","Patil","Kulkarni","Shetty","Hegde","Bhat","Naik","Menon","Pillai",
 "Joshi","Desai","Kumar","Singh","Verma","Gupta","Das","Banerjee","Chatterjee","Mukherjee","Prabhu","Kamath","Murthy",
 "Acharya","Hiremath","Gaonkar","Jain","Agarwal","Chowdhury","Shenoy","Poojary","Nayak","Bhandari","Rangan","Swamy","Raju"]
BRANCHES = {"CS":"Computer Science and Engineering","IS":"Information Science and Engineering",
            "EC":"Electronics and Communication Engineering","ME":"Mechanical Engineering",
            "CV":"Civil Engineering","AI":"AI and Machine Learning"}
BR_W = [0.28,0.18,0.20,0.14,0.08,0.12]

def pw_hash(p):
    try:
        from werkzeug.security import generate_password_hash
        return generate_password_hash(p, method="pbkdf2:sha256")
    except Exception:
        salt = "demosalt"
        return "sha256$" + salt + "$" + hashlib.sha256((salt + p).encode()).hexdigest()

# ---------------- ROLE / USER ----------------
role = pd.DataFrame([
 (1,"Faculty","Issues marks/certificate records and corrections"),
 (2,"Administrator","Manages users and roles, reviews audit and AI alerts"),
 (3,"Verifier","Read-only certificate lookup (employer / institution)")],
 columns=["role_id","role_name","description"])
fac_names = ["Dr. Suresh Hegde","Prof. Lavanya Rao","Dr. Mahesh Kulkarni","Prof. Anitha Nair","Dr. Ramesh Iyer",
             "Prof. Shilpa Bhat","Dr. Venkatesh Murthy","Prof. Geetha Shenoy"]
adm_names = ["Mr. Anil Kumar (Admin)","Ms. Sunitha Reddy (Admin)"]
ver_names = ["Infotech Solutions HR","Nova Systems Recruitment","Orbit Technologies HR","State University Admissions","Bright Future Consultancy"]
users = []
pwh = pw_hash("Demo@123")
uid = 1
for n in fac_names: users.append((uid,n,f"faculty{uid}@college.example",pwh,1,1)); uid += 1
for n in adm_names: users.append((uid,n,f"admin{uid}@college.example",pwh,2,1)); uid += 1
for n in ver_names: users.append((uid,n,f"verifier{uid}@company.example",pwh,3,1)); uid += 1
users[-1] = users[-1][:5] + (0,)      # one inactive verifier account (realistic)
user = pd.DataFrame(users, columns=["user_id","name","email","password_hash","role_id","is_active"])
FACULTY = list(range(1,9)); ADMINS = [9,10]; VERIFIERS = [11,12,13,14,15]

# ---------------- STUDENT ----------------
students, ability, counters = [], {}, {}
sid = 1
for year in (2023, 2024):
    for _ in range(200):
        br = random.choices(list(BRANCHES), BR_W)[0]
        counters[(year,br)] = counters.get((year,br),0) + 1
        fn, ln = random.choice(FIRST), random.choice(LAST)
        roll = f"1RV{str(year)[2:]}{br}{counters[(year,br)]:03d}"
        students.append((sid, f"{fn} {ln}", roll, f"{fn.lower()}.{ln.lower()}.{roll.lower()}@student.example", br, year))
        ability[sid] = float(np.clip(np.random.normal(70,10),45,92))
        sid += 1
student = pd.DataFrame(students, columns=["student_id","name","roll_no","email","branch","year_of_admission"])
batch_of = dict(zip(student.student_id, student.year_of_admission))

# ---------------- RECORD EVENTS ----------------
def bdays(start, n):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d += dt.timedelta(days=1)
    return out
def rtime(d, h0=9, h1=18):
    return dt.datetime(d.year,d.month,d.day,random.randint(h0,h1-1),random.randint(0,59),random.randint(0,59))

SEM_START = {1:(2,12), 2:(8,12), 3:(2,12), 4:(8,12), 5:(2,12), 6:(8,12)}
PLAN = {2023: [(1,2024),(2,2024),(3,2025),(4,2025),(5,2026),(6,2026)],
        2024: [(1,2025),(2,2025),(3,2026),(4,2026)]}
events = []
for year, sems in PLAN.items():
    ids = student.student_id[student.year_of_admission==year].tolist()
    for sem, cal in sems:
        m, d = SEM_START[sem]
        days = bdays(dt.date(cal,m,d), 8)
        for s in ids:
            marks = int(np.clip(round(np.random.normal(ability[s],4)),35,100))
            events.append(dict(student_id=s, record_type=f"Semester {sem} Marksheet", marks=marks,
                created_at=rtime(random.choice(days)), created_by=random.choice(FACULTY),
                orig=None, anomaly=None, semester=sem))
base_idx = list(range(len(events)))
random.shuffle(base_idx)
used = set()

def take(cond, n):
    out = []
    for i in base_idx:
        if i in used: continue
        if cond(events[i]):
            out.append(i); used.add(i)
            if len(out) == n: break
    assert len(out) == n
    return out

for i in take(lambda e: e["semester"]>=2 and ability[e["student_id"]]<62, 20):
    events[i]["marks"] = random.randint(95,99); events[i]["anomaly"] = "marks_spike"
for i in take(lambda e: True, 20):
    c = events[i]["created_at"]
    events[i]["created_at"] = dt.datetime(c.year,c.month,c.day,random.randint(1,3),random.randint(0,59),random.randint(0,59))
    events[i]["anomaly"] = "odd_hours"

def make_corr(i, delta, when, by, anomaly):
    o = events[i]
    new = int(np.clip(o["marks"]+delta,0,100))
    if new == o["marks"]: new = o["marks"]+1 if o["marks"]<100 else o["marks"]-1
    events.append(dict(student_id=o["student_id"], record_type=o["record_type"], marks=new, created_at=when,
        created_by=by, orig=i, anomaly=anomaly, semester=o["semester"]))

# normal corrections (20)
for i in take(lambda e: e["created_at"] < dt.datetime(2026,9,20), 20):
    when = rtime((events[i]["created_at"] + dt.timedelta(days=random.randint(3,40))).date())
    make_corr(i, random.choice([-1,1])*random.randint(1,6), when, random.choice(FACULTY), None)
# large corrections (10)
for i in take(lambda e: e["marks"]<=65 and e["created_at"] < dt.datetime(2026,9,20), 10):
    when = rtime((events[i]["created_at"] + dt.timedelta(days=random.randint(3,40))).date())
    make_corr(i, random.randint(30,40), when, random.choice(FACULTY), "large_correction")
# excessive corrections by one faculty in one day (12)
for i in take(lambda e: e["created_at"] < dt.datetime(2026,9,1), 12):
    make_corr(i, random.choice([-1,1])*random.randint(1,3), rtime(dt.date(2026,9,22)), 5, "excessive_corrections")
# bulk issuance in one hour (30)
bulk_day = dt.date(2026,5,19)
while bulk_day.weekday() >= 5: bulk_day += dt.timedelta(days=1)
for _ in range(30):
    events.append(dict(student_id=random.choice(student.student_id.tolist()), record_type="Supplementary Result",
        marks=random.randint(40,62),
        created_at=dt.datetime(bulk_day.year,bulk_day.month,bulk_day.day,14,random.randint(0,59),random.randint(0,59)),
        created_by=3, orig=None, anomaly="bulk_issuance", semester=0))

order = sorted(range(len(events)), key=lambda k: (events[k]["created_at"], k))
rid_of = {k: n+1 for n,k in enumerate(order)}
rows, prev = [], GENESIS
for k in order:
    e = events[k]; rid = rid_of[k]
    corr = rid_of[e["orig"]] if e["orig"] is not None else None
    issue = e["created_at"].date().isoformat()
    canon = f'{rid}|{e["student_id"]}|{e["record_type"]}|{e["marks"]}|{issue}|{corr if corr else ""}'
    curr = hashlib.sha256((canon + "|" + prev).encode()).hexdigest()
    rows.append((rid, e["student_id"], e["record_type"], e["marks"], e["created_at"].date(), prev, curr,
                 e["created_by"], e["created_at"], corr))
    e["rid"] = rid; prev = curr
record = pd.DataFrame(rows, columns=["record_id","student_id","record_type","marks_or_result","issue_date",
    "prev_hash","curr_hash","created_by","created_at","corrects_record_id"])
rec_ev = {e["rid"]: e for e in events}

# ---------------- CERTIFICATE ----------------
revoked = set(record.corrects_record_id.dropna().astype(int))
crt = []
for r in record.itertuples():
    typ = "Corrected Marksheet" if pd.notna(r.corrects_record_id) else ("Supplementary Marksheet" if "Supp" in r.record_type else "Semester Marksheet")
    crt.append((r.record_id, f"CERT-{r.created_at.year}-{r.record_id:06d}", r.record_id, typ, r.created_at, 1 if r.record_id in revoked else 0))
certificate = pd.DataFrame(crt, columns=["certificate_id","certificate_no","record_id","certificate_type","issued_at","is_revoked"])
cert_no = dict(zip(certificate.certificate_id, certificate.certificate_no))
all_nos = set(cert_no.values())

# ---------------- AUDIT LOG ----------------
aud = []
for r in record.itertuples():
    corr = pd.notna(r.corrects_record_id)
    aud.append((r.created_by, r.record_id, "CORRECT" if corr else "ISSUE", "SUCCESS", r.created_at,
        f"Correction of record {int(r.corrects_record_id)}: {r.record_type}" if corr else f"Issued {r.record_type}"))
for _ in range(20):
    rr = record.sample(1, random_state=random.randint(0,10**6)).iloc[0]
    t = min(rr.created_at + dt.timedelta(days=random.randint(1,200), seconds=random.randint(0,40000)), END)
    aud.append((random.choice(FACULTY+VERIFIERS), int(rr.record_id), "UPDATE_ATTEMPT", "REJECTED", t,
                "Direct UPDATE on issued record blocked by append-only trigger"))
for _ in range(15):
    t = rtime(dt.date(2025,1,1)+dt.timedelta(days=random.randint(0,680)), 8, 21)
    aud.append((random.choice(FACULTY+ADMINS+VERIFIERS), None, "LOGIN", "FAILED", t, "Invalid password"))
aud.sort(key=lambda x: x[4])
audit = pd.DataFrame([(i+1,)+a for i,a in enumerate(aud)],
    columns=["log_id","user_id","record_id","action","outcome","action_time","details"])
audit = audit[["log_id","user_id","record_id","action","outcome","action_time","details"]]

# ---------------- VERIFICATION LOG ----------------
vrows = []   # (verifier, cert_id, attempted_no, time, result, remarks, anomaly)
active_ver = [11,12,13,14]
for _ in range(2500):
    v = random.choice(active_ver)
    if random.random() < 0.025:
        c = random.choice(certificate.certificate_id.tolist())
        no = f"CERT-{random.choice([2024,2025,2026])}-{c+random.randint(5000,9000):06d}"
        t = rtime(dt.date(2024,3,1)+dt.timedelta(days=random.randint(0,990)), 9, 20)
        t = min(t, END)
        vrows.append((v, None, no, t, "NOT_FOUND", "Certificate ID not found", None))
    else:
        cr = certificate.iloc[random.randrange(len(certificate))]
        lo = cr.issued_at + dt.timedelta(days=1)
        if lo >= END: continue
        span = int((END-lo).total_seconds())
        t = lo + dt.timedelta(seconds=random.randint(0,span))
        if not 9 <= t.hour < 20: t = t.replace(hour=random.randint(9,19))
        vrows.append((v, int(cr.certificate_id), cr.certificate_no, t, "VALID", "Hash and chain link verified", None))
for v, start in ((12, dt.datetime(2026,8,14,14,20,0)), (14, dt.datetime(2026,10,5,11,10,0))):
    base = random.randint(900000, 990000)
    for j in range(50):
        vrows.append((v, None, f"CERT-2026-{base+j:06d}", start+dt.timedelta(seconds=j*9+random.randint(0,4)),
                      "NOT_FOUND", "Certificate ID not found", "lookup_abuse"))
vrows.sort(key=lambda x: x[3])
vl = pd.DataFrame([(i+1,)+x for i,x in enumerate(vrows)],
    columns=["verification_id","verified_by","certificate_id","attempted_certificate_no","verification_time","result","remarks","anomaly"])
vl["certificate_id"] = vl["certificate_id"].astype("Int64")
verification = vl[["verification_id","certificate_id","attempted_certificate_no","verified_by","verification_time","result","remarks"]]

# ---------------- ML FEATURES: RECORDS ----------------
hist, fac_times, fac_corr = {}, {}, {}
for r in record.itertuples():
    if pd.notna(r.corrects_record_id): fac_corr[(r.created_by, r.issue_date)] = fac_corr.get((r.created_by, r.issue_date),0)+1
feat = []
for r in record.itertuples():
    e = rec_ev[r.record_id]; is_c = pd.notna(r.corrects_record_id)
    h = hist.get(r.student_id, [])
    prior = float(np.median(h)) if h else 70.0
    ft = fac_times.setdefault(r.created_by, [])
    ft.append(r.created_at)
    # records by same faculty in preceding 60 minutes (incl. this one); list is time-ordered except odd-hour edits
    cnt = sum(1 for x in ft if r.created_at - dt.timedelta(minutes=60) < x <= r.created_at)
    cd = abs(r.marks_or_result - int(record.loc[record.record_id==int(r.corrects_record_id),"marks_or_result"].iloc[0])) if is_c else 0
    feat.append((r.record_id, r.created_by, r.marks_or_result, e["semester"], round(prior,1), round(r.marks_or_result-prior,1),
        r.created_at.hour, int(r.created_at.weekday()>=5), cnt, int(is_c), cd,
        fac_corr.get((r.created_by, r.issue_date),0) if is_c else 0, 1 if e["anomaly"] else 0, e["anomaly"] or ""))
    if not is_c and e["semester"]>0: hist.setdefault(r.student_id, []).append(r.marks_or_result)
ml_rec = pd.DataFrame(feat, columns=["record_id","faculty_id","marks","semester","student_prev_median","marks_delta",
    "hour_of_day","is_weekend","faculty_records_last_60min","is_correction","correction_delta",
    "faculty_corrections_same_day","is_anomaly","anomaly_type"])

# ---------------- ML FEATURES: VERIFIERS ----------------
vv = vl.copy()
vv["window_start"] = vv.verification_time.dt.floor("10min")
g = vv.groupby(["verified_by","window_start"])
ml_ver = g.agg(lookups=("verification_id","count"),
               failed_lookups=("result", lambda s: int((s=="NOT_FOUND").sum())),
               is_anomaly=("anomaly", lambda s: int(s.notna().any()))).reset_index()
ml_ver["fail_ratio"] = (ml_ver.failed_lookups/ml_ver.lookups).round(2)
ml_ver["anomaly_type"] = ml_ver.is_anomaly.map({1:"lookup_abuse",0:""})
ml_ver.insert(0,"window_id",range(1,len(ml_ver)+1))
ml_ver = ml_ver[["window_id","verified_by","window_start","lookups","failed_lookups","fail_ratio","is_anomaly","anomaly_type"]]

# ---------------- GROUND TRUTH ----------------
DESC = {"marks_spike":"Student with low historical marks suddenly receives 95-99",
        "odd_hours":"Record issued between 01:00 and 03:59",
        "large_correction":"Correction changes marks by 30+ points",
        "excessive_corrections":"One faculty makes 12 corrections in a single day",
        "bulk_issuance":"One faculty issues 30 records within one hour",
        "lookup_abuse":"One verifier makes 50 failed lookups in ~8 minutes (ID enumeration)"}
gt = [("RECORD", int(r.record_id), r.anomaly_type, DESC[r.anomaly_type]) for r in ml_rec.itertuples() if r.is_anomaly]
gt += [("VERIFICATION", int(r.verification_id), "lookup_abuse", DESC["lookup_abuse"]) for r in vl.itertuples() if isinstance(r.anomaly,str)]
truth = pd.DataFrame(gt, columns=["event_type","event_id","anomaly_type","description"])

# ---------------- OCR TEST SET ----------------
pool = [r for r in record.itertuples() if pd.isna(r.corrects_record_id) and r.record_type.startswith("Semester")
        and r.record_id not in revoked and not rec_ev[r.record_id]["anomaly"]]
pick = random.sample(pool, 40)
tamper_idx = set(random.sample(range(40), 12)); name_idx = set(random.sample(sorted(tamper_idx), 4))
sname = dict(zip(student.student_id, student.name)); sroll = dict(zip(student.student_id, student.roll_no))
quality = ["clean","noisy_scan","phone_photo"]
ocr = []
for n, r in enumerate(pick):
    nm, rl, mk = sname[r.student_id], sroll[r.student_id], r.marks_or_result
    field = ""
    if n in tamper_idx:
        if n in name_idx:
            p = random.randrange(len(nm)); ch = random.choice([c for c in "abcdefghilmnorstu" if c != nm[p].lower()])
            nm_doc = nm[:p]+ch+nm[p+1:]; field = "name"; mk_doc = mk
        else:
            mk_doc = min(100, mk+random.randint(8,25)) if mk<=75 else mk-random.randint(8,25); nm_doc = nm; field = "marks"
    else: nm_doc, mk_doc = nm, mk
    ocr.append((n+1, f"marksheet_{cert_no[r.record_id]}{'_tampered' if field else ''}.pdf", cert_no[r.record_id],
        nm_doc, rl, mk_doc, nm, rl, mk, 1 if field else 0, field, quality[n%3], None))
ocr_df = pd.DataFrame(ocr, columns=["doc_id","file_name","certificate_no","name_on_doc","roll_no_on_doc","marks_on_doc",
    "ledger_name","ledger_roll_no","ledger_marks","is_tampered","tampered_field","scan_quality","expected_result"])

# ---------------- WRITE EXCEL ----------------
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
sheets = [("ROLE",role),("USER_ACCOUNT",user),("STUDENT",student),("ACADEMIC_RECORD",record),("CERTIFICATE",certificate),
          ("AUDIT_LOG",audit),("VERIFICATION_LOG",verification),("ML_RECORD_FEATURES",ml_rec),
          ("ML_VERIFIER_FEATURES",ml_ver),("ANOMALY_GROUND_TRUTH",truth),("OCR_TEST_SET",ocr_df)]
OUT = "/mnt/user-data/outputs/Tamper_Evident_Ledger_Dataset.xlsx"
with pd.ExcelWriter(OUT, engine="openpyxl") as w:
    for name, df in sheets: df.to_excel(w, sheet_name=name, index=False)
    wb = w.book
    F = lambda **k: Font(name="Arial", size=10, **k)
    HF = PatternFill("solid", fgColor="1F3864")
    for name, df in sheets:
        ws = wb[name]
        for c in ws[1]:
            c.font = Font(name="Arial", size=10, bold=True, color="FFFFFF"); c.fill = HF
            c.alignment = Alignment(horizontal="center", vertical="center")
        for ci, col in enumerate(df.columns, 1):
            L = get_column_letter(ci)
            mx = max([len(str(col))] + [len(str(v)) for v in df[col].head(300)])
            ws.column_dimensions[L].width = min(max(mx+2, 10), 68)
            fmt = None
            if col in ("created_at","issued_at","action_time","verification_time","window_start"): fmt = "yyyy-mm-dd hh:mm:ss"
            elif col == "issue_date": fmt = "yyyy-mm-dd"
            for row in ws.iter_rows(min_row=2, min_col=ci, max_col=ci):
                for c in row:
                    c.font = F()
                    if fmt: c.number_format = fmt
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    # OCR expected_result formula
    ws = wb["OCR_TEST_SET"]
    for r in range(2, 42):
        ws[f"M{r}"] = f'=IF(AND(D{r}=G{r},E{r}=H{r},F{r}=I{r}),"MATCH","MISMATCH")'
        ws[f"M{r}"].font = F()

    # README
    rd = wb.create_sheet("README", 0)
    nR = len(record)
    B = lambda **k: Font(name="Arial", size=10, bold=True, **k)
    rd["A1"] = "Tamper-Evident Ledger with AI Layer - Synthetic Dataset"; rd["A1"].font = Font(name="Arial", size=14, bold=True)
    rd["A2"] = "All data is FICTIONAL, generated by generate_data.py (random seed 42). No real student information."; rd["A2"].font = F(italic=True)
    rd["A4"] = "Sheet"; rd["B4"] = "Rows (live formula)"; rd["C4"] = "Purpose"
    for c in ("A4","B4","C4"): rd[c].font = Font(name="Arial", size=10, bold=True, color="FFFFFF"); rd[c].fill = HF
    purp = {"ROLE":"Faculty / Administrator / Verifier","USER_ACCOUNT":"Application users (demo password for all: Demo@123, stored hashed)",
        "STUDENT":"Fictional students, two admission batches (2023, 2024)","ACADEMIC_RECORD":"Hash-chained ledger (ordered by record_id)",
        "CERTIFICATE":"One certificate per record; is_revoked=1 means superseded by a correction",
        "AUDIT_LOG":"ISSUE / CORRECT events, rejected update attempts, failed logins","VERIFICATION_LOG":"Verifier lookups (certificate_id is blank when the ID was not found; attempted ID is kept)",
        "ML_RECORD_FEATURES":"Model input: one row per ledger record, with anomaly label","ML_VERIFIER_FEATURES":"Model input: one row per verifier per 10-minute window, with label",
        "ANOMALY_GROUND_TRUTH":"List of every injected anomaly (for precision / recall)","OCR_TEST_SET":"Manifest for 40 test marksheet PDFs (12 tampered); expected_result is a formula"}
    r = 5
    for name, _ in sheets:
        rd[f"A{r}"] = name; rd[f"B{r}"] = f"=COUNTA({name}!A:A)-1"; rd[f"C{r}"] = purp[name]
        for c in "ABC": rd[f"{c}{r}"].font = F()
        r += 1
    r += 1
    rd[f"A{r}"] = "Built-in checks"; rd[f"A{r}"].font = B(); r += 1
    checks = [
     ("Genesis link of first record OK?", '=IF(ACADEMIC_RECORD!F2=REPT("0",64),"OK","FAIL")'),
     ("Hash links valid (prev_hash = previous curr_hash)", f"=SUMPRODUCT(--(ACADEMIC_RECORD!F3:F{nR+1}=ACADEMIC_RECORD!G2:G{nR}))"),
     ("Hash links expected (records - 1)", f"=COUNTA(ACADEMIC_RECORD!A:A)-2"),
     ("Anomalous records (injected)", f'=COUNTIF(ML_RECORD_FEATURES!M:M,1)'),
     ("Record anomaly rate", f'=B{r+3}/(COUNTA(ML_RECORD_FEATURES!A:A)-1)'),
     ("Anomalous lookup rows (injected)", f'=COUNTIF(ANOMALY_GROUND_TRUTH!A:A,"VERIFICATION")'),
     ("Failed-lookup share of all lookups", f'=COUNTIF(VERIFICATION_LOG!F:F,"NOT_FOUND")/(COUNTA(VERIFICATION_LOG!A:A)-1)'),
     ("OCR docs where expected_result agrees with is_tampered (of 40)", '=SUMPRODUCT(--((OCR_TEST_SET!M2:M41="MISMATCH")=(OCR_TEST_SET!J2:J41=1)))'),
    ]
    for lab, f in checks:
        rd[f"A{r}"] = lab; rd[f"B{r}"] = f
        rd[f"A{r}"].font = F(); rd[f"B{r}"].font = F()
        if "rate" in lab or "share" in lab: rd[f"B{r}"].number_format = "0.0%"
        r += 1
    r += 1
    rd[f"A{r}"] = "Hash specification"; rd[f"A{r}"].font = B(); r += 1
    for t in ["canonical = record_id|student_id|record_type|marks_or_result|issue_date(YYYY-MM-DD)|corrects_record_id (empty if none)",
              "curr_hash = SHA-256( canonical + '|' + prev_hash ), hex lowercase, 64 chars (hashing is done in Python; Excel cannot compute SHA-256)",
              "prev_hash of record 1 = 64 zeros (GENESIS). Ledger order = record_id = chronological order of created_at."]:
        rd[f"A{r}"] = t; rd[f"A{r}"].font = F(); r += 1
    r += 1
    rd[f"A{r}"] = "Assumptions"; rd[f"A{r}"].font = B(); r += 1
    for t in ["Marks: student ability ~ Normal(70,10) clipped 45-92; each semester mark ~ Normal(ability,4) clipped 35-100.",
              "Normal issuance: 8 working days per semester batch, 09:00-17:59, random faculty. ~2% of records are corrections (20 normal + 10 large + 12 excessive).",
              "Injected anomalies: 20 marks_spike, 20 odd_hours, 30 bulk_issuance, 10 large_correction, 12 excessive_corrections, and 2 x 50 lookup_abuse rows.",
              "Normal lookups: 2,500 over Mar 2024 - Nov 2026, about 2.5% with a mistyped (non-existent) ID.",
              "Deviation from ER diagram: VERIFICATION_LOG.certificate_id is nullable and attempted_certificate_no was added, so failed lookups can be stored.",
              "Verification events are kept in VERIFICATION_LOG, not duplicated in AUDIT_LOG. ANOMALY_ALERT and DOCUMENT_CHECK are left empty: the AI modules fill them.",
              "Anomaly rate here is synthetic; tune it in generate_data.py if your sir wants a different ratio."]:
        rd[f"A{r}"] = t; rd[f"A{r}"].font = F(); r += 1
    rd.column_dimensions["A"].width = 62; rd.column_dimensions["B"].width = 20; rd.column_dimensions["C"].width = 90
print({n: len(d) for n, d in sheets})
