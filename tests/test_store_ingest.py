import json

from ingest import infer_runs, ingest_live, series_of
from record_live import write_manifest
from store import connect, notify


def market(ticker, bid="0.40", ask="0.45"):
    return {"ticker": ticker, "event_ticker": ticker.rsplit("-", 1)[0], "title": "t", "yes_sub_title": "Above 1",
            "strike_type": "greater", "floor_strike": 1, "close_time": "2027-01-13T13:25:00Z",
            "yes_bid_dollars": bid, "yes_ask_dollars": ask, "yes_bid_size_fp": "10", "yes_ask_size_fp": "20",
            "last_price_dollars": "0.42", "volume_fp": "100", "open_interest_fp": "50", "result": ""}


def write_run(day_dir, stamp, series_list, with_manifest=True):
    day_dir.mkdir(parents=True, exist_ok=True)
    at = f"2026-12-18T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}+00:00"
    for s in series_list:
        body = {"recorded_at": at, "series_ticker": s, "count": 1, "markets": [market(f"{s}-26DEC-T1.0")]}
        (day_dir / f"{s}_{stamp}.json").write_text(json.dumps(body))
    (day_dir / f"nowcast_{stamp}.json").write_text(json.dumps(
        {"recorded_at": at, "nowcasts": {"2026-12": {"cpi": 0.05, "core_cpi": 0.24, "cpi_label": "12/16"}}}))


def test_ingest_is_idempotent_and_reads_series_with_digits(tmp_path):
    con = connect(":memory:")
    write_run(tmp_path / "2026-12-18", "20261218T120000Z", ["KXCPI", "KXU3"])
    first = ingest_live(con, tmp_path)
    second = ingest_live(con, tmp_path)
    assert first["snapshots"] == 2  # KXU3 must be picked up (it has a digit in its name)
    assert second == {"snapshots": 0, "nowcasts": 0, "runs": 0, "files": 0}
    assert con.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0] == 2


def test_same_quote_loaded_from_two_copies_is_stored_once(tmp_path):
    con = connect(":memory:")
    write_run(tmp_path / "a" / "2026-12-18", "20261218T120000Z", ["KXCPI"])
    write_run(tmp_path / "b" / "2026-12-18", "20261218T120000Z", ["KXCPI"])  # e.g. laptop and cloud copies
    ingest_live(con, tmp_path / "a")
    ingest_live(con, tmp_path / "b")
    assert con.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0] == 1


def test_runs_without_manifest_are_inferred_as_partial_when_series_missing(tmp_path):
    con = connect(":memory:")
    day = tmp_path / "2026-12-18"
    write_run(day, "20261218T120000Z", ["KXCPI"])
    infer_runs(con, day)
    run = con.execute("SELECT status, errors FROM collection_runs").fetchone()
    assert run["status"] == "partial"
    assert "KXU3: no file saved" in json.loads(run["errors"])


def test_manifest_records_failures(tmp_path):
    from datetime import datetime, timezone
    con = connect(":memory:")
    day = tmp_path / "2026-12-18"
    day.mkdir(parents=True)
    write_manifest(day, "20261218T120000Z", datetime(2026, 12, 18, 12, tzinfo=timezone.utc), {}, ["KXCPI: timeout"])
    ingest_live(con, tmp_path)
    run = con.execute("SELECT status FROM collection_runs").fetchone()
    assert run["status"] == "failed"


def test_old_series_names_map_to_one_family():
    assert series_of("CPI-22AUG") == "KXCPI"
    assert series_of("PROLLS-23APR") == "KXPAYROLLS"
    assert series_of("KXU3-26DEC") == "KXU3"


def test_notifications_dedupe():
    con = connect(":memory:")
    assert notify(con, "t", "error", "collection", "missed", "missed:2026-12-18")
    assert not notify(con, "t", "error", "collection", "missed", "missed:2026-12-18")
