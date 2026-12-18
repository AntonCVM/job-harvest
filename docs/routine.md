# The routine: what gets done every day and every week

What to do and when. How to do each step is in its procedure or in `harvest <cmd> -h`; here
only the order and the link. The steps marked **(agent)** are done by an agent with its skill,
with you there when something has to be decided or sent.

## Once, to build the list

```sh
harvest companies pull          # the Mapa TIC Galicia → <data>/mapatic.csv
$EDITOR <config>/companies.toml # the ones that are in no directory
harvest detect                  # each one's careers page and ATS
harvest boards                  # where each one lists its postings → <data>/notes/companies/
harvest jobs --dry-run          # what would come out, without writing; adjust your profile's [filter] if it brings noise
```

Repeated when the list changes: a new company in `<config>/companies.toml`, or a `companies pull`
after a few months.

## Every day you search

1. **LinkedIn.** Browse as usual and save each posting that interests you with Super+Alt+A.
   Then, `harvest ingest` (what it reads and what it does not: `harvest ingest -h`).
2. **Other portals or contacts** (Tecnoempleo, a website, someone who passes you a posting):
   `harvest note`, or ask an agent, which passes `--data llm`.
3. **The companies' boards.** `harvest jobs`. At the end it warns about two things it does not
   resolve on its own: own pages that have changed and boards that return 403. Those go to the
   weekly step "review boards".
4. **Which ATS is behind** the new ones: `harvest platforms`. What it leaves pending is checked
   with a browser ([application-tracking.md](application-tracking.md), "Which ATS is behind
   it").
5. **Decide.** `harvest status`: on top, what needs a decision; below, each posting by
   status. What you are not going to apply for, `harvest status log <note> discard`. To set
   aside the junior ones, `harvest status --title junior --title jr`.
6. **Apply (agent)**, skill `fill-application`: [applying.md](applying.md). It fills in
   the form, asks you what the cheatsheet does not know, waits for your "yes" to send and
   records the `submitted`.

## Every week, or when replies arrive

1. **Record the applications mail (agent)**, skill `update-applications`: the review
   cycle of [application-tracking.md](application-tracking.md). Each reply ends up as an
   event in its posting, with the email as its source.
2. **Recheck the boards:** `harvest boards`. It warns about the ones that no longer appear;
   removing them is decided by you or whoever looks at it.
3. **Review boards (agent)**, skill `review-boards`:
   [review-boards.md](review-boards.md). The changed pages (`harvest company list
   --review`) and the boards with 403. The postings it finds go in as notes.
4. **Check** that everything adds up: `harvest status --check` and `harvest company list --check`.

## When you want to write to companies with no posting

1. **Analyse a batch (agent)**, skill `analyze-company`:
   [analyze-company.md](analyze-company.md). It leaves in each company its card and signals for
   and against your criteria. It does not propose a priority.
2. **You decide, as a whole:** `harvest company list --balance`, or `--criterion stack` to
   look at one criterion. The ones that interest you, `harvest company log <slug> priority
   --field value=a`.
3. **Write:** the agent drafts the email, you send it (or it does, if you confirm it) and it is
   recorded as `unsolicited` in the company. Details in [analyze-company.md](analyze-company.md),
   "Unsolicited application".

## When you no longer need to be there

- **Applying:** when `harvest cheatsheet --category <cv>` says that the last form of each
  platform would already be answered almost entirely on its own ([applying.md](applying.md),
  "Phase 2"). Sending is still yours.
- **What neither decides nor sends anything** (`ingest`, `jobs`, `boards`, `platforms`) can run
  in cron with `./run.sh <cmd>`; the warnings stay in the notes and in `harvest company list
  --review`.
