"""The one thing about `.envrc` nothing else checks: that `require_allowed` comes first.

Which files it requires and whether they exist is verified by direnv on entering the directory,
better and earlier; repeating it here would be a second copy of the same rule. Nobody checks the
order, and it is what turns the warning into a block: an `.envrc` runs top to bottom, so
whatever comes before the check has already run when direnv says "requires approval". This
project was born with the two lines the other way round, which is why the test exists.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_require_allowed_comes_before_use_flake() -> None:
    lines = [ln.split("#")[0].strip() for ln in (ROOT / ".envrc").read_text().splitlines()]
    order = [ln for ln in lines if ln.startswith(("require_allowed", "use flake"))]
    assert order and order[0].startswith("require_allowed"), f"order in .envrc: {order}"
