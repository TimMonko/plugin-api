"""Which plugins are on conda-forge, and their anaconda.org data, fetched lightly.

conda-forge publishes a sharded index per platform (CEP 16):
``repodata_shards.msgpack.zst`` maps every package name to the sha256 of its
shard, a small file with that package's records from the patched repodata. So:

- the shard indexes (~3 MB for the five platforms) say which names exist, so
  no name is guessed against anaconda.org;
- a package's shard hashes change only when its files do, so anaconda.org is
  asked again only about packages that changed since the last run
  (conda-shards.json keeps the hashes), and about every package once every
  REFRESH_EVERY, which keeps its total download count current;
- a changed package's shards give the patched ``depends`` and ``constrains``
  of each file, which anaconda.org's own copy lacks.

This replaces downloading and parsing the full repodata of every platform
(~216 MB compressed, checked 2026-12-22) with conda.
"""

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import msgpack
import zstandard

CHANNEL = "https://conda.anaconda.org/conda-forge"
SUBDIRS = ("noarch", "linux-64", "osx-64", "osx-arm64", "win-64")
REFRESH_EVERY = timedelta(days=7)
ANACONDA_ORG = "https://api.anaconda.org/package/conda-forge/{package}"
HEADERS = {"User-Agent": "plugin-api (https://github.com/napari/plugin-api)"}
# Where each platform's shards are, from its index's shards_base_url.
SHARD_BASE: dict[str, str] = {}


class FetchError(Exception):
    pass


def get(url: str, attempts: int = 4) -> bytes:
    """GET with retries for dropped connections and 5xx. A 404 raises
    FileNotFoundError; anything else that keeps failing raises FetchError."""
    error = ""
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(Request(url, headers=HEADERS), timeout=60) as f:
                return f.read()
        except HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(url) from e
            error = f"HTTP {e.code}"
            if e.code < 500 and e.code != 429:
                break
        except (URLError, OSError, HTTPException) as e:
            error = str(e)
        if attempt < attempts:
            print(f"  ↻ retrying {url}: {error}", file=sys.stderr)
            time.sleep(2**attempt)
    raise FetchError(f"{error} fetching {url}")


def _unpack(data: bytes):
    return msgpack.unpackb(
        zstandard.ZstdDecompressor().decompress(data, max_output_size=1 << 30)
    )


def shard_indexes() -> dict[str, dict[str, str]]:
    """{subdir: {package name: shard sha256 (hex)}} for every platform."""

    def one(subdir):
        url = f"{CHANNEL}/{subdir}/repodata_shards.msgpack.zst"
        index = _unpack(get(url))
        SHARD_BASE[subdir] = urljoin(url, index["info"].get("shards_base_url") or "./")
        return subdir, {name: sha.hex() for name, sha in index["shards"].items()}

    with ThreadPoolExecutor() as pool:
        return dict(pool.map(one, SUBDIRS))


def hashes_by_package(indexes: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """{package name: {subdir: shard sha256}}, for packages on any platform."""
    by_package: dict[str, dict[str, str]] = {}
    for subdir, shards in indexes.items():
        for name, sha in shards.items():
            by_package.setdefault(name, {})[subdir] = sha
    return by_package


def _normname(name: str, delim: str = "-") -> str:
    """replace underscores and dots by `delim` and change to lowercase."""
    return re.sub(r"[-_.]+", delim, name).lower()


def conda_name(pypi_name: str, on_conda_forge) -> str | None:
    """The conda-forge name of a PyPI package, tried as the old lookup did: as
    spelled, then lower case with dashes, then lower case with underscores."""
    for name in (pypi_name, _normname(pypi_name), _normname(pypi_name, "_")):
        if name in on_conda_forge:
            return name
    return None


def shard_records(subdir: str, sha: str) -> dict[str, dict]:
    """{"<subdir>/<filename>": record} from one package's shard."""
    base = SHARD_BASE.get(subdir, f"{CHANNEL}/{subdir}/")
    shard = _unpack(get(f"{base}{sha}.msgpack.zst"))
    records = {**shard.get("packages", {}), **shard.get("packages.conda", {})}
    return {f"{subdir}/{fn}": record for fn, record in records.items()}


def anaconda_org(name: str, hashes: dict[str, str]) -> dict:
    """A package's anaconda.org data, as reindex.py has always written it, with
    each file's depends and constrains from the patched repodata."""
    data = json.loads(get(ANACONDA_ORG.format(package=name)))
    records: dict[str, dict] = {}
    for subdir, sha in hashes.items():
        records.update(shard_records(subdir, sha))
    files = []
    for file in data["files"]:
        # dependencies are available in a more useful way under `attrs`
        file.pop("dependencies", None)
        # ndownloads makes for an unnecessarily noisy git history
        file.pop("ndownloads", None)
        if record := records.get(file["basename"]):
            file["attrs"]["depends"] = list(record.get("depends", []))
            file["attrs"]["constrains"] = list(record.get("constrains", []))
        files.append(file)
    data["files"] = files
    data["builds"] = sorted(data["builds"])
    data["conda_platforms"] = sorted(data["conda_platforms"])
    return data


def installable_versions(info: dict) -> set[str]:
    """The versions with at least one file not labelled broken, which is what
    conda can install. ``files`` can hold files that are not in the channel, so
    only what ``versions`` lists counts."""
    working = {
        file["version"]
        for file in info.get("files", [])
        if "broken" not in (file.get("labels") or [])
    }
    return working.intersection(info.get("versions", []))


def fetch(pypi_names: list[str], public: Path) -> dict[str, dict]:
    """{pypi name: anaconda.org data, or {} if not on conda-forge}.

    A package whose shards haven't changed since the last run keeps its saved
    conda/<name>.json; so does one anaconda.org can't serve right now.
    """
    from packaging.utils import canonicalize_name

    state_file = public / "conda-shards.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    now = datetime.now(UTC)
    refreshed = state.get("refreshed")
    if refreshed is None or now - datetime.fromisoformat(refreshed) >= REFRESH_EVERY:
        print("conda: asking anaconda.org about every package")
        old_hashes, refreshed = {}, now.isoformat()
    else:
        old_hashes = state["packages"]
    hashes = hashes_by_package(shard_indexes())
    names = {pypi: conda_name(pypi, hashes) for pypi in pypi_names}
    failed: set[str] = set()

    def one(pypi: str) -> tuple[str, dict]:
        name = names[pypi]
        if name is None:
            return pypi, {}
        saved = public / "conda" / f"{canonicalize_name(pypi)}.json"
        if old_hashes.get(name) == hashes[name] and saved.exists():
            return pypi, json.loads(saved.read_text())
        try:
            print(f"conda {name} changed: fetching")
            return pypi, anaconda_org(name, hashes[name])
        # ValueError: an answer that isn't JSON, such as an error page.
        except (FetchError, FileNotFoundError, ValueError) as e:
            print(f"  ⚠️ {name}: {e}; keeping the last run's copy", file=sys.stderr)
            failed.add(name)
            return pypi, json.loads(saved.read_text()) if saved.exists() else {}

    with ThreadPoolExecutor(8) as pool:
        result = dict(pool.map(one, pypi_names))
    # A package that couldn't be fetched keeps its old hashes, so the next run
    # asks again.
    kept = {
        n: old_hashes[n] if n in failed else hashes[n]
        for n in names.values()
        if n is not None and (n not in failed or n in old_hashes)
    }
    state_file.write_text(
        json.dumps(
            {"refreshed": refreshed, "packages": dict(sorted(kept.items()))}, indent=2
        )
    )
    return result
