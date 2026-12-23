import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
pytest.importorskip("msgpack", reason="needs msgpack, zstandard")
import python_releases  # noqa: E402

CALENDAR = {
    "3.12": {"status": "security", "first_release": "2023-10-02"},
    "3.5": {"status": "end-of-life", "first_release": "2015-09-13"},
    "2.7": {"status": "end-of-life", "first_release": "2010-07-03"},
}


def test_each_python_napari_could_run_on(monkeypatch, tmp_path):
    monkeypatch.setattr(python_releases, "get", lambda _: json.dumps(CALENDAR).encode())
    python_releases.update(tmp_path)
    saved = json.loads((tmp_path / "python-releases.json").read_text())
    assert saved == {"3.12": "2023-10-02"}


@pytest.mark.parametrize("answer", [None, b"<html>", b'{"3.12": {}}'])
def test_without_the_calendar_the_last_dates_stay(monkeypatch, tmp_path, answer):
    def get(_):
        if answer is None:
            raise python_releases.FetchError("HTTP 503")
        return answer

    monkeypatch.setattr(python_releases, "get", get)
    (tmp_path / "python-releases.json").write_text('{"3.11": "2022-10-24"}')
    python_releases.update(tmp_path)
    assert (tmp_path / "python-releases.json").read_text() == '{"3.11": "2022-10-24"}'
