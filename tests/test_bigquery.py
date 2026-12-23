import sys
from http.client import IncompleteRead
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
bigquery = pytest.importorskip("bigquery", reason="needs google-cloud-bigquery")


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
