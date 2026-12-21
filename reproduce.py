"""Count delayed positive labels on a fixed 30-day click cohort."""

import argparse
import csv
from glob import has_magic
from pathlib import Path
import re
import sys

import duckdb

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "clicks.csv"
COLUMNS = ("click_id", "clicked_at", "label_received_at", "observed_through")
HEADER = ("window_days", "eligible_clicks", "labeled_clicks")


def load_clicks(db, path: Path) -> None:
    """Load one local file as text so the SQL can interpret every UTC offset."""
    path = path.resolve(strict=True)
    if not path.is_file() or has_magic(str(path)):
        raise ValueError("Expected one local CSV file without wildcard characters.")
    with path.open(encoding="utf-8-sig", newline="") as source:
        fields = next(csv.reader(source, strict=True), [])
    if not set(COLUMNS).issubset(fields):
        raise ValueError("Required CSV columns: " + ", ".join(COLUMNS))
    if not all(fields) or len({f.casefold() for f in fields}) != len(fields):
        raise ValueError("CSV column names must be nonempty and unique.")

    try:
        data = db.read_csv(
            str(path), header=True, auto_detect=False,
            columns={name: "VARCHAR" for name in fields},
            delimiter=",", quotechar='"', escapechar='"',
        )
        data.project(", ".join(COLUMNS)).create("clicks")
    except duckdb.Error as exc:
        # DuckDB CSV diagnostics can include the entire offending data row.
        match = re.search(r"Line: (\d+)", str(exc))
        where = f" at line {match[1]}" if match else ""
        raise ValueError(f"Cannot read CSV{where}. Check encoding, quoting and column count.") from None


def run_audit(db):
    """Run the SQL against an existing clicks table, retaining per-click results."""
    result = db.execute((ROOT / "audit.sql").read_text(encoding="utf-8"))
    return result.fetchall()


def demo_swap(db, baseline):
    """Swap the two sample receipts straddling day seven in memory."""
    db.execute("CREATE TEMP TABLE baseline AS FROM click_windows")
    db.execute("""
        UPDATE clicks AS target
        SET label_received_at = source.label_received_at
        FROM clicks AS source
        WHERE (target.click_id = 'c04' AND source.click_id = 'c05')
           OR (target.click_id = 'c05' AND source.click_id = 'c04')
    """)
    swapped = run_audit(db)
    changes = db.execute("""
        SELECT window_days, click_id, b.labeled, c.labeled
        FROM baseline AS b JOIN click_windows AS c USING (window_days, click_id)
        WHERE b.labeled <> c.labeled
        ORDER BY window_days, click_id
    """).fetchall()
    if swapped != baseline or len(changes) != 2:
        raise ValueError("The demo requires the original sample with its day-7 boundary pair.")
    print("All four summaries match. Two click labels changed:")
    for days, key, before, after in changes:
        print(f"  day {days}  {key}  {before} -> {after}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("csv_path", nargs="?", type=Path, help="Local CSV (default: bundled sample)")
    inputs.add_argument("--input", type=Path, metavar="CSV", help="Alternative to the positional path")
    inputs.add_argument("--demo-swap", action="store_true", help="Run the sample swap demonstration")
    args = parser.parse_args()
    path = args.csv_path or args.input or SAMPLE
    try:
        with duckdb.connect(":memory:") as db:
            load_clicks(db, path)
            summary = run_audit(db)
            malformed = db.execute("""
                SELECT count(*) FROM audit_rows
                WHERE receipt_supplied AND received_at IS NULL
            """).fetchone()[0]
            if malformed:
                print(f"Warning: ignored {malformed} malformed label_received_at value(s).",
                      file=sys.stderr)
            if args.demo_swap:
                demo_swap(db, summary)
                return
    except (OSError, csv.Error, ValueError, duckdb.Error) as exc:
        parser.error(str(exc))

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(summary)


if __name__ == "__main__":
    main()
