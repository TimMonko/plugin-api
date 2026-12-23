"""What installing a plugin takes: releases, conda-forge, requirements, extras."""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import installing  # noqa: E402

PYPI = {
    "releases": {
        "1.0": [{"upload_time": "2024-01-02T03:04:05"}],
        "1.1": [{"upload_time": "2026-05-06T07:08:09"}],
    }
}
META = {
    "provides_extra": ["testing", "All", "pyqt6", "docs"],
    "requires_dist": [
        "numpy",
        'pytest; extra == "testing"',
        'napari[all]; extra == "all"',
        'pyqt6; extra == "pyqt6" or extra == "all"',
        'tomli; python_version < "3.11"',
    ],
}


def test_extras_leave_out_the_ones_for_development():
    assert [(e.name, e.requirements) for e in installing.extras(META)] == [
        ("all", ["napari[all]", "pyqt6"]),
        ("pyqt6", ["pyqt6"]),
    ]


@pytest.mark.parametrize(
    ("extra", "offered"),
    [
        ("test-lint", False),
        ("api_docs", False),
        ("all-dev", False),
        ("pre-commit", False),
        ("latest", True),  # a word, not a part of one
        ("pre", True),
        ("all", True),
    ],
)
def test_one_word_makes_an_extra_a_developers(extra, offered):
    found = installing.extras({"provides_extra": [extra], "requires_dist": []})
    assert bool(found) is offered


def test_an_extra_lists_what_only_another_computer_needs():
    lines = [
        f'{name}; sys_platform == "{name}" and extra == "gui"'
        for name in ("linux", "darwin", "win32")
    ]
    lines.append('old; python_version < "3.10" and extra == "gui"')
    found = installing.extras({"provides_extra": ["gui"], "requires_dist": lines})
    assert found[0].requirements == [
        'linux; sys_platform == "linux"',
        'darwin; sys_platform == "darwin"',
        'win32; sys_platform == "win32"',
        'old; python_version < "3.10"',
    ]


@pytest.mark.parametrize(
    ("marker", "condition"),
    [
        ('extra == "Gui"', ""),
        ('extra == "gui" or extra == "all"', ""),
        ('os_name == "nt" and (extra == "gui" or extra == "all")', 'os_name == "nt"'),
        ('python_version < "3.11" and extra == "gui"', 'python_version < "3.11"'),
        (
            '(os_name == "nt" or python_version < "3.11") and extra == "gui"',
            'os_name == "nt" or python_version < "3.11"',
        ),
        (
            'os_name == "nt" and python_version < "3.11" and extra == "gui"',
            'os_name == "nt" and python_version < "3.11"',
        ),
    ],
)
def test_an_extras_requirement_keeps_its_condition(marker, condition):
    line = f"foo>=1; {marker}"
    found = installing.extras({"provides_extra": ["gui"], "requires_dist": [line]})
    wanted = f"foo>=1; {condition}" if condition else "foo>=1"
    assert found[0].requirements == [wanted]


def test_requirements_are_a_plain_installs():
    assert installing.requirements(META) == ["numpy", 'tomli; python_version < "3.11"']
    assert installing.requirements({}) == []


PYTHONS = {
    "3.9": "2020-10-05",
    "3.10": "2021-10-04",
    "3.11": "2022-10-24",
    "3.12": "2023-10-02",
    "3.13": "2024-10-07",
}


def _classifiers(*versions):
    return [f"Programming Language :: Python :: {v}" for v in ("3", *versions)]


@pytest.mark.parametrize(
    ("listed", "requires_python", "expected"),
    [
        (["3.10", "3.9"], ">=3.9", ["3.9", "3.10"]),
        (["3.8", "3.9"], ">=3.9", ["3.9"]),  # it lists one it rules out
        (["3.10", "3.11"], "==3.10.16", ["3.10"]),
        (["3.10"], None, ["3.10"]),
        (["3.10"], "not a requirement", ["3.10"]),
        ([], ">=3.10", ["3.10", "3.11", "3.12"]),  # 3.13 wasn't out yet
        ([], ">=3.10.2,<3.12", ["3.10", "3.11"]),
        ([], None, []),  # it doesn't say
    ],
)
def test_python_versions(listed, requires_python, expected):
    found = installing.python_versions(
        _classifiers(*listed),
        requires_python,
        released=date(2024, 6, 1),
        python_releases=PYTHONS,
    )
    assert found == expected


@pytest.mark.parametrize(
    ("listed", "expected"),
    [
        (["OS Independent"], ["Windows", "macOS", "Linux"]),
        (["MacOS :: MacOS X", "Microsoft :: Windows"], ["Windows", "macOS"]),
        (["Microsoft :: Windows :: Windows 11"], ["Windows"]),
        (["POSIX :: Linux"], ["Linux"]),
        (["POSIX"], ["macOS", "Linux"]),
        (["Unix"], ["macOS", "Linux"]),
        (["Android"], []),
        ([], []),
    ],
)
def test_operating_systems(listed, expected):
    classifiers = ["Framework :: napari"]
    classifiers += [f"Operating System :: {system}" for system in listed]
    assert installing.operating_systems(classifiers) == expected


def test_the_newest_stable_release_is_not_a_release_candidate():
    versions = ["2.0rc1", "1.10", "1.9", "not a version"]
    assert installing.newest(versions, stable=True) == "1.10"
    assert installing.newest(versions) == "2.0rc1"
    assert installing.newest([]) is None


@pytest.mark.parametrize(
    ("latest_conda", "as_of", "current"),
    [
        ("1.1", date(2027, 1, 1), True),
        ("1.0", date(2026, 5, 10), True),  # 1.1 is 4 days old: within the grace
        ("1.0", date(2026, 5, 30), False),  # 1.1 has been out for 24 days
        (None, date(2026, 5, 30), None),  # not on conda-forge
    ],
)
def test_conda_current(latest_conda, as_of, current):
    versions = ["1.1", "1.0"]
    assert installing.conda_current(PYPI, versions, latest_conda, as_of) is current


def test_conda_current_counts_from_the_first_release_it_lacks():
    days = {"1.3": "2026-05-29", "1.3rc1": "2026-05-01", "1.2": "2026-05-09"}
    releases = {v: [{"upload_time": f"{day}T00:00:00"}] for v, day in days.items()}
    pypi = {"releases": releases}
    as_of = date(2026, 5, 30)
    # 1.3 is a day old, but 1.2 has been missing for three weeks.
    versions = ["1.3", "1.3rc1", "1.2"]
    assert installing.conda_current(pypi, versions, "1.1", as_of) is False
    # With 1.2 there, only 1.3 counts: a pre-release isn't expected.
    assert installing.conda_current(pypi, versions, "1.2", as_of) is True


def test_releases_have_dates_and_say_which_were_plugins():
    pypi = {
        "releases": {
            **PYPI["releases"],
            "0.1": [{"upload_time": "2019-01-01T00:00:00"}],
        }
    }
    assert [
        (r.version, r.uploaded.isoformat(), r.yanked, r.napari)
        for r in installing.releases(pypi, ["1.1", "1.0"])
    ] == [
        ("1.1", "2026-05-06T07:08:09+00:00", False, True),
        ("1.0", "2024-01-02T03:04:05+00:00", False, True),
        ("0.1", "2019-01-01T00:00:00+00:00", False, False),
    ]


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
    found = installing.releases(pypi, [])
    assert [(r.version, r.uploaded.date().isoformat(), r.yanked) for r in found] == [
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
    found = installing.conda_releases(conda)
    assert [(r.version, r.uploaded.isoformat()) for r in found] == [
        ("1.0", "2024-01-31T09:00:00+00:00"),
    ]


def test_an_extra_for_intel_macs_is_kept():
    meta = {
        "provides_extra": ["fast"],
        "requires_dist": [
            'numba<0.63; sys_platform == "darwin" and platform_machine == "x86_64" '
            'and extra == "fast"'
        ],
    }
    assert installing.extras(meta)[0].requirements == [
        'numba<0.63; sys_platform == "darwin" and platform_machine == "x86_64"'
    ]
