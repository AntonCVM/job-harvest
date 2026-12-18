# Proposal: the data model in three entities

> [!note] Proposal accepted and built
> The why of the model; what each command collects is in [collection.md](collection.md).
> **Forms and cheatsheet**: `harvest form save`, `harvest cheatsheet`, procedure in
> [applying.md](applying.md). **Company**: `<data>/notes/companies/`, `harvest company`; where
> it departs from the proposal, at the end of «Company». What is marked **(new)** is what this
> model added to what was there.

## The idea

The seven levels N1–N7 describe well *how* something is discovered. To *store* it, on the other
hand, there are only three things with a life of their own, plus the forms captured while
applying:

| Entity | What it is | Truth | Projection / cache |
|---|---|---|---|
| **Company** (formerly N1–N3) | who it is, where it lists its postings, how to write to it, what we think of it | **(new)** `<data>/notes/companies/<slug>.md`: its log, plus `<config>/companies.toml` (yours) | the note's frontmatter; `mapatic.csv`, `detected.csv` and `boards.csv` still exist as command caches |
| **Posting** (formerly N4–N6) | a specific position and where to respond | `<data>/notes/postings/<note>.md`: description and log | frontmatter |
| **Application** (formerly N7) | what has happened with that posting | the log of the same posting note | `status`, `outcome`, `submitted` |
| **Form** **(new)** | what a specific application asked for and what was answered | **(new)** `<data>/forms/<date>_<note>.json`, saved by the agent while it fills it in | the **cheatsheet** and "what each platform asks for", generated |

Posting and application still share a file, as now: an application without its posting does
not exist.

The entities share a single mechanism, already proven on postings:

- **Append-only log**, with events from a closed catalog (`config.toml`), a `source` on every
  fact and `void` for mistakes.
- **Frontmatter recomputed** from the log (`rebuild`, `--check`).
- **The CSVs and the SQLite are cache**: they can be deleted and are regenerated. They are
  never the only copy of a fact.

Forms are the exception: they have no state to project, so they carry no log. Each capture is
a fact with a date and an origin, and what comes out of them is generated.

The 6 CVs are not an entity: they are your files, which already live in their own place, and
the agent only attaches them.

## Company **(new)**

Today the company is spread over five places, all generated except `companies.toml`. That is
why "a board checked by hand" or "the company record" have nowhere to be stored: whatever was
written into a CSV would be lost on the next pass.

With one note per company, each of those things becomes an event:

| Event (proposal) | Written by | Example attributes |
|---|---|---|
| `board` | `boards`, or an agent with dev-browser | `url`, `platform`, `channel`, `source: page:…` |
| `board-changed` | `jobs` (the company's own page changed) | the URL, in the detail |
| `board-removed` | whoever checks it | `platform`; the reason, in the detail |
| `board-reviewed` | an agent with dev-browser ([review-boards.md](review-boards.md)) | what it found, in the detail; `source: browser:…` |
| `analysis` | an agent, with quotes ([analyze-company.md](analyze-company.md)) | free text, one per aspect: `activity`, `stack`, `team`, `signals`, `contact` |
| `signal` | an agent, with its proof | `criterion` and `direction` (`for`, `against`), from a closed vocabulary; `cv`, optional |
| `priority` | you, looking at the signals as a whole | `value` ∈ `a`, `b`, `c` |
| `unsolicited` | you (application without a posting) | `via` |
| `contact` / `rejected` / … | the same ones from the catalog, when the company answers outside a posting | |

What does it take for the note to exist? It is enough that a command or you have something to
record about that company. The 187 from the Mapa TIC do **not** need to have a note on day one:
they stay in the CSV until something happens.

`boards.csv` does not disappear: it becomes the cache of "which boards `jobs` reads",
regenerated from the company notes and the commands. That way a board you checked with a
browser survives the next pass, because it lives in the log.

`companies.toml` is still yours and no command writes it. What you know about a company comes
in through there; what is checked or deduced goes to the note.

**How it was built** (decided while building it):

- `boards` records a `board` only if the listing, the channel or the contact is **new or has
  changed**; checking it again writes nothing. How many postings it listed and when it was
  last checked go to the cache, `boards.csv`.
- **Nothing removes a board on its own.** That it does not show up today does not prove it is
  no longer valid: `boards` warns about it, and the removal is a `board-removed` recorded by
  whoever looked at it. It is an event that was not in the proposal.
- The old CSV is **adopted**: each of its boards that the note does not mention is recorded
  with its date and its proof. It happens the first time and in a fresh clone, because the CSV
  is versioned and the notes are not.
- The events are in **a single catalog** with `applies_to = ["posting"|"company"]`: `void`,
  `other`, `contact`, `ack` and `rejected` apply to both. Only `priority` goes into the
  frontmatter, because its event declares `projects`.
- Recording is done with **`harvest company log`** (and `list`, `show`, `rebuild`, `events`),
  not with `status log`: the `status` dashboard is still for postings only; `company link`
  sets the source of an entry already made, like `status link`.
- A company that is neither in the list nor in any posting asks for `--name` the first time,
  so that a typo does not create another one.
- A `board-changed` stays pending until a later **`board-reviewed`**, also when there was
  nothing (`company list --review`). What was seen with a browser carries **`source:
  browser:`**, a new type, with the page in `<data>/evidence/browser/` (with retention, so the
  quote goes in the detail). `analysis` is **free text**; what makes it uniform is a procedure
  with a set walk-through and five fixed aspects.
- **The agent does not propose a priority**: with dozens of companies analysed at once, nobody
  checks whether each proposal is calibrated. It records **`signal`s**, facts for or against
  your criteria (closed vocabulary in `config.toml`), and you decide in aggregate with
  `company list --balance` or `--criterion`.

## Posting and application

No format changes. The note links to the company with `company: "[[slug]]"`, as it already
does; with the company note, that link finally points to something.

## Forms and cheatsheet **(new)**

None of this is filled in by hand. It builds itself, by applying.

### Phase 1: applying together

You open dev-browser on the application. An LLM fills it in with your instructions and, before
you submit, saves a copy of what the form asked for:

```
<data>/forms/<date>_<note>.json
  note, url, platform, date, category (the CV handed in; required)
  fields: [
    { key (the canonical question), literal label, type, required, literal options,
      answer, origin: dictated | proposal-accepted | cv | common }
  ]
```

- **The label and the options are copied literally**, as the page shows them. That is the
  proof: what that form asked for that day.
- **`origin` tells who decided the answer.** `dictated` means you gave it. `proposal-accepted`
  means the LLM proposed it and you saw it before submitting. `cv` is a data point that comes
  from the CV (name, phone). `common` comes from the common answers (see below). An answer the
  LLM put in and you did not see is not stored as good.
- **It is saved even if you do not end up submitting**: what a form asks for is worth the same.
- The submission is recorded in the posting as today (`submitted`, with `source: form:<id>`),
  so the log points to the copy.

Unlike `<data>/evidence/`, these copies **do not expire**: they are the origin of the
cheatsheet, not debugging material.

### The cheatsheet, generated

`harvest cheatsheet` reads every capture and groups equivalent questions ("Years of experience
with Python", "How many years have you worked with Python?") by the `key` the agent set when
capturing. It is not stored in any file: it is computed every time.

```
harvest cheatsheet [--category C] [--key K]
  canonical question
    literal variants seen, with the form of each one
    answer per category, with which forms it comes from
    times seen, platforms where it appears
```

- **Grouping is interpretation**, so the cheatsheet says so. Each variant links to its capture
  so the group can be checked.
- **An answer belongs to a question *and* to a category.** "Tell us about yourself" is not
  answered the same way with the backend CV as with the data one, and that is not a
  contradiction: they are two answers. That is why the category (the CV handed in) is required
  in every capture.
- **An answer only holds for its category**, unless you mark it as common (below). That you
  gave it for backend does not prove it works for data. The first time it comes up in another
  category, the agent proposes the one you already have and asks whether it is common.
- **Changing your mind is not a conflict.** Within a category, the one in force is the most
  recent answer you dictated or accepted; the earlier ones stay as history, each with its
  form. To change "tell us about yourself" for data it is enough to answer it differently next
  time.
- **The conflict is something else: a badly made group.** If two questions grouped as the same
  one are of different types (a number in one form, a text in another), the cheatsheet flags
  it. It is resolved by moving one of the labels to another key, in `[regroup]` of
  `cheatsheet.toml`.
- "What each platform asks for" comes out of the same thing: each question says on which
  platforms it has been seen. A per-platform view (which fields are required, which ones always
  appear) is left for when there are captures that justify it.

### Common answers

The phone, the email, the GitHub link or the availability are answered the same way with any
CV. If each category kept its own copy, changing the phone would be six changes, and forgetting
one would be enough to send the old one. That is why a question can be marked as **common**,
and then its answer lives **in a single place**:

```toml
# <data>/cheatsheet.toml — yours; what you decide about the cheatsheet
[common]
telefono = "+34 …"
disponibilidad = "immediate"

# Optional: a category that answers something else for a common one.
[exceptions.data]
disponibilidad = "two weeks"
```

- **Precedence**: the category's exception, if there is one; otherwise, the common one. A
  common one does not multiply when answered: the capture records `origin: common` and the
  answer that was sent.
- **Editing is changing one line.** The next form already uses the new value.
- **Captures are not rewritten.** A form submitted with the old phone still says so, because
  that is what was sent that day. The history is in the captures; what is in force, here.
- **Marking as common is your decision.** The agent proposes it ("you already answered this one
  the same way for backend, is it common?") and, if you say yes, adds the line in front of you.
  No command writes this file on its own.
- This is also where the correction of a badly made group goes, if it ever happens ("these two
  questions are not the same"). It is the only file of the cheatsheet that is edited.

### Phase 2: the LLM alone

With a mature cheatsheet, the agent fills in without asking whatever already has a confirmed
answer **for the category of the CV it hands in**. **It stops as soon as it finds a question
that is new, in conflict or answered only for another category**, and asks you; in that last
case it shows you the other category's answer as a starting point and asks whether it is
common. That answer goes back into the capture as `dictated`, and the cheatsheet grows.
Submitting still needs your confirmation, until you decide otherwise for a specific case.

Moving from phase 1 to phase 2 is not a date: it shows in the figures. Per category and
platform, what share of the fields of the last form already had an answer. One category can be
ready to go alone while another still needs you in front of it.

## Commands

The same as today. Only where some of them write changes:

| Command | Reads | Writes |
|---|---|---|
| `companies pull` | Mapa TIC | cache `mapatic.csv` |
| `detect` | each company's website | cache `detected.csv` |
| `boards` | companies, the postings' `platform` | **(new)** event `board` in the company, if new or changed; cache `boards.csv` |
| `jobs` | boards | new postings; `unlisted`/`reposted` in the postings; **(new)** `board-changed` in the company |
| `ingest` | LinkedIn captures | postings |
| `platforms` | the postings' `ats_url` | event `platform` in the posting |
| `note` | whatever you pass it | a posting |
| `status log` / `link` | a fact and its source | application |
| **(new)** `company log` | what was checked or decided about a company | an event in the company |

```mermaid
flowchart LR
    classDef ent fill:#e8f0fe,stroke:#4a6fa5,color:#111
    classDef ref fill:#f0ebfa,stroke:#7a5ea8,color:#111
    classDef ext fill:#f3f3f3,stroke:#999,color:#333,stroke-dasharray:4
    classDef cmd fill:#fff4d6,stroke:#b38600,color:#111

    MT[(Mapa TIC)]:::ext
    WEB[(websites and ATS)]:::ext
    LI[(LinkedIn captures)]:::ext
    MAIL[(mail)]:::ext

    EMP([Company]):::ent
    OF([Posting + application]):::ent
    FORM([Captured forms]):::ent
    CHU([cheatsheet, generated]):::ref

    discover[companies pull · detect · boards]:::cmd
    jobs[jobs]:::cmd
    enter[ingest · note]:::cmd
    log[status log · company log]:::cmd
    submit[apply]:::cmd

    MT & WEB --> discover --> EMP
    EMP --> jobs --> OF
    jobs -->|page changed| EMP
    LI --> enter --> OF
    MAIL --> log --> OF & EMP
    OF & CHU --> submit --> OF & FORM
    FORM --> CHU
```

Four boxes where there used to be seven, and one of them is generated.

## The planned tasks, now with a place

| Task | Where it writes |
|---|---|
| Read a company's own page that changed | postings via `note`; the warning is already in the company |
| Look with a browser at the boards that return 403 | event `board` in the company, with `source: page:` |
| Explore forms per platform | not a separate task: it comes out of the captures while applying |
| Question → answer per category | `harvest cheatsheet`, computed from the captures |
| Analyse companies for an unsolicited application | events `analysis` and `priority` in the company |
| Fill in and submit forms | `<data>/forms/<date>_<note>.json` and `submitted` in the posting (or `unsolicited` in the company) |

None of them needs a new level or a new format.

## What is discarded and why

- **A database as the source of truth.** The expensive rules (source, void, vocabularies)
  would have to be programmed again in SQL, and hand editing, git diffs and the agents' ease
  with text would be lost. With hundreds of rows, what a DB gives is not needed. If data ever
  has to be cross-referenced, a SQLite **derived** from the notes, with `datasette` to look at
  it.
- **A CRM or Notion/Airtable.** They are designed for sales funnels: they have no "quoted proof"
  and no "void", and they break being self-contained and shareable.
- **Storing the company in an extended `boards.csv` or `companies.toml`.** The CSV is
  regenerated and would lose what was written by hand. `companies.toml` is yours and a command
  must not write it.
- **Reference files written by hand** (what each platform asks for, answers per category). It
  is manual work that is already done while applying: it is enough to capture it along the way.
- **Storing the questions in the posting's log.** A form has dozens of fields, with options: it
  would drown the log. Only the `submitted` goes there, pointing to the capture.
- **Treating form captures as `evidence` with retention.** If they expire, the cheatsheet loses
  its origin.

## What it costs

- ~~Generalise `status` for company notes, mark in `config.toml` what each event applies to,
  and have `boards` and `jobs` write events.~~ Done: `harvest company`, `applies_to` in the
  catalog.
- ~~Forms: the skill, the JSON format, `form` in `[sources]` and the cheatsheet.~~
  Done: `harvest form save`, `harvest cheatsheet` and
  [applying.md](applying.md).

Order:

1. ~~**Form capture**~~, done. It was the urgent one: every application not captured is a
   question lost.
2. ~~**Cheatsheet**~~, done at the same time, because without it the agent reuses nothing.
3. ~~**Company**~~, done.
