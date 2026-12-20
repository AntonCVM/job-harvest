# job-harvest

Keeps a **list of target companies** and watches their **ATS and careers pages**, to see the
postings that do not appear on the job portals. And it **digests the LinkedIn postings you save
by hand** (Super+Alt+A) without making a single request to LinkedIn. Everything ends up as
markdown notes with frontmatter (Obsidian format), outside the repo: the repo is the program and
keeps nobody's data.

A complement to the portals, not a replacement: Tecnoempleo is checked separately; LinkedIn you
browse yourself.

It was written for a job search in Spain, and it shows: the company list comes from the Mapa TIC
Galicia (a directory of ICT companies in Galicia), the portals it names are Spanish ones
(Tecnoempleo), the careers-page search also looks for Spanish and Galician link texts («empleo»,
«traballa»), and the LinkedIn parser reads LinkedIn's Spanish interface («En remoto», «hace 12 días»).

## Starting with none of this

Nix, direnv, the paddock and the fish completions are conveniences of whoever wrote it. You need
Python ≥ 3.12 and [uv](https://docs.astral.sh/uv/). Nothing else:

```sh
git clone <this repo> && cd job-harvest
mkdir -p ~/.config/job-harvest && cp profile.example/* ~/.config/job-harvest/
$EDITOR ~/.config/job-harvest/profile.toml  # your search (below, "Your profile")
cp .env.local.example .env.local            # CAPTURES_DIR, only if you will use ingest
./run.sh paths                              # where it will read and write
./run.sh --help
```

The program is `harvest`: `pyproject.toml` declares it in `[project.scripts]`
(`harvest = "harvest.cli:main"`), and uv, when installing the project into `.venv`, generates
`.venv/bin/harvest`, which calls that function. It is not a file in the repo.

There are two ways to call it and they are equivalent:

- **`./run.sh <cmd>`** — the entry point that always works, also from cron: it enters the repo,
  loads `.env.local` (and `.env.worktree`, if it exists) and runs `uv run harvest <cmd>`, which
  creates or syncs `.venv` if needed.
- **`harvest <cmd>`** — a convenience inside direnv (Nix optional): the `.envrc` puts `.venv/bin`
  on the PATH and loads the same `.env` files, so it is the same program with the same
  environment. With fish, it also completes.

The examples here use `./run.sh`; in the documentation plain `harvest` appears too.

## Where everything is

| What | Default | To change it |
|---|---|---|
| your profile (`profile.toml`, `companies.toml`) | `$XDG_CONFIG_HOME/job-harvest` (`~/.config/job-harvest`) | `HARVEST_CONFIG` |
| your data: notes, captures, evidence, lists, caches | `$XDG_DATA_HOME/job-harvest` (`~/.local/share/job-harvest`) | `HARVEST_DATA` |
| your notes, in Markdown | `notes/` inside the data | — |
| the LinkedIn capture mailbox | — | `CAPTURES_DIR` |

In the documents, `<config>` and `<data>` are those two directories; `harvest paths` says which
ones it uses. The variables go in the environment or in `.env.local`.

**`<data>/notes/` opens on its own as an Obsidian vault.** Make it a vault of its own, not a
folder inside another one you trust: the notes carry text copied from the web (postings, careers
pages) that anyone writes, and agents working in your other vault would read it as if it were
yours.

## Your profile

The repo is the engine and is the same for everyone; **your search lives in `<config>`**, outside
the repo. The template is `profile.example/`:

- `<config>/profile.toml`: the mailbox where the replies arrive and how its mirror is opened
  (`[search]`, `[mail]`), the posting filter (`[filter]`), the Mapa TIC area (`[mapatic]`), one
  category per CV (`[forms]`) and what counts for or against in each signal criterion
  (`[criteria]`).
- `<config>/companies.toml`: the companies you add by hand.

`harvest profile` shows what was loaded; the procedures in `docs/` read it from there (`--json`),
so no document has to be touched to adapt them to another person. Without a profile, any command
stops and says how to create it.

To read the application mail (optional), the procedures expect a local mirror with notmuch;
[mailkit](https://github.com/AntonCVM/mailkit) is one, and the template comes with it.

## How to use it

| What | Where |
|---|---|
| **Day to day**: what is done each day, each week, and when an agent steps in | [`docs/routine.md`](docs/routine.md) |
| What each command collects and which tasks people and agents do | [`docs/collection.md`](docs/collection.md) |
| A specific command: options, examples and what it does inside | `harvest <cmd> -h` |
| Tracking: statuses, events, log, sources, recording the mail | [`docs/application-tracking.md`](docs/application-tracking.md) |
| Applying with an agent, the cheatsheet | [`docs/applying.md`](docs/applying.md) |
| Reviewing boards with a browser | [`docs/review-boards.md`](docs/review-boards.md) |
| Analyzing companies, signals and priority | [`docs/analyze-company.md`](docs/analyze-company.md) |
| Why the data is stored this way (company, posting, form) | [`docs/entity-model.md`](docs/entity-model.md) |
| Discovery sources: proven and hypotheses | [`docs/discovery-sources.md`](docs/discovery-sources.md) |
| Rules for whoever touches the code or the data, and the `--json` output | [`AGENTS.md`](AGENTS.md) |

**Ingesting the captures without having to remember:** `scripts/services/up.sh` starts the
watcher (`harvest ingest --watch`), which ingests whatever is there and then each capture as it
arrives; `scripts/services/stop.sh` stops it and `status.sh` says whether it is running. The same
scripts open the mailbox mirror (the `mail` service: `[mail] open` of the profile, which can also
sync) and close it again, only if they opened it. With `wt` and workmux (optional) the project's
session starts and stops both (`wt session up` / `down`), and they run only once, in the main
worktree (`worktree.toml`).

The procedures in `docs/` are written to be followed by a person or an agent. Agents load them
with the skills in `.agents/skills/` (with a symlink in `.claude/skills/` for Claude Code), which
contain nothing: they only point to the document.

## Files

| File | Who writes it | What it is |
|---|---|---|
| `<config>/profile.toml` | **you** | Your search: mailbox, posting filter, area, CV categories, criteria. No command touches it (template in `profile.example/`) |
| `<config>/companies.toml` | **you** | Companies by hand. Overrides everything else. No command touches it |
| `<data>/mapatic.csv` | `companies pull` | Snapshot of the Mapa TIC filtered by `[mapatic]` in your profile |
| `<data>/detected.csv` | `detect` | Careers page and ATS detected |
| `<data>/notes/companies/*.md` | `boards`, `jobs`, `company log` create and record; **you** edit | One note per company with something to record: boards with their proof, analysis, priority, unsolicited applications. The log is what counts |
| `<data>/boards.csv` | `boards` | Cache of the boards in force in the company notes (API, RSS, HTML or own page, channel, proof), with how many postings each one listed and when it was checked. If a company note that the CSV has is missing, `boards` adopts it |
| `<data>/notes/postings/*.md` | `jobs`, `ingest`, `note` create; `status log`, `status link` and **you** edit | One note per posting, frontmatter + description. **The truth about each posting** (status, CV, tracking) |
| `<data>/captures/` | `ingest` | Captures already processed, with retention: only for debugging, the proof of each fact is quoted in the log |
| `<data>/evidence/` | `platforms`, and the agent with a browser | Application pages downloaded or seen with dev-browser, with the same idea of retention (`[evidence]`) |
| `<data>/forms/*.json` | `form save` | Copy of each application form filled in: literal labels, answers and who decided them. No retention: the cheatsheet comes from here |
| `<data>/cheatsheet.toml` | **you** (or an agent in front of you) | Answers common to every CV, exceptions per category and wrongly grouped labels. No command touches it |
| `<data>/cache/` | `companies pull`, `detect` | HTTP cache; can be deleted |
| `<data>/seen.sqlite` | `jobs`, `ingest` | Index: which postings were emitted, with which hash, in which note; what each board listed last time; page hashes. Rebuildable |
| `paddock.example.toml` | the project | Example of the agents' sandbox (optional), as a zone shared with the repo of your CVs: mounts your profile read-only, opens your mailbox as a sealed mailkit store; the data, inside the project (`HARVEST_DATA=<repo>/data`), because with its own uid the paddock does not write to folders of yours |
| `config.toml` | the project | The engine, the same for everyone: HTTP pace, retention of captures and evidence, dashboard thresholds, catalogs of events (with their vocabularies) and of sources, form field types |
| `<data>/raw/` | you | Raw data from what you pull by hand from a website or an export (`<source>-<what>[-<YYYY-MM-DD>].<ext>`, with the source URL and the date inside if the format allows it) |
| `completions/harvest.fish` | you | fish completion: subcommands, options and their values; notes, events, origins and companies, asked of the command itself. A test compares it with the CLI. The `.envrc` enables it; without fish, it does nothing |
| `.env.local` | you | `CAPTURES_DIR`: web-capture's mailbox; `CV_MD` and `CV_PDF`, optional: where the source and the PDFs of your CVs are, queried with `harvest cv`; `ACCOUNTS_KDBX`, optional: the KeePassXC database (outside the project) with the job-portal accounts, used with `harvest account`. `run.sh` loads it if it exists (see `.env.local.example`) |

The project does not depend on Obsidian. Notes are created once and only appended to; what you
write inside is yours.

## Quality

```sh
./check.sh     # ruff + mypy --strict + pytest
```

## MVP limits, on purpose

- No JavaScript: a careers page rendered on the client looks empty. `detect` reports it as a
  `page` without ATS and `jobs` will watch a hash of almost nothing.
- LinkedIn only through manual capture: no scraping and no guest endpoint. If a sweep is ever
  needed, it is another adapter; this one makes no requests.
- The LinkedIn parser depends on the portal's DOM and internal JSON, which change without
  notice. When it breaks, `<data>/captures/` has the raw input to fix it and `tests/fixtures/`
  the fixture.
- No extraction of `requirements:`: it is filled in when the note is expanded, or in a batch
  with an agent.

## License

Apache-2.0, see [LICENSE](LICENSE). Copyright 2026 Antón Vázquez.
