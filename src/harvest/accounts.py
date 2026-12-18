"""Accounts on job portals: passwords nobody reads, not even the agent that uses them.

Many portals ask you to create an account before applying (Workday creates one per company).
The passwords do not live in the project: they live in a KeePassXC database outside it, the one
`ACCOUNTS_KDBX` names in `.env.local`, so the directory can be deleted without losing anything.
The project talks to it over Secret Service (D-Bus), so it is enough to have it **open and
unlocked** in KeePassXC, with its group exposed; the master password is not typed on every
use.

- `create` generates the password here and stores it in the database without showing it.
- `fill` takes it from the database and types it into the fields of a dev-browser tab: the
  script travels through `dev-browser`'s standard input, which does not save it to disk. No
  clipboard, no file, no output.
- `list` shows site, user and URL; never the password.

No command prints a password, on purpose: an agent reads mail and web pages, which are
untrusted content, and what never reaches its output cannot be pulled out of it by a prompt
injection. An optional convenience: without `secret-tool` or the variable, the rest of the
project works the same.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import string
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Attributes an entry is looked up by; the title is only for the human.
MARKER = ("job-harvest", "account")
# No quotes or slashes: some forms reject them and some scripts escape them badly.
SPECIALS = "!#$%&*+-=?@_"
LENGTH = 24


@dataclass
class Account:
    site: str
    user: str
    url: str


def base() -> Path:
    v = os.environ.get("ACCOUNTS_KDBX", "").strip()
    if not v:
        raise LookupError("ACCOUNTS_KDBX is not set in .env.local (see .env.local.example)")
    return Path(v).expanduser()


def _secret_tool() -> str:
    st = shutil.which("secret-tool")
    if not st:
        raise LookupError("secret-tool (libsecret) is missing: without it there is no KeePassXC")
    return st


def _busctl(*args: str) -> str:
    r = subprocess.run(
        ["busctl", "--user", "get-property", "org.freedesktop.secrets", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def collection() -> str:
    """The database's D-Bus path. With several databases open, `secret-tool store` without
    `--collection` writes to the default one, which may be another."""
    name = base().stem
    paths = _busctl("/org/freedesktop/secrets", "org.freedesktop.Secret.Service", "Collections")
    for path in paths.split()[2:]:  # 'ao 3 "/…" "/…" "/…"'
        path = path.strip('"')
        label = _busctl(path, "org.freedesktop.Secret.Collection", "Label")
        if label.split(" ", 1)[-1].strip('"') != name:
            continue
        locked = _busctl(path, "org.freedesktop.Secret.Collection", "Locked")
        if locked.endswith("true"):
            raise LookupError(f'the database "{name}" is locked: unlock it in KeePassXC')
        return path
    raise LookupError(
        f'the database "{name}" is not exposed over D-Bus: open it in KeePassXC '
        f"({base()}) and expose its group in Secret Service"
    )


def generate(length: int = LENGTH) -> str:
    """At least one of each class: it is what almost every portal's policy asks for."""
    classes = [string.ascii_lowercase, string.ascii_uppercase, string.digits, SPECIALS]
    every = "".join(classes)
    while True:
        pw = "".join(secrets.choice(every) for _ in range(length))
        if all(any(c in cls for c in pw) for cls in classes):
            return pw


def _search(site: str = "") -> list[dict[str, str]]:
    """The attributes of each entry, without the secret: `secret-tool search` prints it and it
    is dropped here before anything else."""
    attrs = [*MARKER] + (["site", site] if site else [])
    r = subprocess.run(
        [_secret_tool(), "search", "--all", *attrs], capture_output=True, text=True, check=False
    )
    out: list[dict[str, str]] = []
    for line in (r.stdout + "\n" + r.stderr).splitlines():
        if line.startswith("["):
            out.append({})
        elif line.startswith("attribute.") and out:
            k, _, v = line[len("attribute.") :].partition(" = ")
            out[-1][k] = v
    return out


def list_accounts() -> list[Account]:
    collection()  # so a locked database is an error and not an empty list
    return sorted(
        (Account(a.get("site", ""), a.get("UserName", ""), a.get("URL", "")) for a in _search()),
        key=lambda c: c.site,
    )


def create(site: str, url: str, user: str) -> Account:
    col = collection()
    if _search(site):
        raise ValueError(f'an account "{site}" already exists: use it with `harvest account fill`')
    # UserName and URL are KeePassXC's usual fields: so the entry looks and works like any
    # other, also from its browser extension.
    r = subprocess.run(
        [
            _secret_tool(),
            "store",
            f"--label=job-harvest: {site}",
            f"--collection={col}",
            *MARKER,
            "site",
            site,
            "UserName",
            user,
            "URL",
            url,
        ],
        input=generate(),
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise LookupError(f"could not store it in the database: {r.stderr.strip()}")
    return Account(site, user, url)


def _secret(site: str) -> str:
    collection()
    r = subprocess.run(
        [_secret_tool(), "lookup", *MARKER, "site", site],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0 or not r.stdout:
        raise LookupError(f'no account "{site}" in the database (`harvest account list`)')
    return r.stdout.rstrip("\n")


def script(page: str, fields: list[str], value: str) -> str:
    """The dev-browser script that types `value` into each selector of the tab. What it prints
    does not carry the value."""
    return (
        f"const page = await browser.getPage({json.dumps(page)});\n"
        f"const v = {json.dumps(value)};\n"
        f"for (const sel of {json.dumps(fields)}) await page.fill(sel, v, {{timeout: 5000}});\n"
        f"console.log({json.dumps(f'{len(fields)} fields filled')});\n"
    )


def fill(site: str, page: str, fields: list[str], connect: str) -> str:
    if not fields:
        raise ValueError("no --field: tell me which selectors the password goes into")
    db = shutil.which("dev-browser")
    if not db:
        raise LookupError("dev-browser is missing: fill needs the agent's browser")
    pw = _secret(site)
    r = subprocess.run(
        [db, "--connect", connect],
        input=script(page, fields, pw),
        capture_output=True,
        text=True,
        check=False,
    )
    # A Playwright error may quote the script; the password does not get out even then.
    output = (r.stdout + r.stderr).replace(pw, "********").strip()
    if r.returncode != 0:
        raise LookupError(f"dev-browser failed: {output}")
    return output
