# Sources for discovering companies: verified endpoints

Verified on **2026-09-13** with `curl` from this project (UA `job-harvest/0.1`), with no
browser and no JavaScript, which is how `harvest` would consume them. What is marked here as
**Confirmed** has been run and its response is pasted; what is marked **Hypothesis** could not
be reproduced and should not go into the code until it is.

Context: a regional company directory (the Mapa TIC that `companies pull` imports) gives a
list, but almost all of it micro and small companies, on-site, and nothing of the national
remote market. The criterion for choosing sources is *a signal of "hiring now for what I am
looking for", not completeness*.

That is why the discovery unit we are after is not "a company in a directory" but **an active
posting that fits and gives the company away**: each posting brings a name, a location and,
with luck, a website or an ATS. Sources are judged on three things:

1. **Useful filter**: can "Spain / remote / python-data" be asked of the server, or does
   everything have to be downloaded and filtered at home?
2. **What it gives about the company**: only the name (the website has to be looked up by
   hand), the website (goes into `harvest detect` as is) or the ATS directly (watchable at
   once with `jobs`).
3. **Stability**: a documented, maintained API, or an internal frontend endpoint that can
   change without notice.

## Verdict

| Source | Status | ES/remote filter | About the company it gives… | Typical companies | Verdict |
|---|---|---|---|---|---|
| [Tecnoempleo RSS](#tecnoempleo-rss) | Confirmed | term + province; remote no | name, city, salary, work mode | national consultancies and bodyshops, some product | **Yes**, first: published salary, and it costs nothing |
| [Workable (aggregated board)](#workable-jobsworkablecom) | Confirmed | country, city, `workplace`, text | name, **website**, description; ATS slug by deduction (5/5) | remote startups and scale-ups, product, English | **Yes**. The one that yields the most *watchable* companies per request |
| [SmartRecruiters (aggregated board)](#smartrecruiters-jobssmartrecruiterscom) | Confirmed with limits | only `keyword` and remote; **no country filter and no pagination** | name + **ATS identifier** (official API directly) | large corporations and IT services | **Yes, with a post-filter** on `location.country == "es"` |
| [Jobicy](#jobicy) | Confirmed | `geo=spain` (= Europe/EMEA/Anywhere) + `tag` | name; website in the posting's JSON-LD | top-tier European/American remote-first product | **Yes**, remote complement |
| [Himalayas](#himalayas) | Confirmed | `country=ES` + `q` | only name and its own slug; posting 403 without a browser | mix: talent agencies, product, marketplaces | **Maybe**. Official API, but gives no website or ATS |
| [GitHub orgs by location](#github-organizations-by-location) | Confirmed | `location:<city or region>` | **website** (`blog`), activity size | local companies with visible engineering + noise | **Yes, once**, as a local seed. Not a hiring signal |
| [BDNS](#bdns-grants) | Hypothesis | API responds, filters not verified | beneficiary (NIF + company name) | any grant recipient | **Parked**: indirect signal and filtering unsolved |
| [Euraxess](#euraxess) | Hypothesis | facets via JS, no RSS | institution | universities and centres: PhD, postdoc | **Parked**: academic |
| Remotive | Confirmed broken | — | — | — | **No**: the public API returns 16 postings in total |
| Arbeitnow | Confirmed | none | name | DACH, London, Paris | **No**: 4 remote out of 250, no country |
| WeWorkRemotely RSS | Confirmed | none | name | "Anywhere in the World" | **Not for now**: 25 items with no geography |

Not tried on purpose: **LinkedIn** as an automatic source (automating it puts the account at
risk; instead, `ingest` digests the postings saved by hand with Super+Alt+A, without a single
request — see README), **InfoJobs** (API with a partner key), **Ardán/Empresite** (directories
with no hiring signal: a huge directory does not help to choose) and the **FIC fair** (a list
of 40 names a year; imported by hand into `<config>/companies.toml`).

---

## Tecnoempleo (RSS)

**Who maintains it:** Tecnoempleo.com, a Spanish IT job portal. Private, with a business model
of paid job postings. The RSS is a service for feed readers.

**What it is:** a Spanish IT job portal, with a published salary range and little competition
per posting. It has no RSS advertised on the site; it exists in `robots.txt` as a path blocked
to crawlers, and it works.

### Endpoint

```
GET https://www.tecnoempleo.com/alertas-empleo-rss.php?te=<term>&pr=%2C<province>%2C
```

Confirmed:

| Request | Result |
|---|---|
| `?te=python` | 80 items (the most recent) |
| `?te=datos` | 80 items |
| `?pr=%2C15%2C` (one province) | 80 items; **includes the remote ones**, which Tecnoempleo indexes in every province |
| `?te=python&pr=%2C15%2C` | 65 items |
| `?te=python&en_remoto=1` | **301** to `?te=python`: the parameter is dropped |
| `?pr=15` | 301 to `?pr=%2C15%2C`: the right format is with commas |

Each `<item>`: `title`, `link` (posting), `pubDate`, and in `description` an HTML block with
`Empresa:`, `Provincia:` (`100% En remoto` when it is), `Población:` and the posting's text.
The work mode **is read from the Provincia field**, not from a parameter.

Each posting's page carries a static JSON-LD `JobPosting` with `hiringOrganization.name`,
`jobLocationType: TELECOMMUTE`, `applicantLocationRequirements`, `baseSalary`
(min/max/year) and `datePosted`. Useful for enrichment, not needed for discovery.

The company page (`/<slug>/re-<id>`) gives city, sector, description and the **number of
active postings** (Baoss: 99), but **not the corporate website**.

### Which companies show up

For `te=python` today: Arelance, Baoss, CAS Training, Sopra Steria, UST, Hays, GMV, GFT,
Inetum, Devoteam, Kyndryl, Deloitte, Accenture, Cognizant, Digital Talent Agency, Michael
Page… and some product or end-client companies: Amenitiz, Deel, FreeNow, Mecalux, Redeia,
Airbus, Merck, Eurecat. The bulk are **consultancies and bodyshops**: they are the ones who
pay to post. Salary 30-42 K in the Python/Databricks ones seen today.

### Why yes

- It covers the national remote market, with published salary, which is the data point most
  missing from the other sources.
- Zero cost: static XML, 80 items per term, no key. Two or three terms a day
  (`python`, `datos`, `backend`) is what a feed reader would do.
- Every new company that shows up with a posting that passes `[filter]` is a candidate with
  the "hiring now" signal already built in.

### Why not, or with care

- **`robots.txt` blocks the RSS path to all crawlers and to AI bots by name.** An RSS is meant
  to be read with a reader; consuming it once or twice a day, with an honest UA and without
  walking the site, is that use. Walking company pages or hundreds of postings no longer is.
  The adapter's limit: **only the RSS, and the JSON-LD page only for the postings that pass
  the filter**.
- It gives no website or ATS: it discovers the **name**. A "name → website" step is needed
  (by hand, or GitHub/Workable/DuckDuckGo) before `detect` can do anything. Large
  consultancies rarely use an ATS with a public API; for them the useful watch is the RSS
  itself, not their website.
- Many companies are intermediaries: the posting's "company" is not where the work happens.
  That is a data point for the record, not a flaw of the source.

---

## Workable (`jobs.workable.com`)

**Who maintains it:** Workable, a paid ATS for SMEs and startups. `jobs.workable.com` is its
aggregated board: every posting published by its customers who have turned on syndication.
The endpoint is the one its own frontend uses; **it is not documented** as a public API.

### Endpoint

```
GET https://jobs.workable.com/api/v1/jobs?query=<text>&location=<place>&workplace=<remote|hybrid|on_site>&pageToken=<token>
```

Confirmed:

| Request | `totalSize` |
|---|---|
| `location=Spain&workplace=remote` | **1,050** |
| `query=python&location=Spain` | 123 |
| `query=python&location=Spain&workplace=remote` | 70 |
| `location=<region>, Spain`, a small region | a dozen |
| `limit=100` | **400**: 20 per page, fixed. Pagination with `nextPageToken` → `pageToken=` (tested) |

Each posting: `title`, `location{city,subregion,countryName}`, `workplace`, `created`,
`updated`, `description`, `url` and `company{title, website, description, url}`.

**The website comes in the response.** Moreover the `apply.workable.com` slug (the one the
`sources/ats.py` adapter needs) **can be deduced from the name**: tested with `cloudlinux`,
`xenon7`, `booksy`, `action1`, `kantox` against
`apply.workable.com/api/v1/widget/accounts/<slug>`, 5/5 answer 200 with the right name. The
board's response does not include it explicitly, so the deduced slug should be verified in
the same discovery run and, if it fails, left for `detect` to find from the website.

### Which companies show up

Xenon7 (AI), Action1, CloudLinux, RealAdvisor, Booksy, Kantox, Darwin AI, BMAT, Codurance,
MediaRadar, NineTwoThree… **startups and scale-ups**, mostly remote, postings in English,
product. Few consultancies. Local ones are scarce outside the big cities.

### Why yes

- It is the source with the **best ratio of watchable companies per request**: each result
  brings a website and, in practice, an ATS. It goes into `detect`/`jobs` with no manual work.
- It filters server-side by country, city, work mode and text. 1,050 remote postings in Spain
  is a manageable universe for a weekly sweep (53 pages).
- It covers the product/remote segment that neither Mapa TIC nor Tecnoempleo covers.

### Why not, or with care

- **Internal endpoint**: it can change shape or disappear without notice. The adapter must
  fail clearly and not break the rest of the discovery run.
- Only companies that use Workable (SMEs and startups). The large ones go through Workday,
  SuccessFactors or SmartRecruiters.
- 20 per page forces pagination: 53 requests for the 1,050 remote ones. With `delay=0.7`
  that is ~40 s; acceptable once a week, not every hour.

---

## SmartRecruiters (`jobs.smartrecruiters.com`)

**Who maintains it:** SmartRecruiters, an ATS aimed at large companies. It has an **official,
documented public API** per company (`api.smartrecruiters.com/v1/companies/{id}/postings`,
the one `sources/ats.py` already uses) and an aggregated board whose search is internal.

### Endpoint

```
GET https://jobs.smartrecruiters.com/sr-jobs/search?keyword=<text>&locationType=<remote|hybrid|onsite>
```

Confirmed by reading the frontend bundle: the only parameters are `keyword`, `locationType`
and `limit` (maximum 100). Tested and **ignored**: `location`, `country`, `countryCode`,
`countries`, `offset`, `latitude/longitude/radius`.

| Request | `totalFound` | Countries in the 100 returned |
|---|---|---|
| `keyword=python` | 632 | fr 24, in 21, gb 8, us 8, **es 5** |
| `keyword=python&locationType=remote` | 44 | in 13, us 12 |
| `keyword=python Spain&locationType=remote` | 294 | **es 84** |

Each result: `name`, `company{identifier, name}`, `location{city, region, country,
remote, hybrid}`, `releasedDate`, `applyUrl`, and `actions.details` pointing to that
company's official API.

**The `company.identifier` is the `ats_slug` the adapter uses.** From discovery to watching
with no intermediate step.

### Which companies show up

Iliad, Netcompany, Eurofins, Turner & Townsend, Domino's… **international corporations and IT
services**. That is SmartRecruiters' customer profile. For Spain it remains to be seen what is
left after the post-filter; today with `keyword=python Spain` there were 84 in `es`.

### Why yes

- It gives the ATS directly and the ATS has an official API: the cleanest source towards `jobs`.
- It covers the "large company" segment that Workable does not cover.

### Why not, or with care

- **No country filter and no pagination.** There is a ceiling of 100 per query, and "Spain"
  has to go into the free text and be filtered at home on `location.country`. Several queries
  (`python Spain`, `data Spain`, `backend Spain`, `Madrid`, `Barcelona`, `remote Spain`)
  recover part of the gap, but there is no guarantee of completeness.
- Internal, undocumented search: the same risk of change as Workable.

---

## Jobicy

**Who maintains it:** Jobicy, a remote job board (private, small). Public API documented on
its site, no key.

### Endpoint

```
GET https://jobicy.com/api/v2/remote-jobs?count=50&geo=spain&tag=python
```

Confirmed: `count` maximum 50; `geo=spain` returns postings whose scope includes Spain
(`jobGeo`: Europe, EMEA, Anywhere, "EMEA, LATAM, Canada, USA"…): only 3 of 50 say "Spain"
literally, but all of them accept candidates in Spain. Fields: `companyName`, `jobTitle`,
`jobGeo`, `jobLevel`, `jobIndustry`, `pubDate`, `url` (page on Jobicy).

Each posting's page carries a static JSON-LD `JobPosting` with
**`hiringOrganization.url` = the company's website** and the full list of accepted countries.
One extra request per posting that passes the filter, and the website goes into `detect`.

### Which companies show up

Canonical, Grafana Labs, Supabase, Zapier, Datadog, DuckDuckGo, Nebius, Remote, Toptal,
Veriff, Synthesia, Vonage, Autodesk, TRM Labs… **top-tier remote-first product**, in English,
salaries on another scale. International remote-first, with its caveat: it changes the tax and
contract conversation.

### Why yes

- High quality per posting, and companies that almost always have an ATS with an API
  (Greenhouse, Ashby, Lever), so watching them afterwards is cheap.
- A stable API designed for this, with a geographic-scope filter.

### Why not, or with care

- Small volume (50 per query, no documented pagination) and a bias towards senior/staff.
- "Europe" is not "Spain": some require residence in a specific country or hiring through an
  EOR. That shows in the posting's JSON-LD, not in the listing.

---

## Himalayas

**Who maintains it:** Himalayas, a remote job board. **Official, documented public API**
(`himalayas.app/api`, "current as of Sep 13, 2026"), no key, with a limit of 20 per page and
a declared rate limit. They ask for a link back and no republishing on third-party sites.

### Endpoint

```
GET https://himalayas.app/jobs/api/search?q=<text>&country=ES&sort=recent&page=<n>
GET https://himalayas.app/jobs/api?limit=20&cursor=<cursor>        # full browsing
```

Confirmed: `q=python&country=ES` → 634; `q=data&country=ES&worldwide=true` → 514.
Fields: `companyName`, `companySlug`, `title`, `locationRestrictions[]`,
`timezoneRestrictions[]`, `minSalary/maxSalary/currency`, `seniority`, `pubDate`,
`applicationLink` (page on Himalayas).

**The posting's page returns 403 to clients without a browser** (tested with two UAs).
There is no way to reach the website or the ATS from the API: it stops at name + slug.

### Which companies show up

lemon.io, micro1, Dura Digital, GR8 Tech, Typeform… a mix of **talent marketplaces, agencies
and some product**. 70 % of the results with `country=ES` had no country restriction (`[]`),
that is, "worldwide" relabelled.

### Verdict: maybe

It is the most formal API of all, but it brings what we need least (names without a website)
and overlaps with Jobicy in the good segment. It only makes sense if a generic "name →
website" step exists later that also serves Tecnoempleo. Until then, out.

---

## GitHub: organizations by location

**Who maintains it:** GitHub. Official, stable REST API. Without a token: 10 searches/min and
60 requests/h; with a personal token: 30/min and 5,000/h.

### Endpoint

```
GET https://api.github.com/search/users?q=type:org+location:<place>&per_page=100
GET https://api.github.com/orgs/<login>          # blog (website), public_repos, created_at, updated_at
```

Confirmed:

| `location:` | Organizations |
|---|---|
| a mid-sized city | about 70 |
| its autonomous community | about 40 |
| a small city | fewer than 10 |

### Which companies show up

Local companies with visible engineering, research centres and university groups. And obvious
noise: meetups, associations, sports clubs, personal accounts with `type:org`.

### Why yes

- It is the only **local** source with the website included and at zero cost, and it finds
  companies a regional directory does not have: in the test, most of the good ones were not
  in `<data>/mapatic.csv`.
- "They publish code" is a signal of engineering culture.
- One or two hundred orgs in total, one pass, and it is done: it is not a recurring source.

### Why not, or with care

- **It is not a hiring signal.** It serves to feed `detect`, and it is `detect` that says
  whether there is a careers page or an ATS. Many orgs are dead (`updated_at` from 2023).
- 30-40 % noise: it needs a manual cull or a filter on `public_repos >= 3` and a non-empty
  `blog`.

---

## BDNS (grants)

**Who maintains it:** IGAE, Ministry of Finance. The Base de Datos Nacional de Subvenciones
(national grants database). Public API of the new portal (`infosubvenciones.es/bdnstrans/api/…`),
with documentation rendered in JavaScript that could not be read without a browser.

### Endpoint

```
GET https://www.infosubvenciones.es/bdnstrans/api/concesiones/busqueda?page=0&pageSize=50&vpd=GE&descripcion=<text>&fechaDesde=dd/mm/yyyy
GET https://www.infosubvenciones.es/bdnstrans/api/convocatorias/busqueda?page=0&pageSize=50&vpd=GE&descripcion=<text>
```

Confirmed that they answer paginated JSON (`content`, `totalElements`, `totalPages`) with
`beneficiario` (NIF + company name; natural persons masked), `importe`, `convocatoria`,
`nivel1/2/3` (granting administration). **Not confirmed**: how to filter by region or by body
(GAIN, CDTI); `descripcion=GAIN` returned grants from the Diputación de Bizkaia, so the
parameter does not do what it seems to.

### Verdict: parked

The idea (recipients of R&D and digitalisation grants = companies investing in technology
now) is still good, and the source is public and stable. But it is an **indirect** signal
(money received, not an open position) and the filtering is unsolved. A high cost for a
second-order signal. Once the first-order sources are running smoothly, come back here.

---

## Euraxess

**Who maintains it:** the European Commission. A job portal for researchers.

Confirmed: a paginated HTML listing (`/jobs/search?page=N`, ~690 pages of 10), with no RSS at
the usual paths (404 on `/jobs/search/rss`, `/jobs/search/feed`, `/rss.xml`). The country
filter is a facet loaded by JavaScript; the `f[0]=…country…` variants tried returned the
listing unfiltered or empty.

Content of the first page: ATER, PhD, postdoc, senior lecturer. **Academic.** Useful for
teaching posts; for R&D contracts or data technicians in technology centres and universities,
not much.

### Verdict: parked

For specific centres it is better to watch their careers pages directly with `jobs`
(`sources/pages.py`), which is what the project already does. If the academic channel is ever
wanted, the facet has to be solved with a browser (`dev-browser`), and the right term is
probably `offer_country`, with values that are not the country's name.

---

## Discarded after trying them

- **Remotive** (`remotive.com/api/remote-jobs`): answers 200 but with **16 postings in
  total**, with or without `category`/`search`. The public API is capped. Out.
- **Arbeitnow** (`arbeitnow.com/api/job-board-api`): 250 per page, no country filter;
  London 29, Paris 24, Berlin 20; **4 remote out of 250**. DACH bias. Out.
- **WeWorkRemotely** (`/categories/remote-programming-jobs.rss`): 25 items, region
  "Anywhere in the World" on all of them, no structured company. Marginal; out for now.

---

## What is missing between discovering and watching

The sources fall into three groups by what they give about the company, and that dictates the
work left afterwards:

| They give… | Sources | Next step |
|---|---|---|
| **The ATS directly** | SmartRecruiters (`identifier`), Workable (deduced slug) | Nothing: `jobs` already watches it |
| **The website** | Workable, Jobicy (JSON-LD), GitHub (`blog`) | `harvest detect` on the website |
| **Only the name** | Tecnoempleo, Himalayas | A "name → website" step that **does not exist**: by hand, or a search engine. Without it, Tecnoempleo discovers companies that can only be followed through the RSS itself |

And one common rule of etiquette, since none of these sources owes us anything: an honest UA
(the one in `config.toml`), a `delay` between requests, a response cache, and **a reader's
frequency, not a crawler's**: RSS and APIs once or twice a day; aggregated boards once a week;
GitHub once, and whatever is worth it into `<config>/companies.toml`.
