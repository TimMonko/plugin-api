"""v0's shape is frozen: released napari and plugin-manager versions read
these files and will never be updated, so a change here breaks them.

Run on every fetch before the data is published (with test_output.py), and
on the latest snapshot in CI. A new fact belongs in the v1 record
(scripts/records.py), not here. If v0 truly must change, change this test in
the same pull request, so the break is visible in review.
"""

import json
import re
from pathlib import Path

import pytest

PUBLIC = Path(__file__).parent.parent / "public"

pytestmark = pytest.mark.skipif(
    not (PUBLIC / "index.json").exists(), reason="needs the data in public/"
)

# /api/extended_summary: keys and the types each may have.
SUMMARY_FIELDS = {
    "normalized_name": (str,),
    "name": (str,),
    "version": (str,),
    "display_name": (str,),
    "summary": (str, type(None)),
    "author": (str, type(None)),
    "license": (str, type(None)),
    "home_page": (str, type(None)),
    "project_url": (list, type(None)),
    "pypi_versions": (list,),
    "conda_versions": (list,),
}
NORMALIZED = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _load(name: str):
    return json.loads((PUBLIC / name).read_text(encoding="utf-8"))


def test_index_maps_normalized_names_to_versions():
    index = _load("index.json")
    assert isinstance(index, dict) and index
    for name, version in index.items():
        assert NORMALIZED.fullmatch(name), name
        assert isinstance(version, str), name


def test_extended_summary_keeps_its_fields():
    summary = _load("extended_summary.json")
    assert isinstance(summary, list) and summary
    for entry in summary:
        assert set(entry) == set(SUMMARY_FIELDS), (
            entry.get("name"),
            set(entry) ^ set(SUMMARY_FIELDS),
        )
        for key, types in SUMMARY_FIELDS.items():
            assert isinstance(entry[key], types), (entry["name"], key)
        for key in ("pypi_versions", "conda_versions"):
            assert all(isinstance(v, str) for v in entry[key]), (entry["name"], key)


def test_conda_map_names_a_conda_forge_package_or_nothing():
    for name, package in _load("conda.json").items():
        assert NORMALIZED.fullmatch(name), name
        assert package is None or package.startswith("conda-forge/"), name


def test_readers_map_patterns_to_plugins():
    for pattern, plugins in _load("readers.json").items():
        assert isinstance(pattern, str)
        assert all(isinstance(p, str) for p in plugins), pattern


def test_the_indexes_list_the_same_plugins():
    index = set(_load("index.json"))
    summary = {e["normalized_name"] for e in _load("extended_summary.json")}
    assert index == summary
    assert set(_load("conda.json")) == index


def test_per_plugin_files_keep_their_source_shape():
    for name in _load("index.json"):
        pypi = PUBLIC / "pypi" / f"{name}.json"
        if pypi.exists():
            assert {"info", "releases"} <= set(json.loads(pypi.read_text("utf-8")))
        conda = PUBLIC / "conda" / f"{name}.json"
        if conda.exists():
            data = json.loads(conda.read_text("utf-8"))
            assert {"name", "versions", "files"} <= set(data), name
            # conda-forge maintainers are v1's (feedstocks.json)
            assert "feedstock" not in data, name
