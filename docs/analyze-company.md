# Analyzing a company

Procedure for an agent that prepares a company's profile: what it does, what it works with,
whether it is hiring, and which facts count for or against what the user is looking for. It is
always the same route and the same format, so that profiles can be compared with each other and
so that another pass months later says what has changed.

The profile is not a separate file. It is two kinds of event in the company's note
(`<data>/notes/companies/<slug>.md`):

- **`analysis`**: what the company is, one per aspect, in free text with a common shape.
- **`signal`**: a specific fact for or against one of the user's criteria, with its proof. These
  are the ones that are counted.

**The agent does not propose a priority.** Dozens of companies are analyzed at once, and nobody
is going to check one by one whether each proposal is well calibrated. The user decides the
priority afterwards, looking at the whole (`harvest company list --balance`, `--criterion`).

## Rules

- **Every claim with its proof**: the URL and the literal text that backs it, between «». What
  you do not find is written «not identified», never the best guess.
- **Facts, not judgements.** An analysis says what is written somewhere; a signal, a fact that
  touches a criterion. «Seems like a good company» is neither.
- **LinkedIn is not looked at** (it puts the account at risk). If the user has saved captures of
  the company, they are in their posting notes.
- **About 15 minutes per company.** Beyond that, whatever is missing stays «not identified».
- **Nobody is contacted.** An unsolicited application is sent by the user (below).

## Which companies, and in what order

If the user does not say which:

1. `harvest company list --json`: first those with postings or a board in force, which have
   already given signals; then the rest from `harvest companies list --json`.
2. Those with an `analysis` less than 6 months old are skipped.

## Where to look, always in this order

1. **What the project already knows.** `harvest company show <slug> --json` (boards, postings,
   log) and `harvest companies list --only <slug> --json` (website, province, size, activity from
   the Mapa TIC). The descriptions of its postings (`harvest status show <note>`) are often the
   best source for the stack.
2. **Its website**: home, «about us», products or services, clients and sectors, technical blog
   and careers page.
3. **Its public code**: the GitHub or GitLab organization linked from its website; if there is no
   link, `github.com/<name>` only if the website or the repos prove it is that company.
4. **News from the last year**: a search for «<name> <city>» in a search engine. Funding,
   growth, acquisitions, closures or layoffs, with a date.

## What gets recorded: five aspects

One `analysis` per aspect, with the aspect first and the proof after:

| Aspect | What it is | Example detail |
|---|---|---|
| `activity` | what it does, for whom, product or services | `activity: management software for clinics («…» at https://acme.es/producto)` |
| `stack` | technologies they actually use | `stack: Python, Django, AWS («…» in the posting 2026-09-21-acme-backend.md; repos at https://github.com/acme)` |
| `team` | size, offices, remote | `team: about 40 people in Vigo and remote («…» at https://acme.es/equipo)` |
| `signals` | hiring, growing, cutting; with a date | `signals: €2M round in 2026-05 («…» at https://…); 3 active postings` |
| `contact` | how it takes an unsolicited application | `contact: rrhh@acme.es («Envíanos tu CV a…» at https://acme.es/empleo)` |

```sh
harvest company log <slug> analysis --detail "stack: Python, Django … («…» at https://…)"
harvest company log <slug> analysis#2 --detail "team: …"
```

On the same day, the following ones are numbered (`analysis#2`, `#3`…). If a saved page is the
main proof, save it as in [review-boards.md](review-boards.md), "Evidence", and pass it in
`--source browser:<evidence>`. If, coming back months later, something has changed, the aspect is
recorded again: the most recent one holds, and the old one stays as history. If you find the
careers page or an ATS the project did not have, that is a `board`
([review-boards.md](review-boards.md)), not an analysis.

## Signals: for and against each criterion

The criteria are those in `values.criterion` of `[events.signal]` in `config.toml`: `stack`,
`role`, `work-mode`, `hiring`, `seniority` and `unsolicited`. What counts for or against each one
is the user's preference and is in their profile (`[criteria]` of `<config>/profile.toml`).
**Read it before starting**: `harvest profile --json`, field `criteria`. A criterion the profile
does not describe can still be recorded, but ask what the user is looking for in it before taking
a fact as for or against.

For `stack` and `role`, what counts as «from their CVs» is in the CVs themselves:
`harvest cv <category> --format md` for each category of `harvest cv`. Always with that command,
never by searching the directories: someone else's CV may be right next to it. If it fails, ask
the user before starting the batch.

One signal per fact, with the literal proof; `cv` if the fact concerns a specific category of
`[forms].categories`:

```sh
harvest company log <slug> signal --field criterion=stack --field direction=for \
    --field cv=data --detail "«dbt, Airflow y Snowflake» in the posting 2026-09-21-acme-datos.md"
harvest company log <slug> signal#2 --field criterion=work-mode --field direction=against \
    --detail "«100% presencial en Madrid» at https://acme.es/empleo"
```

- **What you do not find is not a signal.** Not seeing the stack does not count against: it stays
  «not identified» in the analysis.
- **Two proofs of the same fact are one signal**, not two; two different facts (two postings in
  Python) are two.
- Signals come from the same material as the analysis: if you record one, its fact is usually
  already in an aspect.
- **A signal that stops being true** (they start hiring again, they drop remote work) is voided
  with `void` and the new one is recorded: the balance counts only what is in force.

## When done

`harvest company list --check` has to come out clean. To the user, a short summary: which
companies you looked at, how many signals on each side, and what you could not see. No priority
proposals: they set it by looking at the whole, and if they tell you, you record it with
`harvest company log <slug> priority --field value=<a|b|c>`.

## Unsolicited application

If the user decides to write to a company with no posting, you draft the email (to whom, with
which CV, what it mentions from the analysis) and show it to them. The attached CV, with or
without a photo following the rule in [applying.md](applying.md), "With or without a photo". They
send it, or you do if they confirm right before it is sent. Afterwards:

```sh
harvest company log <slug> unsolicited --field via=email --detail "CV data with photo to rrhh@acme.es"
```

If they reply, the reply goes in the same note (`contact`, `rejected`, with `--source
email:<Message-ID>`); if a specific position comes out of it, it is recorded with `harvest note`.
