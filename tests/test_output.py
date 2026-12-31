"""This script runs during fetch and checks the validity of the data.

If it fails, new data will not be pushed to main or released in the API.
here we can add any additional checks to prevent invalid data from being
published.
"""

import json
import logging
import os
import subprocess
from pathlib import Path

import pytest

logger = logging.getLogger(__name__)


PUBLIC = Path(__file__).parent.parent / "public"
MANIFESTS = PUBLIC / "manifest"
# More plugins than this gone at once is our mistake, not their authors'. From
# 2024-02 to 2026-12 the biggest drop between two runs was 2.5%.
MAX_FEWER = 0.10


@pytest.mark.skipif(not (PUBLIC / ".git").exists(), reason="needs the last list")
@pytest.mark.skipif(bool(os.getenv("ALLOW_FEWER_PLUGINS")), reason="told to allow it")
def test_the_list_of_plugins_did_not_shrink():
    """compare the new list with the last one saved in the data repository"""
    last = subprocess.run(
        ["git", "-C", str(PUBLIC), "show", "HEAD:index.json"],
        capture_output=True,
        check=True,
    ).stdout
    before = set(json.loads(last))
    gone = sorted(before - set(json.loads((PUBLIC / "index.json").read_text())))
    assert len(gone) <= MAX_FEWER * len(before), (
        f"{len(gone)} of {len(before)} plugins are gone, such as {gone[:5]}"
    )


@pytest.mark.parametrize(
    "mf_file", filter(lambda f: f != "errors.json", MANIFESTS.glob("*.json"))
)
def test_manifests_are_valid(mf_file):
    """load and verify each manifest"""
    with mf_file.open(encoding="utf-8") as f:
        data = json.load(f)

    assert data["name"], "package has no name"
    assert data["package_metadata"]["version"], "package has no version"
    contributions = data["contributions"]

    if not any(contributions.values()):
        logger.warning(f"⚠️  No contributions in {mf_file.name}")


def _get_summary_packages():
    with (PUBLIC / "extended_summary.json").open() as f:
        data = json.load(f)
    return data


@pytest.mark.parametrize("pkg", _get_summary_packages())
def test_summary_packages_parse_with_npe2(pkg):
    """test each summary package can be parsed into an npe2.PackageMetadata"""
    from npe2 import PackageMetadata

    pkg.pop("display_name", None)  # this is a hack because napari pops this value too
    try:
        PackageMetadata(**pkg)
    except Exception:
        raise AssertionError(f"failed to parse package '{pkg['name']}'")
