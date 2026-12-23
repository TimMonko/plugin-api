"""The v1 records: every plugin's facts, worked out from the files in public/.

models.py says what each field is; build_record says where it comes from. To
add a fact, add a field there and set it here. Nothing is fetched here.

build_site.py calls write_records to publish them under ``api/v1/``.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from installing import (
    conda_current,
    conda_releases,
    extras,
    newest,
    operating_systems,
    python_versions,
    releases,
    requirements,
    upload_date,
)
from models import PluginCard, PluginRecord, Status, schema
from readme import render_readme
from repository import links, plugin_repository

API_PATH = Path("api") / "v1"
# A plugin whose record can't be made is left out until it can. More than this
# is our mistake, so nothing is published.
MAX_LEFT_OUT = 0.05

# Short names for licences that authors paste in full: what to look for, in
# order. GNU's text can't say "only" or "or later", so neither do we.
LICENSE_TEXTS = [
    (r"^GNU GENERAL PUBLIC LICENSE Version 3", "GPL-3.0"),
    (r"^GNU LESSER GENERAL PUBLIC LICENSE Version 3", "LGPL-3.0"),
    (r"^GNU AFFERO GENERAL PUBLIC LICENSE Version 3", "AGPL-3.0"),
    (r"BSD 3-Clause|^BSD-?3$", "BSD-3-Clause"),
    (r"MIT License|to deal in the Software without restriction", "MIT"),
    (r"Apache License", "Apache-2.0"),
    (
        r"Redistribution and use in source and binary forms.*n?either the name",
        "BSD-3-Clause",
    ),
]


# What a file format looks like: ".tif", ".ome.zarr", ".r3d_d3d".
FORMAT = re.compile(r"\.[^\s*/:?,<>\[\]]+")


def _formats(endings: Iterable[str]) -> list[str]:
    lowered = {ending.strip().lower() for ending in endings}
    return sorted(ending for ending in lowered if FORMAT.fullmatch(ending))


def read_formats(patterns: list[str]) -> list[str]:
    """The formats a reader's filename patterns name: "*.TIF" is ".tif". One that
    names none is left out: "*", "s3://*", "data/*.csv"."""
    return _formats(pattern.strip().strip("*") for pattern in patterns)


def write_formats(extensions: list[str]) -> list[str]:
    """The same for a writer's extensions, which may lack the dot: "TIF"."""
    return _formats("." + ext.strip().lstrip(".") for ext in extensions)


def _authors(meta: dict) -> list[str]:
    """Everyone in the author field, then everyone else in author_email. Packaging
    tools put an author without an email in the first and one with it in the second,
    so half the authors can be in each."""
    named = [a.strip().strip('"') for a in (meta.get("author") or "").split(",")]
    # "Name <email>, Other <email>", where a quoted name may be a list of names;
    # bare emails aren't names.
    found = re.findall(
        r'(?:^|,)\s*("[^"]*"|[^,<>]+?)\s*<[^>]*>', meta.get("author_email") or ""
    )
    named += [name for entry in found for name in entry.strip('"').split(",")]
    found_once: dict[str, str] = {}
    for name in named:
        if name.strip():
            found_once.setdefault(name.strip().casefold(), name.strip())
    return list(found_once.values())


def _license(info: dict) -> str | None:
    if info.get("license_expression"):
        return info["license_expression"]
    text = (info.get("license") or "").strip()
    if not text:
        return None
    words = " ".join(text.split())
    for pattern, short in LICENSE_TEXTS:
        if re.search(pattern, words, re.IGNORECASE):
            return short
    first_line = text.splitlines()[0]
    return first_line if len(first_line) <= 40 else f"{first_line[:40]}…"


def build_record(
    summary: dict,
    manifest: dict,
    pypi: dict,
    conda_name: str | None,
    conda: dict | None = None,
    feedstock: dict | None = None,
    python_releases: dict[str, str] | None = None,
    as_of: date | None = None,
) -> PluginRecord:
    """The record for one plugin, from its extended_summary entry, its npe2
    manifest, its PyPI JSON, its conda package name, conda/<name>.json, its
    entry in feedstocks.json and python-releases.json (any may be empty). as_of
    is the day judgements like conda_current are made for (today by default)."""
    conda = conda or {}
    feedstock = feedstock or {}
    name = summary["normalized_name"]
    info = pypi.get("info") or {}
    meta = manifest.get("package_metadata") or {}
    contributions = manifest.get("contributions") or {}
    pypi_versions = summary.get("pypi_versions") or []
    classifiers = meta.get("classifier") or info.get("classifiers") or []

    readers = contributions.get("readers") or []
    writers = contributions.get("writers") or []
    reads = sorted({p for r in readers for p in r.get("filename_patterns") or []})
    writes = sorted({e for w in writers for e in w.get("filename_extensions") or []})
    widgets = [w["display_name"] for w in contributions.get("widgets") or []]
    sample_data = [s["display_name"] for s in contributions.get("sample_data") or []]
    themes = [t["label"] for t in contributions.get("themes") or []]
    plugin_types = [
        kind
        for kind, present in [
            ("reader", readers),
            ("writer", writers),
            ("widget", widgets),
            ("sample_data", sample_data),
            ("theme", themes),
        ]
        if present
    ]
    requires_python = meta.get("requires_python") or info.get("requires_python") or None
    version = summary.get("version") or info.get("version") or ""
    # Not the first and last version: people upload out of order.
    uploads = [day for v in pypi_versions if (day := upload_date(pypi, v))]

    repository = plugin_repository(info, meta)
    readme = meta.get("description") or info.get("description") or ""
    conda_versions = summary.get("conda_versions") or []
    latest_pypi = newest(pypi_versions, stable=True)
    latest_conda = newest(conda_versions)
    return PluginRecord(
        name=name,
        pypi_name=summary.get("name") or info.get("name") or name,
        display_name=manifest.get("display_name")
        or summary.get("display_name")
        or name,
        summary=summary.get("summary") or info.get("summary") or "",
        version=version,
        first_released=min(uploads, default=None),
        last_updated=max(uploads, default=None),
        authors=_authors(meta or info),
        license=_license(info or meta),
        links=links(name, info, repository),
        plugin_types=plugin_types,
        python_versions=python_versions(
            classifiers,
            requires_python,
            upload_date(pypi, version),
            python_releases or {},
        ),
        requires_python=requires_python,
        operating_systems=operating_systems(classifiers),
        reads=reads,
        writes=writes,
        read_formats=read_formats(reads),
        write_formats=write_formats(writes),
        pypi_versions=pypi_versions,
        conda_versions=conda_versions,
        conda_name=conda_name,
        latest_pypi=latest_pypi,
        latest_conda=latest_conda,
        conda_current=conda_current(
            pypi, pypi_versions, latest_conda, as_of or date.today()
        ),
        extras=extras(meta or info),
        conda_feedstock=feedstock.get("name"),
        conda_maintainers=feedstock.get("maintainers") or [],
        conda_teams=feedstock.get("teams") or [],
        releases=releases(pypi, pypi_versions),
        conda_releases=conda_releases(conda),
        requirements=requirements(meta or info),
        widgets=widgets,
        sample_data=sample_data,
        themes=themes,
        categories=manifest.get("categories") or [],
        readme_html=render_readme(
            readme, repository, (name, manifest.get("display_name") or "")
        ),
        readme=readme,
        readme_content_type=meta.get("description_content_type")
        or info.get("description_content_type")
        or None,
    )


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_records(public_dir: Path) -> list[PluginRecord]:
    """A record for every plugin in extended_summary.json, sorted by name. One that
    can't be made is left out with a warning, unless there are many."""
    summaries = json.loads((public_dir / "extended_summary.json").read_text())
    conda = _read(public_dir / "conda.json")
    feedstocks = _read(public_dir / "feedstocks.json").get("packages") or {}
    python_releases = _read(public_dir / "python-releases.json")
    records = []
    left_out = []
    for summary in summaries:
        name = summary.setdefault(
            "normalized_name", re.sub(r"[-_.]+", "-", summary["name"]).lower()
        )
        try:
            records.append(
                build_record(
                    summary,
                    _read(public_dir / "manifest" / f"{name}.json"),
                    _read(public_dir / "pypi" / f"{name}.json"),
                    conda.get(name),
                    _read(public_dir / "conda" / f"{name}.json"),
                    feedstocks.get(name),
                    python_releases,
                )
            )
        except Exception as error:  # whatever it is, the other plugins are fine
            left_out.append(name)
            # shown on the run's page on GitHub
            print(f"::warning::No v1 record for {name}: {error!r}")
    if len(left_out) > MAX_LEFT_OUT * len(summaries):
        raise RuntimeError(
            f"No v1 record for {len(left_out)} of {len(summaries)} plugins, such as "
            f"{', '.join(left_out[:5])}"
        )
    return sorted(records, key=lambda r: r.name)


def _data_changed(public_dir: Path) -> datetime | None:
    """When the data repository checked out in public_dir last changed."""
    if not (public_dir / ".git").exists():
        return None
    command = ["git", "-C", str(public_dir), "log", "-1", "--format=%cI"]
    found = subprocess.run(command, capture_output=True, text=True).stdout.strip()
    return datetime.fromisoformat(found).astimezone(UTC) if found else None


def write_records(public_dir: Path, write: Callable[..., None]) -> None:
    """Write everything in api/v1/ but its landing page with ``write``,
    build_site's writer: write(dest, text=...)."""
    records = build_records(public_dir)
    card_fields = set(PluginCard.model_fields)
    cards = [r.model_dump(mode="json", include=card_fields) for r in records]
    write(API_PATH / "plugins.json", text=json.dumps(cards, separators=(",", ":")))
    for record in records:
        write(
            API_PATH / "plugins" / f"{record.name}.json",
            text=record.model_dump_json(),
        )
    write(
        API_PATH / "schema.json",
        text=json.dumps(schema(), indent=2),
    )
    status = Status(
        data_changed=_data_changed(public_dir),
        last_run=datetime.now(UTC).replace(microsecond=0),
        plugins=len(records),
    )
    write(API_PATH / "status.json", text=status.model_dump_json())
