# Conversion delay audit

**How many labels would we miss if we stopped at day 7?** In this synthetic
DuckDB experiment, we would see 4 of the 8 positive labels available by day 30.
One pair of clicks explains why even a correct total can hide a labeling error.

![Counted labels among 11 clicks at days 1, 7, 14 and 30: 2, 4, 6 and 8. At day 7, c04 counts and c05 misses by one second.](windows.svg)

## Read the results

Of 12 synthetic clicks, 11 have a full 30 days of follow-up. We use those
same 11 click IDs at every deadline. Each row below is cumulative.

| By day | Clicks with a qualifying label | Share of the 8 day-30 labels seen | Day-30 labels still missing |
| ---: | ---: | ---: | ---: |
| 1 | 2 / 11 (18.2%) | 2 / 8 (25%) | 6 |
| 7 | 4 / 11 (36.4%) | 4 / 8 (50%) | 4 |
| 14 | 6 / 11 (54.5%) | 6 / 8 (75%) | 2 |
| 30 | 8 / 11 (72.7%) | 8 / 8 (100%) | 0 |

**Why two percentages?** On day 7, 36.4% of eligible clicks had a positive
label. Those four labels represent 50% of the labels seen by day 30.
The first number describes the cohort. The second describes how much of
the day-30 result was already visible. Later labels are possible.

## Reproduce the audit

From the repository root, run this command in a Python 3.12 virtual environment.

```sh
python3 -m pip install duckdb==1.4.4 && python3 reproduce.py
```

<details>
<summary>Set up a fresh environment on macOS, Linux or Windows</summary>

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install duckdb==1.4.4
.venv/bin/python reproduce.py
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install duckdb==1.4.4
.\.venv\Scripts\python.exe reproduce.py
```

Use the same Python executable to run the optional demo below.

</details>

After installation the audit runs offline in memory. [The verifier](reproduce.py)
checks the input IDs, all 44 click-window classifications and the ordered
summary against [expected.csv](expected.csv). A failed check exits with a
nonzero status. A successful run prints this CSV.

```csv
window_days,eligible_clicks,labeled_clicks
1,11,2
7,11,4
14,11,6
30,11,8
```

## Try it: can the totals pass with two wrong labels?

Click `c04` received its label exactly 7 days after the click. Click `c05`
received its label one second later. Imagine a join assigned each receipt
to the other click. Which check would catch it?

```sh
python3 reproduce.py --demo-swap
```

The demo verifies the original data first, then swaps the two receipt times
in a separate in-memory database and reruns the same [SQL](audit.sql).
It leaves the files untouched. The demo succeeds only if all four summaries
stay identical and exactly these two classifications change.

```text
All four summaries match. Two click labels changed:
  day 7  c04  True -> False
  day 7  c05  False -> True
```

At day 1 neither label qualifies. At days 14 and 30 both qualify.
Only the day-7 deadline separates them, and the two errors cancel out.
**A check you can reuse:** keep a small set of hand-labeled IDs on both
sides of each deadline. Compare the actual IDs with those expectations
even when every aggregate matches.

## How a click qualifies

[The input](clicks.csv) has one row per synthetic `click_id`. All timestamps
are UTC, and a day is 24 elapsed hours.

1. **Select once.** Keep a click if `clicked_at + INTERVAL '30 days' <= observed_through`.
   Even an immediate label cannot make up for incomplete follow-up.
2. **Count once per window.** A positive label qualifies when its first
   receipt time (`label_received_at`) falls between the click and the
   deadline, including both endpoints. Missing or invalid receipts leave
   the eligible click in the denominator.

<details>
<summary>Trace all 12 records, including the excluded click</summary>

| Click | Receipt relative to click | First counted window |
| --- | --- | --- |
| c01 | Immediately | 1 day |
| c02 | 1 day | 1 day |
| c03 | 1 day + 1 second | 7 days |
| c04 | 7 days | 7 days |
| c05 | 7 days + 1 second | 14 days |
| c06 | 14 days | 14 days |
| c07 | 14 days + 1 second | 30 days |
| c08 | 30 days, exactly at the observation cutoff | 30 days |
| c09 | 30 days + 1 second | None |
| c10 | 1 second before click | None, invalid order |
| c11 | Missing | None |
| c12 | 1 second after click | Excluded, follow-up is 1 second short |

The first 11 clicks enter all four denominators. Click `c12` enters none.

</details>

## Scope and provenance

These hand-built examples test boundary behavior. The equal increases of
two labels per window reflect the sample design. They cannot estimate
real-world conversion rates, delay distributions or causal advertising lift.
Receipt time combines time to the action with reporting delay. The data
cannot separate them. Requiring 30 days of follow-up can also make the
cohort less representative of recent traffic.

This implementation was reconstructed with AI assistance from a written
experiment specification and expected counts. All identifiers and timestamps
are synthetic. The audit uses no production data, external services or credentials.
