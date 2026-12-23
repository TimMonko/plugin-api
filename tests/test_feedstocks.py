import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
pytest.importorskip("msgpack", reason="needs msgpack, zstandard")
import feedstocks  # noqa: E402

INDEX = {"napari-foo": "conda-forge/napari-foo", "napari-bar": None}
OUTPUTS = {"napari-foo": ["foo-suite"], "napari-new": ["napari-new"]}
RECIPE = {"meta_yaml": {"extra": {"recipe-maintainers": ["jo", "org/team", "Ada"]}}}
FOO = {"name": "foo-suite", "maintainers": ["Ada", "jo"], "teams": ["org/team"]}


@pytest.fixture
def calls(monkeypatch):
    calls = []

    def get(url):
        calls.append(url)
        return json.dumps(OUTPUTS if url == feedstocks.OUTPUTS else RECIPE).encode()

    monkeypatch.setattr(feedstocks, "get", get)
    return calls


def _packages(public):
    return json.loads((public / "feedstocks.json").read_text())["packages"]


def test_only_plugins_on_conda_forge_have_a_feedstock(calls, tmp_path):
    feedstocks.update(INDEX, tmp_path)
    assert _packages(tmp_path) == {"napari-foo": FOO}


def test_only_new_plugins_are_fetched_within_a_day(calls, tmp_path):
    feedstocks.update(INDEX, tmp_path)
    assert len(calls) == 2
    before = (tmp_path / "feedstocks.json").read_bytes()
    feedstocks.update(INDEX, tmp_path)
    assert len(calls) == 2
    assert (tmp_path / "feedstocks.json").read_bytes() == before  # no commit
    feedstocks.update({**INDEX, "napari-new": "conda-forge/napari-new"}, tmp_path)
    assert len(calls) == 4
    assert set(_packages(tmp_path)) == {"napari-foo", "napari-new"}


@pytest.mark.parametrize("fails", ["outputs", "recipe"])
def test_a_failed_refresh_keeps_what_there_was(calls, tmp_path, monkeypatch, fails):
    old = {"refreshed": "2026-01-01T00:00:00+00:00", "packages": {"napari-foo": FOO}}
    (tmp_path / "feedstocks.json").write_text(json.dumps(old))

    def down(url):
        if fails == "recipe" and url == feedstocks.OUTPUTS:
            return json.dumps(OUTPUTS).encode()
        raise feedstocks.FetchError("HTTP 503")

    monkeypatch.setattr(feedstocks, "get", down)
    feedstocks.update(INDEX, tmp_path)
    assert _packages(tmp_path) == {"napari-foo": FOO}


def test_an_answer_that_is_not_json_does_not_stop_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(feedstocks, "get", lambda url: b"<html>Sorry</html>")
    feedstocks.update({"napari-foo": "conda-forge/napari-foo"}, tmp_path)
