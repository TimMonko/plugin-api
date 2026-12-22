"""Tests for scripts/records.py: the facts worked out for each plugin."""

import json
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
    assert record.operating_systems == ["OS Independent"]
    assert record.conda_name == "conda-forge/napari-foo"


def test_links_prefer_the_source_repository(record):
    assert [(link.kind, link.label, link.url) for link in record.links] == [
        ("pypi", "PyPI", "https://pypi.org/project/napari-foo/"),
        ("github", "ada/napari-foo", "https://github.com/ada/napari-foo"),
        ("website", "Website", "https://foo.example.org"),
    ]


def test_metadata_is_npe2s_without_the_readme(record):
    assert record.metadata.requires_dist == ["numpy"]
    assert record.metadata.description is None


def test_license_expression_wins():
    pypi = {**PYPI, "info": {**PYPI["info"], "license_expression": "BSD-3-Clause"}}
    assert records.build_record(SUMMARY, MANIFEST, pypi, None).license == "BSD-3-Clause"


def test_empty_inputs_still_make_a_record():
    record = records.build_record({"normalized_name": "bare"}, {}, {}, None)
    assert record.display_name == "bare"
    assert record.links[0].kind == "pypi"
    assert record.metadata is None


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
    assert full["metadata"]["name"] == "napari-foo"
    assert (
        "PluginRecord" in written["api/v1/schema.json"]
        or json.loads(written["api/v1/schema.json"])["title"] == "PluginRecord"
    )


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


@pytest.mark.parametrize(
    ("project_urls", "home_page", "expected"),
    [
        # Source first, though the bug tracker names a repository too.
        (
            {
                "Bug Tracker": "https://github.com/x/old/issues",
                "Source": "https://github.com/x/new",
            },
            None,
            ("https://github.com/x/new", ""),
        ),
        # Only a bug tracker names it.
        (
            {"Bug Tracker": "https://github.com/x/y/issues"},
            None,
            ("https://github.com/x/y", ""),
        ),
        # A monorepo package.
        (
            {"Source Code": "https://github.com/x/mono/tree/main/pkg"},
            None,
            ("https://github.com/x/mono", "pkg/"),
        ),
        (None, "https://gitlab.com/x/y", ("https://gitlab.com/x/y", "")),
        (None, None, None),
    ],
)
def test_repository_from_any_project_url(project_urls, home_page, expected):
    info = {"project_urls": project_urls, "home_page": home_page}
    repository = records._repository(info, {})
    found = repository and (repository.root, repository.folder)
    assert found == expected


def test_repository_from_npe2s_project_url_list():
    meta = {"project_url": ["Bug Tracker, https://github.com/x/y/issues"]}
    assert records._repository({}, meta).root == "https://github.com/x/y"


@pytest.mark.parametrize(
    ("project_urls", "expected"),
    [
        # Named only by the bug tracker.
        (
            {"Bug Tracker": "https://github.com/x/y/issues"},
            ("x/y", "https://github.com/x/y"),
        ),
        # A monorepo package links to its folder.
        (
            {"Source Code": "https://github.com/x/mono/tree/main/pkg"},
            ("x/mono", "https://github.com/x/mono/tree/main/pkg/"),
        ),
        # Its homepage is the repository: no separate Website link.
        (
            {
                "Homepage": "https://github.com/x/mono",
                "Source Code": "https://github.com/x/mono/tree/main/pkg",
            },
            ("x/mono", "https://github.com/x/mono/tree/main/pkg/"),
        ),
        # GitLab: a gitlab link, not a github one.
        ({"Source Code": "https://gitlab.com/x/y"}, None),
    ],
)
def test_github_link_from_any_project_url(project_urls, expected):
    pypi = {**PYPI, "info": {**PYPI["info"], "project_urls": project_urls}}
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    github = [(link.label, link.url) for link in record.links if link.kind == "github"]
    assert github == ([expected] if expected else [])
    assert not any(
        link.url.startswith("https://github.com/x/")
        for link in record.links
        if link.kind == "website"
    )


@pytest.mark.parametrize(
    "project_urls",
    [
        {"Homepage": "https://gitlab.pasteur.fr/group/sub/plugin"},
        {
            "Homepage": "https://gitlab.pasteur.fr/group/sub/plugin",
            "Source Code": "https://gitlab.pasteur.fr/group/sub/plugin",
            "Bug Tracker": "https://gitlab.pasteur.fr/group/sub/plugin/issues",
        },
    ],
)
def test_a_gitlab_repository_is_a_gitlab_link(project_urls):
    pypi = {**PYPI, "info": {**PYPI["info"], "project_urls": project_urls}}
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    # The homepage is the repository: no separate Website link.
    assert [(link.kind, link.label, link.url) for link in record.links[1:]] == [
        ("gitlab", "group/sub/plugin", "https://gitlab.pasteur.fr/group/sub/plugin")
    ]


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
        {
            "feedstock": {
                "name": "napari-foo",
                "maintainers": ["ada"],
                "teams": ["conda-forge/napari"],
            }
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


def test_releases_have_dates(record):
    assert [
        (r.version, r.uploaded.isoformat(), r.yanked, r.napari) for r in record.releases
    ] == [
        ("1.1", "2026-05-06T07:08:09+00:00", False, True),
        ("1.0", "2024-01-02T03:04:05+00:00", False, True),
    ]


def test_releases_from_before_it_was_a_plugin_are_kept():
    pypi = {
        "releases": {
            **PYPI["releases"],
            "0.1": [{"upload_time": "2019-01-01T00:00:00"}],
        }
    }
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    assert [(r.version, r.napari) for r in record.releases][-1] == ("0.1", False)
    assert record.first_released == date(2024, 1, 2)  # the first plugin release


def test_a_release_is_yanked_only_if_every_file_is():
    pypi = {
        "releases": {
            "1.0": [
                {"upload_time_iso_8601": "2024-01-02T03:04:05.123Z", "yanked": True},
                {"upload_time_iso_8601": "2024-01-01T00:00:00Z", "yanked": False},
            ],
            "1.1": [{"upload_time_iso_8601": "2025-01-01T00:00:00Z", "yanked": True}],
            "1.2": [],  # no files: never released
        }
    }
    record = records.build_record(SUMMARY, MANIFEST, pypi, None)
    assert [
        (r.version, r.uploaded.date().isoformat(), r.yanked) for r in record.releases
    ] == [
        ("1.1", "2025-01-01", True),
        ("1.0", "2024-01-01", False),  # its first file's time
    ]


def test_conda_releases_leave_out_broken_and_unlisted_files():
    conda = {
        "versions": ["1.0", "1.1"],
        "files": [
            {
                "version": "1.0",
                "upload_time": "2024-02-01 10:00:00.000000+00:00",
                "labels": ["main"],
            },
            {
                "version": "1.0",
                "upload_time": "2024-01-31 09:00:00.000000+00:00",
                "labels": ["main"],
            },
            {
                "version": "1.1",
                "upload_time": "2024-03-01 10:00:00+00:00",
                "labels": ["broken"],
            },
            {
                "version": "0.9",
                "upload_time": "2023-01-01 10:00:00+00:00",
                "labels": ["main"],
            },
        ],
    }
    record = records.build_record(
        SUMMARY, MANIFEST, PYPI, "conda-forge/napari-foo", conda
    )
    assert [(r.version, r.uploaded.isoformat()) for r in record.conda_releases] == [
        ("1.0", "2024-01-31T09:00:00+00:00"),
    ]


@pytest.mark.parametrize(
    ("conda_versions", "as_of", "current"),
    [
        (["1.1"], date(2027, 1, 1), True),
        (["1.0"], date(2026, 5, 30), False),  # 1.1 out for 24 days
        ([], date(2026, 5, 30), None),  # not on conda-forge
    ],
)
def test_conda_current(conda_versions, as_of, current):
    record = records.build_record(
        {**SUMMARY, "conda_versions": conda_versions}, MANIFEST, PYPI, None, as_of=as_of
    )
    assert record.conda_current is current
