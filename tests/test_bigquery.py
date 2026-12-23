import sys
from datetime import UTC, datetime, timedelta
from http.client import IncompleteRead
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


def test_a_run_that_finds_nothing_new_is_saved_once_a_day():
    old = state(NOW - timedelta(days=3), NOW - timedelta(hours=2))
    same = bigquery._merge(old, {}, NOW - timedelta(days=2), NOW)
    assert not bigquery._worth_saving(old, same)
    later = bigquery._merge(old, {}, NOW, NOW + timedelta(hours=22))
    assert bigquery._worth_saving(old, later)
    found = bigquery._merge(old, {"napari-new": {"1.0"}}, NOW, NOW)
    assert bigquery._worth_saving(old, found)
    full = bigquery._merge(old, {"napari-foo": {"0.2", "0.1"}}, None, NOW)
    assert bigquery._worth_saving(old, full)
    assert bigquery._worth_saving(None, full)


def test_denied_users_match_any_owner_case_blind():
    info = {
        "ownership": {
            "roles": [{"role": "Owner", "user": "Someone"}, {"user": "HANS474"}]
        }
    }
    assert bigquery._is_denied(info, {"hans474"})
    assert not bigquery._is_denied({"ownership": {}}, {"hans474"})


class FakeResponse:
    def __init__(self, body, etag):
        self.body, self.headers = body, {"ETag": etag}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self.body


def test_an_unchanged_package_costs_a_304(tmp_path, monkeypatch):
    import json
    from urllib.error import HTTPError

    monkeypatch.setattr(bigquery, "PYPI_DIR", tmp_path)
    sent = []

    def first(request, timeout):
        sent.append(request.get_header("If-none-match"))
        return FakeResponse(
            b'{"info": {"name": "napari-foo"}, "releases": {}}', '"abc"'
        )

    monkeypatch.setattr(bigquery, "urlopen", first)
    etags = {}
    name, info, fresh = bigquery._fetch_package_info("napari-foo", etags)
    assert (info["info"]["name"], fresh, etags) == (
        "napari-foo",
        True,
        {"napari-foo": '"abc"'},
    )

    def second(request, timeout):
        sent.append(request.get_header("If-none-match"))
        raise HTTPError(request.full_url, 304, "Not Modified", {}, None)

    monkeypatch.setattr(bigquery, "urlopen", second)
    name, info, fresh = bigquery._fetch_package_info("napari-foo", etags)
    assert sent == [None, '"abc"']
    assert (info, fresh) == (
        json.loads((tmp_path / "napari-foo.json").read_text()),
        True,
    )


def test_a_package_pypi_cannot_serve_keeps_the_last_runs_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(bigquery, "PYPI_DIR", tmp_path)
    monkeypatch.setattr(bigquery.time, "sleep", lambda seconds: None)
    (tmp_path / "napari-foo.json").write_text('{"info": {"name": "napari-foo"}}')

    def unreachable(*args, **kwargs):
        raise OSError("connection reset")

    monkeypatch.setattr(bigquery, "urlopen", unreachable)
    name, info, fresh = bigquery._fetch_package_info("napari-foo", {})
    assert (info, fresh) == ({"info": {"name": "napari-foo"}}, False)
    assert bigquery._fetch_package_info("napari-new", {}) == ("napari-new", None, False)


def test_a_deleted_package_stays_deleted_when_pypi_cannot_be_reached(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(bigquery, "PUBLIC", tmp_path)
    monkeypatch.setattr(bigquery, "PYPI_DIR", tmp_path)
    monkeypatch.setattr(bigquery.time, "sleep", lambda seconds: None)
    (tmp_path / "napari-foo.json").write_text('{"info": {"name": "napari-foo"}}')
    (tmp_path / "classifiers.json").write_text('{"deleted": {"napari-foo": []}}')

    def cut_short(*args, **kwargs):
        raise IncompleteRead(b"")

    monkeypatch.setattr(bigquery, "urlopen", cut_short)
    assert bigquery._fetch_package_info("napari-foo", {}) == ("napari-foo", {}, False)


def test_versions_that_are_equal_keep_one_order():
    for versions in (["1", "1.0", "0.9"], ["1.0", "0.9", "1"]):
        assert bigquery._sorted_versions(versions) == ["1.0", "1", "0.9"]


def test_a_full_query_that_loses_packages_stops_the_run(monkeypatch):
    monkeypatch.delenv("ALLOW_FEWER_PLUGINS", raising=False)
    state = {"packages": {f"napari-{n}": ["1.0"] for n in range(100)}}
    found = {name: {"1.0"} for name in state["packages"]}
    for n in range(5):
        del found[f"napari-{n}"]
    bigquery._check_lost(state, found)  # 5% is allowed
    bigquery._check_lost(None, found)  # nothing to compare with
    del found["napari-5"]
    with pytest.raises(RuntimeError, match="6 of 100"):
        bigquery._check_lost(state, found)
    monkeypatch.setenv("ALLOW_FEWER_PLUGINS", "1")
    bigquery._check_lost(state, found)
