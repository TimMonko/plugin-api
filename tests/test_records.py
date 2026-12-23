"""Tests for scripts/records.py: the facts worked out for each plugin."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

# build_site.py imports records the same way, so both share one module.
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import records  # noqa: E402

SUMMARY = {
    "normalized_name": "napari-foo",
    "name": "napari-foo",
    "version": "1.1",
    "summary": "Foo for napari",
    "pypi_versions": ["1.1", "1.0"],
    "conda_versions": ["1.0"],
}
MANIFEST = {
    "name": "napari-foo",
    "display_name": "Foo",
    "categories": ["IO"],
    "contributions": {
        "readers": [{"filename_patterns": ["*.foo", "*.bar", "*.foo"]}],
        "writers": [{"filename_extensions": [".foo"]}],
        "widgets": [{"display_name": "Foo widget"}],
        "sample_data": None,
        "themes": None,
    },
    "package_metadata": {
        "metadata_version": "2.4",
        "name": "napari-foo",
        "version": "1.1",
        "description": "# napari-foo\n\nA long README",
        "author_email": 'Ada Lovelace <ada@example.org>, "Bob B" <bob@example.org>, '
        "c@example.org",
        "classifier": [
            "Framework :: napari",
            "Programming Language :: Python :: 3.12",
            "Programming Language :: Python :: 3.10",
            "Operating System :: OS Independent",
        ],
        "requires_python": ">=3.10",
        "requires_dist": ["numpy"],
    },
}
PYPI = {
    "info": {
        "license": "MIT License\n\nCopyright (c) 2026 ...",
        "license_expression": None,
        "project_urls": {
            "Bug Tracker": "https://github.com/ada/napari-foo/issues",
            "Documentation": "https://github.com/ada/napari-foo#README.md",
            "Source Code": "https://github.com/ada/napari-foo.git",
            "Homepage": "https://foo.example.org",
        },
    },
    "releases": {
        "1.0": [{"upload_time": "2024-01-02T03:04:05"}],
        "1.1": [{"upload_time": "2026-05-06T07:08:09"}],
    },
}


@pytest.fixture
def record():
    return records.build_record(SUMMARY, MANIFEST, PYPI, "conda-forge/napari-foo")


def test_facts(record):
    assert record.display_name == "Foo"
    assert record.first_released == date(2024, 1, 2)
    assert record.last_updated == date(2026, 5, 6)
    assert record.authors == ["Ada Lovelace", "Bob B"]
    assert record.license == "MIT"
    assert record.plugin_types == ["reader", "writer", "widget"]
    assert record.reads == ["*.bar", "*.foo"]
    assert record.python_versions == ["3.10", "3.12"]
    assert record.operating_systems == ["Windows", "macOS", "Linux"]
    assert record.conda_name == "conda-forge/napari-foo"


def test_license_expression_wins():
    pypi = {**PYPI, "info": {**PYPI["info"], "license_expression": "BSD-3-Clause"}}
    assert records.build_record(SUMMARY, MANIFEST, pypi, None).license == "BSD-3-Clause"


def test_empty_inputs_still_make_a_record():
    record = records.build_record({"normalized_name": "bare"}, {}, {}, None)
    assert record.display_name == "bare"
    assert record.links[0].kind == "pypi"


def test_cards_hold_only_card_fields(tmp_path):
    written = {}
    public = tmp_path
    (public / "manifest").mkdir()
    (public / "pypi").mkdir()
    (public / "extended_summary.json").write_text(json.dumps([SUMMARY]))
    (public / "manifest" / "napari-foo.json").write_text(json.dumps(MANIFEST))
    (public / "pypi" / "napari-foo.json").write_text(json.dumps(PYPI))
    records.write_records(
        public, lambda rel, text: written.__setitem__(rel.as_posix(), text)
    )
    cards = json.loads(written["api/v1/plugins.json"])
    assert set(cards[0]) == set(records.PluginCard.model_fields)
    full = json.loads(written["api/v1/plugins/napari-foo.json"])
    assert full["name"] == "napari-foo"
    assert json.loads(written["api/v1/schema.json"])["title"] == "PluginRecord"
    status = json.loads(written["api/v1/status.json"])
    assert status["plugins"] == 1
    assert status["data_changed"] is None  # not a checkout of the data repository


def test_readme_is_rendered_against_the_repository(record):
    assert record.readme_html == "<p>A long README</p>\n"
    assert record.readme == "# napari-foo\n\nA long README"  # as written
    record = records.build_record(
        SUMMARY,
        {
            **MANIFEST,
            "package_metadata": {
                **MANIFEST["package_metadata"],
                "description": "![logo](docs/logo.png)<script>x</script>",
            },
        },
        PYPI,
        None,
    )
    assert "https://github.com/ada/napari-foo/raw/HEAD/docs/logo.png" in (
        record.readme_html
    )
    assert "<script>" not in record.readme_html


def test_install_facts():
    meta = {
        **MANIFEST["package_metadata"],
        "provides_extra": ["testing", "All", "pyqt6", "docs"],
        "requires_dist": [
            "numpy",
            'pytest; extra == "testing"',
            'napari[all]; extra == "all"',
            'pyqt6; extra == "pyqt6" or extra == "all"',
        ],
    }
    record = records.build_record(
        {
            **SUMMARY,
            "pypi_versions": ["2.0rc1", "1.1", "1.0"],
            "conda_versions": ["1.0"],
        },
        {**MANIFEST, "package_metadata": meta},
        PYPI,
        "conda-forge/napari-foo",
        feedstock={
            "name": "napari-foo",
            "maintainers": ["ada"],
            "teams": ["conda-forge/napari"],
        },
        as_of=date(2026, 5, 10),
    )
    assert record.latest_pypi == "1.1"  # not the release candidate
    assert record.latest_conda == "1.0"
    assert record.conda_current is True  # 1.1 is 4 days old: within the grace
    assert [(e.name, e.requirements) for e in record.extras] == [
        ("all", ["napari[all]", "pyqt6"]),
        ("pyqt6", ["pyqt6"]),
    ]
    assert record.conda_feedstock == "napari-foo"
    assert record.conda_maintainers == ["ada"]
    assert record.conda_teams == ["conda-forge/napari"]


def test_pypi_name_keeps_pypis_spelling():
    record = records.build_record(
        {**SUMMARY, "normalized_name": "napari-foo", "name": "Napari_Foo"},
        MANIFEST,
        PYPI,
        None,
    )
    assert (record.name, record.pypi_name) == ("napari-foo", "Napari_Foo")


def test_first_released_is_the_first_release_that_was_a_plugin():
    pypi = {
        "releases": {
            **PYPI["releases"],
            "0.1": [{"upload_time": "2019-01-01T00:00:00"}],
        }
    }
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    assert record.releases[-1].version == "0.1"
    assert record.first_released == date(2024, 1, 2)


def test_read_formats_are_the_patterns_that_name_one():
    patterns = ["*.TIF", "*.tif", "*.ome.zarr", "*.zarr*", ".czi"]
    assert records.read_formats(patterns) == [".czi", ".ome.zarr", ".tif", ".zarr"]
    odd = [
        "*",
        "*.*",
        "*/",
        "data/*.csv",
        "s3://*",
        "*.[ch]",
        "*.tif, tiff",
        "<EDIT_ME>",
    ]
    assert records.read_formats(odd) == []


def test_write_formats_gain_a_dot():
    assert records.write_formats(["TIF", ".png", "..zarr", " csv "]) == [
        ".csv",
        ".png",
        ".tif",
        ".zarr",
    ]
    assert records.write_formats(["", "*", "a b"]) == []


def test_the_data_repositorys_last_commit_says_when_the_data_changed(tmp_path):
    def git(*args):
        who = ["-c", "user.name=a", "-c", "user.email=a@example.org"]
        subprocess.run(["git", "-C", str(tmp_path), *who, *args], check=True)

    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "x", "--date", "2026-01-02T03:04:05Z")
    changed = records._data_changed(tmp_path)
    assert changed is not None and changed.tzinfo is not None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Copyright (c) 2025, Ada\nAll rights reserved.\n\nRedistribution and use "
            "in source and binary forms, with or\nwithout modification ... Neither the "
            "name of the copyright holder",
            "BSD-3-Clause",
        ),
        ("Permission ... to deal\nin the Software without restriction", "MIT"),
        ("GNU GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007", "GPL-3.0"),
        ("GNU LESSER GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007", "LGPL-3.0"),
        ("BSD-3", "BSD-3-Clause"),
        ("BSD3", "BSD-3-Clause"),
        ("GPL-3.0-only", "GPL-3.0-only"),
        ("See LICENSE", "See LICENSE"),
    ],
)
def test_common_licenses_are_recognised(text, expected):
    assert records._license({"license": text}) == expected


def test_quoted_authors():
    assert records._authors({"author": '"Ada Lovelace, Bob B"'}) == [
        "Ada Lovelace",
        "Bob B",
    ]
    meta = {"author_email": '"Ada L, Bob B" <team@example.org>, Cy <c@example.org>'}
    assert records._authors(meta) == ["Ada L", "Bob B", "Cy"]


def test_dates_are_the_earliest_and_latest_upload():
    pypi = {
        "releases": {
            "1.1": [{"upload_time": "2026-05-06T07:08:09"}],
            "1.0": [{"upload_time": "2026-05-07T07:08:09"}],
        }
    }
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    assert (record.first_released, record.last_updated) == (
        date(2026, 5, 6),
        date(2026, 5, 7),
    )


def test_an_empty_text_is_null():
    pypi = {"info": {"requires_python": "", "description_content_type": ""}}
    record = records.build_record(SUMMARY, {}, pypi, None)
    assert (record.requires_python, record.readme_content_type) == (None, None)


def test_authors_with_and_without_an_email_are_all_kept():
    meta = {
        "author": "Peter S, Ada Lovelace",
        "author_email": "Will M <w@example.org>, peter s <p@example.org>",
    }
    assert records._authors(meta) == ["Peter S", "Ada Lovelace", "Will M"]


def _public_with(tmp_path, count):
    names = [f"napari-{n}" for n in range(count)]
    summaries = [{**SUMMARY, "name": n, "normalized_name": n} for n in names]
    (tmp_path / "extended_summary.json").write_text(json.dumps(summaries))
    return names


def test_one_plugin_that_fails_does_not_stop_the_rest(tmp_path, monkeypatch, capsys):
    names = _public_with(tmp_path, 40)
    build = records.build_record
    broken = set(names[:2])

    def sometimes(summary, *args):
        if summary["name"] in broken:
            raise ValueError("odd data")
        return build(summary, *args)

    monkeypatch.setattr(records, "build_record", sometimes)
    assert len(records.build_records(tmp_path)) == 38
    assert "::warning::No v1 record for napari-0" in capsys.readouterr().out
    broken.add(names[2])  # 3 of 40 is over 5%
    with pytest.raises(RuntimeError, match="3 of 40"):
        records.build_records(tmp_path)
