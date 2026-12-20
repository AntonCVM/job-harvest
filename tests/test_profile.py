"""The profile is kept apart from the engine: what belongs to each person is not in config.toml."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from harvest import config as cfgmod
from harvest.cli import main

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "profile.example"


def test_without_a_profile_it_says_how_to_start(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as e:
        cfgmod.load(profile=tmp_path / "does-not-exist")
    assert "mkdir -p" in str(e.value) and "cp profile.example/*" in str(e.value)


def test_the_engine_carries_nothing_personal() -> None:
    raw = tomllib.loads((ROOT / "config.toml").read_text())
    assert not {"filter", "mapatic", "search", "criteria"} & set(raw)
    assert "categories" not in raw.get("forms", {})
    assert "languages" not in raw.get("forms", {})
    assert "cv" not in raw["events"]["signal"].get("values", {})


def test_the_profile_fills_what_the_engine_leaves_open(tmp_path: Path) -> None:
    (tmp_path / "profile.toml").write_text(
        '[search]\nmailbox = "a@example.com"\ncontact = "test contact"\n'
        '[forms]\ncategories = ["one", "two"]\nlanguages = ["es", "en"]\n'
        '[criteria.stack]\nfor = "x"\n'
    )
    cfg = cfgmod.load(profile=tmp_path)
    assert cfg.profile.mailbox == "a@example.com"
    assert cfg.http.user_agent == "job-harvest/0.1 (test contact)"
    assert cfg.company_events["signal"].values["cv"] == ["one", "two"]
    assert cfg.profile.criteria == {"stack": {"for": "x"}}
    assert cfg.forms.languages == ["es", "en"]


def test_without_contact_the_user_agent_goes_bare(tmp_path: Path) -> None:
    (tmp_path / "profile.toml").write_text("")
    cfg = cfgmod.load(profile=tmp_path)
    assert cfg.http.user_agent == "job-harvest/0.1"
    assert cfg.forms.languages == ["en"]


def test_a_criterion_outside_the_catalog_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "profile.toml").write_text('[criteria.made-up]\nfor = "x"\n')
    with pytest.raises(ValueError, match="made-up"):
        cfgmod.load(profile=tmp_path)


def test_the_template_covers_every_criterion_in_the_catalog() -> None:
    cfg = cfgmod.load(profile=TEMPLATE)
    assert set(cfg.profile.criteria) == set(cfg.company_events["signal"].values["criterion"])


def test_harvest_profile_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["profile", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["mailbox"] == "your-mail@example.com"
    assert data["categories"] == ["backend", "data"]
    assert set(data["criteria"]) >= {"stack", "work-mode"}
    assert set(data["mail"]) == {"open", "close", "status", "notmuch"}
