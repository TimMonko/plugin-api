import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
bigquery = pytest.importorskip("bigquery", reason="needs google-cloud-bigquery")

NOW = datetime(2026, 12, 22, 6, tzinfo=UTC)


def state(full, queried, packages=None):
    return {
        "queried": queried.isoformat(),
        "full": full.isoformat(),
        "packages": packages or {"napari-foo": ["0.2", "0.1"]},
    }


def test_first_run_is_a_full_query():
    assert bigquery._plan(None, NOW) is None


def test_a_full_query_runs_once_a_week_or_when_asked():
    week_old = state(NOW - timedelta(days=7), NOW - timedelta(days=1))
    assert bigquery._plan(week_old, NOW) is None
    fresh = state(NOW - timedelta(days=1), NOW - timedelta(days=1))
    assert bigquery._plan(fresh, NOW, force_full=True) is None


def test_otherwise_it_asks_from_the_last_query_with_overlap():
    last = NOW - timedelta(days=1)
    since = bigquery._plan(state(NOW - timedelta(days=3), last), NOW)
    assert since == last - bigquery.OVERLAP


def test_an_incremental_query_adds_to_what_was_found():
    old = state(NOW - timedelta(days=3), NOW - timedelta(days=1))
    found = {"napari-foo": {"0.3"}, "napari-new": {"1.0", None}}
    new = bigquery._merge(old, found, NOW - timedelta(days=3), NOW)
    assert new["packages"] == {
        "napari-foo": ["0.3", "0.2", "0.1"],
        "napari-new": ["1.0"],
    }
    assert new["full"] == old["full"]
    assert new["queried"] == NOW.isoformat()


def test_a_full_query_replaces_what_was_found():
    old = state(NOW - timedelta(days=8), NOW - timedelta(days=1))
    new = bigquery._merge(old, {"napari-bar": {"1.0"}}, None, NOW)
    assert new["packages"] == {"napari-bar": ["1.0"]}
    assert new["full"] == NOW.isoformat()


def test_denied_users_match_any_owner_case_blind():
    info = {
        "ownership": {
            "roles": [{"role": "Owner", "user": "Someone"}, {"user": "HANS474"}]
        }
    }
    assert bigquery._is_denied(info, {"hans474"})
    assert not bigquery._is_denied({"ownership": {}}, {"hans474"})
