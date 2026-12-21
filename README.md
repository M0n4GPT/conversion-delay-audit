# Conversion delay audit

Use DuckDB to count clicks that have received a positive label by days 1, 7, 14 and 30.
Run the included example or [audit your own CSV](#audit-your-own-csv).
Every window uses the same set of clicks, even when multiple receipts refer to one click.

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

## Run the example

From the repository root, run this command in a Python 3.12 virtual environment.

```sh
python3 -m pip install -r requirements.txt && python3 reproduce.py
```

<details>
<summary>Set up a fresh environment on macOS, Linux or Windows</summary>

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python reproduce.py
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe reproduce.py
```

Use the same Python executable to run the optional demo below.

</details>

The CLI runs locally after installation and writes only the summary to standard output.
With no arguments it reads [clicks.csv](clicks.csv). The expected result is in
[expected.csv](expected.csv). Run [the tests](#verify-the-results) to compare them.

```csv
window_days,eligible_clicks,labeled_clicks
1,11,2
7,11,4
14,11,6
30,11,8
```

## Audit your own CSV

Run `python3 reproduce.py --input path/to/events.csv` or pass the path directly.
Use one local UTF-8 comma-separated file with a header. Column order can vary.
Extra columns are ignored. Column names must be unique. Avoid wildcard characters
in file paths. Keep private input files outside the repository.

```csv
click_id,clicked_at,label_received_at,observed_through
A,2026-01-01 00:00:00,2026-01-06 00:00:00,2026-02-01 00:00:00
A,2026-01-01 00:00:00,2026-01-02 07:00:00+08:00,2026-02-01 00:00:00
B,2026-01-01 00:00:00,N/A,2026-02-01 00:00:00
```

Save this as `events.csv` and run `python3 reproduce.py events.csv`. The second
receipt for A is **23 hours** after the click in UTC. It qualifies by day 1,
even though the later receipt appears first in the file. B has no usable
receipt and stays in the denominator. Each window reports **1 of 2** clicks
labeled. The CLI warns about one malformed receipt on standard error.

### Input rules

| Field | Meaning and validation |
| --- | --- |
| `click_id` | Nonempty text after trimming outer spaces. Case and leading zeros matter. |
| `clicked_at` | Required start of follow-up for the click. |
| `label_received_at` | Time a positive label became available. Use a blank for no receipt. |
| `observed_through` | Required inclusive cutoff for this click, at or after the click time. |

**Times.** Supply `YYYY-MM-DD HH:MM:SS` or use `T` between date and time.
Fractional seconds may have up to six digits. Use `Z`, a numeric offset
such as `+08:00`, or no suffix for UTC. Convert local wall times to an explicit
offset before exporting. Each day is 24 elapsed hours.

**Repeated IDs.** Supply one row per receipt, in any order. For a click with no
receipts, include one row with a blank receipt time. Rows for an ID must agree
on both the click time and cutoff after UTC conversion. The audit fails on
conflicts, missing IDs, malformed required times or a cutoff before the click.
An error exits nonzero without a summary.

**Receipts.** Take the earliest valid receipt between the click and cutoff,
inclusive. Blank, malformed, pre-click and post-cutoff receipts cannot qualify.
The CLI reports the number of malformed nonblank receipts before deduplication.
An invalid receipt does not remove the click or override a later valid receipt.

**Denominator.** Keep a click only when its 30-day deadline is at or before
its cutoff. Count it at most once in each window whose inclusive deadline
covers its first valid receipt. Even a click with an immediate receipt needs
30 days of follow-up. If no click qualifies, all four rows show zero counts.

<details>
<summary>Run the SQL directly in the DuckDB CLI</summary>

Start a fresh DuckDB session in the repository root. Preserve the raw timestamps
and ID strings when reading the CSV. A cast to plain `TIMESTAMP` before the audit
can irreversibly discard offsets.

```sql
.bail on
CREATE TABLE clicks AS
SELECT * FROM read_csv('clicks.csv', header = true, all_varchar = true);
.read audit.sql
```

[The SQL](audit.sql) sets the session time zone to UTC and creates temporary
tables. Inspect `audit_clicks` for first receipts and `click_windows` for
individual classifications. The final query returns the four summary rows.

</details>

## Can the totals pass with two wrong labels?

Click `c04` received its label exactly 7 days after the click. Click `c05`
received its label one second later. Imagine a join assigned each receipt
to the other click. Which check would catch it?

```sh
python3 reproduce.py --demo-swap
```

The demo saves the baseline in memory, swaps these receipt times and reruns
the same SQL. No file changes. In the bundled example all four totals stay
identical and exactly two classifications change.

```text
All four summaries match. Two click labels changed:
  day 7  c04  True -> False
  day 7  c05  False -> True
```

At day 1 neither label qualifies. At days 14 and 30 both qualify.
Only the day-7 deadline separates them, and the two errors cancel out.

**A check you can reuse** is to keep a small set of known IDs on both
sides of each deadline. Compare the actual IDs with those expectations
even when every aggregate matches.

## Verify the results

```sh
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -q
```

[The tests](tests/test_audit.py) compare all 44 sample classifications with
explicit expected deadlines, check the chart and CSV, and verify the swap.
A separate Python `datetime` calculation checks microsecond boundaries across
different UTC offsets. Tests also exercise duplicate rows, invalid times,
conflicting metadata, empty cohorts and external CSVs. The CLI never compares
your data with the sample IDs or expected counts.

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

The bundled identifiers and timestamps are synthetic. The audit needs no
production data, external services or credentials.

### AI use

AI tools assisted with code, tests and documentation. The sample expectations
are explicit in the test suite. The boundary tests use Python time arithmetic
to check the DuckDB results independently.

## License

[MIT](LICENSE) © 2026 Yanwen Mei.
