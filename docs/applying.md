# Applying: filling in a form and saving a copy

Procedure for an agent that fills in an application with dev-browser while the user watches. It
does two things at once: it **uses the cheatsheet** for what already has an answer, and it
**extends it** by asking the user what is missing. Extending is not a separate step: the
cheatsheet is computed from the form copies, so what the user answers goes into it when the copy
is saved (`harvest form save`). An answer that does not end up in a saved copy is lost. With
every application there is less to ask. The reasoning behind the design is in
[entity-model.md](entity-model.md), in "Forms and cheatsheet".

## Rules

- **The user confirms submitting, right before**, every time (AGENTS.md, "Outward"). The agent
  fills in; the submit button is not pressed without a "yes" to that specific form.
- **LinkedIn is not touched.** A LinkedIn quick application is done by the user by hand; only
  ATS and company-website forms come in here.
- **Nothing invented as a good answer.** An answer the user has not seen is not saved with an
  origin. If you leave a field unconfirmed, it goes without an answer.
- **The label and the options are copied literally**, as the page shows them: they are the proof
  of what was asked. The key (the canonical question) is yours to set, and it is interpretation.
- **The copy is always saved**, also if in the end nothing is submitted: what a form asks for is
  worth just as much.

## Before opening the form

1. `harvest status show <note> --json`: where one applies (`form`, `ats_url` or `url`) and on
   which `platform`, if it is proven.
2. Agree with the user on the **category**: the CV being handed in. It is one of
   `[forms].categories` in the profile (`harvest profile`). The files, **always with `harvest
   cv`**, never by searching the directories (someone else's CV may be right next to it):
   - `harvest cv <category> --format md`: the source. The data answered with origin `cv` (name,
     experience, education) come from there, and its frontmatter carries form fields already
     thought out.
   - `harvest cv <category> --photo no|yes`: the PDF to attach, following "With or without a
     photo" (below). `--format docx` if the form asks for Word.
   - `--lang <code>`: the same CV in another language of `[forms].languages`, for a posting
     written in that language. The language does not change the category; like the photo, it
     goes in the detail of the `submitted`.
   - If it fails (the file is missing, or `CV_MD`/`CV_PDF` in `.env.local`), you tell the user;
     do not look for a similar one.
3. `harvest cheatsheet --category <cat> --json`: the current answers for that category. Each
   question carries `current` (per category), `variants` (literal labels already seen) and
   `history`.

### With or without a photo

Decided with the user; it also applies to unsolicited applications:

- **Without a photo**, by default: ATS and forms (a machine reads it first) and technology or
  product companies, even small ones.
- **With a photo**: an email to a person at a small, traditional company (a local consultancy,
  an industrial company with an IT department), or when the posting or the company asks for it.
- When in doubt, without a photo, and tell the user.

The variant always goes in the detail of the `submitted` or of the `unsolicited` ("CV data
without photo", "CV data in English without photo"): that way one can later compare how many
replies each one brings.

## Filling in

With dev-browser (its skill explains how), on the form's page. A captcha is solved by the user
in the visible window.

### If the portal asks for an account

The passwords live in the KeePassXC database of `ACCOUNTS_KDBX`, outside the project, and are
used through Secret Service: the database has to be open and unlocked in KeePassXC (`harvest
account list` says if it is not). **Neither the agent nor the output of any command sees a
password**:

```sh
harvest account create crowdstrike-workday --url <where one logs in> --user <email>
harvest account fill crowdstrike-workday --page <tab> \
    --field '[data-automation-id=password]' --field '[data-automation-id=verifyPassword]'
```

`create` generates the password and stores it; `fill` types it into those fields of the
dev-browser tab. The site is a short, unique name: Workday creates one account per company
(`<company>-workday`); a portal with a single account for everything, its own name
(`tecnoempleo`). To log in again, the same `fill` on the password field.

Workday, specifically: its «Sign In» button opens the form in a pop-up window, on top of the
page's own, and both have the same fields. The one in the pop-up is filled in and submitted:
`--field '[data-automation-id=popUpDialog] [data-automation-id=password]'`. The session expires
if a step sits too long without saving, and whatever was not saved is lost: on each step, «Save
and Continue» as soon as it is complete.

In the form copy, the account step goes in like any other: the email with its answer and the
password **without an answer, always** (the cheatsheet learns that it was asked for, not what was
entered). The field's value is not read after filling it in.

For each field, first: **is it a question already in the cheatsheet?** Compare the label with the
`variants` of each key. The same question in other words uses the same key; that way it is
grouped and inherits the answers. If you are unsure whether it is the same one (similar but asks
for something else, or another field type), treat it as new and tell the user: merging two
different questions is worse than having one repeated.

Then, depending on what there is:

| Case | What you do | `origin` |
|---|---|---|
| There is a current answer for the category and it comes from `common` or `exceptions` | you enter it | `common` |
| There is a current answer for the category, from a form | you enter it and show it to the user | `proposal-accepted`; `dictated` if they change it |
| The user changes a current answer | you enter the new one: when the copy is saved it becomes the current one, and the previous one stays as history | `dictated` |
| The question has a conflict (`⚠` in the cheatsheet) | you reuse nothing: you ask, and propose separating the label with `[regroup]` | `dictated` or `proposal-accepted` |
| There is only an answer for another category | you show it as a starting point and ask: does it do, does it change, or is it common? | `proposal-accepted` if accepted; `dictated` if changed |
| New question | you propose an answer, based on the CV and the posting, or you ask | `proposal-accepted` or `dictated` |
| A piece of data from the CV, or the attachment itself | you enter it; the agent uploads the attachment if it can and, if not, the user does | `cv` |
| It will not be answered (optional) | you leave it empty | empty |

Until there is a cheatsheet with answers, it is better to gather the new questions and ask them
together than to interrupt field by field.

**Marking as common.** If the user says an answer is valid for any CV (phone, email,
availability…), add it to `<data>/cheatsheet.toml` under `[common]`, in front of them and showing
them the line. If it is different for a specific category, it goes in `[exceptions.<category>]`.
It is the user's file: no command writes it, and you only do when they ask you to.

```toml
[common]
phone = "+34 …"
availability = "immediate"

[exceptions.data]
availability = "two weeks"

# A label that was grouped under a key that is not its own: literal label → key.
[regroup]
"Describe tu experiencia" = "experience-text"
```

## Saving the copy

Before submitting, the JSON of what is on screen:

```json
{
  "url": "https://acme.teamtailor.com/jobs/123/applications/new",
  "platform": "teamtailor",
  "category": "backend",
  "fields": [
    {"key": "phone", "label": "Teléfono", "type": "phone", "required": true,
     "answer": "+34 …", "origin": "common"},
    {"key": "about-me", "label": "Cuéntanos sobre ti", "type": "paragraph",
     "required": false, "answer": "…", "origin": "proposal-accepted"},
    {"key": "work-mode", "label": "¿Qué modalidad prefieres?", "type": "select",
     "options": ["Remoto", "Híbrido", "Presencial"], "answer": "Remoto", "origin": "dictated"}
  ]
}
```

- `platform`: only if it is proven (the note's, or the catalog's if the page is without doubt
  that ATS's); otherwise, empty.
- `type`: one of `[forms].types` in `config.toml`.
- `key`: slug of the question. Reuse the one from `harvest cheatsheet` when it is the same
  question in other words; that way they are grouped. A new question, a new key.
- `date` is optional (by default, today).

```sh
harvest form save <note> --json < copy.json
```

It validates everything at once and says what fails. It returns the `id` and the `source`
(`form:<id>`). Retrying with the same copy does not duplicate it.

## Submitting and recording it

1. You show the user the summary (field, answer, origin) and wait for their confirmation.
2. You submit (or they do).
3. Record it, with the CV variant in the detail:

   ```sh
   harvest status log <note> submitted --field via=ats --source form:<id> \
       --detail "CV <cat> without photo"
   ```

   `via` is `form` if it is the company's website and not an ATS, and the portal's name
   (`tecnoempleo`) if it was submitted from a job portal; a new portal is added to `values.via`
   of `[events.submitted]`. If it was not submitted, there is no `submitted`: the copy stays all
   the same.

## Phase 2: without asking

When the coverage of `harvest cheatsheet --category <cat>` (how much of the last form of each
platform would already be answered with the cheatsheet alone) is close to the total, the agent
may fill in without asking whatever has a current answer for that category. It stops at a new
question, one with a conflict (`⚠`), or one that only has an answer in another category.
Submitting still requires the user's confirmation until they decide otherwise.
