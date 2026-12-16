"""Run the synthetic DuckDB audit and print CSV only after both checks pass."""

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


def main() -> None:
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

        result = db.execute((ROOT / "audit.sql").read_text(encoding="utf-8"))
        header = tuple(column[0] for column in result.description)
        summary = result.fetchall()
        classifications = db.execute(
            "SELECT click_id, window_days, labeled FROM click_windows "
            "ORDER BY click_id, window_days"
        ).fetchall()

    expected = [
        (click_id, days, click_id in positives)
        for (click_id,) in ids
        if click_id != "c12"
        for days, positives in POSITIVE_IDS.items()
    ]
    if classifications != expected:
        raise SystemExit("Click-window classification differs from the fixture expectations.")

    with (ROOT / "expected.csv").open(encoding="utf-8", newline="") as source:
        rows = csv.reader(source)
        if header != HEADER or tuple(next(rows, ())) != HEADER:
            raise SystemExit("Unexpected summary columns.")
        if summary != [tuple(map(int, row)) for row in rows]:
            raise SystemExit("Summary differs from expected.csv.")

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(summary)


if __name__ == "__main__":
    main()
