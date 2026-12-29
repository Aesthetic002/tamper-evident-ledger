# Results: Hash Only vs Hash + AI

**In one line:** the hash finds records that were **changed after issue**. The AI finds **suspicious activity through a valid login**, which the hash accepts as correct.

## 1. Main comparison

| Test | Total | Hash only | Hash + AI |
|---|---|---|---|
| Marks changed directly in the database | 100 | **100** | **100** |
| Suspicious events through a valid login | 192 | **0** | **184 (95.8%)** |
| Normal events flagged by mistake | 4,480 | 0 | 35 (0.8%) |

- The hash finds 0 of the 192 because those records were issued properly, so their hashes are correct. It is not a fault in the hash.
- The cost of adding AI is 35 false alarms, so a person must review each alert.

## 2. Results by type of suspicious event

| Suspicious event | Planted | Hash only | Hash + AI |
|---|---|---|---|
| Records entered at odd hours | 20 | 0 | 20 |
| Sudden jump in marks | 20 | 0 | 20 |
| Large correction | 10 | 0 | 10 |
| Too many corrections in one day | 12 | 0 | 12 |
| Many records in a short time | 30 | 0 | 22 |
| Many failed certificate lookups | 100 | 0 | 100 |
| **Total** | **192** | **0** | **184** |

## 3. AI scores

| Measure | Meaning | Result |
|---|---|---|
| Recall | Suspicious events that were caught | 184 of 192 = 95.8% |
| Precision | Alerts that were right | 184 of 219 = 84.0% |
| F1 | Both combined | 89.5% |

## 4. Example: 46 becomes 93

| How it was done | Hash | AI |
|---|---|---|
| Changed directly in the database | **FAILS at that record** | Not flagged (score 0.537, just under 0.54) |
| Entered as a **correction** through a login | Valid | **Flagged, HIGH** (score 0.71) |
| Entered as a **new semester mark** for a student who usually gets about 47 | Valid | **Flagged, MEDIUM** (score 0.59) |

This is why both are needed: each catches a case that the other misses.

### Which fields caused the flag

To measure this, each field was changed to a normal value, one at a time, to see how far the score fell. A bigger fall means the field mattered more.

**As a correction (46 to 93)**

| Field | Value | Normal value | Fall in score |
|---|---|---|---|
| correction_delta (size of the change) | 47 | 0 | **0.079** |
| is_correction | 1 | 0 | 0.047 |
| marks_delta (difference from usual mark) | +40 | 0 | 0.026 |
| faculty_corrections_same_day | 1 | 0 | 0.024 |
| marks_vs_record_type_average | +22 | 0 | 0.011 |

**As a new semester mark (93)**

| Field | Value | Normal value | Fall in score |
|---|---|---|---|
| marks_delta (difference from usual mark) | +46 | 0 | **0.059** |
| student_previous_median (usual mark) | 47 | 70 | 0.051 |
| marks_vs_record_type_average | +22 | 0 | 0.043 |
| marks | 93 | 70 | 0.028 |
| semester | 6 | 3 | 0.021 |

The entry was at 11 AM on a weekday, so the time fields added almost nothing. At 2 AM they would also count.

## 5. AI compared with fixed rules

| Method | Caught | False alarms |
|---|---|---|
| Fixed rules only | 189 of 192 | 0 |
| AI only | 184 of 192 | 35 |
| Rules + AI | **192 of 192** | 35 |

The AI caught 3 sudden mark jumps that the rules missed. The rules score very well because the sample data was made using similar patterns, so the AI is an **addition** to the rules, not better than them overall.

## 6. Limits

- **Every correction gets flagged**, even a change of 1 mark, because corrections are rare. Small ones are usually MEDIUM; changes of 30 or more are usually HIGH. This causes 20 of the 35 false alarms.
- **A believable wrong mark is missed.** For students who usually get about 50, a new mark of 80 was not flagged, but 93 was.
- The AI cannot tell who is using an account. It only sees that the activity is unusual.
- The model was tested on the same **synthetic data** it learned from, so these are not real-world results.

## 7. How this was measured

- Data: the original sample dataset (2,072 records and 2,600 lookups), using the project's trained models.
- The tests ran on a copy, so the real database was not changed.
- Direct changes: 100 randomly chosen records, each changed by 40 marks, one at a time. The hash named the correct record every time.
- The AI results page may show slightly different numbers, because it also counts records and lookups added later and changes after retraining.
