#!/usr/bin/env python3
"""Check that a candidate deployment answers the API like the current one.

Fetches the same routes from two base URLs and compares them. Run it before
switching DNS, e.g. against a local Worker:

    python scripts/check_parity.py --candidate http://127.0.0.1:8787

Routes checked: every fixed route, and the per-plugin routes for a sample of
plugins, by their normalized name and (manifest, shields) another spelling.
Each answer needs the same status and JSON, sent as JSON that any site can read.

Not every difference is a fault. Each is reported as one of:

- newer: only plugins whose version differs between the two are different, so
  one of them simply has newer data;
- expected: the old API answered 500, for an unknown plugin or another
  spelling, and the candidate gives a 404 or the data;
- FAIL: anything else, with the plugins that differ. Look at these.

It can't check api.napari-hub.org, which only answers there after the switch
(worker/test does). Uses only the standard library.
"""

import argparse
import json
import random
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

USER_AGENT = "plugin-api-parity-check"

FIXED_ROUTES = [
    "/api/plugins",
    "/api/plugins/",
    "/api/extended_summary",
    "/api/conda",
    "/api/conda-map",
    "/api/readers",
    "/index.json",
    "/extended_summary.json",
    "/conda.json",
    "/readers.json",
    "/classifiers.json",
    "/errors.json",
]

UNKNOWN = "not-a-real-plugin-xyz"


class Answer(NamedTuple):
    status: int  # 0 if there was none
    kind: str  # the content type
    cors: bool
    body: object  # parsed JSON, or the start of the text


def without_downloads(entry: dict) -> dict:
    return {key: value for key, value in entry.items() if key != "ndownloads"}


def fetch(url: str) -> Answer:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status, headers, body = response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        status, headers, body = error.code, error.headers, error.read()
    except OSError as error:
        return Answer(0, "", False, f"no answer: {error}")
    try:
        # A download count that moves all the time isn't a difference.
        content = json.loads(body, object_hook=without_downloads)
    except ValueError:
        content = body.decode(errors="replace")[:200]
    cors = headers.get("Access-Control-Allow-Origin") == "*"
    return Answer(status, headers.get_content_type(), cors, content)


def variant(name: str) -> str:
    """A non-normalized spelling of a plugin name: Title_Case with underscores."""
    return name.replace("-", "_").title()


def routes_for(names: list[str], conda_names: set[str]) -> list[tuple[str, str]]:
    """(route, plugin) to check; the plugin is "" for one about all of them."""
    routes = [(route, "") for route in FIXED_ROUTES]
    for name in names:
        paths = [f"/api/manifest/{name}", f"/api/pypi/{name}", f"/api/shields/{name}"]
        paths += [f"/manifest/{name}.json"]
        paths += [f"/api/manifest/{variant(name)}", f"/api/shields/{variant(name)}"]
        if name in conda_names:
            paths += [f"/api/conda/{name}", f"/conda/{name}.json"]
        routes += [(path, name) for path in paths]
    for kind in ("manifest", "pypi", "conda", "shields"):
        routes.append((f"/api/{kind}/{UNKNOWN}", UNKNOWN))
    return routes


def by_key(body: object) -> dict:
    """An answer about many plugins as {name: what it says}."""
    if isinstance(body, list):
        return {entry.get("normalized_name") or entry["name"]: entry for entry in body}
    if isinstance(body, dict) and "active" in body:  # classifiers.json
        return {name: kind for kind in body for name in [*body[kind]]} | body["active"]
    return body if isinstance(body, dict) else {"": body}


def differing(old: object, new: object) -> dict[str, str]:
    """The entries of two answers that differ, with the fields that do."""
    old, new = by_key(old), by_key(new)
    found = {}
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        if a == b:
            continue
        fields = ""
        if isinstance(a, dict) and isinstance(b, dict):
            changed = [f for f in sorted(a.keys() | b.keys()) if a.get(f) != b.get(f)]
            fields = f" ({', '.join(changed)})"
        found[key] = f"{key}{fields}"
    return found


def compare(plugin: str, old: Answer, new: Answer, newer: set[str]) -> tuple[str, str]:
    """(verdict, detail): ok, newer, expected or FAIL."""
    if old.status == 500 and new.status in (200, 404):
        return "expected", f"the old route answered 500, the new one {new.status}"
    if old.status != new.status or not new.status:
        detail = f"status {old.status} -> {new.status}"
        return "FAIL", f"{detail} {old.body if not old.status else ''}".strip()
    # The old API sent some of its JSON as text/plain.
    if isinstance(new.body, (dict, list)) and new.kind != "application/json":
        return "FAIL", f"content type {old.kind} -> {new.kind}"
    if old.cors and not new.cors:
        return "FAIL", "other websites can't read it any more (CORS)"
    if old.body == new.body:
        return "ok", ""
    changed = differing(old.body, new.body)
    detail = "; ".join(list(changed.values())[:5])
    if len(changed) > 5:
        detail += f"; and {len(changed) - 5} more"
    if ({plugin} if plugin else set(changed)) <= newer:
        return "newer", detail
    return "FAIL", detail


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="https://api.napari.org")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--sample", type=int, default=40, help="plugins to check")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    index, new_index, conda_map = (
        fetch(url).body
        for url in (
            args.base + "/api/plugins",
            args.candidate + "/api/plugins",
            args.base + "/api/conda-map",
        )
    )
    if not all(isinstance(body, dict) for body in (index, new_index, conda_map)):
        sys.exit("Couldn't read the list of plugins from both")
    newer = set(differing(index, new_index))
    names = sorted(index)
    random.Random(args.seed).shuffle(names)
    sample = sorted(names[: args.sample])
    routes = routes_for(sample, {k for k, v in conda_map.items() if v})

    def check(item: tuple[str, str]) -> tuple[str, str, str]:
        route, plugin = item
        old, new = fetch(args.base + route), fetch(args.candidate + route)
        return route, *compare(plugin, old, new, newer)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check, routes))

    counts = {"ok": 0, "newer": 0, "expected": 0, "FAIL": 0}
    for route, verdict, detail in results:
        counts[verdict] += 1
        if verdict != "ok":
            print(f"{verdict:8} {route}  {detail}")
    print(
        f"\n{len(results)} routes: {counts['ok']} identical, {counts['newer']} with "
        f"newer data, {counts['expected']} expected differences, {counts['FAIL']} "
        "failures"
    )
    sys.exit(1 if counts["FAIL"] else 0)


if __name__ == "__main__":
    main()
