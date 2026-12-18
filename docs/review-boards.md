# Reviewing boards with a browser

Procedure for an agent with dev-browser. It covers what `harvest jobs` cannot do on its own, in
two jobs:

- **A. Own pages that changed.** `jobs` watches careers pages without an ATS by fingerprint and,
  when they change, records `board-changed` in the company. It cannot read postings on them: you
  do that, and close it with `board-reviewed`.
- **B. Boards that do not serve `job-harvest`** (HTTP 403, almost always Factorial). We do not
  pose as a browser: they are looked at with a real one. Factorial sometimes answers 404 instead
  of 403: the page exists, but not for our User-Agent.

What you find goes in through the same commands as everything else: postings, through `harvest
note`; what you learn about the board, through `harvest company log`. The model is in
[entity-model.md](entity-model.md), "Company".

## Rules

- **Nothing invented.** A posting is a specific position with a title on the page. «Envíanos tu
  CV» or «siempre buscamos talento» is not a posting: it is said in the `board-reviewed` and
  that is all.
- **What you prove, quoted literally**: the title as it appears, «3 ofertas» as the page says it.
  What you interpret, stated as interpretation.
- **Save the page you use as proof** (below, "Evidence"). It has retention, so the quote in the
  detail is the proof that lasts.
- **No account, no captcha and no LinkedIn.** If the page asks you to log in or for a captcha,
  you leave it and say so: the user does it if they want.
- **A person's pace.** One company after another, without opening dozens of tabs at once.
- **Nothing is sent.** Here one only looks and records; applying is [applying.md](applying.md).

## Evidence

With dev-browser, the rendered HTML of the page that proves something is saved in:

```
<data>/evidence/browser/<YYYY-MM-DD>_<slug>.html      (another on the same day: _<slug>_2.html)
```

and cited as source `browser:<YYYY-MM-DD>_<slug>`. It is a folder separate from what `harvest
platforms` downloads, with the same retention of `[evidence]`, which that command applies. The
source expires, and that is why every line that takes a piece of data from it carries in the
detail the literal text that proves it (`--check` requires it).

## A. Own pages that changed

1. `harvest company list --review --json`: the companies with an unreviewed change and since
   when.
2. For each one, `harvest company show <slug> --json`: the board (`listing`, channel, contact),
   its postings already recorded and the log.
3. Open the `listing` with dev-browser and save the evidence. Look for postings: on the page
   itself or in what it links as «ofertas», «vacantes», «trabaja con nosotros».
4. For each posting, first as a dry run, to see whether it already exists and whether it passes
   the `jobs` filter:

   ```sh
   harvest note --company "<name from company show>" --title "<literal title>" \
       --url <URL of the posting> --origin company-site --data llm \
       --description - --dry-run --json < description.txt
   ```

   - `--company` is the `name` that `company show` gives: that way the posting's slug links to
     the company.
   - `--url` is the posting's identity: its own if it has one. If there is only a block on the
     shared page, `<listing>#<slug-of-the-title>`.
   - `--description`: the posting's text, copied, not summarized.
   - `existed: true` → nothing to do, unless its note came out without a description («no
     description in the API»): then `harvest status describe <note> --description - --source
     browser:<evidence> --data llm`, with the same text. `passes_filter: false` → you do not
     record it (jobs would not either), but you name it in the reviewed line.
   - If all is well, the same command without `--dry-run`.
5. Close the review, **also if there was nothing**:

   ```sh
   harvest company log <slug> board-reviewed --source browser:<evidence> \
       --detail "2 postings: <file>, <file>; «Técnico de sistemas» does not pass the filter"
   ```

   Without postings: `--detail "no postings: <what changed, e.g. the footer or a news item>
   changed"`.
6. If the page is no longer the careers page (it redirects, 404, something else) or now lists
   the postings on an ATS: `board-removed` for the page, with the reason in the detail, and, if
   there is an ATS, a new `board` as in B. The review is closed all the same with
   `board-reviewed`.

## B. Boards that do not serve `job-harvest`

1. The candidates come from two places; both commands go to the network but write nothing:
   - `harvest boards --dry-run --json`: `pending` entries whose `reason` says `HTTP 403` (or
     401). They are boards that could never be checked.
   - `harvest jobs --dry-run --json`: `errors` with `HTTP 403`, or `HTTP 404` on a board that
     used to read fine. They are boards already recorded that `jobs` cannot read: their postings
     only come in if you look at them. If with the browser the 404 is real, it is a
     `board-removed` (A, step 6).
2. Open the listing (or the careers page of the pending one) with dev-browser and save the
   evidence.
3. If it lists postings and the board **was not recorded**, record it:

   ```sh
   harvest company log <slug> board --field platform=<ats> --field listing=<url> \
       --field channel=ats --source browser:<evidence> \
       --detail "«N ofertas» at <url>, seen with a browser (job-harvest gets a 403)"
   ```

   `platform` only if the page proves it (the ATS's domain, its resources); otherwise, `page`.
   A `,` and a `)` in a URL are written `%2C` and `%29`.
4. Record its postings as in A, step 4: `jobs` will never see them. If `jobs` does read the
   listing but not each posting's page (Factorial, some days), the notes come out without a
   description: it is completed as in A, step 4, with `harvest status describe`.
5. If it says there are no vacancies, nothing is recorded: it goes in the summary.

## When done

A summary for the user: which companies you looked at, which new postings there are (with their
file), which boards you recorded or removed, and what you could not see (login, captcha, doubts).
Afterwards, `harvest company list --check` and `harvest status --check` have to come out clean.
