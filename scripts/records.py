"""One record per plugin, with every fact a site or the plugin manager shows.

The original routes (``/api/...``, unversioned: call them v0) serve what was fetched (PyPI's JSON, the npe2 manifest, the
summary) and leaves each client to work out the facts. This module works them
out once. Every field of ``PluginRecord`` says where it comes from; to add a
fact, add a field and set it in ``build_record``.

Written by ``build_site.py`` under ``api/v1/``, for the hub and the plugin
manager alike (the shape may still change until clients depend on it):

- ``plugins.json``: a ``PluginCard`` for every plugin, for lists and filters;
- ``plugins/<name>.json``: the full ``PluginRecord`` for one plugin;
- ``schema.json``: the JSON Schema of ``PluginRecord``.

Everything is read from files in ``public/``; nothing is fetched here.
"""

from __future__ import annotations

import json
import logging
import re
import string
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

from npe2 import PackageMetadata
from pydantic import BaseModel, Field, ValidationError
from readme import render_readme

logger = logging.getLogger(__name__)

API_PATH = Path("api") / "v1"

# A repository's own page: github.com/<owner>/<repo>, optionally .git or a
# trailing slash; not an issue tracker, a file or a #fragment.
GITHUB_REPO = re.compile(
    r"https?://(?:www\.)?github\.com/([^/#?]+)/([^/#?]+?)(?:\.git)?/?$"
)
# Project URL labels (normalized) that name the source, most telling first.
SOURCE_LABELS = ("source", "sourcecode", "repository", "code", "github", "homepage")
PYTHON_CLASSIFIER = re.compile(r"Programming Language :: Python :: (3\.\d+)")
OS_CLASSIFIER = "Operating System :: "
# Short names for licences that authors paste in full.
LICENSE_PHRASES = {
    "BSD 3-Clause": "BSD-3-Clause",
    "MIT License": "MIT",
    "Apache License": "Apache-2.0",
}


class Link(BaseModel):
    label: str
    url: str
    kind: Literal["pypi", "github", "website"]


class PluginCard(BaseModel):
    """What a list of plugins shows and filters on: one entry of plugins.json."""

    name: str = Field(description="Normalized PyPI name; the plugin's id.")
    display_name: str = Field(description="From the npe2 manifest, else the name.")
    summary: str = Field(description="PyPI summary of the latest release.")
    version: str = Field(description="Latest release that isn't yanked.")
    first_released: date | None = Field(description="Upload date of the first release.")
    last_updated: date | None = Field(description="Upload date of the latest release.")
    authors: list[str] = Field(
        description="Author names: the author field, else the names in author_email."
    )
    license: str | None = Field(
        description="SPDX license expression if declared, else a short form of "
        "the license field."
    )
    links: list[Link] = Field(
        description="PyPI, then the GitHub repository and the homepage if declared."
    )
    plugin_types: list[Literal["reader", "writer", "widget", "sample_data", "theme"]]
    python_versions: list[str] = Field(
        description='From "Programming Language :: Python :: 3.x" classifiers.'
    )
    reads: list[str] = Field(description="Reader filename patterns.")
    writes: list[str] = Field(description="Writer filename extensions.")
    pypi_versions: list[str] = Field(description="Releases on PyPI, newest first.")
    conda_versions: list[str] = Field(
        description="Releases on conda-forge, newest first."
    )
    conda_name: str | None = Field(
        description='The conda package as "channel/name", if there is one.'
    )


class PluginRecord(PluginCard):
    """Everything about one plugin: plugins/<name>.json."""

    requires_python: str | None
    requirements: list[str] = Field(description="requires-dist, as declared.")
    operating_systems: list[str] = Field(
        description='From "Operating System ::" classifiers.'
    )
    widgets: list[str] = Field(description="Widget display names.")
    sample_data: list[str] = Field(description="Sample data display names.")
    themes: list[str] = Field(description="Theme labels.")
    categories: list[str] = Field(description="Categories in the npe2 manifest.")
    metadata: PackageMetadata | None = Field(
        description="The latest release's core metadata, as npe2 reads it, "
        "without the description."
    )
    readme_html: str = Field(
        description="The PyPI description rendered to sanitized HTML, without its "
        "first heading; code is highlighted with Pygments' classes."
    )


def _upload_date(pypi: dict, version: str) -> date | None:
    files = pypi.get("releases", {}).get(version) or []
    if not files:
        return None
    return date.fromisoformat(files[0]["upload_time"][:10])


def _authors(meta: dict) -> list[str]:
    if meta.get("author"):
        return [a.strip() for a in meta["author"].split(",") if a.strip()]
    # "Name <email>, Other <email>"; bare emails aren't names.
    return [
        match.group(1).replace('"', "").strip()
        for entry in (meta.get("author_email") or "").split(",")
        if (match := re.match(r"\s*(.+?)\s*<.*?>", entry))
    ]


def _license(info: dict) -> str | None:
    if info.get("license_expression"):
        return info["license_expression"]
    text = (info.get("license") or "").strip()
    if not text:
        return None
    for phrase, short in LICENSE_PHRASES.items():
        if phrase in text:
            return short
    first_line = text.splitlines()[0]
    return first_line if len(first_line) <= 40 else f"{first_line[:40]}…"


def _normalize_label(label: str) -> str:
    # https://packaging.python.org/en/latest/specifications/well-known-project-urls/
    return label.translate(
        str.maketrans("", "", string.punctuation + string.whitespace)
    ).lower()


def _links(name: str, info: dict) -> list[Link]:
    links = [Link(label="PyPI", url=f"https://pypi.org/project/{name}/", kind="pypi")]
    urls = dict(info.get("project_urls") or {})
    if not urls and info.get("home_page"):
        urls = {"homepage": info["home_page"]}
    repos = {
        _normalize_label(label): match.groups()
        for label, url in urls.items()
        if (match := GITHUB_REPO.match(url.strip()))
    }
    # A source-like label first, then any other label that is a repository.
    label = next((x for x in SOURCE_LABELS if x in repos), next(iter(repos), None))
    github = None
    if label:
        owner, repo = repos[label]
        github = f"https://github.com/{owner}/{repo}"
        links.append(Link(label=f"{owner}/{repo}", url=github, kind="github"))
    website = next(
        (u for label, u in urls.items() if _normalize_label(label) == "homepage"),
        None,
    )
    if website and website.rstrip("/").removesuffix(".git") != github:
        links.append(Link(label="Website", url=website, kind="website"))
    return links


def _metadata(name: str, manifest: dict) -> PackageMetadata | None:
    meta = dict(manifest.get("package_metadata") or {})
    meta.pop("description", None)
    if not meta:
        return None
    try:
        return PackageMetadata.model_validate(meta)
    except ValidationError as e:
        logger.warning("%s: package metadata not valid: %s", name, e)
        return None


def build_record(
    summary: dict, manifest: dict, pypi: dict, conda_name: str | None
) -> PluginRecord:
    """The record for one plugin, from its extended_summary entry, its npe2
    manifest, its PyPI JSON and its conda package (any may be empty)."""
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
    python_versions = sorted(
        {m.group(1) for c in classifiers if (m := PYTHON_CLASSIFIER.fullmatch(c))},
        key=lambda v: int(v.split(".")[1]),
    )

    links = _links(name, info)
    return PluginRecord(
        name=name,
        display_name=manifest.get("display_name")
        or summary.get("display_name")
        or name,
        summary=summary.get("summary") or info.get("summary") or "",
        version=summary.get("version") or info.get("version") or "",
        first_released=_upload_date(pypi, pypi_versions[-1]) if pypi_versions else None,
        last_updated=_upload_date(pypi, pypi_versions[0]) if pypi_versions else None,
        authors=_authors(meta or info),
        license=_license(info or meta),
        links=links,
        plugin_types=plugin_types,
        python_versions=python_versions,
        reads=reads,
        writes=writes,
        pypi_versions=pypi_versions,
        conda_versions=summary.get("conda_versions") or [],
        conda_name=conda_name,
        requires_python=meta.get("requires_python") or info.get("requires_python"),
        requirements=meta.get("requires_dist") or info.get("requires_dist") or [],
        operating_systems=[
            c.removeprefix(OS_CLASSIFIER)
            for c in classifiers
            if c.startswith(OS_CLASSIFIER)
        ],
        widgets=widgets,
        sample_data=sample_data,
        themes=themes,
        categories=manifest.get("categories") or [],
        metadata=_metadata(name, manifest),
        readme_html=render_readme(
            meta.get("description") or info.get("description") or "",
            next((link.url for link in links if link.kind == "github"), None),
        ),
    )


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_records(public_dir: Path) -> list[PluginRecord]:
    """A record for every plugin in extended_summary.json, sorted by name."""
    summaries = json.loads((public_dir / "extended_summary.json").read_text())
    conda = _read(public_dir / "conda.json")
    records = []
    for summary in summaries:
        name = summary.setdefault(
            "normalized_name", re.sub(r"[-_.]+", "-", summary["name"]).lower()
        )
        records.append(
            build_record(
                summary,
                _read(public_dir / "manifest" / f"{name}.json"),
                _read(public_dir / "pypi" / f"{name}.json"),
                conda.get(name),
            )
        )
    return sorted(records, key=lambda r: r.name)


def write_records(public_dir: Path, write: Callable[..., None]) -> None:
    """Write plugins.json, plugins/<name>.json and schema.json with ``write``,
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
        text=json.dumps(PluginRecord.model_json_schema(), indent=2),
    )
