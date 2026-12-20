"""harvest — CLI.

harvest companies pull        downloads the Mapa TIC Galicia to <data>/mapatic.csv (per profile)
harvest companies list        the merged list (mapatic + detected + manual)
harvest detect [--only X]     each company's careers page and ATS → <data>/detected.csv
harvest boards [--only X]     where each company lists its postings → company note
harvest jobs [--only X] [--dry-run]
                              reads the boards: new postings → notes; own pages → notice
harvest ingest [--dry-run]    LinkedIn captures ($CAPTURES_DIR) → notes; raw → <data>/captures
harvest note --company C --title T --url U --origin O --data manual|llm
                              a posting from outside the automatic sources → note
harvest platforms [--dry-run]
                              which ATS is behind each application, proven by the page
harvest status [filters]      dashboard: what needs a decision, and every note by status
harvest status summary        funnel, response rates, timings and submissions per week
harvest status show N         a whole note, with its log
harvest status --check        audits logs and frontmatter
harvest status log N EVENT    records what happened; the event decides the transition
harvest status rebuild        re-projects the frontmatter from the log
harvest status link N REF S
                              sets the source (email:<Message-ID>…) of an existing entry
                              (vocabulary and procedure: docs/application-tracking.md)
harvest form save N           copy of what a note's application form asked for
harvest cheatsheet [--category C]
                              question → current answer per category, from those copies
                              (procedure: docs/applying.md)
harvest cv [CATEGORY]         which CVs exist, or the path of one (--format, --photo, --lang)
harvest profile               your search: mailbox, CV categories, criteria, filter
harvest paths                 where your profile and your data live (outside the repo)
harvest company list          the company notes (<data>/notes/companies/): priority, boards…
harvest company show C        one company: boards in force, its postings and its log
harvest company log C EVENT   records something about a company (board, analysis, priority…)
                              (procedures: docs/review-boards.md, docs/analyze-company.md)
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from . import accounts as acc
from . import board as brd
from . import captures as cap
from . import companies as co
from . import company_notes as cn
from . import config as cfgmod
from . import cvs, emit, jobs
from . import forms as frm
from . import job_boards as jb
from . import platforms as plat
from . import tracking as trk
from .detect import detect
from .filter import passes
from .http import Client, cache_dir
from .model import Company, Posting, fingerprint, slugify
from .seen import Seen
from .sources import linkedin_capture, mapatic


def cmd_companies_pull(cfg: cfgmod.Config, _: argparse.Namespace) -> int:
    cl = Client(cfg.http, cache=cache_dir("mapatic"))
    pages = mapatic.list_company_pages(cl)
    print(f"{len(pages)} company pages in the Mapa TIC")
    kept = []
    for i, c in enumerate(mapatic.pull(cl), 1):
        if cfg.mapatic.provinces and not any(p in c.province for p in cfg.mapatic.provinces):
            continue
        if cfg.mapatic.sizes and c.size not in cfg.mapatic.sizes:
            continue
        kept.append(c)
        print(f"  [{i:3}] {c.name} · {c.province} · {c.size} · {c.web}")
    co.write_csv(co.MAPATIC_CSV, kept)
    print(f"{len(kept)} companies → {co.MAPATIC_CSV}")
    return 0


def cmd_companies_list(_: cfgmod.Config, args: argparse.Namespace) -> int:
    if args.json:
        _json([dataclasses.asdict(c) for c in co.select(co.load_all(), args.only)])
        return 0
    for c in co.select(co.load_all(), args.only):
        ats_s = f"{c.ats}:{c.ats_slug}" if c.ats else "-"
        print(f"{c.slug:40} {ats_s:24} {c.careers_url or c.web}")
    return 0


def cmd_detect(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    cl = Client(cfg.http, cache=cache_dir("detect"))
    cs = co.select(co.load_all(), args.only)
    found = []
    for c in cs:
        d = detect(cl, c)
        tag = f"{d.ats}:{d.ats_slug}" if d.ats else ("page" if d.careers_url else "nothing")
        print(f"  {d.name:40} {tag:28} {d.careers_url}")
        found.append(d)
    if not args.only:
        co.write_csv(co.DETECTED_CSV, [c for c in found if c.source != "manual"])
        print(f"→ {co.DETECTED_CSV}")
    else:
        print("(--only: detected.csv is not written; drop --only to persist)")
    return 0


def cmd_boards(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Where each company lists its postings and how one applies there: see job_boards.py."""
    companies = co.select(co.load_all(), args.only)
    notes = [n for n in trk.load(cfg.events) if not args.only or slugify(args.only) in n.company]
    res = jb.build(Client(cfg.http), companies, notes)
    g = jb.save(cfg, res, jb.read_csv(), apply=not args.dry_run)
    if not args.dry_run:
        jb.write_csv(g.boards)
    if args.json:
        _json(
            {
                "boards": [dataclasses.asdict(t) for t in res.boards],
                "recorded": g.recorded,
                "adopted": g.adopted,
                "errors": g.errors,
                "pending": res.pending,
                "not_rechecked": [dataclasses.asdict(t) for t in g.not_rechecked],
                "missing": [dataclasses.asdict(t) for t in g.missing],
                "in_force": len(g.boards),
                "written": not args.dry_run,
            }
        )
        return 0
    ats_ = [t for t in res.boards if t.platform]
    own = [t for t in res.boards if not t.platform]
    for t in ats_:
        mark = "+" if t.key in g.recorded else " "
        print(f"  {mark} {t.company:32} {t.platform:12} {t.postings:4} postings  {t.listing}")
    for p in res.pending:
        print(f"  ? {p['company']:32} {p['platform'] or '-':12} {p['reason']}")
    for t in g.not_rechecked:
        print(
            f"  = {t.company:32} {t.platform or '-':12} could not be rechecked today; "
            f"keeping the one from {t.checked}"
        )
    for t in g.missing:
        platform = t.platform or jb.PAGE_IN_NOTE
        print(
            f"  ! {t.company:32} {platform:12} in force in its note and missing today; if no "
            f"longer valid: harvest company log {t.company} {jb.BOARD_REMOVED} "
            f"--field platform={platform}"
        )
    for d in g.errors:
        print(f"  ✗ {d['board']:45} not recorded: {d['reason']}")
    channels = ", ".join(
        f"{sum(1 for t in own if t.channel == c)} {c or 'no visible channel'}"
        for c in ("form", "email", "")
    )
    print(
        f"\n{len(ats_)} ATS boards, {len(res.pending)} pending; {len(own)} own pages ({channels})"
    )
    new = f"{len(g.recorded)} new or changed"
    if g.adopted:
        new += f", {len(g.adopted)} adopted from {_rel(jb.CSV)}"
    print(f"{new}; {len(g.boards)} in force in the company notes")
    print(
        "(dry-run: nothing written)" if args.dry_run else f"→ {_rel(cn.COMPANIES)}/, {_rel(jb.CSV)}"
    )
    return 0


def cmd_jobs(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    in_force = jb.load(cn.load(cfg.company_events), jb.read_csv())
    boards = [t for t in in_force if not args.only or slugify(args.only) in t.company]
    if not boards:
        return _fail(
            args,
            "No boards to read: run `harvest boards` first (it records them "
            f"in {_rel(cn.COMPANIES)}/)",
        )
    res = jobs.sweep(
        cfg, Client(cfg.http), Seen(), boards, trk.load(cfg.events), apply=not args.dry_run
    )
    if args.json:
        _json({**dataclasses.asdict(res), "written": not args.dry_run})
        return 0
    for d in res.new:
        form = f"\n      form: {d['form']}" if d["form"] else ""
        print(f"  + {d['file'] or d['company'] + ': ' + d['title']}\n      {d['url']}{form}")
    for d in res.linked:
        print(f"  = already in {d['file']}: {d['url']}")
    for name, rows in (("unlisted", res.unlisted), ("reposted", res.reposted)):
        for d in rows:
            print(
                f"  {'-' if name == 'unlisted' else '^'} {name}: "
                f"{d['file'] or '(no note)'} {d['url']}"
            )
    for d in res.errors:
        print(f"  ! {d['board']}: {d['reason']}")
    for a in res.notices:
        print(f"  ~ {a}")
    print(
        f"\n{len(res.new)} new postings, {len(res.linked)} already had a note"
        + (" (dry-run, nothing written)" if args.dry_run else "")
    )
    if res.changed_pages:
        print("Own pages that have CHANGED since last time — check by hand:")
        for d in res.changed_pages:
            channel = (
                f" [{d['channel']}{': ' + d['contact'] if d['contact'] else ''}]"
                if d["channel"]
                else ""
            )
            print(f"  * {d['company']}: {d['url']}{channel}")
        print("  (recorded in its company note: `harvest company show <company>`)")
    if res.first_seen_pages:
        saved = "" if args.dry_run else " (baseline saved)"
        print(f"{res.first_seen_pages} pages seen for the first time{saved}")
    return 0


def _rel(p: Path) -> str:
    """A path for display: with `~` instead of your home."""
    home = Path.home()
    return f"~/{p.relative_to(home)}" if p.is_relative_to(home) else str(p)


def _pending(src: Path) -> list[str]:
    """Posting captures in the mailbox that `ingest` has not ingested yet (by base name)."""
    seen = Seen()
    try:
        return sorted(
            c.base
            for c in cap.discover(src)
            if linkedin_capture.is_job_url(c.url) and not seen.capture_done(c.base)
        )
    finally:
        seen.db.close()


def cmd_watch(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """`ingest --watch`: ingests what is already in the mailbox, then waits for something to
    arrive (inotify, via `watchfiles`; without inotify, it polls). It only looks at the `.json`
    files, which web-capture writes last, with the `.html` already in place; a burst is grouped
    into a single pass. A capture that fails to read stays pending and is not retried until
    another one arrives. Exits cleanly on SIGTERM or Ctrl+C. It is what
    `scripts/services/up.sh` starts."""
    import signal
    import threading

    import watchfiles

    src = cfg.captures_dir
    if not src.is_dir():
        print(f"CAPTURES_DIR does not exist: {src}", flush=True)
        return 1
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    def run_pass() -> None:
        if _pending(src):
            cmd_ingest(cfg, argparse.Namespace(dry_run=False, watch=False))
            sys.stdout.flush()

    print(f"watching {src}", flush=True)
    run_pass()  # whatever arrived while nobody was watching
    try:
        for changes in watchfiles.watch(
            src,
            stop_event=stop,
            watch_filter=lambda ch, path: (
                ch != watchfiles.Change.deleted and path.endswith(".json")
            ),
            recursive=False,
        ):
            del changes  # what changed does not matter: _pending looks at the whole mailbox
            run_pass()
    except KeyboardInterrupt:
        pass
    print("watch stopped", flush=True)
    return 0


def cmd_ingest(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    if getattr(args, "watch", False):
        return cmd_watch(cfg, args)
    src = cfg.captures_dir
    if not src.is_dir():
        print(f"CAPTURES_DIR does not exist: {src}")
        return 1
    seen = Seen()
    excl = cfgmod.Filter(exclude=cfg.filter.exclude)  # opened by hand: include already passed
    counts = {"new": 0, "updated": 0, "unchanged": 0, "discarded": 0, "error": 0}
    done: list[cap.Capture] = []
    already = 0
    for c in cap.discover(src):
        if seen.capture_done(c.base):
            already += 1  # ingested before; the mailbox would not let it go (swept by age)
            continue
        if not linkedin_capture.is_job_url(c.url):
            continue
        try:
            o = linkedin_capture.parse(c.html_path.read_text(errors="replace"), c.saved_at)
        except (OSError, linkedin_capture.ParseError) as e:
            counts["error"] += 1
            print(f"  ! {c.base}: {e} (stays in the mailbox)")
            continue
        # The note carries only what LinkedIn says. Nothing from the company list is copied into
        # it: the relation is the link `company: [[slug]]`, so the origin of every value is known.
        h = fingerprint(o)
        key = o.key
        if not passes(excl, o):
            counts["discarded"] += 1
            print(f"  - {o.company.name}: {o.title} (excluded by title)")
        else:
            st = seen.offer_status(key, h)
            orig = f"linkedin:{o.reposted_from}" if o.reposted_from else ""
            if st == "new" and orig and not seen.offer_is_new(orig):
                key, st = orig, "changed"  # repost: updates the original note
            if st == "new":
                counts["new"] += 1
                print(f"  + {o.company.name}: {o.title} ({o.location}) {o.url}")
                if not args.dry_run:
                    p = emit.write(o)
                    seen.mark_offer(key, h, str(p))
                    print(f"    → {p.name}")
            elif st == "changed":
                counts["updated"] += 1
                note = Path(seen.note_for(key))
                print(f"  ~ {o.company.name}: {o.title} (description changed) → {note.name}")
                if not args.dry_run:
                    if note.is_file():
                        # Same catalog and same way of citing the source as manual tracking: the
                        # capture stays in <data>/captures/<base>.html once archived.
                        ev = cfg.events.get("description", cfgmod.Event("description"))
                        trk.record(
                            trk.read(note, cfg.events), ev, cfg.events, source=f"capture:{c.base}"
                        )
                    else:
                        p = emit.write(o)
                        note = p
                    seen.mark_offer(key, h, str(note))
            else:
                counts["unchanged"] += 1
                print(f"  = {o.company.name}: {o.title} (already emitted, unchanged)")
        done.append(c)
    removed = 0
    if not args.dry_run:
        for c in done:
            a = cap.archive(c)
            seen.mark_capture(c.base, a.meta["ingested_at"])
            removed += cap.remove(c)
        pruned = cap.prune(cfg.captures)
    else:
        pruned = cap.prune(cfg.captures, apply=False)
    tail = " (dry-run: nothing written or moved)" if args.dry_run else ""
    print(
        "\n" + ", ".join(f"{v} {k}" for k, v in counts.items() if v) + tail
        if any(counts.values())
        else "\nNothing to ingest in " + str(src) + tail
    )
    if not args.dry_run and done:
        print(f"{len(done)} captures copied to {_rel(cfgmod.CAPTURES)}/", end="")
        left = len(done) - removed
        print(f"; {left} still in the mailbox (it does not allow deleting them)" if left else "")
    if already:
        print(f"{already} captures in the mailbox were already ingested")
    if pruned:
        verb = "would be deleted" if args.dry_run else "deleted"
        print(
            f"{len(pruned)} old captures {verb} by retention "
            f"(keep={cfg.captures.keep}, max_age_days={cfg.captures.max_age_days})"
        )
    return 0


def cmd_note(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """A posting that arrives neither through jobs nor through ingest (Tecnoempleo, a company's
    website, a contact). The caller supplies the data; emit writes the note, like every other,
    so it comes out in the same format and enters `harvest status` like any other."""
    if linkedin_capture.is_job_url(args.url):
        return _fail(
            args,
            "It is a LinkedIn posting: capture it and use `harvest ingest`, which gives "
            "it its id and does not duplicate it if it was already captured.",
        )
    try:
        for field in ("published", "expires"):
            if getattr(args, field):
                date.fromisoformat(getattr(args, field))
        description = ""
        if args.description == "-":
            description = sys.stdin.read()
        elif args.description:
            description = Path(args.description).read_text()
    except ValueError as e:
        return _fail(args, f"invalid date (YYYY-MM-DD): {e}")
    except OSError as e:
        return _fail(args, f"cannot read the description: {e}")
    origin = slugify(args.origin)
    o = Posting(
        Company(args.company),
        args.title,
        args.url,
        location=args.location,
        published=args.published,
        description=description.strip(),
        source=origin,
        modality=args.work_mode,
        employment=args.employment,
        expires=args.expires,
        recruiter=args.recruiter,
        apply_url=args.ats_url,
    )
    seen = Seen()
    passed = passes(cfg.filter, o)  # the one `jobs` uses: whoever records by hand, same yardstick
    if not seen.offer_is_new(o.key):
        existing = Path(seen.note_for(o.key)).name
        if args.json:
            _json({"file": existing, "created": False, "existed": True, "passes_filter": passed})
        else:
            print(f"already exists: {existing}")
        return 0
    who = "by hand" if args.data == "manual" else "extracted by an LLM"
    if args.dry_run:
        if args.json:
            _json({"file": None, "created": False, "existed": False, "passes_filter": passed})
        else:
            print(f"  + {o.company.name}: {o.title} (origin [[{origin}]], data {who})")
            if not passed:
                print("  (does not pass your profile's [filter]: jobs would not have recorded it)")
            print("(dry-run: nothing written)")
        return 0
    p = emit.write(
        o,
        origin=origin,
        notice=f"Recorded with `harvest note`; data {who}.",
        provenance=("job-harvest authored", f"data: {args.data}"),
    )
    seen.mark_offer(o.key, fingerprint(o), str(p))
    if args.json:
        _json({"file": p.name, "created": True, "existed": False, "passes_filter": passed})
    else:
        print(f"  + {_rel(p)}")
    return 0


def cmd_platforms(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Which ATS is behind each application, proven by the page: see platforms.py."""
    notes = trk.load(cfg.events)
    if args.note:
        notes = [n for n in notes if args.note.lower() in n.path.name.lower()]
    try:
        res = plat.sweep(cfg, notes, Client(cfg.http), apply=not args.dry_run)
    except LookupError as e:  # the catalog lacks the event
        return _fail(args, e)
    if args.json:
        _json({**dataclasses.asdict(res), "written": not args.dry_run})
        return 0
    for d in res.identified:
        print(f"  + {d['file']}: {d['platform']}\n      {d['quote']}")
    for d in res.pending:
        print(f"  ? {d['file']}: {d['reason']}\n      {d['url']}")
    print(
        f"\n{len(res.identified)} identified, {len(res.pending)} pending; "
        f"{res.already_checked} already checked, {res.no_ats_url} without ats_url"
    )
    if res.pending:
        print(
            'Pending ones are identified with a browser: docs/application-tracking.md, "Platform".'
        )
    if res.evidence_deleted:
        verb = "would be deleted" if args.dry_run else "deleted"
        print(f"{res.evidence_deleted} old evidence files {verb} by retention")
    if args.dry_run:
        print("(dry-run: nothing written or saved)")
    return 0


def _filter(args: argparse.Namespace) -> brd.NoteFilter:
    return brd.NoteFilter(
        statuses=args.status or [],
        outcomes=args.outcome or [],
        company=args.company,
        origin=args.origin,
        search=args.search,
        titles=args.title or [],
        since=args.since,
        until=args.until,
        idle=args.idle,
    )


def cmd_status(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    today, filt = date.today(), _filter(args)
    every = trk.load(cfg.events)
    notes = filt.apply(every, today)
    bad = [(n, p) for n in notes if (p := n.problems(cfg.events, sources=cfg.sources))]
    if args.check:
        if args.json:
            _json(
                {
                    "notes": len(notes),
                    "problems": [{"file": n.path.name, "problems": p} for n, p in bad],
                }
            )
        else:
            for n, probs in bad:
                print(f"  {n.path.name}: {'; '.join(probs)}")
            print(f"{len(notes)} notes, {len(bad) or 'none'} with problems")
        return 1 if bad else 0
    if args.json:
        _json(
            {
                "today": today.isoformat(),
                "total": len(every),
                "matching": len(notes),
                "filters": {k: v for k, v in vars(filt).items() if v},
                "decisions": brd.decisions(notes, cfg.events, cfg.tracking, today),
                "groups": brd.listing(notes, cfg.events, today),
                "with_problems": len(bad),
            }
        )
        return 0
    if args.tsv:
        print("\n".join(brd.tsv(notes, cfg.events, today)))
        return 0
    if not every:
        print(f"No notes in {_rel(cfgmod.POSTINGS)}/")
        return 0
    if not notes:
        print(f"None of the {len(every)} notes matches the filters.")
        return 0
    if not filt.active:
        blocks = brd.decisions(notes, cfg.events, cfg.tracking, today)
        print("TO DECIDE" + "\n".join(brd.decisions_text(blocks, today)))
        print("\n" + "─" * 40 + "\nALL")
    fold = () if args.all or "closed" in filt.statuses or filt.outcomes else ("closed",)
    groups = brd.listing(notes, cfg.events, today)
    print(
        "\n".join(brd.listing_text(groups, today, fold=fold)).lstrip("\n")
        if filt.active
        else "\n".join(brd.listing_text(groups, today, fold=fold))
    )
    count = f"{len(notes)} of {len(every)} notes" if filt.active else f"{len(every)} notes"
    print(f"\n{count}" + (f", {len(bad)} with problems (--check)" if bad else ""))
    return 0


def cmd_status_summary(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    today, filt = date.today(), _filter(args)
    notes = filt.apply(trk.load(cfg.events), today)
    m = brd.metrics(notes, cfg.events, today, weeks=args.weeks)
    if args.json:
        _json({**m, "filters": {k: v for k, v in vars(filt).items() if v}})
    elif not notes:
        print("No note matches the filters.")
    else:
        print("\n".join(brd.summary_text(m)))
    return 0


def cmd_status_show(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    try:
        n = trk.find(cfg.events, args.note)
    except LookupError as e:
        return _fail(args, e)
    today = date.today()
    f = brd.card(n, cfg.events, today, n.problems(cfg.events, sources=cfg.sources))
    if args.json:
        _json({**f, "path": str(_rel(n.path))})
    else:
        print("\n".join(brd.card_text(f, today)))
        print(f"\n{_rel(n.path)}")
    return 0


def _fields(pairs: list[str]) -> dict[str, str]:
    """`--field when=2026-10-08`, repeatable. Without `=`, the attribute is declared, no value."""
    out = {}
    for pair in pairs:
        k, _, v = pair.partition("=")
        out[k.strip()] = v.strip()
    return out


def _changes(args: argparse.Namespace, file: str, changes: list[str], notice: str = "") -> int:
    """The shared output of the commands that write to a note."""
    if args.json:
        _json(
            {
                "file": file,
                "changes": changes,
                "written": bool(changes) and not args.dry_run,
                "notice": notice or None,
            }
        )
        return 0
    if not changes:
        print(f"{file}: {notice}")
        return 0
    print(file)
    for c in changes:
        print(f"  {c}")
    if args.dry_run:
        print("(dry-run: nothing written)")
    return 0


def _event_rep(event: str) -> tuple[str, int]:
    """`contact#2` is written the same way it reads in the log and is referenced when voiding."""
    name, _, rep = event.partition("#")
    if rep and not rep.isdigit():
        raise ValueError(f'"{rep}" is not a repetition number; write "{name}#2", "{name}#3"…')
    return name, int(rep or 0)


def cmd_status_log(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    try:
        name, rep = _event_rep(args.event)
        note = trk.find(cfg.events, args.note)
        source = trk.source_of(args.source, cfg.sources) if args.source else ""
        when = date.fromisoformat(args.date) if args.date else date.today()
        changes = trk.record(
            note,
            cfg.event(name),
            cfg.events,
            detail=args.detail,
            fields=_fields(args.field),
            when=when,
            apply=not args.dry_run,
            repeat=rep,
            source=source,
        )
    except (LookupError, ValueError) as e:
        return _fail(args, e)
    notice = ""
    if not changes:
        notice = "that fact was already recorded, nothing to do"
        ref = f"{when.isoformat()} {args.event}"
        if source and any(ln.ref == ref and not ln.source for ln in note.lines):
            notice += f"\n  no source; to set it: harvest status link {args.note} '{ref}' {source}"
    return _changes(args, note.path.name, changes, notice)


def cmd_status_rebuild(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The log rules: if someone edited the frontmatter by hand, this restores the truth."""
    notes = trk.load(cfg.events)
    if args.note:
        try:
            notes = [trk.find(cfg.events, args.note)]
        except LookupError as e:
            return _fail(args, e)
    touched = [(n, c) for n in notes if (c := trk.rebuild(n, apply=not args.dry_run))]
    if args.json:
        _json(
            {
                "notes": len(notes),
                "written": not args.dry_run,
                "touched": [{"file": n.path.name, "changes": c} for n, c in touched],
            }
        )
        return 0
    for n, items in touched:
        print(n.path.name)
        for line in items:
            print(f"  {line}")
    verb = "would be rewritten" if args.dry_run else "rewritten"
    print(f"{len(touched) or 'none'} of {len(notes)} notes {verb}")
    return 0


def cmd_status_link(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    try:
        note = trk.find(cfg.events, args.note)
        changes = trk.link(
            note,
            args.ref,
            trk.source_of(args.source, cfg.sources),
            replace=args.replace,
            apply=not args.dry_run,
        )
    except (LookupError, ValueError) as e:
        return _fail(args, e)
    return _changes(
        args, note.path.name, changes, f'"{args.ref}" already had that source, nothing to do'
    )


def cmd_status_describe(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The description of a note that came out without one: the copy made by whoever saw it."""
    try:
        note = trk.find(cfg.events, args.note)
        source = trk.source_of(args.source, cfg.sources)
        text = sys.stdin.read() if args.description == "-" else Path(args.description).read_text()
        emit.describe(
            note.path, text, f"description: {source}, data: {args.data}", apply=not args.dry_run
        )
    except (LookupError, ValueError, OSError) as e:
        return _fail(args, e)
    if args.json:
        _json({"file": note.path.name, "source": source, "written": not args.dry_run})
    else:
        verb = "would be set" if args.dry_run else "set"
        print(f"{note.path.name}: description {verb} ({source})")
    return 0


def cmd_sources(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The [sources] catalog in config.toml: which types exist and what each one identifies."""
    if args.json:
        _json([{"type": t, "desc": d} for t, d in cfg.sources.items()])
        return 0
    for kind, desc in cfg.sources.items():
        print(f"{kind}\t{desc}" if args.tsv else f"  {kind + ':':10} {desc}")
    return 0


def cmd_events(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The posting catalog as it stands in config.toml, which is where it is extended."""
    return _catalog(cfg.events, args)


def cmd_company_events(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The events that apply to a company (`applies_to` in config.toml)."""
    return _catalog(cfg.company_events, args)


def _catalog(cat: dict[str, cfgmod.Event], args: argparse.Namespace) -> int:
    if args.json:
        _json(
            [
                {
                    "name": ev.name,
                    "desc": ev.desc,
                    "status": ev.status or None,
                    "outcome": ev.outcome or None,
                    "fields": ev.fields,
                    "values": ev.values,
                    "applies_to": ev.applies_to,
                    "projects": ev.projects or None,
                }
                for ev in cat.values()
            ]
        )
        return 0
    if args.tsv:  # read by completions/harvest.fish: name, attributes, description
        for ev in cat.values():  # a closed attribute carries its values: via=ats|email
            attrs = [
                c + ("=" + "|".join(ev.values[c]) if c in ev.values else "") for c in ev.fields
            ]
            print(f"{ev.name}\t{','.join(attrs)}\t{ev.desc}")
        return 0
    for ev in cat.values():
        moves = f"→ {ev.status}" + (f"/{ev.outcome}" if ev.outcome else "") if ev.status else ""
        if "posting" not in ev.applies_to:
            moves = f"→ {ev.name}: {ev.projects}" if ev.projects else ""
        fields = f"({', '.join(ev.fields)})" if ev.fields else ""
        print(f"  {ev.name:14} {moves:23} {fields:12} {ev.desc}")
    return 0


def _platforms(cfg: cfgmod.Config) -> list[str]:
    ev = cfg.events.get("platform")
    return ev.values.get("name", []) if ev else []


def cmd_form_save(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Saves the copy of an application form an agent has filled in: forms.py.
    The agent composes the JSON; this validates and writes it, as `note` does with postings."""
    try:
        note = trk.find(cfg.events, args.note)
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text()
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("the JSON must be an object")
        fc = cfg.forms
        cs = frm.load_cheatsheet(fc.categories)
        errors = frm.validate(
            data,
            categories=fc.categories,
            types=fc.types,
            platforms=_platforms(cfg),
            common=cs,
        )
        if errors:
            raise ValueError("the copy is not saved:\n  " + "\n  ".join(errors))
        copy, new = frm.save(frm.build(data, note.path.name), apply=not args.dry_run)
    except (LookupError, ValueError, OSError) as e:  # JSONDecodeError is a ValueError
        return _fail(args, e)
    source = f"form:{copy.id}"
    if args.json:
        _json(
            {
                "id": copy.id,
                "source": source,
                "created": new and not args.dry_run,
                "existed": not new,
                "fields": len(copy.fields),
            }
        )
        return 0
    if not new:
        print(f"already saved: {copy.id}")
    else:
        print(f"  + {copy.id} ({len(copy.fields)} fields, category {copy.category})")
        if args.dry_run:
            print("(dry-run: nothing written)")
    print(f"  source for the submission: {source}")
    return 0


def cmd_cheatsheet(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Question → current answer per category, computed from the captured forms."""
    cats = cfg.forms.categories
    if args.category and args.category not in cats:
        return _fail(
            args,
            f'category "{args.category}" not among {", ".join(cats)} ([forms] in config.toml)',
        )
    try:
        cs = frm.load_cheatsheet(cats)
    except ValueError as e:
        return _fail(args, e)
    copies = frm.load()
    questions = frm.compute(copies, cs, cats)
    cov = frm.coverage(copies, questions, cs)
    if args.category:
        cov = [c for c in cov if c.category == args.category]
    if args.key:
        questions = {k: q for k, q in questions.items() if args.key in k}
    if args.json:
        _json(
            {
                "forms": len(copies),
                "questions": [
                    {**dataclasses.asdict(q), "conflict": q.conflict or None}
                    for q in questions.values()
                ],
                "coverage": [dataclasses.asdict(c) for c in cov],
            }
        )
        return 0
    if not questions:
        print(
            "no questions yet: they come from the forms captured when applying (docs/applying.md)"
        )
        return 0
    for q in questions.values():
        where = f" · {', '.join(q.platforms)}" if q.platforms else ""
        print(f"{q.key}  (in {q.seen} forms{where})" + (f"  ⚠ {q.conflict}" if q.conflict else ""))
        for label in q.variants:
            print(f'    "{label}"')
        for cat in [args.category] if args.category else cats:
            r = q.current.get(cat)
            if r:
                src = r.form or "cheatsheet.toml"
                print(f"  {cat:14} {_short(r.answer)}  [{r.origin}, {src}]")
                for h in q.history.get(cat, []):
                    print(f"  {'':14} before: {_short(h.answer)}  [{h.form}]")
            elif args.category:
                others = [c for c in cats if c in q.current]
                print(
                    f"  {cat:14} no answer"
                    + (f"; there is one for {', '.join(others)}" if others else "")
                )
    if cov:
        print("\ncoverage of the latest form, with today's cheatsheet:")
        for c in cov:
            print(f"  {c.category:14} {c.platform or '-':14} {c.answered}/{c.fields}  {c.form}")
    return 0


def _short(t: str, n: int = 70) -> str:
    t = " ".join(t.split())
    return t if len(t) <= n else t[: n - 1] + "…"


# --- output for automations -----------------------------------------------------------------


def _json(obj: object) -> None:
    """--json: a single document on standard output, and nothing else on it."""
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _fail(args: argparse.Namespace, e: object) -> int:
    """A usage error. With --json it is JSON too, so automations never parse prose."""
    if getattr(args, "json", False):
        _json({"error": str(e)})
    else:
        print(e)
    return 1


def _output(sp: argparse.ArgumentParser, *, tsv: str = "") -> None:
    """--json on every command that supports it; and --tsv, mutually exclusive, where it was."""
    g = sp.add_mutually_exclusive_group()
    g.add_argument(
        "--json",
        action="store_true",
        help="one JSON document on standard output, for automations",
    )
    if tsv:
        g.add_argument("--tsv", action="store_true", help=tsv)


def cmd_paths(cfg: cfgmod.Config | None, args: argparse.Namespace) -> int:
    """Where your profile and your data live. Outside the repo: config in HARVEST_CONFIG (or
    $XDG_CONFIG_HOME/job-harvest), data in HARVEST_DATA (or $XDG_DATA_HOME/job-harvest); the
    notes, in notes/ inside the data, which opens on its own as an Obsidian vault. Works without
    a profile: it is the first thing you need to know to create one."""
    data = {
        "config": str(cfgmod.PROFILE_DIR),
        "profile": str(cfgmod.PROFILE_DIR / "profile.toml"),
        "data": str(cfgmod.DATA),
        "notes": str(cfgmod.NOTES),
        "repo": str(cfgmod.ROOT),
    }
    if args.json:
        _json(data)
        return 0
    missing = "" if (cfgmod.PROFILE_DIR / "profile.toml").exists() else "   (missing: see README)"
    print(f"config  {_rel(cfgmod.PROFILE_DIR)}{missing}")
    print(f"data    {_rel(cfgmod.DATA)}")
    print(f"notes   {_rel(cfgmod.NOTES)}")
    print(f"repo    {_rel(cfgmod.ROOT)}")
    return 0


def cmd_profile(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The personal side of the search, from profile.toml (see `harvest paths`): what a
    procedure needs to know about the person searching (which mailbox to watch, what counts for
    each criterion) without reading the file."""
    data = {
        "file": str(cfgmod.PROFILE_DIR / "profile.toml"),
        "mailbox": cfg.profile.mailbox,
        "contact": cfg.profile.contact,
        "user_agent": cfg.http.user_agent,
        "categories": cfg.forms.categories,
        "criteria": cfg.profile.criteria,
        "mail": cfg.profile.mail,
        "filter": dataclasses.asdict(cfg.filter),
        "mapatic": dataclasses.asdict(cfg.mapatic),
    }
    if args.json:
        _json(data)
        return 0
    print(f"profile     {data['file']}")
    print(f"mailbox     {cfg.profile.mailbox or '(not set: [search] mailbox)'}")
    print(f"user-agent  {cfg.http.user_agent}")
    print("mail")
    for key in ("open", "close", "status", "notmuch"):
        print(f"  {key:10}{cfg.profile.mail.get(key) or '(not set: [mail])'}")
    print(f"categories  {', '.join(cfg.forms.categories) or '(none)'}")
    print("criteria")
    for name, c in cfg.profile.criteria.items():
        print(f"  {name:12} for: {c.get('for', '-')}")
        print(f"  {'':12} against: {c.get('against', '-')}")
    f = cfg.filter
    print(
        f"filter      {len(f.include)} words, {len(f.exclude)} exclusions, "
        f"{len(f.locations)} locations"
    )
    return 0


def cmd_cv(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Without a category, which CVs exist; with one, the path of one: see cvs.py."""
    cats, langs = cfg.forms.categories, cfg.forms.languages
    if not args.category:
        inv, dirs = cvs.inventory(cats, langs), cvs.directories()
        if args.json:
            _json({**dirs, "categories": [dataclasses.asdict(c) for c in inv]})
            return 0
        for var, d in dirs.items():
            print(f"  {var:14} {d or '(not set in .env.local: see .env.local.example)'}")
        print()
        for c in inv:
            formats = "  ".join(f"{sub}: {','.join(fs) or '-'}" for sub, fs in c.compiled.items())
            print(
                f"  {c.category:14} {c.language}  md: {'yes' if c.md else '-'}  "
                f"{formats or 'nothing compiled'}"
            )
        return 0
    lang = args.lang or (langs[0] if langs else "")  # the primary language, by default
    try:
        p = cvs.path(
            cats, args.category, fmt=args.format, photo=args.photo, lang=lang, languages=langs
        )
    except (LookupError, ValueError) as e:
        return _fail(args, e)
    if args.json:
        _json(
            {
                "category": args.category,
                "language": lang,
                "format": args.format,
                "photo": args.photo if args.format != "md" else None,
                "path": str(p),
            }
        )
    else:
        print(p)
    return 0


def cmd_account_list(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """The accounts in the database: site, user and URL. The password never comes out."""
    try:
        accounts = acc.list_accounts()
    except LookupError as e:
        return _fail(args, e)
    if args.json:
        _json({"database": str(acc.base()), "accounts": [dataclasses.asdict(c) for c in accounts]})
        return 0
    if not accounts:
        print(f"no accounts in {acc.base()}")
    for c in accounts:
        print(f"  {c.site:28} {c.user:32} {c.url}")
    return 0


def cmd_account_create(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Generates the password and stores it in the database without showing it: accounts.py."""
    try:
        c = acc.create(args.site, args.url, args.user)
    except (LookupError, ValueError) as e:
        return _fail(args, e)
    if args.json:
        _json({**dataclasses.asdict(c), "database": str(acc.base())})
    else:
        print(
            f"  + {c.site}: {c.user} in {acc.base().name}; used with "
            f"`harvest account fill {c.site}`"
        )
    return 0


def cmd_account_fill(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    """Types the password into the fields of a dev-browser tab, without it passing through
    anyone's output: accounts.py."""
    try:
        output = acc.fill(args.site, args.page, args.field, args.connect)
    except (LookupError, ValueError) as e:
        return _fail(args, e)
    if args.json:
        _json(
            {
                "site": args.site,
                "page": args.page,
                "fields": args.field,
                "dev_browser": output,
            }
        )
    else:
        print(output)
    return 0


def _known(cfg: cfgmod.Config) -> dict[str, str]:
    """{slug: name} of the companies that already exist for the project even without a note:
    those in the list and those the posting notes link to."""
    out = {n.company: n.company for n in trk.load(cfg.events) if n.company}
    out.update({c.slug: c.name for c in co.load_all()})
    return out


def _company_card(cfg: cfgmod.Config, e: cn.CompanyNote) -> dict[str, object]:
    alive = {id(ln) for ln in trk.in_force(e.lines)}
    postings = [n for n in trk.load(cfg.events) if n.company == e.slug]
    cache = jb.read_csv()
    return {
        "slug": e.slug,
        "name": e.name,
        "exists": e.exists,
        "path": str(_rel(e.path)),
        **e.projection,
        "signals": cn.signals(e),
        "boards": [dataclasses.asdict(t) for t in jb.load([e], cache)],
        "postings": [
            {
                "file": n.path.name,
                "title": n.title,
                "status": n.status,
                "outcome": n.outcome or None,
            }
            for n in postings
        ],
        "log": [
            {
                "text": ln.render(),
                "event": ln.event,
                "date": ln.date,
                "voided": ln.event != trk.VOID and id(ln) not in alive,
            }
            for ln in e.lines
        ],
        "unparsed": e.loose,
        "problems": e.problems(cfg.company_events, sources=cfg.sources) if e.exists else [],
    }


def cmd_company_list(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    cat = cfg.company_events
    companies = cn.load(cat)
    bad = [(e, p) for e in companies if (p := e.problems(cat, sources=cfg.sources))]
    if args.check:
        if args.json:
            _json(
                {
                    "companies": len(companies),
                    "problems": [{"file": e.path.name, "problems": p} for e, p in bad],
                }
            )
        else:
            for e, probs in bad:
                print(f"  {e.path.name}: {'; '.join(probs)}")
            print(f"{len(companies)} companies, {len(bad) or 'none'} with problems")
        return 1 if bad else 0
    postings: dict[str, int] = {}
    for n in trk.load(cfg.events):
        postings[n.company] = postings.get(n.company, 0) + 1
    rows: list[dict[str, Any]] = []
    for e in companies:
        last = max(e.lines, key=lambda ln: ln.date, default=None)
        sig = cn.signals(e)
        rows.append(
            {
                "slug": e.slug,
                "name": e.name,
                **e.projection,
                "signals": sig,
                "balance": cn.balance(sig),
                "boards": len(jb.of_company(e)),
                "postings": postings.get(e.slug, 0),
                "last": f"{last.date} {last.event}" if last else "",
                "review": jobs.unreviewed(e) or None,
            }
        )
    if args.review:
        rows = [f for f in rows if f["review"]]
    if args.criterion:
        rows = [f for f in rows if args.criterion in f["signals"]]
    if args.balance:
        rows.sort(key=lambda f: -f["balance"])
    if args.json:
        _json({"companies": rows, "with_problems": len(bad)})
        return 0
    if not rows:
        print(
            "No changed page left unreviewed."
            if args.review
            else f"No company notes in {_rel(cn.COMPANIES)}/: `harvest boards` "
            "or `harvest company log` creates them"
        )
        return 0
    proj = [ev.name for ev in cat.values() if ev.projects]
    for f in rows:
        extra = " ".join(f"{k}:{f[k] or '-'}" for k in proj)
        review = f"  ← changed on {f['review']}, not reviewed" if f["review"] else ""
        print(
            f"  {f['slug']:34} {extra}  {f['boards']} boards  {f['postings']:2} postings"
            f"  {f['last']}{review}"
        )
        if sig := f["signals"]:
            print(
                f"  {'':34} {f['balance']:+d}  "
                + "  ".join(
                    f"{c} "
                    + " ".join(f"{'+' if s == cn.FOR else '−'}{n}" for s, n in sorted(by.items()))
                    for c, by in sorted(sig.items())
                )
            )
    print(f"\n{len(rows)} companies" + (f", {len(bad)} with problems (--check)" if bad else ""))
    return 0


def cmd_company_show(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    try:
        e = cn.find(cfg.company_events, args.company, _known(cfg))
    except (LookupError, ValueError) as err:
        return _fail(args, err)
    f = _company_card(cfg, e)
    if args.json:
        _json(f)
        return 0
    proj = "  ".join(f"{k}: {e.projection[k] or '-'}" for k in e.projection)
    print(f"{e.name} ({e.slug})" + (f"  ·  {proj}" if proj else ""))
    boards = f["boards"]
    assert isinstance(boards, list)
    print(f"\nBoards ({len(boards)})" if boards else "\nNo boards in force")
    for t in boards:
        channel = (
            f" [{t['channel']}{': ' + t['contact'] if t['contact'] else ''}]"
            if t["channel"]
            else ""
        )
        print(
            f"  {t['platform'] or jb.PAGE_IN_NOTE:12} {t['listing']}{channel}  "
            f"(checked {t['checked']})"
        )
    sig = cn.signals(e)
    if sig:
        print(f"\nSignals (balance {cn.balance(sig):+d})")
        for c, by in sorted(sig.items()):
            count = "  ".join(f"{n} {s}" for s, n in sorted(by.items()))
            print(f"  {c:14} {count}")
    postings = f["postings"]
    assert isinstance(postings, list)
    print(f"\nPostings ({len(postings)})" if postings else "\nNo posting notes")
    for o in postings:
        res = f"/{o['outcome']}" if o["outcome"] else ""
        print(f"  {o['status']}{res:14} {o['file']}")
    if not e.exists:
        print(f"\nNo note yet: the first `harvest company log {e.slug} …` creates it")
        return 0
    alive = {id(ln) for ln in trk.in_force(e.lines)}
    print(f"\nLog ({len(e.lines)})")
    for ln in e.lines:
        mark = "  ✗ voided" if ln.event != trk.VOID and id(ln) not in alive else ""
        print(f"  {ln.render()}{mark}")
    print("".join(f"\n  ? {x}  (not understood: does not count)" for x in e.loose), end="")
    problems = f["problems"]
    assert isinstance(problems, list)
    if problems:
        print("\nProblems")
        print("\n".join(f"  {x}" for x in problems))
    print(f"\n{_rel(e.path)}")
    return 0


def cmd_company_log(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    cat = cfg.company_events
    try:
        name, rep = _event_rep(args.event)
        e = cn.find(cat, args.company, _known(cfg), name=args.name)
        source = trk.source_of(args.source, cfg.sources) if args.source else ""
        when = date.fromisoformat(args.date) if args.date else date.today()
        changes = cn.record(
            e,
            cfg.company_event(name),
            cat,
            detail=args.detail,
            fields=_fields(args.field),
            when=when,
            apply=not args.dry_run,
            repeat=rep,
            source=source,
        )
    except (LookupError, ValueError) as err:
        return _fail(args, err)
    return _changes(args, e.path.name, changes, "that fact was already recorded, nothing to do")


def cmd_company_link(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    try:
        e = cn.find(cfg.company_events, args.company, {})
        changes = trk.link(
            e,
            args.ref,
            trk.source_of(args.source, cfg.sources),
            replace=args.replace,
            apply=not args.dry_run,
        )
    except (LookupError, ValueError) as err:
        return _fail(args, err)
    return _changes(
        args, e.path.name, changes, f'"{args.ref}" already had that source, nothing to do'
    )


def cmd_company_rebuild(cfg: cfgmod.Config, args: argparse.Namespace) -> int:
    cat = cfg.company_events
    try:
        companies = [cn.find(cat, args.company, {})] if args.company else cn.load(cat)
    except (LookupError, ValueError) as err:
        return _fail(args, err)
    touched = [(e, c) for e in companies if (c := cn.rebuild(e, apply=not args.dry_run))]
    if args.json:
        _json(
            {
                "companies": len(companies),
                "written": not args.dry_run,
                "touched": [{"file": e.path.name, "changes": c} for e, c in touched],
            }
        )
        return 0
    for e, items in touched:
        print(e.path.name)
        for line in items:
            print(f"  {line}")
    verb = "would be rewritten" if args.dry_run else "rewritten"
    print(f"{len(touched) or 'none'} of {len(companies)} companies {verb}")
    return 0


_STATUS_HELP = """\
Without a subcommand, the day-to-day dashboard: first what needs a decision (the active ones
with their appointment, the applied ones silent for a while, the detected ones not decided yet),
then every note grouped by status, the idlest on top. With filters, only the listing of what
matches; the closed ones come out folded unless --all is given or they are filtered for.

examples:
  harvest status                                  what is due today
  harvest status --status applied --idle 21       candidates to be given up on
  harvest status --origin linkedin --since 2026-09-01
  harvest status summary                          funnel, rates, timings, submissions per week
  harvest status show axpe                        a whole note, with its log
  harvest status log axpe interview --field when=2026-10-08
  harvest status --tsv > applications.tsv         for a spreadsheet

The log rules; the vocabulary and the procedure, in docs/application-tracking.md."""


def _date(v: str) -> str:
    """argparse type for YYYY-MM-DD: a typo is reported, not silently filtered on.
    argparse also applies it to the default value, "", which means "no filter"."""
    if not v:
        return v
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f'"{v}" is not a YYYY-MM-DD date') from None


def _filters(sp: argparse.ArgumentParser) -> None:
    """The filters of the dashboard and of the summary: the same ones, to compare what is seen
    with what is measured. They go after the subcommand (`status summary --origin linkedin`)."""
    g = sp.add_argument_group("filters", "they combine; the repeatable ones match if any matches")
    g.add_argument(
        "--status",
        action="append",
        choices=trk.STATUSES,
        metavar="STATUS",
        help=f"repeatable: {', '.join(trk.STATUSES)}",
    )
    g.add_argument(
        "--outcome",
        action="append",
        choices=trk.OUTCOMES,
        metavar="OUTCOME",
        help=f"repeatable: {', '.join(trk.OUTCOMES)}",
    )
    g.add_argument("--company", default="", help="substring of the company's slug")
    g.add_argument("--origin", default="", help="where it was found: linkedin, tecnoempleo…")
    g.add_argument(
        "--search",
        default="",
        metavar="TEXT",
        help="substring of the title, the company or the file name",
    )
    g.add_argument(
        "--title",
        action="append",
        metavar="TEXT",
        help="repeatable: substring of the job title only (--title junior --title jr)",
    )
    g.add_argument(
        "--since",
        default="",
        type=_date,
        metavar="YYYY-MM-DD",
        help="detected on or after that day",
    )
    g.add_argument(
        "--until",
        default="",
        type=_date,
        metavar="YYYY-MM-DD",
        help="detected on or before that day",
    )
    g.add_argument(
        "--idle",
        type=int,
        default=0,
        metavar="DAYS",
        help="only those that have not moved for at least that many days",
    )


def parser() -> argparse.ArgumentParser:
    """The whole CLI tree. Separate from `main` so the tests can walk it: the fish
    completions must cover every subcommand, option and value it declares."""
    p = argparse.ArgumentParser(
        prog="harvest", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pc = sub.add_parser("companies", help="the list of target companies").add_subparsers(
        dest="sub", required=True
    )
    pc.add_parser("pull", help="downloads the Mapa TIC Galicia → <data>/mapatic.csv").set_defaults(
        fn=cmd_companies_pull
    )
    pl = pc.add_parser("list", help="the merged list: mapatic + detected + manual")
    pl.add_argument("--only", help="substring of the company's slug")
    _output(pl)
    pl.set_defaults(fn=cmd_companies_list)

    pd = sub.add_parser("detect", help="each company's careers page and ATS")
    pd.add_argument("--only", help="substring of the company's slug")
    pd.set_defaults(fn=cmd_detect)

    pt = sub.add_parser(
        "boards",
        help="where each company lists its postings",
        description=jb.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pt.add_argument("--only", help="substring of the company's slug")
    pt.add_argument("--dry-run", action="store_true", help="checks without writing the CSV")
    _output(pt)
    pt.set_defaults(fn=cmd_boards)

    pj = sub.add_parser(
        "jobs",
        help="reads the boards: new postings → notes",
        description=jobs.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pj.add_argument("--only", help="substring of the company's slug")
    pj.add_argument("--dry-run", action="store_true", help="writes no notes, marks nothing seen")
    _output(pj)
    pj.set_defaults(fn=cmd_jobs)

    pi = sub.add_parser(
        "ingest",
        help="LinkedIn captures → notes",
        description=f"{linkedin_capture.__doc__}\n{cap.__doc__}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pi.add_argument("--dry-run", action="store_true", help="writes no notes, moves no captures")
    pi.add_argument(
        "--watch",
        action="store_true",
        help="does not exit: ingests what is there, then every capture that reaches the mailbox "
        "(the service in scripts/services/)",
    )
    pi.set_defaults(fn=cmd_ingest)

    pn = sub.add_parser("note", help="a posting from outside the automatic sources → note")
    pn.add_argument("--company", required=True)
    pn.add_argument("--title", required=True)
    pn.add_argument(
        "--url",
        required=True,
        help="the posting's; it is its identity, so repeating the command does not duplicate",
    )
    pn.add_argument(
        "--origin",
        required=True,
        help="where you found it (tecnoempleo, infojobs, contact…): [[origin]]",
    )
    pn.add_argument(
        "--data",
        required=True,
        choices=("manual", "llm"),
        help="who entered the data; recorded in provenance",
    )
    pn.add_argument(
        "--description",
        default="",
        metavar="FILE",
        help='the posting\'s text; "-" reads it from standard input',
    )
    pn.add_argument("--location", default="")
    pn.add_argument("--work-mode", default="", help="En remoto | Híbrido | Presencial")
    pn.add_argument("--employment", default="")
    pn.add_argument("--published", default="", metavar="YYYY-MM-DD")
    pn.add_argument("--expires", default="", metavar="YYYY-MM-DD")
    pn.add_argument("--recruiter", default="")
    pn.add_argument("--ats-url", default="", help="where one applies, if not the --url itself")
    pn.add_argument("--dry-run", action="store_true", help="shows the note without writing it")
    _output(pn)
    pn.set_defaults(fn=cmd_note)

    ppl = sub.add_parser(
        "platforms",
        help="which ATS is behind each application, with proof",
        description=plat.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ppl.add_argument("--note", default="", help="only the notes whose file name contains this")
    ppl.add_argument(
        "--dry-run",
        action="store_true",
        help="shows what it would record, without writing or saving pages",
    )
    _output(ppl)
    ppl.set_defaults(fn=cmd_platforms)

    pe = sub.add_parser(
        "status",
        help="application tracking: dashboard, summary, log",
        description=_STATUS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pe.add_argument(
        "--check",
        action="store_true",
        help="audits the log and the frontmatter; exits with 1 if something does not add up",
    )
    pe.add_argument("--all", action="store_true", help="also unfolds the closed ones")
    _output(pe, tsv="one row per note with a header, for spreadsheets")
    _filters(pe)
    pe.set_defaults(fn=cmd_status)
    ps = pe.add_subparsers(dest="sub", title="subcommands", metavar="[SUBCOMMAND]")

    pre = ps.add_parser("summary", help="aggregate figures: funnel, rates, timings, per week")
    pre.add_argument(
        "--weeks",
        type=int,
        default=8,
        metavar="N",
        help="how many weeks the weekly table shows (default: 8)",
    )
    _output(pre)
    _filters(pre)
    pre.set_defaults(fn=cmd_status_summary)

    pv = ps.add_parser("show", help="a whole note: data, pending appointment and log")
    pv.add_argument("note", help="substring of the file name; it must match exactly one")
    _output(pv)
    pv.set_defaults(fn=cmd_status_show)

    def _common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("note", help="substring of the file name; it must match exactly one")
        sp.add_argument(
            "--detail", default="", help="the nuance, in prose: who, how, what was said"
        )
        sp.add_argument(
            "--date",
            default="",
            help="YYYY-MM-DD of the fact (default: today; the email often carries another)",
        )
        sp.add_argument("--dry-run", action="store_true", help="shows the change, writes nothing")

    pel = ps.add_parser("log", help="records an event from the catalog; it decides the transition")
    _common(pel)
    pel.add_argument(
        "event",
        help="one of `harvest status events`; if the same fact "
        'repeats on the same day, "event#2", "event#3"…',
    )
    pel.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help='an attribute of the event, repeatable; without a value it is recorded as "?"',
    )
    pel.add_argument(
        "--source",
        default="",
        metavar="TYPE:ID",
        help="where the fact comes from, e.g. email:<Message-ID> (types: `harvest status sources`)",
    )
    _output(pel)
    pel.set_defaults(fn=cmd_status_log)

    pr = ps.add_parser("rebuild", help="re-projects the frontmatter from the log")
    pr.add_argument("note", nargs="?", default="", help="a single note; by default, all")
    pr.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(pr)
    pr.set_defaults(fn=cmd_status_rebuild)

    pen = ps.add_parser("link", help="sets the source of an existing entry")
    pen.add_argument("note", help="substring of the file name; it must match exactly one")
    pen.add_argument(
        "ref", help='the line as referenced: "2026-09-30 rejected", "2026-09-23 contact#2"'
    )
    pen.add_argument("source", metavar="TYPE:ID", help="e.g. email:<Message-ID>")
    pen.add_argument("--replace", action="store_true", help="if the line already had a source")
    pen.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(pen)
    pen.set_defaults(fn=cmd_status_link)

    pde = ps.add_parser(
        "describe",
        help="sets the description of a note that came out without one",
        description=emit.describe.__doc__,
    )
    pde.add_argument("note", help="substring of the file name; it must match exactly one")
    pde.add_argument(
        "--description",
        required=True,
        metavar="FILE",
        help="the posting's text, copied, not summarised; - for stdin",
    )
    pde.add_argument(
        "--source",
        required=True,
        metavar="TYPE:ID",
        help="where the text comes from, e.g. browser:<evidence>",
    )
    pde.add_argument(
        "--data",
        required=True,
        choices=("manual", "llm"),
        help="who copied it; recorded in provenance",
    )
    pde.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(pde)
    pde.set_defaults(fn=cmd_status_describe)

    pfu = ps.add_parser("sources", help="the [sources] catalog in config.toml")
    _output(pfu, tsv="type/description, for scripts")
    pfu.set_defaults(fn=cmd_sources)

    pev = ps.add_parser("events", help="the catalog in config.toml")
    _output(pev, tsv="name/attributes/description, for scripts")
    pev.set_defaults(fn=cmd_events)

    pf = sub.add_parser(
        "form",
        help="application forms, copied while filling them in",
        description=frm.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pfs = pf.add_subparsers(dest="sub", required=True)
    pfg = pfs.add_parser("save", help="saves the copy of what the form asked for")
    pfg.add_argument("note", help="substring of the file name; it must match exactly one")
    pfg.add_argument(
        "--file",
        default="-",
        metavar="FILE",
        help='the copy\'s JSON; by default "-": standard input',
    )
    pfg.add_argument("--dry-run", action="store_true", help="validates without writing")
    _output(pfg)
    pfg.set_defaults(fn=cmd_form_save)

    pcu = sub.add_parser(
        "account",
        help="accounts on job portals: passwords nobody reads",
        description=acc.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pcus = pcu.add_subparsers(dest="sub", required=True)
    pcl = pcus.add_parser("list", help="site, user and URL of every account")
    _output(pcl)
    pcl.set_defaults(fn=cmd_account_list)
    pcc = pcus.add_parser("create", help="generates the password and stores it in the database")
    pcc.add_argument("site", help='short, unique name: "crowdstrike-workday"')
    pcc.add_argument("--url", required=True, help="where one logs in")
    pcc.add_argument("--user", required=True, help="what one logs in with (the email)")
    _output(pcc)
    pcc.set_defaults(fn=cmd_account_create)
    pcr = pcus.add_parser("fill", help="types the password into dev-browser fields")
    pcr.add_argument("site", help="one from `harvest account list`")
    pcr.add_argument(
        "--page",
        required=True,
        help="the tab: its name in dev-browser or its id from listPages()",
    )
    pcr.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="SELECTOR",
        help='the field\'s selector; repeated for "confirm password"',
    )
    pcr.add_argument(
        "--connect",
        default="http://localhost:9222",
        help="the browser's CDP (default: http://localhost:9222)",
    )
    _output(pcr)
    pcr.set_defaults(fn=cmd_account_fill)

    pch = sub.add_parser(
        "cheatsheet",
        help="question → current answer per category",
        description=frm.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pch.add_argument("--category", default="", help="only that category (the CV handed in)")
    pch.add_argument("--key", default="", help="only the questions whose key contains this")
    _output(pch)
    pch.set_defaults(fn=cmd_cheatsheet)

    pcv = sub.add_parser(
        "cv",
        help="which CVs exist, or the exact path of one",
        description=cvs.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pcv.add_argument(
        "category",
        nargs="?",
        default="",
        help="one of [forms].categories; without it, the inventory",
    )
    pcv.add_argument(
        "--format",
        default="pdf",
        choices=cvs.FORMATS,
        help="md is the source; the others, compiled (default: pdf)",
    )
    pcv.add_argument(
        "--photo",
        default="no",
        choices=tuple(cvs.VARIANTS),
        help="with or without a photo (default: no): docs/applying.md",
    )
    pcv.add_argument(
        "--lang",
        default="",
        metavar="LANG",
        help="one of [forms].languages (default: the first, the primary language)",
    )
    _output(pcv)
    pcv.set_defaults(fn=cmd_cv)

    ppe = sub.add_parser(
        "profile",
        help="your search: mailbox, CV categories, criteria",
        description=cmd_profile.__doc__,
    )
    _output(ppe)
    ppe.set_defaults(fn=cmd_profile)

    pru = sub.add_parser(
        "paths",
        help="where your profile and your data live (outside the repo)",
        description=cmd_paths.__doc__,
    )
    _output(pru)
    pru.set_defaults(fn=cmd_paths, no_config=True)

    pem = sub.add_parser(
        "company",
        help="company notes: boards, analysis, priority",
        description=cn.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pems = pem.add_subparsers(dest="sub", required=True)
    pel_ = pems.add_parser("list", help="the company notes, with priority and boards")
    pel_.add_argument(
        "--check",
        action="store_true",
        help="audits logs and frontmatter; exits with 1 if something does not add up",
    )
    pel_.add_argument(
        "--review", action="store_true", help="only those with a changed page not yet reviewed"
    )
    pel_.add_argument(
        "--criterion",
        default="",
        metavar="CRITERION",
        help="only those with some signal for that criterion",
    )
    pel_.add_argument(
        "--balance", action="store_true", help="sorts by signals for minus signals against"
    )
    _output(pel_)
    pel_.set_defaults(fn=cmd_company_list)

    pev_ = pems.add_parser("show", help="one company: boards, postings and log")
    pev_.add_argument("company", help="the slug, or a fragment matching a single note")
    _output(pev_)
    pev_.set_defaults(fn=cmd_company_show)

    peg = pems.add_parser("log", help="records a company event; creates the note if missing")
    peg.add_argument("company", help="the slug (the one in company: [[slug]] in the postings)")
    peg.add_argument(
        "event",
        help='one of `harvest company events`; "event#2" if it repeats on the same day',
    )
    peg.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help='an attribute of the event, repeatable; without a value it is recorded as "?"',
    )
    peg.add_argument(
        "--source",
        default="",
        metavar="TYPE:ID",
        help="where the fact comes from (types: `harvest status sources`)",
    )
    peg.add_argument("--detail", default="", help="the proof or the nuance, in prose")
    peg.add_argument("--date", default="", help="YYYY-MM-DD of the fact (default: today)")
    peg.add_argument(
        "--name", default="", help="for a company that is neither in the list nor in any posting"
    )
    peg.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(peg)
    peg.set_defaults(fn=cmd_company_log)

    pen_ = pems.add_parser("link", help="sets the source of an existing entry")
    pen_.add_argument("company", help="the slug, or a fragment matching a single note")
    pen_.add_argument("ref", help='the line as referenced: "2026-09-30 board"')
    pen_.add_argument("source", metavar="TYPE:ID", help="e.g. browser:<evidence>")
    pen_.add_argument("--replace", action="store_true", help="if the line already had a source")
    pen_.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(pen_)
    pen_.set_defaults(fn=cmd_company_link)

    per = pems.add_parser("rebuild", help="re-projects the frontmatter from the log")
    per.add_argument("company", nargs="?", default="", help="a single one; by default, all")
    per.add_argument("--dry-run", action="store_true", help="shows the change without writing it")
    _output(per)
    per.set_defaults(fn=cmd_company_rebuild)

    pee = pems.add_parser("events", help="the events that apply to a company")
    _output(pee, tsv="name/attributes/description, for scripts")
    pee.set_defaults(fn=cmd_company_events)

    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    # `paths` does not load the configuration: it must answer precisely when the profile is missing.
    cfg = None if getattr(args, "no_config", False) else cfgmod.load()
    return int(args.fn(cfg, args))


if __name__ == "__main__":
    sys.exit(main())
