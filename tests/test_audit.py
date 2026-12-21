import csv
from datetime import datetime, timedelta, timezone
import subprocess
import sys
import xml.etree.ElementTree as ET

import duckdb
import pytest

from reproduce import COLUMNS, ROOT, SAMPLE, load_clicks, run_audit

DAYS = (1, 7, 14, 30)
START = "2026-01-01 00:00:00"
END = "2026-01-31 00:00:00"


def cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "reproduce.py"), *args],
        capture_output=True, text=True, cwd=ROOT.parent,
    )


@pytest.fixture
def db():
    with duckdb.connect(":memory:") as connection:
        yield connection


def raw_table(db, rows):
    # Exercise audit.sql directly without Python CSV validation or primary keys.
    db.execute("""
        CREATE TABLE clicks (click_id VARCHAR, clicked_at VARCHAR,
                             label_received_at VARCHAR, observed_through VARCHAR)
    """)
    db.executemany("INSERT INTO clicks VALUES (?, ?, ?, ?)", rows)


def test_sample_ids_cells_and_figure(db):
    load_clicks(db, SAMPLE)
    assert db.execute("SELECT click_id FROM clicks ORDER BY 1").fetchall() == [
        (f"c{i:02}",) for i in range(1, 13)
    ]
    run_audit(db)
    actual = db.execute("""
        SELECT window_days, click_id, labeled FROM click_windows ORDER BY 1, 2
    """).fetchall()
    # First qualifying deadline for c01 through c11. c12 never enters.
    first = (1, 1, 7, 7, 14, 14, 30, 30, None, None, None)
    expected = [
        (day, f"c{i:02}", threshold is not None and day >= threshold)
        for day in DAYS for i, threshold in enumerate(first, 1)
    ]
    assert actual == expected
    chart = ET.parse(ROOT / "windows.svg")
    markers = chart.findall(".//{*}g[@transform]/{*}use")
    assert [m.get("{http://www.w3.org/1999/xlink}href") for m in markers] == [
        "#yes" if labeled else "#no" for _, _, labeled in expected
    ]


def test_sample_csv_and_demo():
    original = SAMPLE.read_bytes()
    result = cli()
    assert result.returncode == 0 and not result.stderr
    assert result.stdout == (ROOT / "expected.csv").read_text(encoding="utf-8")
    demo = cli("--demo-swap")
    assert demo.returncode == 0 and not demo.stderr
    assert demo.stdout.splitlines() == [
        "All four summaries match. Two click labels changed:",
        "  day 7  c04  True -> False",
        "  day 7  c05  False -> True",
    ]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert result.stdout in readme and demo.stdout in readme
    assert SAMPLE.read_bytes() == original


def test_elapsed_time_against_python_reference(db):
    # Generate cases independently at each deadline in several local offsets.
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows, expected = [], []
    for day in (0, *DAYS):
        for us in (-1, 0, 1):
            delta = timedelta(days=day, microseconds=us)
            key = f"{day}/{us}"
            receipt = (start + delta).astimezone(timezone(timedelta(hours=-5)))
            rows.append((key, "2026-01-01T05:30:00+05:30", receipt.isoformat(),
                         "2026-01-30T20:00:00-04:00"))
            expected.extend((key, d, timedelta(0) <= delta <= timedelta(days=d)) for d in DAYS)
    raw_table(db, rows)
    db.execute("SET TimeZone='America/Los_Angeles'")
    run_audit(db)
    assert sorted(db.execute("FROM click_windows").fetchall()) == sorted(expected)


def test_duplicate_receipts_in_sql(db):
    events = ["2026-01-08 00:00:00", None, "N/A", "2025-12-31 23:59:59",
              "2026-01-02 07:00:00+08:00", "2026-01-02 07:00:00+08:00"]
    raw_table(db, [("x", START, event, END) for event in events] + [
        ("x", "2026-01-01T08:00:00+08:00", "2026-02-03 00:00:00", END),
        ("y", START, None, END), ("y", START, "N/A", END),
    ])
    assert run_audit(db) == [(d, 2, 1) for d in DAYS]
    assert db.execute("SELECT first_received_at FROM audit_clicks WHERE click_id='x'").fetchone() == (
        datetime(2026, 1, 1, 23),
    )
    db.execute("INSERT INTO clicks SELECT * FROM clicks")
    assert run_audit(db) == [(d, 2, 1) for d in DAYS]


@pytest.mark.parametrize(("row", "reason"), [
    ((" ", START, None, END), "Missing click_id"),
    (("x", "2026-02-30 00:00:00", None, END), "Invalid clicked_at"),
    (("x", START, None, "N/A"), "Invalid observed_through"),
    (("x", END, None, START), "Cutoff before click"),
    (("x", "2026-01-01 00:00:01", None, END), "Conflicting"),
    (("x", START, None, "2026-02-01 00:00:00"), "Conflicting"),
])
def test_invalid_metadata(db, row, reason):
    raw_table(db, [("x", START, None, END), row])
    with pytest.raises(duckdb.Error, match=reason):
        run_audit(db)


@pytest.mark.parametrize("flag", [[], ["--input"]])
def test_custom_csv(tmp_path, flag):
    path = tmp_path / "other data.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["extra", "clicked_at", "click_id", "observed_through", "label_received_at"])
        for key, value in [("001", "2026-01-02 07:00:00+08:00"), ("1", "N/A"),
                           ("a,b", ""), ("001", "2026-01-04T00:00:00Z")]:
            writer.writerow(["ignored", START, key, END, value])
    r = cli(*flag, path)
    assert r.returncode == 0 and "ignored 1 malformed" in r.stderr
    assert r.stdout.splitlines()[1:] == [f"{day},3,1" for day in DAYS]


def test_empty_or_short_follow_up(tmp_path):
    path = tmp_path / "tiny.csv"
    for row in ("", f"x,2026-01-01 00:00:01,2026-01-01 00:00:01,{END}"):
        path.write_text(",".join(COLUMNS) + "\n" + row, encoding="utf-8")
        r = cli(path)
        assert r.returncode == 0
        assert r.stdout.splitlines()[1:] == [f"{day},0,0" for day in DAYS]


@pytest.mark.parametrize("content", [
    "click_id,clicked_at\n",
    ",".join(COLUMNS) + ",click_id\n",
    ",".join(COLUMNS) + "\nprivate-value,missing,fields\n",
    ",".join(COLUMNS) + f"\nprivate-value,N/A,,{END}\n",
])
def test_bad_input_fails_without_data_or_summary(tmp_path, content):
    path = tmp_path / "bad.csv"
    path.write_text(content, encoding="utf-8")
    r = cli(path)
    assert r.returncode != 0 and not r.stdout and "error:" in r.stderr
    assert "private-value" not in r.stderr


def test_readme_custom_input(tmp_path):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    example = readme.split("```csv\n")[2].split("```")[0]
    path = tmp_path / "events.csv"
    path.write_text(example, encoding="utf-8")
    r = cli(path)
    assert r.returncode == 0 and "ignored 1 malformed" in r.stderr
    assert r.stdout.splitlines()[1:] == [f"{day},2,1" for day in DAYS]
