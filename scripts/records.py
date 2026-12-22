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
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from npe2 import PackageMetadata
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, Field, ValidationError
from readme import Repository, find_repository, render_readme

logger = logging.getLogger(__name__)

API_PATH = Path("api") / "v1"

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


class Extra(BaseModel):
    name: str
    requirements: list[str] = Field(description="What the extra adds, as declared.")


class Link(BaseModel):
    label: str
    url: str
    kind: Literal["pypi", "github", "gitlab", "website"]


class Release(BaseModel):
    version: str
    uploaded: datetime = Field(description="Upload time of its first file, UTC.")
    yanked: bool = Field(description="Whether every file of it is yanked.")
    napari: bool = Field(
        description="Whether it is in pypi_versions: it has the napari classifier."
    )


class CondaRelease(BaseModel):
    version: str
    uploaded: datetime = Field(description="Upload time of its first file, UTC.")


class PluginCard(BaseModel):
    """What a list of plugins shows and filters on: one entry of plugins.json."""

    name: str = Field(description="Normalized PyPI name; the plugin's id.")
    pypi_name: str = Field(
        description='The project\'s name as PyPI spells it, e.g. "AlveolEye" or '
        '"micro-sam" (a wheel\'s own metadata may spell it "micro_sam").'
    )
    display_name: str = Field(description="From the npe2 manifest, else the name.")
    summary: str = Field(description="PyPI summary of the latest release.")
    version: str = Field(description="Latest release that isn't yanked.")
    first_released: date | None = Field(
        description="Upload date of the oldest version in pypi_versions."
    )
    last_updated: date | None = Field(
        description="Upload date of the newest version in pypi_versions."
    )
    authors: list[str] = Field(
        description="Author names: the author field, else the names in author_email."
    )
    license: str | None = Field(
        description="SPDX license expression if declared, else a short form of "
        "the license field."
    )
    links: list[Link] = Field(
        description=(
            "PyPI, then the repository (kind github or gitlab) if any project URL"
            " names one (a source URL first, else e.g. a bug tracker's; a"
            " monorepo package links to its folder), then the homepage if"
            " declared and not the repository."
        )
    )
    plugin_types: list[Literal["reader", "writer", "widget", "sample_data", "theme"]]
    python_versions: list[str] = Field(
        description='From "Programming Language :: Python :: 3.x" classifiers.'
    )
    reads: list[str] = Field(description="Reader filename patterns.")
    writes: list[str] = Field(description="Writer filename extensions.")
    pypi_versions: list[str] = Field(
        description="Releases on PyPI that have the napari classifier and aren't "
        "yanked, newest first. A package's earlier releases may not be plugins; "
        "the record's releases list them all."
    )
    conda_versions: list[str] = Field(
        description="Releases on conda-forge, newest first."
    )
    conda_name: str | None = Field(
        description='The conda package as "channel/name", if there is one.'
    )
    latest_pypi: str | None = Field(
        description="Newest release on PyPI that isn't a pre-release."
    )
    latest_conda: str | None = Field(description="Newest release on conda-forge.")
    conda_current: bool | None = Field(
        description="Whether conda-forge has latest_pypi (or PyPI's newer release "
        "is under 10 days old). None if the plugin isn't on conda-forge."
    )
    extras: list[Extra] = Field(
        description="Optional dependencies a user can install, as plugin[extra]: "
        "provides-extra without the development ones (tests, docs, dev, ...)."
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
    conda_feedstock: str | None = Field(
        description="The conda-forge feedstock that builds the package."
    )
    conda_maintainers: list[str] = Field(
        description="GitHub users in the feedstock's recipe-maintainers."
    )
    conda_teams: list[str] = Field(
        description='GitHub teams in the recipe-maintainers, e.g. "conda-forge/napari".'
    )
    releases: list[Release] = Field(
        description="Every release on PyPI that has files, pre-releases and "
        "yanked ones included, newest upload first."
    )
    conda_releases: list[CondaRelease] = Field(
        description="Every version that can be installed from conda-forge, "
        "newest upload first (anaconda.org's files, without those labelled broken)."
    )
    metadata: PackageMetadata | None = Field(
        description="The latest release's core metadata, as npe2 reads it, "
        "without the description."
    )
    readme_html: str = Field(
        description="The PyPI description rendered to sanitized HTML, without its "
        "first heading; code is highlighted with Pygments' classes. For showing."
    )
    readme: str = Field(
        description="The PyPI description as written, for reading rather than "
        "showing: it keeps what readme_html leaves out (comments, link "
        "definitions, raw HTML). Never insert it into a page unsanitized."
    )
    readme_content_type: str | None = Field(
        description='Its declared type, e.g. "text/markdown"; reStructuredText '
        "or plain text if none."
    )


def _upload_date(pypi: dict, version: str) -> date | None:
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


def _releases(pypi: dict, plugin_versions: list[str]) -> list[Release]:
    napari = set(plugin_versions)
    releases = [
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
    return sorted(releases, key=lambda r: r.uploaded, reverse=True)


def _conda_releases(conda: dict) -> list[CondaRelease]:
    """Like ``_releases``, for conda-forge. ``files`` can hold files that are
    not in the channel; ``versions`` lists only those that are."""
    listed = set(conda.get("versions") or [])
    first: dict[str, datetime] = {}
    for file in conda.get("files") or []:
        version = file.get("version")
        if version in listed and "broken" not in (file.get("labels") or []):
            moment = _when(file["upload_time"])
            first[version] = min(first.get(version, moment), moment)
    releases = [CondaRelease(version=v, uploaded=t) for v, t in first.items()]
    return sorted(releases, key=lambda r: r.uploaded, reverse=True)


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


def _repository(info: dict, meta: dict) -> Repository | None:
    """The plugin's repository, from any of its project URLs.

    Many plugins don't declare a clean "Source" URL: some name their
    repository only in a bug tracker's /issues URL, some are a folder of a
    monorepo (github.com/<owner>/<repo>/tree/main/<package>), some live on
    GitLab. So every project URL is tried (PyPI's dict and npe2's
    "Label, url" list): source-like labels first (SOURCE_LABELS), then the
    other labels, then home_page. readme.find_repository says which URLs
    name a repository. The same answer gives the record's GitHub link and
    the base of its README's relative links.
    """
    urls = dict(info.get("project_urls") or {})
    for entry in meta.get("project_url") or []:  # "Label, https://..."
        label, _, url = entry.partition(",")
        urls.setdefault(label.strip(), url.strip())

    def rank(label: str) -> int:
        normalized = _normalize_label(label)
        if normalized in SOURCE_LABELS:
            return SOURCE_LABELS.index(normalized)
        return len(SOURCE_LABELS)

    ordered = [urls[label] for label in sorted(urls, key=rank)]
    return find_repository([*ordered, info.get("home_page"), meta.get("home_page")])


def _links(name: str, info: dict, repository: Repository | None) -> list[Link]:
    """PyPI, the repository on GitHub or GitLab (see _repository), the homepage."""
    links = [Link(label="PyPI", url=f"https://pypi.org/project/{name}/", kind="pypi")]
    same: set[str] = set()
    if repository:
        # The label is the repository's path: owner/repo, group/.../project.
        label = urlsplit(repository.root).path.strip("/")
        kind = "gitlab" if repository.gitlab else "github"
        links.append(Link(label=label, url=repository.page, kind=kind))
        same = {repository.page, repository.root}
    urls = dict(info.get("project_urls") or {})
    if not urls and info.get("home_page"):
        urls = {"homepage": info["home_page"]}
    website = next(
        (u for label, u in urls.items() if _normalize_label(label) == "homepage"),
        None,
    )
    # Not when it is the repository (a monorepo package links to its folder,
    # and its homepage is often the repository's root).
    if website and website.rstrip("/").removesuffix(".git") not in same:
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


def _newest(versions: list[str], stable: bool = False) -> str | None:
    parsed = []
    for v in versions:
        try:
            parsed.append((Version(v), v))
        except InvalidVersion:
            continue
    if stable:
        parsed = [(pv, v) for pv, v in parsed if not pv.is_prerelease]
    return max(parsed)[1] if parsed else None


def _conda_current(
    pypi: dict, latest_pypi: str | None, latest_conda: str | None, as_of: date
) -> bool | None:
    if latest_conda is None:
        return None
    if latest_pypi is None or Version(latest_conda) >= Version(latest_pypi):
        return True
    released = _upload_date(pypi, latest_pypi)
    return released is not None and as_of - released < CONDA_GRACE


def _extras(meta: dict) -> list[Extra]:
    """User-facing extras and their requirements, from the core metadata."""
    names = [canonicalize_name(e) for e in meta.get("provides_extra") or []]
    wanted = [n for n in dict.fromkeys(names) if n not in DEVELOPMENT_EXTRAS]
    requirements: dict[str, list[str]] = {name: [] for name in wanted}
    for line in meta.get("requires_dist") or []:
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue
        for name in wanted:
            if (
                req.marker
                and req.marker.evaluate({"extra": name})
                and not (req.marker.evaluate({"extra": ""}))
            ):
                requirements[name].append(str(req).split(";")[0].strip())
    return [Extra(name=n, requirements=requirements[n]) for n in wanted]


def build_record(
    summary: dict,
    manifest: dict,
    pypi: dict,
    conda_name: str | None,
    conda: dict | None = None,
    feedstock: dict | None = None,
    as_of: date | None = None,
) -> PluginRecord:
    """The record for one plugin, from its extended_summary entry, its npe2
    manifest, its PyPI JSON, its conda package name, conda/<name>.json and its
    entry in feedstocks.json (any may be empty). as_of is the day judgements
    like conda_current are made for (today by default)."""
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
    python_versions = sorted(
        {m.group(1) for c in classifiers if (m := PYTHON_CLASSIFIER.fullmatch(c))},
        key=lambda v: int(v.split(".")[1]),
    )

    repository = _repository(info, meta)
    readme = meta.get("description") or info.get("description") or ""
    links = _links(name, info, repository)
    conda_versions = summary.get("conda_versions") or []
    latest_pypi = _newest(pypi_versions, stable=True)
    latest_conda = _newest(conda_versions)
    return PluginRecord(
        name=name,
        pypi_name=summary.get("name") or info.get("name") or name,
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
        conda_versions=conda_versions,
        conda_name=conda_name,
        latest_pypi=latest_pypi,
        latest_conda=latest_conda,
        conda_current=_conda_current(
            pypi, latest_pypi, latest_conda, as_of or date.today()
        ),
        extras=_extras(meta or info),
        conda_feedstock=feedstock.get("name"),
        conda_maintainers=feedstock.get("maintainers") or [],
        conda_teams=feedstock.get("teams") or [],
        releases=_releases(pypi, pypi_versions),
        conda_releases=_conda_releases(conda),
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
        readme_html=render_readme(readme, repository),
        readme=readme,
        readme_content_type=meta.get("description_content_type")
        or info.get("description_content_type"),
    )


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_records(public_dir: Path) -> list[PluginRecord]:
    """A record for every plugin in extended_summary.json, sorted by name."""
    summaries = json.loads((public_dir / "extended_summary.json").read_text())
    conda = _read(public_dir / "conda.json")
    feedstocks = _read(public_dir / "feedstocks.json").get("packages") or {}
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
                _read(public_dir / "conda" / f"{name}.json"),
                feedstocks.get(name),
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
