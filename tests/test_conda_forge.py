import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
conda_forge = pytest.importorskip("conda_forge", reason="needs msgpack, zstandard")

ANACONDA = {
    "full_name": "conda-forge/napari-foo",
    "versions": ["0.1"],
    "builds": ["b", "a"],
    "conda_platforms": ["noarch"],
    "files": [
        {
            "basename": "noarch/napari-foo-0.1-pyh_0.conda",
            "version": "0.1",
            "ndownloads": 5,
            "dependencies": {"depends": []},
            "attrs": {"depends": ["python"], "constrains": []},
        }
    ],
}
SHARD = {"noarch/napari-foo-0.1-pyh_0.conda": {"depends": ["python >=3.10", "napari"]}}


@pytest.fixture
def remote(monkeypatch):
    """conda-forge with one package, napari-foo, and the calls made to it."""
    calls = []
    state = {"hash": "aa"}

    def shard_indexes():
        return {"noarch": {"napari-foo": state["hash"], "numpy": "bb"}, "linux-64": {}}

    def anaconda_org_get(url):
        calls.append(url)
        return json.dumps(ANACONDA).encode()

    monkeypatch.setattr(conda_forge, "shard_indexes", shard_indexes)
    monkeypatch.setattr(conda_forge, "get", anaconda_org_get)
    monkeypatch.setattr(conda_forge, "shard_records", lambda subdir, sha: SHARD)
    return calls, state


def test_names_are_looked_up_as_before():
    on = {"napari-foo", "napari_bar"}
    assert conda_forge.conda_name("Napari.Foo", on) == "napari-foo"
    assert conda_forge.conda_name("napari-bar", on) == "napari_bar"
    assert conda_forge.conda_name("napari-baz", on) is None


def test_files_get_patched_depends_and_lose_noise(remote, tmp_path):
    (tmp_path / "conda").mkdir()
    data = conda_forge.fetch(["napari-foo", "napari-baz"], tmp_path)
    assert data["napari-baz"] == {}
    file = data["napari-foo"]["files"][0]
    assert file["attrs"]["depends"] == ["python >=3.10", "napari"]
    assert file["attrs"]["constrains"] == []
    assert "ndownloads" not in file and "dependencies" not in file
    assert data["napari-foo"]["builds"] == ["a", "b"]


def test_only_changed_packages_are_fetched_again(remote, tmp_path):
    calls, state = remote
    (tmp_path / "conda").mkdir()
    data = conda_forge.fetch(["napari-foo"], tmp_path)
    (tmp_path / "conda" / "napari-foo.json").write_text(json.dumps(data["napari-foo"]))
    assert len(calls) == 1
    conda_forge.fetch(["napari-foo"], tmp_path)
    assert len(calls) == 1  # unchanged: the saved copy
    state["hash"] = "cc"
    conda_forge.fetch(["napari-foo"], tmp_path)
    assert len(calls) == 2


def test_an_answer_that_is_not_json_keeps_the_old_copy(remote, tmp_path, monkeypatch):
    (tmp_path / "conda").mkdir()
    saved = tmp_path / "conda" / "napari-foo.json"
    saved.write_text(json.dumps(ANACONDA))
    monkeypatch.setattr(conda_forge, "get", lambda url: b"<html>Bad gateway</html>")
    data = conda_forge.fetch(["napari-foo"], tmp_path)
    assert data["napari-foo"] == ANACONDA


def test_a_failed_fetch_keeps_the_old_copy_and_tries_again(
    remote, tmp_path, monkeypatch
):
    calls, state = remote
    (tmp_path / "conda").mkdir()
    saved = conda_forge.fetch(["napari-foo"], tmp_path)["napari-foo"]
    (tmp_path / "conda" / "napari-foo.json").write_text(json.dumps(saved))
    state["hash"] = "cc"

    def down(url):
        raise conda_forge.FetchError("HTTP 503")

    monkeypatch.setattr(conda_forge, "get", down)
    assert conda_forge.fetch(["napari-foo"], tmp_path)["napari-foo"] == saved
    hashes = json.loads((tmp_path / "conda-shards.json").read_text())["packages"]
    assert hashes["napari-foo"] == {"noarch": "aa"}  # so the next run asks again


def test_every_package_is_fetched_again_once_a_week(remote, tmp_path):
    calls, state = remote
    (tmp_path / "conda").mkdir()
    data = conda_forge.fetch(["napari-foo"], tmp_path)
    (tmp_path / "conda" / "napari-foo.json").write_text(json.dumps(data["napari-foo"]))
    state_file = tmp_path / "conda-shards.json"
    saved = json.loads(state_file.read_text())
    week_ago = datetime.now(UTC) - timedelta(days=7)
    state_file.write_text(json.dumps({**saved, "refreshed": week_ago.isoformat()}))
    conda_forge.fetch(["napari-foo"], tmp_path)
    assert len(calls) == 2


def test_versions_that_are_all_broken_or_unlisted_cannot_be_installed():
    info = {
        "versions": ["0.1", "0.2", "0.3"],
        "files": [
            {"version": "0.1", "labels": ["main"]},
            {"version": "0.2", "labels": ["main", "broken"]},
            {"version": "0.3", "labels": ["broken"]},
            {"version": "0.3", "labels": ["main"]},
            {"version": "0.4", "labels": ["main"]},
        ],
    }
    assert conda_forge.installable_versions(info) == {"0.1", "0.3"}
    assert conda_forge.installable_versions({}) == set()
