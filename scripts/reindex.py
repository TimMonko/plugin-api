"""Build the indexes from the manifests, then add conda-forge and GitHub facts.

Runs after scripts/bigquery.py and scripts/fetch_manifests.py in the update job.
conda-forge comes from scripts/conda_forge.py (sharded repodata, anaconda.org
only for packages that changed).
"""

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import TypedDict

from packaging.utils import canonicalize_name
from packaging.version import Version

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
import conda_forge  # noqa: E402
import feedstocks  # noqa: E402
import python_releases  # noqa: E402

from lib.pyapi import github  # noqa: E402

PluginName = str


class SummaryDict(TypedDict):
    """Structure of dicts in index.json."""

    normalized_name: str
    name: str
    version: str
    display_name: str
    summary: str
    author: str
    license: str
    home_page: str
    project_url: list[str]
    pypi_versions: list[str]
    conda_versions: list[str]


HERE = Path(__file__)
# Path to the public directory in this repo
PUBLIC = HERE.parent.parent / "public"
# index of filename pattern to list of plugin names
READER_INDEX: defaultdict[str, list[PluginName]] = defaultdict(list)
# summary index, used plugin install widget list items
PYPI_INDEX: list["SummaryDict"] = []


if __name__ == "__main__":
    # the classifiers endpoint is populated by scripts/bigquery.py and it
    # contains the list of active versions on PyPI with the napari classifier -
    # we get the available versions from there to include in the summary
    CLASSIFIERS = PUBLIC / "classifiers.json"
    try:
        active_pypi_versions = json.loads(CLASSIFIERS.read_text())["active"]
    except Exception as exc:
        print(
            f"failed to retrieve active PyPI versions from {CLASSIFIERS}",
            file=sys.stderr,
        )
        print(f"{type(exc)}: {exc}", file=sys.stderr)
        active_pypi_versions = {}

    # load each manifest & build the indices (while verifying the manifest)
    for normalized_name, info in active_pypi_versions.items():
        name = info["name"]
        pypi_versions = info["pypi_versions"]

        manifest_file = Path(f"{PUBLIC}/manifest/{normalized_name}.json")
        if not manifest_file.exists():
            print(f"❌ {normalized_name} - no manifest found.")
            continue

        with manifest_file.open(encoding="utf-8") as f:
            data = json.load(f)

        if data.get("visibility", "public") != "public":
            print(f"❌ {normalized_name} - not public.")
            continue

        # create the summary index item
        meta = data["package_metadata"]
        # the license may be null, in which case we check for the presence
        # of a 'license_expression` key in the PyPI info loaded from
        # the pypa warehouse XML-RPC API
        plugin_license = meta["license"]
        if not plugin_license:
            plugin_pypi_json_path = Path(f"{PUBLIC}/pypi/{normalized_name}.json")
            if plugin_pypi_json_path.exists():
                with plugin_pypi_json_path.open() as f:
                    plugin_pypi_json_info = json.load(f)
                    if license_expression := (
                        plugin_pypi_json_info.get("info", {}).get("license_expression")
                    ):
                        plugin_license = license_expression

        PYPI_INDEX.append(
            {
                "normalized_name": normalized_name,
                "name": name,
                "version": meta["version"],
                "display_name": data["display_name"],
                "summary": meta["summary"],
                "author": meta["author"],
                "license": plugin_license,
                "home_page": meta["home_page"],
                "project_url": meta["project_url"],
            }
        )

        # index contributions
        for contrib_type, contribs in data.get("contributions", {}).items():
            if not contribs:
                continue

            if contrib_type == "readers":
                for contrib in contribs:
                    for pattern in contrib["filename_patterns"]:
                        READER_INDEX[pattern].append(normalized_name)

    # sort things
    READER_INDEX = {  # type: ignore
        # sort reader index by filename pattern and sort the list of plugins
        # that provide each filename pattern
        k: sorted(v, key=str.lower)
        for k, v in sorted(READER_INDEX.items())
    }

    EXTENDED_SUMMARY = [
        {
            **pkg,
            "pypi_versions":
            # pypi versions are sorted before writing to classifiers.json
            active_pypi_versions.get(pkg["normalized_name"], {}).get(
                "pypi_versions", []
            ),
        }
        for pkg in PYPI_INDEX
    ]

    # now check conda for each package and write data to public/conda/{package}.json
    if not os.getenv("SKIP_CONDA"):
        # output directory for conda info
        CONDA = PUBLIC / "conda"
        CONDA.mkdir(exist_ok=True)

        # conda summary, mapping from pypi package name to conda channel/name
        CONDA_INDEX: dict[str, str] = {}

        data = conda_forge.fetch([i["name"] for i in PYPI_INDEX], PUBLIC)
        for package_name, info in data.items():
            normalized_name = canonicalize_name(package_name)
            CONDA_INDEX[normalized_name] = info.get("full_name")
            if not info:
                continue
            (CONDA / f"{normalized_name}.json").write_text(json.dumps(info, indent=2))

        # write summary map of pypi package name to conda channel/name
        (PUBLIC / "conda.json").write_text(json.dumps(CONDA_INDEX, indent=2))

        # anaconda.org doesn't know who maintains a package: for the v1 record
        feedstocks.update(CONDA_INDEX, PUBLIC)

        # update the main index (summary) with the conda versions, without the
        # ones conda-forge marked broken; sort as in scripts/bigquery.py
        for pkg in EXTENDED_SUMMARY:
            versions = conda_forge.installable_versions(data.get(pkg["name"], {}))
            pkg["conda_versions"] = sorted(versions, key=Version, reverse=True)

    # write out data to public locations
    (PUBLIC / "extended_summary.json").write_text(
        json.dumps(EXTENDED_SUMMARY, indent=2)
    )
    (PUBLIC / "readers.json").write_text(json.dumps(READER_INDEX))
    (PUBLIC / "index.json").write_text(
        json.dumps({x["normalized_name"]: x["version"] for x in PYPI_INDEX}, indent=2)
    )

    # for the v1 record: which Pythons a plugin could have been tried with
    python_releases.update(PUBLIC)

    github.fetch_all_github_info()
