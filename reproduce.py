"""Verify a fixed synthetic cohort or demonstrate a count-preserving error."""

import argparse
import csv
from pathlib import Path
import sys

import duckdb

ROOT = Path(__file__).resolve().parent
HEADER = ("window_days", "eligible_clicks", "labeled_clicks")

# Hand-classified independently of the SQL. c12 is ineligible at all windows.
POSITIVE_IDS = {
    1: {"c01", "c02"},
    7: {"c01", "c02", "c03", "c04"},
    14: {"c01", "c02", "c03", "c04", "c05", "c06"},
    30: {"c01", "c02", "c03", "c04", "c05", "c06", "c07", "c08"},
}


def run_audit(swap=False):
    with (ROOT / "clicks.csv").open(encoding="utf-8", newline="") as source:
        if next(csv.reader(source), []) != [
            "click_id", "clicked_at", "label_received_at", "observed_through"
        ]:
            raise SystemExit("Unexpected input columns.")

    with duckdb.connect(":memory:") as db:
        db.execute(
            """
            CREATE TABLE clicks (
                click_id VARCHAR PRIMARY KEY,
                clicked_at TIMESTAMP NOT NULL,
                label_received_at TIMESTAMP,
                observed_through TIMESTAMP NOT NULL
            );
            """
        )
        db.execute(
            "INSERT INTO clicks SELECT * FROM read_csv(?, header=true, all_varchar=true)",
            [str(ROOT / "clicks.csv")],
        )
        ids = db.execute("SELECT click_id FROM clicks ORDER BY click_id").fetchall()
        if ids != [(f"c{i:02}",) for i in range(1, 13)]:
            raise SystemExit("Expected exactly one row for each click c01 through c12.")

        if swap:
            # Simulate two receipts assigned to the wrong clicks, in memory only.
            db.execute("""
                UPDATE clicks AS target
                SET label_received_at = source.label_received_at
                FROM clicks AS source
                WHERE (target.click_id = 'c04' AND source.click_id = 'c05')
                   OR (target.click_id = 'c05' AND source.click_id = 'c04')
            """)

        result = db.execute((ROOT / "audit.sql").read_text(encoding="utf-8"))
        header = tuple(column[0] for column in result.description)
        summary = result.fetchall()
        rows = db.execute(
            "SELECT click_id, window_days, labeled FROM click_windows "
            "ORDER BY click_id, window_days"
        ).fetchall()

    expected_keys = [
        (click_id, days)
        for (click_id,) in ids if click_id != "c12"
        for days in POSITIVE_IDS
    ]
    if [(key, days) for key, days, _ in rows] != expected_keys:
        raise SystemExit("Expected c01 through c11 exactly once per window. Check follow-up.")

    differences = []
    for key, days, observed in rows:
        expected = key in POSITIVE_IDS[days]
        if observed != expected:
            differences.append((key, days, expected, observed))

    if header != HEADER:
        raise SystemExit("Unexpected summary columns.")
    return summary, differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-swap", action="store_true",
                        help="Run the verified baseline, then swap c04 and c05 receipt times.")
    args = parser.parse_args()
    summary, differences = run_audit()
    if differences:
        raise SystemExit(f"Mismatch (click, day, expected, observed): {differences}")

    with (ROOT / "expected.csv").open(encoding="utf-8", newline="") as source:
        rows = csv.reader(source)
        if tuple(next(rows, ())) != HEADER:
            raise SystemExit("Unexpected expected.csv columns.")
        if summary != [tuple(map(int, row)) for row in rows]:
            raise SystemExit("Summary differs from expected.csv.")

    if args.demo_swap:
        swapped, errors = run_audit(swap=True)
        if swapped != summary or errors != [
            ("c04", 7, True, False), ("c05", 7, False, True)
        ]:
            raise SystemExit("The swap did not produce the expected two errors and equal totals.")
        print("All four summaries match. Two click labels changed:")
        for key, days, expected, observed in errors:
            print(f"  day {days}  {key}  {expected} -> {observed}")
        return

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(summary)


if __name__ == "__main__":
    main()
