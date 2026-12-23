"""Find all napari plugins on PyPI and write their status to classifiers.json.

Candidate packages and versions come from the public PyPI BigQuery dataset
(`bigquery-public-data.pypi.distribution_metadata`). Each package is then checked
against the PyPI JSON API, which is authoritative for whether the package still
exists, which versions are yanked, and whether the latest release still has the
napari classifier.

The query is incremental. The table prunes on upload_time, so asking only for
files uploaded since the last run reads ~50 MB instead of ~8 GB (checked
2026-12-22). Candidates found so far are kept in bigquery.json with the time of
the query; each run adds the files uploaded since then, with OVERLAP to spare.
A full query runs when there is no bigquery.json, once it is FULL_EVERY old, or
when BIGQUERY_FULL is set.

Requires Google Cloud credentials, e.g. via GOOGLE_APPLICATION_CREDENTIALS.
"""

import json
import os
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from google.cloud import bigquery
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

PUBLIC = Path(__file__).parent.parent / "public"
PYPI_DIR = PUBLIC / "pypi"
DENYLIST = Path(__file__).parent.parent / "denylist.toml"
STATE = PUBLIC / "bigquery.json"
# PyPI's ETag for each package's JSON, as last fetched: sent back, PyPI answers
# 304 Not Modified for a package that hasn't changed, and the saved copy is used.
ETAGS = PUBLIC / "etags.json"
FULL_EVERY = timedelta(days=7)
# A run that finds nothing new leaves bigquery.json alone, so it makes no
# commit in the data repository, unless the file is older than this.
SAVE_EVERY = timedelta(days=1)
# BigQuery's copy of PyPI runs about an hour behind; a missed day or two of
# runs is covered as well.
OVERLAP = timedelta(days=2)
CLASSIFIER = "Framework :: napari"
# fail the run, rather than publish a stale index, if more packages than this
# could not be fetched from PyPI
MAX_STALE_FRACTION = 0.05
# fail it as well if a full query no longer finds more packages than this: its
# answer replaces the list, and packages don't leave BigQuery
MAX_LOST_FRACTION = 0.05
QUERY = """
SELECT
  name,
  ARRAY_AGG(DISTINCT version) AS versions
FROM `bigquery-public-data.pypi.distribution_metadata`
WHERE @classifier IN UNNEST(classifiers) {since}
GROUP BY name
"""
SINCE = "AND upload_time > @since"


def _sorted_versions(versions) -> list[str]:
    """De-dupe and sort versions in descending order, dropping unparseable ones."""
    valid = []
    for version in set(versions):
        if version is None:
            # ARRAY_AGG from bigquery can include NULLs
            continue
        try:
            Version(version)
        except InvalidVersion:
            print(f"  ⚠️ skipping invalid version {version!r}", file=sys.stderr)
            continue
        valid.append(version)
    # 1 and 1.0 are the same version: the text decides, so the order never changes
    return sorted(valid, key=lambda v: (Version(v), v), reverse=True)


def _query(classifier: str, since: datetime | None) -> dict[str, set[str]]:
    """Packages with the classifier, and their versions, from BigQuery: all of
    them, or only files uploaded after ``since``. Keyed by normalized name."""
    params = [bigquery.ScalarQueryParameter("classifier", "STRING", classifier)]
    if since is not None:
        params.append(bigquery.ScalarQueryParameter("since", "TIMESTAMP", since))
    sql = QUERY.format(since=SINCE if since is not None else "")
    job = bigquery.Client().query(
        sql, job_config=bigquery.QueryJobConfig(query_parameters=params)
    )
    rows = job.result()
    print(f"BigQuery: {(job.total_bytes_billed or 0) / 1e9:.3f} GB billed")

    # the same project may appear under differently-cased/punctuated names
    # across releases, so merge versions by normalized name
    package_versions: dict[str, set[str]] = {}
    for name, versions in rows:
        package_versions.setdefault(canonicalize_name(name), set()).update(versions)
    return package_versions


def _plan(state: dict | None, now: datetime, force_full: bool = False):
    """What to ask BigQuery: None for a full query, else the time to ask from."""
    if force_full or not state:
        return None
    if now - datetime.fromisoformat(state["full"]) >= FULL_EVERY:
        return None
    return datetime.fromisoformat(state["queried"]) - OVERLAP


def _merge(state: dict | None, found: dict[str, set[str]], since, now) -> dict:
    """The new bigquery.json: what a full query found, or the last state plus
    what an incremental one found."""
    packages = (
        {}
        if since is None
        else {name: set(versions) for name, versions in state["packages"].items()}
    )
    for name, versions in found.items():
        packages.setdefault(name, set()).update(versions)
    return {
        "queried": now.isoformat(),
        "full": now.isoformat() if since is None else state["full"],
        "packages": {
            name: _sorted_versions(versions)
            for name, versions in sorted(packages.items())
        },
    }


def _check_lost(state: dict | None, found: dict[str, set[str]]) -> None:
    """Stop if a full query misses too many of the packages known so far.
    ALLOW_FEWER_PLUGINS accepts its answer as it is."""
    if not state or os.getenv("ALLOW_FEWER_PLUGINS"):
        return
    known = state["packages"]
    lost = sorted(known.keys() - found.keys())
    if len(lost) > MAX_LOST_FRACTION * len(known):
        raise RuntimeError(
            f"BigQuery no longer finds {len(lost)} of {len(known)} packages, such "
            f"as {', '.join(lost[:5])}; keeping the last list"
        )


def _worth_saving(old: dict | None, new: dict) -> bool:
    """Whether the new bigquery.json says more than a later query time."""
    if old is None or old["packages"] != new["packages"] or old["full"] != new["full"]:
        return True
    age = datetime.fromisoformat(new["queried"]) - datetime.fromisoformat(
        old["queried"]
    )
    return age >= SAVE_EVERY


def _find_by_classifier(classifier: str) -> tuple[dict[str, list[str]], dict]:
    """All packages with the classifier and their versions, sorted newest
    first, plus the bigquery.json to save once the run succeeds."""
    state = json.loads(STATE.read_text()) if STATE.exists() else None
    now = datetime.now(UTC)
    since = _plan(state, now, force_full=bool(os.getenv("BIGQUERY_FULL")))
    print("BigQuery: full query" if since is None else f"BigQuery: files since {since}")
    found = _query(classifier, since)
    if since is None:
        _check_lost(state, found)
    new_state = _merge(state, found, since, now)
    return new_state["packages"], new_state


def _previous_package_info(normalized_name: str) -> dict | None:
    """The package's PyPI JSON from the last successful run, if there is one."""
    path = PYPI_DIR / f"{normalized_name}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def _was_deleted(normalized_name: str) -> bool:
    """Whether the last run found it deleted: its old JSON is still there, but
    mustn't bring it back."""
    path = PUBLIC / "classifiers.json"
    return path.exists() and normalized_name in json.loads(path.read_text())["deleted"]


def _fetch_package_info(
    normalized_name: str, etags: dict[str, str], attempts: int = 4
) -> tuple[str, dict | None, bool]:
    """Fetch a package's PyPI JSON, as (name, info, fresh).

    Network errors and HTTP 5xx are retried. If PyPI still can't be reached,
    the copy saved by the last run is used instead (fresh is False), so one
    bad request doesn't stop the index. A 404 returns {}: the package is gone.
    With a known ETag, an unchanged package costs a 304 and the saved copy.
    """
    url = f"https://pypi.org/pypi/{normalized_name}/json"
    saved = PYPI_DIR / f"{normalized_name}.json"
    headers = {}
    if normalized_name in etags and saved.exists():
        headers["If-None-Match"] = etags[normalized_name]
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(Request(url, headers=headers), timeout=30) as f:
                info = json.load(f)
                etag = f.headers.get("ETag")
        except HTTPError as e:
            if e.code == 304:
                return normalized_name, _previous_package_info(normalized_name), True
            if e.code == 404:
                etags.pop(normalized_name, None)
                return normalized_name, {}, True
            error = f"HTTP {e.code}"
            if e.code < 500:
                break
        except (URLError, OSError, HTTPException, ValueError) as e:
            # dropped connections, timeouts, SSL errors and answers cut short
            # or not JSON are transient
            error = str(e)
        else:
            saved.write_text(json.dumps(info, indent=2))
            if etag:
                etags[normalized_name] = etag
            return normalized_name, info, True
        if attempt < attempts:
            print(f"  ↻ retrying {normalized_name}: {error}", file=sys.stderr)
            time.sleep(2**attempt)
    print(f"  ⚠️ {error} fetching {normalized_name}", file=sys.stderr)
    if _was_deleted(normalized_name):
        return normalized_name, {}, False
    return normalized_name, _previous_package_info(normalized_name), False


def _prune_yanked_versions(info, versions):
    releases = info["releases"] if info else {}
    return [
        version
        for version in versions
        if version in releases and not all(dist["yanked"] for dist in releases[version])
    ]


def _is_denied(info, denied_users) -> bool:
    """Whether any PyPI owner of the package is a denied user."""
    roles = (info.get("ownership") or {}).get("roles") or []
    return any((role.get("user") or "").lower() in denied_users for role in roles)


def main():
    PYPI_DIR.mkdir(exist_ok=True, parents=True)
    denylist = tomllib.loads(DENYLIST.read_text(encoding="utf-8"))
    denied_users = {user.lower() for user in denylist["users"]}
    all_packages_with_classifier, state = _find_by_classifier(CLASSIFIER)
    if not all_packages_with_classifier:
        # never overwrite classifiers.json with an empty index
        raise RuntimeError(f"BigQuery returned no packages with {CLASSIFIER!r}")

    active = {}
    withdrawn = {}
    deleted = {}
    denied = {}
    etags = json.loads(ETAGS.read_text()) if ETAGS.exists() else {}

    with ThreadPoolExecutor() as pool:
        icon = {
            "active": "✅",
            "withdrawn": "🔵",
            "deleted": "❌",
            "denied": "⛔",
            "error": "⚠️",
        }
        stale = []
        for normalized_name, info, fresh in pool.map(
            lambda name: _fetch_package_info(name, etags),
            all_packages_with_classifier,
        ):
            if not fresh:
                stale.append(normalized_name)
            if info is None:
                print(f"{icon['error']} {normalized_name} (could not fetch info)")
                continue
            if not fresh:
                print(f"{icon['error']} {normalized_name} (using the last run's info)")

            status = "active"
            versions = _prune_yanked_versions(
                info, all_packages_with_classifier[normalized_name]
            )

            if not versions:
                deleted[normalized_name] = versions
                status = "deleted"

            if status == "active" and _is_denied(info, denied_users):
                denied[normalized_name] = versions
                status = "denied"

            if status == "active" and CLASSIFIER not in info["info"].get(
                "classifiers", []
            ):
                withdrawn[normalized_name] = versions
                status = "withdrawn"

            if status == "active":
                active[normalized_name] = {
                    "name": info["info"]["name"],
                    "pypi_versions": versions,
                }

            print(f"{icon[status]} {normalized_name}")

    if len(stale) > MAX_STALE_FRACTION * len(all_packages_with_classifier):
        raise RuntimeError(
            f"Could not fetch {len(stale)} of {len(all_packages_with_classifier)} "
            "packages from PyPI; not writing classifiers.json"
        )
    if stale:
        print(f"⚠️ could not fetch from PyPI: {', '.join(sorted(stale))}")

    # sort by normalized name
    output = {
        "active": dict(sorted(active.items())),
        "withdrawn": dict(sorted(withdrawn.items())),
        "deleted": dict(sorted(deleted.items())),
        "denied": dict(sorted(denied.items())),
    }
    (PUBLIC / "classifiers.json").write_text(json.dumps(output, indent=2))
    if _worth_saving(json.loads(STATE.read_text()) if STATE.exists() else None, state):
        STATE.write_text(json.dumps(state, indent=2))
    ETAGS.write_text(json.dumps(dict(sorted(etags.items())), indent=2))


if __name__ == "__main__":
    main()
