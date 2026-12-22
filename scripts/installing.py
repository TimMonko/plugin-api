"""What installing a plugin takes: its releases on PyPI and conda-forge, whether
conda-forge is up to date, its requirements and its extras."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

from models import CondaRelease, Extra, Release
from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

# Extras for working on a plugin, not for using it: not offered to users.
DEVELOPMENT_EXTRAS = {
    "all-dev",
    "bench",
    "benchmark",
    "build",
    "ci",
    "coverage",
    "dev",
    "develop",
    "development",
    "doc",
    "docs",
    "documentation",
    "lint",
    "linting",
    "mypy",
    "pre-commit",
    "release",
    "style",
    "test",
    "testing",
    "tests",
    "typing",
}
# A conda-forge release counts as current if PyPI's newer release is younger
# than this: the bot's version PR needs a few days.
CONDA_GRACE = timedelta(days=10)
PYTHON_CLASSIFIER = re.compile(r"Programming Language :: Python :: (3\.\d+)")
# When each Python came out. Add a line for a new one (each October).
PYTHON_RELEASED = {
    "3.6": date(2016, 12, 23),
    "3.7": date(2018, 6, 27),
    "3.8": date(2019, 10, 14),
    "3.9": date(2020, 10, 5),
    "3.10": date(2021, 10, 4),
    "3.11": date(2022, 10, 24),
    "3.12": date(2023, 10, 2),
    "3.13": date(2024, 10, 7),
    "3.14": date(2025, 10, 7),
    "3.15": date(2026, 10, 9),
}
# The computers a requirement's marker may name (";sys_platform == 'win32'").
COMPUTERS = [
    {
        "sys_platform": sys_platform,
        "platform_system": system,
        "os_name": os_name,
        "platform_machine": machine,
        "python_version": f"3.{minor}",
        "python_full_version": f"3.{minor}.0",
    }
    for sys_platform, system, os_name, machine in (
        ("linux", "Linux", "posix", "x86_64"),
        ("darwin", "Darwin", "posix", "arm64"),
        ("win32", "Windows", "nt", "AMD64"),
    )
    for minor in range(8, 16)
]


def upload_date(pypi: dict, version: str) -> date | None:
    files = pypi.get("releases", {}).get(version) or []
    if not files:
        return None
    return _when(files[0].get("upload_time_iso_8601") or files[0]["upload_time"]).date()


def _when(text: str) -> datetime:
    """An upload time from PyPI or anaconda.org, in UTC."""
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (
        moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    )


def releases(pypi: dict, plugin_versions: list[str]) -> list[Release]:
    napari = set(plugin_versions)
    found = [
        Release(
            version=version,
            uploaded=min(
                _when(f.get("upload_time_iso_8601") or f["upload_time"]) for f in files
            ),
            yanked=all(f.get("yanked", False) for f in files),
            napari=version in napari,
        )
        for version, files in (pypi.get("releases") or {}).items()
        if files
    ]
    return sorted(found, key=lambda r: r.uploaded, reverse=True)


def conda_releases(conda: dict) -> list[CondaRelease]:
    """Like ``releases``, for conda-forge. ``files`` can hold files that are
    not in the channel; ``versions`` lists only those that are."""
    listed = set(conda.get("versions") or [])
    first: dict[str, datetime] = {}
    for file in conda.get("files") or []:
        version = file.get("version")
        if version in listed and "broken" not in (file.get("labels") or []):
            moment = _when(file["upload_time"])
            first[version] = min(first.get(version, moment), moment)
    found = [CondaRelease(version=v, uploaded=t) for v, t in first.items()]
    return sorted(found, key=lambda r: r.uploaded, reverse=True)


def newest(versions: list[str], stable: bool = False) -> str | None:
    parsed = []
    for v in versions:
        try:
            parsed.append((Version(v), v))
        except InvalidVersion:
            continue
    if stable:
        parsed = [(pv, v) for pv, v in parsed if not pv.is_prerelease]
    return max(parsed)[1] if parsed else None


def conda_current(
    pypi: dict, latest_pypi: str | None, latest_conda: str | None, as_of: date
) -> bool | None:
    if latest_conda is None:
        return None
    if latest_pypi is None or Version(latest_conda) >= Version(latest_pypi):
        return True
    released = upload_date(pypi, latest_pypi)
    return released is not None and as_of - released < CONDA_GRACE


def _allows(requires_python: SpecifierSet, python: str) -> bool:
    """Whether any patch release of a Python ("3.12") is allowed: ">=3.12.4" and
    "==3.12.1" both allow 3.12."""
    return any(requires_python.contains(f"{python}.{patch}") for patch in range(40))


def python_versions(
    classifiers: list[str], requires_python: str | None, released: date | None
) -> list[str]:
    """The Python versions a plugin says it supports, oldest first.

    The ones its classifiers name, without any that requires-python rules out.
    With none left, every Python that requires-python allows and that was out
    when the plugin was released: a newer one can't have been tried."""
    named = {m[1] for c in classifiers if (m := PYTHON_CLASSIFIER.fullmatch(c))}
    try:
        required = SpecifierSet(requires_python or "")
    except InvalidSpecifier:
        required = SpecifierSet()
    found = {python for python in named if _allows(required, python)}
    if not found and required and released:
        found = {
            python
            for python, came_out in PYTHON_RELEASED.items()
            if came_out <= released and _allows(required, python)
        }
    return sorted(found or named, key=Version)


def requirements(meta: dict) -> list[str]:
    """What a plain install requires: requires-dist without the extras' lines."""
    declared = meta.get("requires_dist") or []
    return [line for line in declared if not re.search(r"\bextra\s*==", line)]


def _needs_extra(marker: Marker, extra: str) -> bool:
    """Whether some computer gets this requirement with the extra and not without.
    Not just the one this runs on: a requirement may be for Windows only."""
    return any(
        marker.evaluate({**computer, "extra": extra})
        and not marker.evaluate({**computer, "extra": ""})
        for computer in COMPUTERS
    )


def extras(meta: dict) -> list[Extra]:
    """User-facing extras and their requirements, from the core metadata."""
    names = [canonicalize_name(e) for e in meta.get("provides_extra") or []]
    wanted = [n for n in dict.fromkeys(names) if n not in DEVELOPMENT_EXTRAS]
    added: dict[str, list[str]] = {name: [] for name in wanted}
    for line in meta.get("requires_dist") or []:
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue
        for name in wanted:
            if req.marker and _needs_extra(req.marker, name):
                added[name].append(str(req).split(";")[0].strip())
    return [Extra(name=n, requirements=added[n]) for n in wanted]
