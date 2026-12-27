# How the AI Works, in Simple Words

## In one sentence

> The AI looks at all the records, learns what is **normal**, and points out the ones that look **unusual**, so a person can check them.

---

## 1. Why do we need AI?

We already have the hash chain. It works like a **seal on a box**: if someone opens the box, the seal is broken and we know.

But what if a person with a valid key puts something **odd** inside the box before it is sealed? The seal is fine, yet something is strange.

That is the AI's job. It works like a **security guard** who says "that looks odd, please check".

| | Hash chain | AI |
|---|---|---|
| Like | A seal on a box | A security guard |
| Finds | A record that was **changed** after issue | Activity that looks **unusual** |
| Answer | Changed or not changed | "Please check this one" |
| Example | 65 changed to 99 in the database | Marks entered at 2 AM |

---

## 2. The red shirt example

Imagine 100 students in a hall. 99 wear blue shirts and one wears a red shirt.

- To find the **red** one, you ask one question: "Is the shirt red?" **Done in 1 question.**
- To find one particular **blue** student, you ask many: "Tall? Glasses? Front row? Black shoes?" **It takes many questions.**

So:

- **Few questions** to separate someone means they are **unusual**.
- **Many questions** means they are **normal**.

That is the whole idea. The method is called **Isolation Forest**: it *isolates* (separates) each record, using a *forest* (many trees) of questions.

---

## 3. How it works, step by step

```text
Records  -->  Numbers  -->  Random questions  -->  Score  -->  Alert  -->  A person checks
```

### Step 1: Turn each record into numbers

A computer cannot "read" a marksheet, so the app describes each record with **12 numbers**:

| # | Number | In simple words |
|---|---|---|
| 1 | Marks | The mark given |
| 2 | Semester | Which semester |
| 3 | Student's previous median | The student's usual mark |
| 4 | Marks difference | How far from the usual mark |
| 5 | Hour | What time it was entered |
| 6 | Weekend | Was it a weekend? |
| 7 | Records in the last 60 minutes | How many this faculty member just entered |
| 8 | Is it a correction? | Yes or no |
| 9 | Correction size | How much the mark was changed |
| 10 | Corrections that day | How many this faculty member made that day |
| 11 | Difference from the average | Compared with similar records |
| 12 | Hours outside 8 AM to 8 PM | How far outside working hours |

> If a student has no earlier record, the app uses 70 as the usual mark.

### Step 2: Ask random questions

The AI builds **200 trees**. Each tree asks random yes/no questions, such as:

- "Is the correction bigger than 20?"
- "Was it entered before 6 AM?"
- "Are the marks above 80?"

Each tree counts **how many questions** it takes to separate a record from the others.

### Step 3: Give a score

The average over the 200 trees becomes an **anomaly score** from 0 to 1:

| Score | Meaning |
|---|---|
| Low, such as 0.37 | Many questions needed: **normal** |
| **Above 0.54** | Few questions needed: **flagged** |

### Step 4: Raise an alert

A formula turns the score into a **risk** value:

| Risk | Level |
|---|---|
| 0.75 or more | HIGH |
| 0.55 to 0.74 | MEDIUM |
| Below 0.55 | LOW |

The alert also shows a **reason**. The AI chooses the record; simple rules in the code write the reason.

### Step 5: A person decides

An administrator checks the alert and marks it **reviewed** or **dismissed**. The AI **never** changes a record.

---

## 4. Real examples from our project

| Record | What happened | Score | Result |
|---|---|---|---|
| 100 | Ordinary: marks 65, entered at 1 PM | 0.37 | **Normal** |
| 218 | Student got 50 in one semester, then **99** in the next | 0.59 | Flagged, MEDIUM |
| 70 | Entered at **2:08 AM** | 0.62 | Flagged, MEDIUM |
| 146 | A correction changed **55 to 94** | 0.72 | Flagged, HIGH |

Record 146 is the best example. The **hash says it is valid**, because nobody changed it after issue. The **AI says it is unusual**. That is why we need both.

---

## 5. There are two AI models

| | Record model | Verifier model |
|---|---|---|
| Watches | Marks entered by faculty | Certificate lookups by companies |
| Looks at | 12 numbers for each record | 3 numbers for each 10 minutes: lookups, failed lookups, share that failed |
| Flags above | 0.54 | 0.70 |
| Example | Marks entered at 2 AM | 50 failed lookups within 10 minutes (someone guessing numbers) |

On our data there are **219 AI alerts**: 117 for records and 102 for lookups.

---

## 6. How does it learn?

**Nobody tells it what cheating looks like.** It looks at all the records and learns what most of them are like. This is called **unsupervised learning**.

| Button on the AI dashboard | What it does |
|---|---|
| **Retrain model** | Learns "normal" again from the current data |
| **Run anomaly detection** | Scores every record and raises new alerts |

It does not run by itself. An administrator clicks the button.

---

## 7. How do we know if it is any good?

Our sample data has **192 suspicious events planted on purpose**. They are the **answer key**. The AI does not see the key while learning; we use it only for marking, like an exam.

| | Count |
|---|---|
| Planted events it caught | 184 |
| Planted events it missed | 8 |
| False alarms | 39 |

| Word | Simple meaning | Result |
|---|---|---|
| **Recall** | Of all the suspicious events, how many did it catch? | 184 of 192 = **96%** |
| **Precision** | When it raised an alarm, how often was it right? | 184 of 223 = **82.5%** |
| **F1** | One score combining both | **About 87-88%** |

What it caught:

| Planted event | Caught |
|---|---|
| Entered at odd hours | 20 of 20 |
| Sudden high marks | 20 of 20 |
| Large corrections | 10 of 10 |
| Too many corrections in a day | 12 of 12 |
| Many failed lookups | 100 of 100 |
| Many records in one hour | 22 of 30 |

The results move slightly as you use the app, because your own lookups are scored too.

---

## 8. What about reading documents?

When a company uploads a certificate:

1. If it is a normal PDF, the app reads the text directly. **No AI is used.**
2. If it is a scan or photo, **Tesseract OCR** reads the text from the picture. Recent versions use a ready-made AI model. We did not train it, and it must be installed separately.
3. The text is compared with the stored record using simple rules.

A mismatch means "please check". It is not proof of forgery.

---

## 9. What the AI cannot do

- It **cannot prove cheating**. It only says "unusual".
- It **gives false alarms**: about 1 in 6 of its alerts is wrong.
- It **can miss things**: it missed 8 of 192.
- Many similar attacks together can start to look "normal" and be missed.
- It was tested only on **made-up data**, so this is not real-world accuracy.

---

## 10. How to explain it in 30 seconds

> "The hash chain tells us if a record was changed. The AI tells us if something looks unusual. We describe each record with 12 numbers and use a method called Isolation Forest. It asks random questions to separate each record from the rest. If a record separates quickly, it is unusual, like one red shirt among blue shirts. It gets a score, and above 0.54 it is flagged with a reason. The AI only warns; a person decides."

---

## 11. Quick questions and answers

| Question | Answer |
|---|---|
| Which algorithm? | Isolation Forest, from Scikit-learn. |
| Supervised or unsupervised? | Unsupervised: it learns without labels. |
| How many trees? | 200 in each model. |
| Why this algorithm? | We do not have real labelled cheating data, and it works without labels. |
| Does it use ChatGPT or an LLM? | No. It is classical machine learning. |
| Does it block or change records? | No. It only raises alerts. |
| Does it need internet? | No. It runs on this PC. Only some charts load from the web. |
| Who writes the reason? | Simple rules in the code, after the AI flags the record. |
| How were 0.54 and 0.70 chosen? | By testing on separately generated sample data, not on this dataset. |
| Can it work without the hash chain? | Yes, but they find different problems, so we use both. |
