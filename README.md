# Conversion delay audit

How many positive conversion labels are available 1, 7, 14 and 30 days
after a click? This small DuckDB experiment follows the **same 11 eligible
clicks** at every horizon. Twelve synthetic records exercise time boundaries,
missing data and incomplete follow-up.

## Reproduce the result

Use Python 3.12 and DuckDB 1.4.4. From the directory containing this README,
run the commands for your platform. Only the package installation needs a
network connection. The audit uses an in-memory database.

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

Success prints the following CSV and exits with status 0. A failed check
exits with a nonzero status before printing the result.

```csv
window_days,eligible_clicks,labeled_clicks
1,11,2
7,11,4
14,11,6
30,11,8
```

## What is counted?

[clicks.csv](clicks.csv) has one row per synthetic click. All timestamps
represent UTC at one-second resolution. A day is 24 elapsed hours.

| Field | Meaning |
| --- | --- |
| `click_id` | Unique synthetic identifier |
| `clicked_at` | Start of the observation window |
| `label_received_at` | Time a positive label first became available, blank if missing |
| `observed_through` | Inclusive end of available follow-up |

[audit.sql](audit.sql) first requires `clicked_at + INTERVAL '30 days' <= observed_through`.
Using this rule once keeps short follow-up from changing the denominator
between windows. Without it, a click with just one day of observation could
be misclassified as having no label by day 30.

For each eligible click and window, the receipt time must fall **between
the click and the end of the window, inclusive**. The counts are cumulative.
The relative share at day 7 is 4/8 = 50% of the labels available by day 30.
The fraction of eligible clicks labeled by day 7 is 4/11 = 36.36%.
These fractions answer different questions.

## Inspect the boundary cases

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

Clicks c09 through c11 stay in the denominator. Even though c12 has a
label, its follow-up is too short to enter **any** of the four windows.

## Check the checks

[reproduce.py](reproduce.py) verifies the input IDs and compares all 44
click-window classifications with hand-written sets of expected IDs.
It then compares the ordered aggregate output with [expected.csv](expected.csv).
This catches swaps that leave the aggregate counts unchanged.

Try changing the 30-day eligibility requirement to 1 day in a **copy** of
`audit.sql` alongside the other four files. Run the copy of `reproduce.py`.
The classification check should fail because c12 entered the cohort.
Restore the original condition and rerun to recover the expected CSV.

## Limitations and provenance

The inputs were constructed to test specific cases. They cannot estimate
real conversion rates, delay distributions or causal advertising lift.
Receipt time combines time to the action with reporting delay. These data
cannot separate them. Day 30 is a reference horizon, and labels can still
arrive later. Restricting the cohort to older clicks may limit how well
it represents recent traffic.

This implementation was reconstructed with AI assistance from a written
experiment specification and expected counts. The identifiers and timestamps
are synthetic. No production data, external services or credentials are used.
