import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
pytest.importorskip("gql", reason="needs gql")
from lib.pyapi import github  # noqa: E402

NOW = datetime(2026, 12, 22, 6, tzinfo=UTC)


def test_every_plugin_is_asked_about_first_and_then_once_a_day():
    names, state = github.plugins_to_fetch(["b", "a"], None, NOW)
    assert names == ["b", "a"]
    assert state == {"fetched": NOW.isoformat(), "plugins": ["a", "b"]}
    tomorrow = NOW + timedelta(days=1)
    names, later = github.plugins_to_fetch(["b", "a"], state, tomorrow)
    assert names == ["b", "a"]
    assert later["fetched"] == tomorrow.isoformat()


def test_only_new_plugins_are_asked_about_in_between():
    _, state = github.plugins_to_fetch(["a"], None, NOW)
    soon = NOW + timedelta(hours=2)
    assert github.plugins_to_fetch(["a"], state, soon) == ([], state)
    names, later = github.plugins_to_fetch(["a", "b"], state, soon)
    assert names == ["b"]
    assert later == {"fetched": NOW.isoformat(), "plugins": ["a", "b"]}


def test_a_plugin_that_failed_is_asked_about_again(tmp_path, monkeypatch):
    asked = []

    def summary(name):
        asked.append(name)
        if name == "down":
            raise OSError("connection reset")
        raise ValueError("no github repo")

    monkeypatch.setattr(github, "FETCHED", tmp_path / "github-fetched.json")
    monkeypatch.setattr(github, "active_plugins", lambda: ["down", "no-repo"])
    monkeypatch.setattr(github, "repo_summary", summary)
    monkeypatch.setattr(
        github, "org_repo", lambda name: ("o", "r") if name == "down" else None
    )
    github.fetch_all_github_info()
    github.fetch_all_github_info()
    assert sorted(asked) == ["down", "down", "no-repo"]
