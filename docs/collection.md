# What information is collected and who collects it

Map of the collection: which data levels there are, which command reads and writes each one, and
which tasks for people or agents are planned. The details of each command are in `harvest <cmd> -h`;
when each one is used, in [routine.md](routine.md). Why the data is stored in three entities
(company, posting with its application, form) is in [entity-model.md](entity-model.md).

## Data levels

From "this company exists" to "they are looking for this and this is where to reply". Each level
rests on the previous ones, but you can have one without the one below (a LinkedIn posting
without the company in the list).

| Level | What it is | Where it lives |
|---|---|---|
| **N1 Company** | name, website, province, size, activity; what is recorded about it (analysis, priority, unsolicited applications) | `<data>/mapatic.csv`, `<config>/companies.toml`; what is recorded, in its note `<data>/notes/companies/<slug>.md` |
| **N2 Careers page** | the URL where the company talks about jobs; the ATS if it is detected | `<data>/detected.csv`, `companies.toml` |
| **N3 Board and channel** | where it lists its postings (API/RSS/HTML of an ATS, or its own page) and how to apply (ATS, form with attachment, HR email), with proof | `board` event in the company note; cache in `<data>/boards.csv` |
| **N4 Posting** | a specific job: title, URL, location, date, description | a note in `<data>/notes/postings/` |
| **N5 Where to reply** | `ats_url`, `form` (only if literal), `platform` (the ATS, proven) | the note's frontmatter and log |
| **N6 Person** | who recruits: name and position | `recruiter:` in the note |
| **N7 Application** | what has happened: submission, acknowledgement, reply, interview… with its source | the note's log |
| **Form** | what an application asked for and what was answered, with the CV category | `<data>/forms/<date>_<note>.json`; what is common to all CVs, in `<data>/cheatsheet.toml` (yours) |

An N3 without N4 (an own page with an HR email) says there is someone to write to, not that
they are looking for anyone. An N4 with N5 is a hiring signal and a place to reply.

The form is not one more level: it comes from applying, not from discovering. The copies do not
expire, because the cheatsheet is computed from them (what has been asked and what was answered,
per CV category), and the cheatsheet is not stored anywhere.

## Collection commands

In the tables, **external** is what comes from outside the project (a directory, LinkedIn, the
mail, what someone checks by hand).

| Command | Input | Output | Network |
|---|---|---|---|
| `companies pull` | external: Mapa TIC Galicia directory | N1 | yes |
| `detect` | N1 (each company's website) | N2 | yes |
| `boards` | N1-N2 of the list; N5 (`platform`) of the notes | N3, only what is new or changed | yes |
| `jobs` | N3 | N4 and N5 (literal `form`) in new notes; N7 `unlisted` / `reposted` in existing ones; N3 `board-changed` if an own page changed | yes |
| `ingest` | external: LinkedIn captures you save by hand | N4, N5 (`ats_url`), N6; N7 `description` | **no** |
| `platforms` | N5 (each note's `ats_url`) | N5 (`platform` event, with the signature quoted) | yes |
| `note` | external: the posting you hand it (person or LLM) | N4, N5 | no |
| `status log` / `link` | N4 (the note); external: the fact and its source (an email, a capture) | N7 | no |
| `form save` | N4 (the note); the copy of the form the agent makes while filling it in | form | no |
| `cheatsheet` | forms; `cheatsheet.toml` | nothing: it computes and prints it | no |
| `company log` | external: what was checked or decided about a company | N1 (analysis, priority…), N3 (`board`, `board-removed`) | no |

Grey cylinder: external. Blue oval: a level. Yellow box: a command.

```mermaid
flowchart LR
    classDef data fill:#e8f0fe,stroke:#4a6fa5,color:#111
    classDef ext fill:#f3f3f3,stroke:#999,color:#333,stroke-dasharray:4
    classDef cmd fill:#fff4d6,stroke:#b38600,color:#111

    MT[(Mapa TIC)]:::ext
    LI[(LinkedIn captures)]:::ext
    OUTSIDE[(posting from outside)]:::ext
    MAIL[(mail)]:::ext
    HAND[(checked by hand)]:::ext

    N1([N1 Company]):::data
    N2([N2 Careers page]):::data
    N3([N3 Board and channel]):::data
    N4([N4 Posting]):::data
    N5([N5 Where to reply]):::data
    N6([N6 Person]):::data
    N7([N7 Application]):::data

    pull[companies pull]:::cmd
    detect[detect]:::cmd
    boards[boards]:::cmd
    jobs[jobs]:::cmd
    ingest[ingest]:::cmd
    plat[platforms]:::cmd
    note[note]:::cmd
    log[status log / link]:::cmd
    complog[company log]:::cmd

    MT --> pull --> N1
    N1 --> detect --> N2
    N1 & N2 --> boards
    N5 -->|platform| boards
    boards --> N3
    N3 --> jobs --> N4 & N5
    jobs -->|unlisted / reposted| N7
    jobs -->|board-changed| N3
    LI --> ingest --> N4 & N5 & N6
    N5 -->|ats_url| plat -->|platform| N5
    OUTSIDE --> note --> N4 & N5
    MAIL --> log --> N7
    HAND --> complog --> N1 & N3
```

Common rules (AGENTS.md): only what is proven is stored, every fact cites its source, and what
is not proven stays pending, not filled in.

## Tasks for people and agents

**Existing today**

| Task | Who | Input | Output |
|---|---|---|---|
| Capture postings on LinkedIn (Super+Alt+A) | person | external: LinkedIn | external: capture → `ingest` → N4-N6 |
| Add companies to `companies.toml` | person | external: what they know about a company | N1-N2 (N2 includes the ATS, if they know it) |
| Record a posting from outside (Tecnoempleo, a website, a contact) | person or agent (`--data llm`) | external: the posting | N4-N5 via `note` |
| Record the applications mail (skill `update-applications`) | agent, with confirmation | N4; external: emails | N7 with `source: email:` |
| Identify the platform that `platforms` leaves pending | agent with dev-browser | N5 (`ats_url`) | N5 (`platform` event with a quote) |
| Decide what to apply for | person | N4-N7 (`status` dashboard) | N7 (`discard`…) |
| Record something about a company: the priority, the removal of a board | person, or agent with its proof | external | N1-N3 via `company log` |
| Review the own pages that changed ([review-boards.md](review-boards.md), skill `review-boards`) | agent with dev-browser | N3 (`company list --review`) | N4-N5 via `note --data llm`; N3 `board-reviewed` |
| Look with a browser at the boards that return 403 (same procedure) | agent with dev-browser | N3 (pending from `boards`, errors from `jobs`) | N3 `board` with `source: browser:`; N4-N5 via `note` |
| Analyse companies for an unsolicited application ([analyze-company.md](analyze-company.md), skill `analyze-company`) | agent (quoted interpretation) + person (priority) | N1-N4, N6-N7; external: its website, GitHub, news | N1: one `analysis` per aspect and one `signal` per fact for or against; `priority` a/b/c is set by you in aggregate; `unsolicited` |
| Fill in an application ([applying.md](applying.md), skill `fill-application`) | agent with dev-browser; the person answers what is new and confirms the submission | N4-N5; cheatsheet; external: CV | form; N7 (`submitted` with `source: form:`) |

Grey cylinder: external. Blue oval: a level. Green box: a task that already exists.

```mermaid
flowchart LR
    classDef data fill:#e8f0fe,stroke:#4a6fa5,color:#111
    classDef new fill:#fde8e8,stroke:#b54a4a,color:#111,stroke-dasharray:4
    classDef ext fill:#f3f3f3,stroke:#999,color:#333,stroke-dasharray:4
    classDef today fill:#e6f4ea,stroke:#3c8a4f,color:#111
    classDef planned fill:#ffffff,stroke:#3c8a4f,color:#111,stroke-dasharray:5

    LI[(LinkedIn)]:::ext
    MAIL[(mail)]:::ext
    N1([N1 Company]):::data
    N4([N4 Posting]):::data
    N5([N5 Where to reply]):::data
    N7([N7 Application]):::data
    capture[capture on LinkedIn]:::today
    manual[add to companies.toml]:::today
    record[record posting]:::today
    mailrec[record the mail]:::today
    identify[pending platform]:::today
    decide[decide what to apply for]:::today
    fill[fill in application]:::today
    review[review boards]:::today
    analyze[analyse company]:::today
    FORM([forms]):::data
    N3([N3 Board and channel]):::data

    LI --> capture -->|ingest| N4
    manual --> N1
    record -->|note| N4
    MAIL --> mailrec --> N7
    N5 --> identify --> N5
    N4 & N5 --> decide --> N7
    N4 & N5 & FORM --> fill --> FORM & N7
    N3 --> review --> N3 & N4
    N1 & N4 & N7 --> analyze --> N1
```

**Planned**: needs nothing new, only captured applications

| Task | Who | Input | Output |
|---|---|---|---|
| Fill in without asking (phase 2 of [applying.md](applying.md)) | agent with dev-browser; the person sends | cheatsheet with coverage close to the total | form; N7 |

Dashed border: planned task.

```mermaid
flowchart LR
    classDef data fill:#e8f0fe,stroke:#4a6fa5,color:#111
    classDef new fill:#fde8e8,stroke:#b54a4a,color:#111,stroke-dasharray:4
    classDef ext fill:#f3f3f3,stroke:#999,color:#333,stroke-dasharray:4
    classDef today fill:#e6f4ea,stroke:#3c8a4f,color:#111
    classDef planned fill:#ffffff,stroke:#3c8a4f,color:#111,stroke-dasharray:5

    N4([N4 Posting]):::data
    N5([N5 Where to reply]):::data
    N7([N7 Application]):::data
    FORM([forms]):::data
    alone[fill in without asking]:::planned

    N4 & N5 & FORM --> alone --> FORM & N7
```
