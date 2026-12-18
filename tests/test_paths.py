"""Profile and data live outside the repo: the variable rules, else XDG, else ~/.config and
~/.local/share. And `harvest paths` answers even when the profile is missing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harvest import config as cfgmod
from harvest.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for v in ("HARVEST_CONFIG", "HARVEST_DATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    return tmp_path


def test_with_nothing_set_they_go_to_config_and_local_share(env: Path) -> None:
    assert cfgmod.config_dir() == env / "home" / ".config" / "job-harvest"
    assert cfgmod.data_dir() == env / "home" / ".local" / "share" / "job-harvest"


def test_xdg_rules_over_home(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(env / "dat"))
    assert cfgmod.config_dir() == env / "cfg" / "job-harvest"
    assert cfgmod.data_dir() == env / "dat" / "job-harvest"


def test_the_own_variable_rules_over_xdg(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(env / "dat"))
    monkeypatch.setenv("HARVEST_CONFIG", str(env / "my-profile"))
    monkeypatch.setenv("HARVEST_DATA", "~/JobHarvest")
    assert cfgmod.config_dir() == env / "my-profile"
    assert cfgmod.data_dir() == Path("~/JobHarvest").expanduser()


def test_an_empty_variable_is_as_if_unset(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARVEST_DATA", "  ")
    assert cfgmod.data_dir() == env / "home" / ".local" / "share" / "job-harvest"


def test_nothing_lands_inside_the_repo() -> None:
    for d in (cfgmod.PROFILE_DIR, cfgmod.DATA, cfgmod.NOTES):
        assert d == ROOT / "profile.example" or not d.is_relative_to(ROOT)
    assert cfgmod.POSTINGS.parent == cfgmod.NOTES


def test_paths_answers_without_a_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cfgmod, "PROFILE_DIR", tmp_path / "empty")
    assert main(["paths", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["config"] == str(tmp_path / "empty")
    assert data["notes"] == str(cfgmod.DATA / "notes")


def test_company_notes_sit_next_to_posting_notes() -> None:
    from harvest import company_notes as cn

    assert cn.COMPANIES == cfgmod.NOTES / "companies"
