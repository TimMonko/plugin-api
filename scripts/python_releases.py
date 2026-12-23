"""When each Python came out, from Python's own release calendar.

Kept in python-releases.json, which only the v1 record reads
(scripts/installing.py). A Python that isn't out yet is in it too, with its
planned date.
"""

import json
import sys
from pathlib import Path

from conda_forge import FetchError, get

# the data behind https://devguide.python.org/versions/
CALENDAR = "https://peps.python.org/api/release-cycle.json"
OLDEST = 6  # napari has always needed Python 3.6 or newer


def update(public: Path) -> None:
    """Write python-releases.json: {"3.12": "2023-10-02", ...}. If the calendar
    can't be read, the last run's file stays."""
    try:
        calendar = json.loads(get(CALENDAR))
        found = {
            python: about["first_release"]
            for python, about in calendar.items()
            if python.startswith("3.") and int(python[2:]) >= OLDEST
        }
    except (FetchError, FileNotFoundError, LookupError, TypeError, ValueError) as e:
        print(f"  ⚠️ {e!r}; keeping the last run's Python dates", file=sys.stderr)
        return
    file = public / "python-releases.json"
    file.write_text(json.dumps(dict(sorted(found.items())), indent=2))
