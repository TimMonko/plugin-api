"""The shape of /api/v1/: what every field is, and where it comes from.

- ``plugins.json``: a list with a ``PluginCard`` for every plugin;
- ``plugins/<name>.json``: the ``PluginRecord`` of one plugin;
- ``status.json``: a ``Status``, about the data as a whole;
- ``schema.json``: the JSON Schema of ``PluginRecord`` (a card is part of it).

docs/v1.md says how the shape may change. tests/test_v1_shape.py compares it
with tests/v1-schema.json, so a change to it always shows in review.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class Extra(BaseModel):
    name: str
    requirements: list[str] = Field(
        description="What the extra adds, with any condition it has, e.g. "
        "'napari<0.6.4; python_version < \"3.11\"'."
    )


class Link(BaseModel):
    label: str
    url: str
    kind: Literal["pypi", "github", "gitlab", "codeberg", "bitbucket", "website"]


class Release(BaseModel):
    version: str
    uploaded: datetime = Field(description="Upload time of its first file, UTC.")
    yanked: bool = Field(description="Whether every file of it is yanked.")
    napari: bool = Field(
        description="Whether it is in pypi_versions: it has the napari classifier "
        "and isn't yanked."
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
    version: str = Field(
        description="Newest release that isn't yanked. A pre-release only if there "
        "is nothing else."
    )
    first_released: date | None = Field(
        description="The earliest upload date in pypi_versions."
    )
    last_updated: date | None = Field(
        description="The latest upload date in pypi_versions, which can be a "
        "pre-release's."
    )
    authors: list[str] = Field(
        description="Author names: the ones in the author field, then any others in "
        "author_email."
    )
    license: str | None = Field(
        description="SPDX license expression if declared, else a short form of "
        "the license field."
    )
    links: list[Link] = Field(
        description=(
            "PyPI, then the repository (kind github, gitlab, codeberg or"
            " bitbucket) if any project URL names one (a source URL first, else"
            " e.g. a bug tracker's; a monorepo package links to its folder), then"
            " the homepage if declared and not the repository."
        )
    )
    plugin_types: list[Literal["reader", "writer", "widget", "sample_data", "theme"]]
    python_versions: list[str] = Field(
        description="The Python versions it says it supports, for showing and "
        "filtering: those its classifiers name and requires_python allows, else "
        "those requires_python allows that were out when it was released."
    )
    requires_python: str | None = Field(
        description='What pip enforces, as declared, e.g. ">=3.10": to check '
        "against the Python someone has."
    )
    operating_systems: list[Literal["Windows", "macOS", "Linux"]] = Field(
        description="What its classifiers say it runs on: all three for "
        '"OS Independent", macOS and Linux for "POSIX" or "Unix". Empty if it '
        "doesn't say."
    )
    reads: list[str] = Field(
        description='Reader filename patterns, as declared, e.g. "*.TIF". napari '
        "matches files against these."
    )
    writes: list[str] = Field(
        description='Writer filename extensions, as declared, e.g. ".tif".'
    )
    read_formats: list[str] = Field(
        description='The file formats in reads, e.g. ".tif": lower case, without '
        "patterns that name no format (a bare *, a folder, a web address)."
    )
    write_formats: list[str] = Field(
        description="The file formats in writes, written the same way."
    )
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
        description="Whether conda-forge has latest_pypi, or is less than 10 days "
        "late: counted from the first release it's missing, not the newest. None if "
        "the plugin isn't on conda-forge."
    )
    extras: list[Extra] = Field(
        description="Optional dependencies a user can install, as plugin[extra]: "
        "provides-extra without the development ones (tests, docs, dev, ...)."
    )


class PluginRecord(PluginCard):
    """Everything about one plugin: plugins/<name>.json."""

    requirements: list[str] = Field(
        description="What a plain install requires: requires-dist without the "
        "requirements of an extra."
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


class Status(BaseModel):
    """About the data as a whole: status.json."""

    data_changed: datetime | None = Field(
        description="When the data last changed, UTC. Null if that isn't known, "
        "as in a local build from a copy of the data."
    )
    last_run: datetime = Field(
        description="When the job last ran and published, UTC. More than "
        "a day old means the job is failing."
    )
    plugins: int = Field(description="How many plugins there are.")


def schema() -> dict:
    """What schema.json holds."""
    return PluginRecord.model_json_schema()
