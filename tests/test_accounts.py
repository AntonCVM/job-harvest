"""Accounts: the password reaches the database and the form without ever leaving through output.

`secret-tool`, `busctl` and `dev-browser` are fake scripts on the PATH that record what they
receive; the database is a JSON file.
"""

from __future__ import annotations

import json
import string
from pathlib import Path

import pytest

from harvest import accounts as acc
from harvest.cli import main

SECRET_TOOL = r"""#!/usr/bin/env python3
import json, os, sys
db = os.environ["FAKE_DB"]
items = json.load(open(db)) if os.path.exists(db) else []
cmd, args = sys.argv[1], sys.argv[2:]
if cmd == "store":
    args = [a for a in args if not a.startswith("--")]
    items.append({"attrs": dict(zip(args[::2], args[1::2])), "secret": sys.stdin.read()})
    json.dump(items, open(db, "w"))
    sys.exit(0)
args = [a for a in args if not a.startswith("--")]
want = dict(zip(args[::2], args[1::2]))
hits = [i for i in items if all(i["attrs"].get(k) == v for k, v in want.items())]
if cmd == "lookup":
    if not hits:
        sys.exit(1)
    sys.stdout.write(hits[0]["secret"])
elif cmd == "search":
    for n, i in enumerate(hits):
        print(f"[/org/freedesktop/secrets/collection/x/{n}]")
        print(f"secret = {i['secret']}")
        for k, v in i["attrs"].items():
            print(f"attribute.{k} = {v}")
"""

BUSCTL = r"""#!/bin/sh
case "$6" in
  Collections) echo 'ao 1 "/org/freedesktop/secrets/collection/x"' ;;
  Label) echo "s \"$FAKE_LABEL\"" ;;
  Locked) echo "b $FAKE_LOCKED" ;;
esac
"""

DEV_BROWSER = r"""#!/bin/sh
cat > "$FAKE_SCRIPT"
echo "2 fields filled"
"""


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, text in (
        ("secret-tool", SECRET_TOOL),
        ("busctl", BUSCTL),
        ("dev-browser", DEV_BROWSER),
    ):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("FAKE_DB", str(tmp_path / "db.json"))
    monkeypatch.setenv("FAKE_SCRIPT", str(tmp_path / "script.js"))
    monkeypatch.setenv("FAKE_LABEL", "job-sites")
    monkeypatch.setenv("FAKE_LOCKED", "false")
    monkeypatch.setenv("ACCOUNTS_KDBX", "/x/job-sites.kdbx")
    return tmp_path


def _stored(env: Path) -> list[dict[str, object]]:
    return json.loads((env / "db.json").read_text())  # type: ignore[no-any-return]


def test_generate_meets_the_usual_policies() -> None:
    for _ in range(50):
        pw = acc.generate()
        assert len(pw) == acc.LENGTH
        for cls in (
            string.ascii_lowercase,
            string.ascii_uppercase,
            string.digits,
            acc.SPECIALS,
        ):
            assert any(c in cls for c in pw)
        assert not set(pw) & set("'\"\\` ")


def test_create_stores_without_showing(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(
            [
                "account",
                "create",
                "acme-workday",
                "--url",
                "https://acme.example/login",
                "--user",
                "me@example.com",
            ]
        )
        == 0
    )
    [item] = _stored(env)
    secret = item["secret"]
    assert isinstance(secret, str) and len(secret) == acc.LENGTH
    assert item["attrs"] == {
        "job-harvest": "account",
        "site": "acme-workday",
        "UserName": "me@example.com",
        "URL": "https://acme.example/login",
    }
    assert secret not in capsys.readouterr().out
    # the same site twice does not overwrite
    assert main(["account", "create", "acme-workday", "--url", "u", "--user", "v"]) == 1
    assert len(_stored(env)) == 1


def test_list_without_passwords(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["account", "create", "acme", "--url", "https://a", "--user", "me@example.com"])
    secret = str(_stored(env)[0]["secret"])
    capsys.readouterr()
    assert main(["account", "list", "--json"]) == 0
    out = capsys.readouterr().out
    assert secret not in out
    assert json.loads(out)["accounts"] == [
        {"site": "acme", "user": "me@example.com", "url": "https://a"}
    ]


def test_fill_hands_the_password_only_to_the_browser(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["account", "create", "acme", "--url", "https://a", "--user", "me@example.com"])
    secret = str(_stored(env)[0]["secret"])
    capsys.readouterr()
    assert (
        main(["account", "fill", "acme", "--page", "main", "--field", "#pw", "--field", "#pw2"])
        == 0
    )
    assert secret not in capsys.readouterr().out
    script = (env / "script.js").read_text()
    assert json.dumps(secret) in script and '["#pw", "#pw2"]' in script
    assert 'browser.getPage("main")' in script


def test_what_is_missing_is_explained(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["account", "fill", "nobody", "--page", "p", "--field", "#x", "--json"]) == 1
    assert 'no account "nobody"' in json.loads(capsys.readouterr().out)["error"]
    monkeypatch.setenv("FAKE_LOCKED", "true")
    assert main(["account", "list", "--json"]) == 1
    assert "is locked" in json.loads(capsys.readouterr().out)["error"]
    monkeypatch.setenv("FAKE_LABEL", "other")
    assert main(["account", "list", "--json"]) == 1
    assert "is not exposed" in json.loads(capsys.readouterr().out)["error"]
    monkeypatch.delenv("ACCOUNTS_KDBX")
    assert main(["account", "list", "--json"]) == 1
    assert "ACCOUNTS_KDBX" in json.loads(capsys.readouterr().out)["error"]
