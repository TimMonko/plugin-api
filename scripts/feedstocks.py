"""The conda-forge feedstock of every plugin, and who maintains it.

anaconda.org doesn't know either, so they come from conda-forge's own data:
which feedstock builds a package (feedstock-outputs), and each recipe as the
conda-forge bot parsed it. Kept in feedstocks.json, which only the v1 record
reads (scripts/records.py): v0's files stay as they are.
"""

import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from conda_forge import FetchError, get

# conda-forge package name -> names of the feedstocks that build it
OUTPUTS = "https://raw.githubusercontent.com/conda-forge/feedstock-outputs/single-file/feedstock-outputs.json"
# recipes as parsed by the conda-forge bot, one file per feedstock
ATTRS = "https://raw.githubusercontent.com/conda-forge/conda-forge-bot-data-node_attrs/main/{path}"
# Maintainers rarely change. Under a day, so a daily refresh doesn't slip.
REFRESH_EVERY = timedelta(hours=23)


def feedstock(name: str) -> dict:
    """A feedstock's name and its recipe's maintainers; teams are listed as
    "org/team", e.g. "conda-forge/napari"."""
    # the bot spreads its files over folders named after the file name's hash
    file_name = f"{name}.json"
    shard = hashlib.sha1(file_name.encode()).hexdigest()[:5]
    attrs = json.loads(get(ATTRS.format(path="/".join([*shard, file_name]))))
    listed = attrs["meta_yaml"]["extra"]["recipe-maintainers"]
    return {
        "name": name,
        "maintainers": sorted((m for m in listed if "/" not in m), key=str.lower),
        "teams": sorted((m for m in listed if "/" in m), key=str.lower),
    }


def update(conda_index: dict[str, str | None], public: Path) -> None:
    """Write feedstocks.json for the plugins in conda.json: all of them once a
    day, new ones on every run. One that can't be fetched keeps what it had."""
    file = public / "feedstocks.json"
    state = json.loads(file.read_text()) if file.exists() else {}
    now = datetime.now(UTC)
    refreshed = state.get("refreshed")
    saved: dict[str, dict] = state.get("packages", {})
    on_conda = {name: full for name, full in conda_index.items() if full}
    if refreshed is None or now - datetime.fromisoformat(refreshed) >= REFRESH_EVERY:
        wanted, refreshed = on_conda, now.isoformat()
    else:
        wanted = {n: full for n, full in on_conda.items() if n not in saved}

    found: dict[str, dict] = {}
    if wanted:
        try:
            outputs = json.loads(get(OUTPUTS))
        except (FetchError, FileNotFoundError, ValueError) as e:
            print(f"  ⚠️ {e}; keeping the last run's feedstocks", file=sys.stderr)
            return

        def one(item: tuple[str, str]) -> tuple[str, dict | None]:
            name, full_name = item
            try:
                return name, feedstock(outputs[full_name.split("/")[-1]][0])
            except (
                FetchError,
                FileNotFoundError,
                LookupError,
                TypeError,
                ValueError,
            ) as e:
                print(f"  ⚠️ {name} feedstock: {e!r}", file=sys.stderr)
                return name, None

        with ThreadPoolExecutor() as pool:
            found = {n: f for n, f in pool.map(one, wanted.items()) if f}
        print(f"feedstocks: {len(found)} of {len(wanted)} fetched")

    packages = {n: found.get(n) or saved.get(n) for n in sorted(on_conda)}
    packages = {n: f for n, f in packages.items() if f}
    file.write_text(
        json.dumps({"refreshed": refreshed, "packages": packages}, indent=2)
    )
