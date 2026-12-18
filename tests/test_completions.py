"""That completions/harvest.fish does not fall behind the CLI.

What changes with use (events, sources, notes) the file asks for live. What is written in it
—subcommands, options, the closed values of `choices`— is compared here with the argparse
tree: adding an option without its Tab makes the test fail.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from harvest.cli import parser

FISH = Path(__file__).resolve().parents[1] / "completions" / "harvest.fish"
TEXT = FISH.read_text()
# What the file offers as values: the arguments of every `-a`.
VALUES = " ".join(
    m.group(1) or m.group(2) or m.group(3)
    for m in re.finditer(r"-a\s+(?:'([^']*)'|\"([^\"]*)\"|(\S+))", TEXT)
)


def _tree(
    p: argparse.ArgumentParser, path: str = "harvest"
) -> Iterator[tuple[str, argparse.ArgumentParser]]:
    yield path, p
    for a in p._actions:
        if isinstance(a, argparse._SubParsersAction):
            for name, sub in a.choices.items():
                yield from _tree(sub, f"{path} {name}")


TREE = list(_tree(parser()))


def _word(w: str, text: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text) is not None


@pytest.mark.parametrize("path,p", TREE, ids=[r for r, _ in TREE])
def test_every_option_has_its_tab(path: str, p: argparse.ArgumentParser) -> None:
    for a in p._actions:
        for opt in a.option_strings:
            if opt.startswith("--"):
                assert f"-l {opt[2:]}" in TEXT, f"{path}: {opt} missing from {FISH.name}"
        for value in a.choices or () if not isinstance(a, argparse._SubParsersAction) else ():
            assert _word(str(value), VALUES), f'{path}: value "{value}" missing'


@pytest.mark.parametrize("path,p", TREE, ids=[r for r, _ in TREE])
def test_every_subcommand_has_its_tab(path: str, p: argparse.ArgumentParser) -> None:
    for a in p._actions:
        if isinstance(a, argparse._SubParsersAction):
            for name in a.choices:
                assert _word(name, VALUES), f'{path}: subcommand "{name}" missing'


@pytest.mark.skipif(shutil.which("fish") is None, reason="without fish there is nothing to check")
def test_syntax_is_valid() -> None:
    r = subprocess.run(["fish", "--no-execute", str(FISH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
