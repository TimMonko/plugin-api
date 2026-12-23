"""v1's shape changes only on purpose.

If this fails and the change is meant, check it against "How v1 may change" in
docs/v1.md, then write the new shape down in the same pull request:

    python tests/test_v1_shape.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import models  # noqa: E402

SCHEMA = Path(__file__).parent / "v1-schema.json"


def test_the_record_has_the_shape_written_down():
    assert models.schema() == json.loads(SCHEMA.read_text(encoding="utf-8"))


def test_a_card_is_part_of_the_record():
    assert set(models.PluginCard.model_fields) < set(models.PluginRecord.model_fields)


def test_status_says_when_and_how_many():
    assert set(models.Status.model_fields) == {"data_changed", "last_run", "plugins"}


if __name__ == "__main__":
    SCHEMA.write_text(json.dumps(models.schema(), indent=2) + "\n", encoding="utf-8")
