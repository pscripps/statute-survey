# State code sources — the backbone digest

The official statutory-code home per jurisdiction, plus a citation→URL **pattern** where one is
cleanly derivable. This is **topic-agnostic**: the hosts/patterns below address any statute in that
state's code, not just the public-records statutes they were derived from.

> **Provenance.** Base URLs and patterns below were derived on **2026-06-29** from the live official
> deep links embedded in NCSL's *Public Records Law and State Legislatures* survey (the per-section
> links it published per state). Hosts are therefore **real and current as of that source**, a big
> step up from guesswork — but **patterns are derived, not verified at scale.**
>
> **How the skill must use this (important):** treat a pattern as a **fast-path hint** to skip a
> search — try it first. If it 404s, returns empty, or the page clearly isn't the section, **do not
> trust it** — fall back to: (1) site search on the official host, then (2) Claude-in-Chrome, then
> (3) a trustworthy backup (Justia/Cornell LII) as a non-sole source. Never present a pattern-built
> URL as the consulted deep link unless a retrieval actually succeeded on it.
>
> **Maintenance (end-of-run checklist - the run is not done until this is done):**
> 1. Read the run's fetch log (regime-atlas: `logs/fetch-log.jsonl`) - it is the evidence this
>    digest distills; every attempt, success and failure, is a line there.
> 2. For each state touched, compare the log's outcomes to the row: promote (`host-known` →
>    `pattern-verified` once a pattern actually returned the right section) or demote (to
>    `Chrome-required` on failure).
> 3. Update the access note / pattern / last-verified for every promoted or demoted row.
>
> Per-site format-prediction beyond a single pattern is deferred.
>
> **Re-test rule (don't overcook a stale verdict).** An access note is a snapshot — sites get
> rebuilt. Before relying on a *difficult* row (`Chrome-required` / `PDF` / `stale-link` /
> `Lexis-routed`) whose `last verified` is older than ~6–12 months, **re-run the cheap path test
> first** — the easy way may now work, and you'd skip Chrome for nothing. (Conversely, when a
> `headless-OK` fast-path fails, that's the signal to re-test and possibly demote.) The point is to
> avoid both stale pessimism and stale optimism; the label earns its keep only while it's fresh.
>
> **Access notes** (a 2026-06-29 headless triage classified one known section per state):
> `headless-OK` (plain GET returned the section text — fastest path) · `PDF` (serves a compressed
> PDF; needs a PDF read or Chrome) · `Chrome-required` (blocked, timed out, or JS-rendered — go
> straight to the browser) · `search-required`/`stale-link` (recorded URL is dead/erroring; discover
> via search) · `recheck` (ambiguous triage result — confirm before trusting) · `Lexis-routed`
> (publisher is `advance.lexis.com`, untested; treat like Chrome) · `unverified` (no data).

> **Derivability ≠ confidence.** A `—` in the pattern column means only "you can't *build* the URL
> from the cite, so always search/navigate for it" — a **speed** cost, not a **trust** cost. Big,
> well-indexed states (IL, NJ, KY, LA) are non-derivable yet easy to verify; general search resolves
> the cite regardless of an opaque URL id. Do not treat a non-derivable row as low-confidence or as
> needing extra verification — that's a separate axis (reachability + indexing), tracked in the access note.

`{sec}` = full section number as cited (e.g. `42.56.280`); `{ch}` = chapter; `{t}` = title.

*Access notes below reflect the 2026-06-29 headless triage. **★ = flipped from assumed-hard to
headless-OK** — sites that quietly got easier (the re-test rule paying off).*

| Jurisdiction | Official base URL | citation→URL pattern | Access note | Last verified |
|---|---|---|---|---|
| AL Alabama | https://alison.legislature.state.al.us | `/graphql?query=codesOfAlabama(where:{displayId:{eq:"{sec}"}})…` (GET; returns title/content/history) | headless-OK via GraphQL API only — the reader page `/code-of-alabama?section={sec}` is a Next.js shell with no text headless | re-test 2026-07-02 |
| AK Alaska | https://www.akleg.gov | `/basis/statutes.asp?media=print&secStart={sec}&secEnd={sec}` (clean per-section/range HTML; the bare `#anchor` URL is a JS shell) | headless-OK via print-range params; serves undeclared windows-1252 — decode cp1252 | re-test 2026-07-02 |
| AZ Arizona | https://www.azleg.gov | — (title-level only) | headless-OK | triage 2026-06-29 |
| AR Arkansas | https://advance.lexis.com | — | Chrome-required, NOT agreement-gated. FindLaw-in-Chrome is the fast path (curl 403): `codes.findlaw.com/ar/...`; official Lexis not headless-reachable (arkleg JS onclick, session-bound config). Currency litmus: 25-19-105(b)(28) Governor-security present = post-Sept-2023 amendment | re-test 2026-07-02 |
| CA California | https://leginfo.legislature.ca.gov | `/faces/codes_displaySection.xhtml?lawCode={CODE}&sectionNum={sec}.` (note trailing dot; pattern-verified via Civ. Code 1798.90.51; page chrome precedes the text — slice from the section body) | headless-OK | re-test 2026-07-10 |
| CO Colorado | https://advance.lexis.com (backup: colorado.public.law) | — | Lexis official CAPTCHAs on full-doc open (dead end for automation). **Official curl-able alternative: OLLS annual PDFs `content.leg.colorado.gov/sites/default/files/images/olls/crs{year}-title-{NN}.pdf`** (pdftotext -layout). colorado.public.law = headless-OK (verified verbatim against the OLLS crs2024 PDF 2026-07-02) | re-test 2026-07-02 |
| CT Connecticut | https://www.cga.ct.gov | `/current/pub/chap_{ch}.htm#sec_{sec}` (needs chapter) | headless-OK — but serves an incomplete TLS chain (missing GoDaddy G2 intermediate): curl OK; Python urllib needs SSL_CERT_FILE with the intermediate appended | re-test 2026-07-02 |
| DE Delaware | https://delcode.delaware.gov | `/title{t}/c{ch}/index.html` (chapter index) | headless-OK | triage 2026-06-29 |
| FL Florida | https://www.leg.state.fl.us | `/Statutes/…/Sections/{padded}.html` (zero-padded ranges) | headless-OK | triage 2026-06-29 |
| GA Georgia | https://advance.lexis.com | — | Chrome-required, NOT agreement-gated: the free Lexis portal `lexisnexis.com/hottopics/gacode/` (from legis.ga.gov) auto-mints a public session and opens to the OCGA TOC, no terms click — but as of 2026-07-10 it CAPTCHAs the FIRST document open (PawFirstDocAccess); one human click clears the session, then sections open normally. Search results still render partial section text + history line without the CAPTCHA (good for currency checks). WARNING: FindLaw GA can be STALE — 35-1-22 showed current-as-of 2024-03-28, missing the Ga. L. 2025 SB 153 amendment (eff. 2025-07-01); check FindLaw's current-as-of line against the Lexis history line before relying | re-test 2026-07-10 |
| HI Hawaii | https://www.capitol.hawaii.gov | `/hrscurrent/Vol…/HRS{chap}/HRS_{sec}.htm` (needs volume) | Chrome-required - Cloudflare-gated at the HTTP layer (curl 403 even with a full browser UA + Accept/Referer/Language headers; NOT UA-fixable). In Chrome each section is a trivial static `.htm` (get_page_text first-try); dir listing `/HRS{ch}/` (no filename) shows every file's mod-date = currency check; `HRS_{ch}-.htm` is the chapter TOC; sections zero-padded, subsections like 92F-15.5 -> `HRS_0092F-0015_0005.htm` | re-test 2026-07-02 |
| ID Idaho ★ | https://legislature.idaho.gov | `/statutesrules/idstat/Title{t}/T{t}CH{ch}/SECT{sec}/` | headless-OK (browser UA; 2026-06-29 timeout did not recur) | re-test 2026-07-01 |
| IL Illinois ★ | https://www.ilga.gov | `/Legislation/ILCS/Articles?ActID={id}&ChapterID={ch}` (new scheme; whole act ~660KB) | headless-OK; old `/legislation/ilcs/ilcs3.asp` URLs 500 | re-test 2026-07-01 |
| IN Indiana | https://iga.in.gov | `/legislative/laws/{year}/ic/titles/{ttt}#{sec}` | headless-OK via a STATIC endpoint: `iga.in.gov/ic/{year}/Title_{N}.html` (whole-title HTML, plain curl GET; the SPA hides section bodies but this file serves them; sections are `div.section#{sec}` anchors, slice at the next anchor). `Title_{N}.json` = TOC only (no bodies) | re-test 2026-07-02 |
| IA Iowa | https://www.legis.iowa.gov | `/docs/code/{year}/{sec}.pdf` | PDF | triage 2026-06-29 |
| KS Kansas | https://ksrevisor.gov (was www.ksrevisor.org; old URLs 301-redirect) | `/statutes/chapters/ch{ch}/0{ch}_00{art}_00{sec}.html`-style zero-padded per-section pages; chapter index `/statutes/ksa_ch{ch}.html` | headless-OK | re-test 2026-07-02 |
| KY Kentucky | https://apps.legislature.ky.gov | — (opaque id; serves a PDF) | PDF | triage 2026-06-29 |
| LA Louisiana | https://www.legis.la.gov | — (opaque `?d=` id; discover via search, then fetch works) | headless-OK · search-to-discover | triage 2026-06-29 |
| ME Maine | https://legislature.maine.gov | `/legis/statutes/{t}/title{t}sec{secnum}.html` | headless-OK | triage 2026-06-29 |
| MD Maryland | https://mgaleg.maryland.gov | `/mgawebsite/Laws/StatuteText?article={art}&section={sec}` | headless-OK | triage 2026-06-29 |
| MA Massachusetts | https://malegislature.gov | `/Laws/GeneralLaws/Part…/Title…/Chapter{ch}/Section{sec}` | headless-OK | triage 2026-06-29 |
| MI Michigan ★ | https://www.legislature.mi.gov | `/Laws/MCL?objectName=mcl-{sec}` (new scheme, e.g. mcl-15-233) | headless-OK (browser UA) | re-test 2026-07-01 |
| MN Minnesota | https://www.revisor.mn.gov | `/statutes/cite/{sec}` | headless-OK | triage 2026-06-29 |
| MS Mississippi | https://advance.lexis.com | — | Chrome-required, NOT agreement-gated. FindLaw-in-Chrome fast path (curl 403): `codes.findlaw.com/ms/...`, current-as-of Jan-2025 = post the two 2024 amendments to 25-61-5 (7-working-day cap); NOTE 25-61-5 self-repeals 7/1/2028. electronic_format is in 25-61-10(2) | re-test 2026-07-02 |
| MO Missouri | https://revisor.mo.gov | `/main/OneChapter.aspx?chapter={ch}` (chapter-level) | headless-OK | triage 2026-06-29 |
| MT Montana | https://mca.legmt.gov (live MCA host; www.leg.mt.gov → archive.legmt.gov placeholders) | `/bills/mca/title_{tttt}/chapter_{cccc}/part_{pppp}/section_{ssss}/{tttt}-{cccc}-{pppp}-{ssss}.html` + `sections_index.html` per part | headless-OK | re-test 2026-07-02 |
| NE Nebraska | https://nebraskalegislature.gov | `/laws/statutes.php?statute={sec}` | headless-OK | triage 2026-06-29 |
| NV Nevada | https://www.leg.state.nv.us | `/nrs/nrs-{ch}.html` (chapter; `#NRS{ch}SecNNN` anchors) | headless-OK; serves undeclared windows-1252 — decode cp1252 or quotes with curly apostrophes corrupt | re-test 2026-07-02 |
| NH New Hampshire | https://gc.nh.gov (was gencourt.state.nh.us; old URLs 301-redirect) | `/rsa/html/{titleRoman}/{ch}/{sec}.htm` | headless-OK | re-test 2026-07-02 |
| NJ New Jersey | https://lis.njleg.state.nj.us | — (gateway.dll frameset/JS portal) | Chrome-required (NXT frameset) but DOES render CURRENT statute text in Chrome, incl. the amendment-history footer (currency proof); node deep-link `.../nxt/gateway.dll/statutes/1/{vol}/{node}?f=templates$fn=document-frame.htm$3.0`. WARNING: FindLaw NJ is STALE (pre the 2024 OPRA overhaul P.L.2024 c.16) - do not use it for current NJ law | re-test 2026-07-02 |
| NM New Mexico | https://nmonesource.com | — (JS-rendered) | headless-OK via the Qweri chunk JSON API: `nmonesource.com/w/nmos/{docId}/document/chunk/getContentByDocumentFragmentAnchorText?anchorText={a}` (docId + per-section anchors from `/w/nmos/{docId}/includes.js`; chapter-to-item map at `/nmos/nmsa/en/nav_date.do?iframe=true`; ch.14 IPRA = item 4383, docId 1518602). Whole-chapter PDF also at `/nmos/nmsa/en/4383/1/document.do`. Strip htmlContent tags before snapshotting | re-test 2026-07-02 |
| NY New York | https://opengovernment.ny.gov (Committee on Open Government, Dept of State) | FOIL full text at `/foil-law-text` (official PDF) | headless-OK via the official COOG full-text PDF. public.leginfo.state.ny.us CGI is dead (404); nysenate.gov 403s headless but RENDERS in Chrome (get_page_text returns clean full-section text in one call). Enacted Consolidated Laws (nysenate) match the COOG PDF except two cosmetic variants: a comma in 87(3)(c) and "acknowledgment" vs "acknowledgement" in 89(3)(a) | re-test 2026-07-02 |
| NC North Carolina | https://www.ncleg.gov | `/Laws/GeneralStatuteSections/Chapter{ch}` (chapter) | headless-OK | triage 2026-06-29 |
| ND North Dakota | https://www.ndlegis.gov | `/cencode/t{tt}c{cc}.pdf` (chapter) | PDF | triage 2026-06-29 |
| OH Ohio | https://codes.ohio.gov | `/orc/{sec}` | headless-OK | triage 2026-06-29 |
| OK Oklahoma | https://www.oklegislature.gov | — (title index only) | headless-OK | triage 2026-06-29 |
| OR Oregon | https://www.oregonlegislature.gov | `/bills_laws/ors/ors{ch}.html` (chapter, ~800KB) | headless-OK; serves windows-1252 — decode cp1252. Public-records review petitions: AG = ORS 192.411, DA (local bodies) = 192.415 (192.401 is the health-board special path) | re-test 2026-07-02 |
| PA Pennsylvania ★ | https://www.legis.state.pa.us | `/cfdocs/legis/LI/uconsCheck.cfm?txtType=HTM&yr={yr}&sessInd=0&smthLwInd=0&act={n}` (act-level) | headless-OK (browser UA); Pa Code regs at `pacodeandbulletin.gov` also headless-OK | re-test 2026-07-01 |
| RI Rhode Island | https://webserver.rilegislature.gov | `/Statutes/TITLE{t}/{t}-{ch}/{sec}.htm` | headless-OK | triage 2026-06-29 |
| SC South Carolina | https://www.scstatehouse.gov | `/code/t{tt}c{ccc}.php` (chapter, zero-padded) | headless-OK | triage 2026-06-29 |
| SD South Dakota ★ | https://sdlegislature.gov | `/api/Statutes/{sec}.html` (JSON-ish API serves the section) | headless-OK via API; the human-facing `/Statutes` pages remain JS | re-test 2026-07-01 |
| TN Tennessee | https://advance.lexis.com | — | Chrome-required, NOT agreement-gated. FindLaw-in-Chrome fast path (curl 403): `codes.findlaw.com/tn/...`. TRAP: 10-7-504 exemptions is ~100K chars and blows the get_page_text 50K cap - use 800-char `JSON.stringify(substring)` windows. 503(a)(7)(C) self-repealed 7/1/2025 (still in FindLaw Jan-2024 text) | re-test 2026-07-02 |
| TX Texas | https://statutes.capitol.texas.gov (backup: texas.public.law) | official `/Docs/{CODE}/htm/{CODE}.{ch}.htm#{sec}` now a JS SPA — use **texas.public.law** instead | the `statutes.capitol.texas.gov/Docs/...` path is only the Angular shell, BUT the real chapter text is a static curl-able file at **`tcss.legis.texas.gov/resources/{CODE}/htm/{CODE}.{ch}.htm`** (headless-OK - found via Chrome resource list). `texas.public.law` also headless-OK (verified verbatim against the tcss official file 2026-07-02) | re-test 2026-07-02 |
| UT Utah | https://le.utah.gov | `/xcode/Title{t}/Chapter{ch}/C{sec}_<datestamp>.html` — the bare `{sec}.html` page is a JS shell; read its `versionDefault` JS var to get the versioned content page, which serves clean text | headless-OK via versioned content page only | re-test 2026-07-02 |
| VT Vermont | https://legislature.vermont.gov | `/statutes/section/{tt}/{ccc}/{sssss}` (zero-padded; `00317a` form works for lettered sections) | headless-OK — but incomplete TLS chain (missing GlobalSign RSA OV intermediate): curl OK; Python urllib needs SSL_CERT_FILE with the intermediate appended | re-test 2026-07-02 |
| VA Virginia | https://law.lis.virginia.gov | `/vacode/title{t}/chapter{ch}/section{sec}/` | headless-OK | triage 2026-06-29 |
| WA Washington | https://app.leg.wa.gov | `/RCW/default.aspx?cite={sec}` | headless-OK | triage 2026-06-29 |
| WV West Virginia ★ | https://code.wvlegislature.gov | `/{ch}/` (chapter) | headless-OK | triage 2026-06-29 |
| WI Wisconsin | https://docs.legis.wisconsin.gov | `/statutes/statutes/{ch}/{subchRoman}/{sec}` | headless-OK | triage 2026-06-29 |
| WY Wyoming | https://www.wyoleg.gov | `/statutes/compress/title{NN}.pdf` (title-level PDF, zero-padded) | PDF (free official; headless) | tested 2026-06-29 |
| DC District of Columbia ★ | https://code.dccouncil.gov | `/us/dc/council/code/sections/{sec}` (e.g. 2-532; server-rendered now) | headless-OK | re-test 2026-07-01 |

### Cleanest per-section patterns (most reliable fast-paths)
These take a full section cite and build a section-level URL directly — try these first.
**`pattern-verified 2026-06-29`** (built from a fresh cite → fetched → section text present):
- **WA** `…/RCW/default.aspx?cite={sec}` · **MN** `…/statutes/cite/{sec}` · **NE** `…/laws/statutes.php?statute={sec}`
- **AL** `…/code-of-alabama?section={sec}` · **OH** `…/orc/{sec}` · **MD** `…?article={art}&section={sec}`
- **VA** `…/vacode/title{t}/chapter{ch}/section{sec}/` · **ME** `…/legis/statutes/{t}/title{t}sec{secnum}.html` · **NC** `…/Laws/GeneralStatuteSections/Chapter{ch}` (chapter)

Caveats: **IA** pattern works but returns a **PDF**; **SD** pattern is correct but the site is
**Chrome-required** (JS), so the pattern doesn't help headless.

## Testing & verifying a row (including non-derivable states)
You can't pattern-test a non-derivable state — so test the **retrieval path the skill will actually
use**, with a known section per state (e.g. from the public-records seed):
1. **Path test (search→fetch):** search the cite (`"<state> Revised Statutes <sec>"`), fetch the top
   official result, confirm the section text is present. This is what the skill does anyway.
2. **Extractability triage** — the test sorts each site into one of:
   - **clean HTML** (e.g. LA via `?d=`): headless fetch returns text → `headless-OK`.
   - **PDF** (e.g. KY): WebFetch can't read compressed PDFs → needs a PDF read or Chrome → tag `PDF`.
   - **frameset / JS portal** (e.g. NJ): no content headless → `Chrome-required`.
   - **dead link** (e.g. IL 2025 link): site moved → `stale-link`, re-discover via search.
3. **Backup fast-path:** even when the official URL is opaque, a backup with a derivable scheme
   (Justia `law.justia.com/codes/{state}/{year}/…`) can be pattern-built — but Justia 403s headless,
   so this path needs Chrome too, and a backup is never the sole source for a High row.
4. **Regression harness:** keep one known section + an expected text snippet per state; periodically
   fetch and assert the snippet appears. Pass → promote access note; fail → demote. This is how the
   digest stays honest over time.

## Territories (only when scope = maximally inclusive)
| Jurisdiction | Official base URL | citation→URL pattern | Access note | Last verified |
|---|---|---|---|---|
| PR Puerto Rico | https://www.oslpr.org | — | unverified | — |
| GU Guam | https://www.guamlegislature.com | — | unverified | — |
| VI U.S. Virgin Islands | VERIFY | — | unverified | — |
| AS American Samoa | https://www.asbar.org (code host VERIFY) | — | unverified | — |
| MP Northern Mariana Islands | https://cnmilaw.org | — | unverified | — |

## Trustworthy backups (never the sole source for a High row)
*Backup triage 2026-06-29:*
- **Public.Law** — `{state}.public.law/statutes` — **headless-OK** clean static HTML, and the only
  backup that fetches without a browser. **Coverage (all 50 tested 2026-06-29): only CO, FL, NV, OR,
  TX.** The ones that matter: it resolves **TX** (a JS-SPA officially) and **CO** (a Lexis state) into
  a plain fetch; FL/NV/OR are already headless-OK officially so it's just a bonus alternate there.
  No subdomain for any other state.
- **Justia** (`law.justia.com/codes/`) and **FindLaw** (`codes.findlaw.com/`) — comprehensive but
  **hard-block headless (403)**; usable only via Chrome or as a search target, not as a fetch backup.
- **Cornell LII** (`law.cornell.edu`) — headless-OK but weak on state codes (stronger on federal).
- **Public.Resource.Org** (`law.resource.org/pub/us/code/`) — Carl Malamud's archival bulk codes
  (incl. the Georgia OCGA freed by *Georgia v. PRO*). Principled, free, but static file dumps that may
  be **dated** — an archival fallback, verify currency.

**No free *headless* path (4 states): AR, GA, MS, TN** — official routes go to Lexis, and a plain curl
403s on FindLaw/Justia too. **But (verified 2026-07-02) they are Chrome-reachable and NOT agreement-gated.**
The free Lexis public portals (e.g. GA `lexisnexis.com/hottopics/gacode/`) auto-open to the code TOC with no
terms-acceptance click; and **FindLaw rendered in Chrome is the fast path** (`codes.findlaw.com/{st}/...`,
clean per-section text via get_page_text). Do NOT log in, create an account, or click any "I agree/accept"
gate; a footer ToS link is fine (Justia is separately Cloudflare-bot-gated — skip it). The real risk for
these four is **currency, not reachability**: FindLaw stamps a "Current as of" date that can predate a recent
amendment (it did for NJ's 2024 OPRA overhaul), so verify the amendment stamp per section. Backup is never sole-source for a High row.

> **JS-site trick (2026-07-02):** before tagging an official site `Chrome-required`, check for a STATIC endpoint
> behind the SPA — many serve the real text from a plain-fetchable file (inspect `performance.getEntriesByType('resource')`
> / network log). This flipped **IN** (`iga.in.gov/ic/{year}/Title_{N}.html`) and **NM** (Qweri chunk JSON API)
> from Chrome-required to headless-OK. For a >50K-char section that blows the get_page_text cap (TN 10-7-504), pull
> 800-char `JSON.stringify(substring)` windows or fetch a page-side download.

> **It's an access barrier, not a copyright barrier.** The statutory *text* is public domain — no one
> can own the law (government edicts doctrine; *Georgia v. Public.Resource.Org*, 590 U.S. 255 (2020)
> held even the official annotations uncopyrightable). What's locked up is the *platform* (Lexis
> contracts + bot-blocking), not the law itself. So the right move for these four is engineering
> access (Chrome / archival mirror), not worrying about rights to the text.

## Seed surveys on hand
- Public records (all 50 states, with per-section official deep links): bundled at
  [`../examples/seed-public-records.md`](../examples/seed-public-records.md) — also a model of the
  deep-link quality to aim for. Sourced from NCSL's *Public Records Law and State Legislatures*.
