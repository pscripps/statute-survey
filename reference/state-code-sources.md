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
> **Maintenance:** each run overwrites the access note / pattern / last-verified for sites it touched
> (promote `host-known` → `pattern-verified` once a pattern actually returns the right section, or
> demote to `Chrome-required` on failure). Per-site format-prediction beyond a single pattern is deferred.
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
| AL Alabama | https://alison.legislature.state.al.us | `/code-of-alabama?section={sec}` | headless-OK | triage 2026-06-29 |
| AK Alaska | https://www.akleg.gov | `/basis/statutes.asp#{sec}` (chapter page + anchor) | headless-OK | triage 2026-06-29 |
| AZ Arizona | https://www.azleg.gov | — (title-level only) | headless-OK | triage 2026-06-29 |
| AR Arkansas | https://advance.lexis.com | — | Lexis-routed → Chrome or backup+verify | NCSL 2025 |
| CA California | https://leginfo.legislature.ca.gov | — (hierarchical: code+division+title+chapter+article) | headless-OK | triage 2026-06-29 |
| CO Colorado | https://advance.lexis.com (backup: colorado.public.law) | — | Lexis official; **colorado.public.law = headless-OK** | triage 2026-06-29 |
| CT Connecticut | https://www.cga.ct.gov | `/current/pub/chap_{ch}.htm#sec_{sec}` (needs chapter) | headless-OK | triage 2026-06-29 |
| DE Delaware | https://delcode.delaware.gov | `/title{t}/c{ch}/index.html` (chapter index) | headless-OK | triage 2026-06-29 |
| FL Florida | https://www.leg.state.fl.us | `/Statutes/…/Sections/{padded}.html` (zero-padded ranges) | headless-OK | triage 2026-06-29 |
| GA Georgia | https://advance.lexis.com | — | Lexis-routed → Chrome or backup+verify | NCSL 2025 |
| HI Hawaii | https://www.capitol.hawaii.gov | `/hrscurrent/Vol…/HRS{chap}/HRS_{sec}.htm` (needs volume) | Chrome-required (403) | triage 2026-06-29 |
| ID Idaho | https://legislature.idaho.gov | `/statutesrules/idstat/Title{t}/T{t}CH{ch}/SECT{sec}/` | Chrome-required (timeout) | triage 2026-06-29 |
| IL Illinois | https://www.ilga.gov | — (opaque ActID; 2025 link 404/500 — site migrating) | search-required · stale-link | triage 2026-06-29 |
| IN Indiana | https://iga.in.gov | `/legislative/laws/{year}/ic/titles/{ttt}#{sec}` | Chrome-required (JS) | triage 2026-06-29 |
| IA Iowa | https://www.legis.iowa.gov | `/docs/code/{year}/{sec}.pdf` | PDF | triage 2026-06-29 |
| KS Kansas | https://www.ksrevisor.org | — (internal chapter numbering) | headless-OK | triage 2026-06-29 |
| KY Kentucky | https://apps.legislature.ky.gov | — (opaque id; serves a PDF) | PDF | triage 2026-06-29 |
| LA Louisiana | https://www.legis.la.gov | — (opaque `?d=` id; discover via search, then fetch works) | headless-OK · search-to-discover | triage 2026-06-29 |
| ME Maine | https://legislature.maine.gov | `/legis/statutes/{t}/title{t}sec{secnum}.html` | headless-OK | triage 2026-06-29 |
| MD Maryland | https://mgaleg.maryland.gov | `/mgawebsite/Laws/StatuteText?article={art}&section={sec}` | headless-OK | triage 2026-06-29 |
| MA Massachusetts | https://malegislature.gov | `/Laws/GeneralLaws/Part…/Title…/Chapter{ch}/Section{sec}` | headless-OK | triage 2026-06-29 |
| MI Michigan | https://www.legislature.mi.gov | — (act-based) | Chrome-required (timeout) | triage 2026-06-29 |
| MN Minnesota | https://www.revisor.mn.gov | `/statutes/cite/{sec}` | headless-OK | triage 2026-06-29 |
| MS Mississippi | https://advance.lexis.com | — | Lexis-routed → Chrome or backup+verify | NCSL 2025 |
| MO Missouri | https://revisor.mo.gov | `/main/OneChapter.aspx?chapter={ch}` (chapter-level) | headless-OK | triage 2026-06-29 |
| MT Montana ★ | https://www.leg.mt.gov | `/bills/mca/title_{tttt}/chapter_{cccc}/part_…` | headless-OK | triage 2026-06-29 |
| NE Nebraska | https://nebraskalegislature.gov | `/laws/statutes.php?statute={sec}` | headless-OK | triage 2026-06-29 |
| NV Nevada ★ | https://www.leg.state.nv.us | `/nrs/nrs-{ch}.html` (chapter) | headless-OK | triage 2026-06-29 |
| NH New Hampshire | https://www.gencourt.state.nh.us | `/rsa/html/{titleRoman}/{ch}/{sec}.htm` | headless-OK | triage 2026-06-29 |
| NJ New Jersey | https://lis.njleg.state.nj.us | — (gateway.dll frameset/JS portal) | Chrome-required (JS) | triage 2026-06-29 |
| NM New Mexico | https://nmonesource.com | — (JS-rendered) | Chrome-required (JS) | triage 2026-06-29 |
| NY New York | https://public.leginfo.state.ny.us | — (`lawssrch.cgi` search interface) | headless-OK | triage 2026-06-29 |
| NC North Carolina | https://www.ncleg.gov | `/Laws/GeneralStatuteSections/Chapter{ch}` (chapter) | headless-OK | triage 2026-06-29 |
| ND North Dakota | https://www.ndlegis.gov | `/cencode/t{tt}c{cc}.pdf` (chapter) | PDF | triage 2026-06-29 |
| OH Ohio | https://codes.ohio.gov | `/orc/{sec}` | headless-OK | triage 2026-06-29 |
| OK Oklahoma | https://www.oklegislature.gov | — (title index only) | headless-OK | triage 2026-06-29 |
| OR Oregon | https://www.oregonlegislature.gov | `/bills_laws/ors/ors{ch}.html` (chapter) | headless-OK | triage 2026-06-29 |
| PA Pennsylvania | https://www.legis.state.pa.us | (Pa Code regs at `pacodeandbulletin.gov` = headless-OK) | Chrome-required (statutes site) | triage 2026-06-29 |
| RI Rhode Island | https://webserver.rilegislature.gov | `/Statutes/TITLE{t}/{t}-{ch}/{sec}.htm` | headless-OK | triage 2026-06-29 |
| SC South Carolina | https://www.scstatehouse.gov | `/code/t{tt}c{ccc}.php` (chapter, zero-padded) | headless-OK | triage 2026-06-29 |
| SD South Dakota | https://sdlegislature.gov | `/Statutes/Codified_Laws/DisplayStatute.aspx?Statute={sec}` | Chrome-required (JS) | triage 2026-06-29 |
| TN Tennessee | https://advance.lexis.com | — | Lexis-routed → Chrome or backup+verify | NCSL 2025 |
| TX Texas | https://statutes.capitol.texas.gov (backup: texas.public.law) | official `/Docs/{CODE}/htm/{CODE}.{ch}.htm#{sec}` now a JS SPA — use **texas.public.law** instead | official Chrome-required; **texas.public.law = headless-OK** | triage 2026-06-29 |
| UT Utah ★ | https://le.utah.gov | `/xcode/Title{t}/Chapter{ch}/{sec}.html` (version suffix varies) | headless-OK | triage 2026-06-29 |
| VT Vermont | https://legislature.vermont.gov | `/statutes/section/{tt}/{ccc}/{sssss}` (zero-padded) | headless-OK | triage 2026-06-29 |
| VA Virginia | https://law.lis.virginia.gov | `/vacode/title{t}/chapter{ch}/section{sec}/` | headless-OK | triage 2026-06-29 |
| WA Washington | https://app.leg.wa.gov | `/RCW/default.aspx?cite={sec}` | headless-OK | triage 2026-06-29 |
| WV West Virginia ★ | https://code.wvlegislature.gov | `/{ch}/` (chapter) | headless-OK | triage 2026-06-29 |
| WI Wisconsin | https://docs.legis.wisconsin.gov | `/statutes/statutes/{ch}/{subchRoman}/{sec}` | headless-OK | triage 2026-06-29 |
| WY Wyoming | https://www.wyoleg.gov | `/statutes/compress/title{NN}.pdf` (title-level PDF, zero-padded) | PDF (free official; headless) | tested 2026-06-29 |
| DC District of Columbia | https://code.dccouncil.gov | — (JS-rendered) | Chrome-required (JS) | triage 2026-06-29 |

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

**No free *headless* path (4 states): AR, GA, MS, TN.** Official routes to Lexis; AR.gov 403s,
GA `legis.ga.gov` is JS, Justia/FindLaw block headless. **But these are not a special class** — they're
reachable in a real browser, so treat them exactly like the other `Chrome-required` states (see
[`claude-in-chrome.md`](claude-in-chrome.md)): retrieve via Chrome (Lexis public TOC, or Justia/FindLaw
rendered), then independently verify. Backup is never sole-source for a High row.

> **It's an access barrier, not a copyright barrier.** The statutory *text* is public domain — no one
> can own the law (government edicts doctrine; *Georgia v. Public.Resource.Org*, 590 U.S. 255 (2020)
> held even the official annotations uncopyrightable). What's locked up is the *platform* (Lexis
> contracts + bot-blocking), not the law itself. So the right move for these four is engineering
> access (Chrome / archival mirror), not worrying about rights to the text.

## Seed surveys on hand
- Public records (all 50 states, with per-section official deep links): bundled at
  [`../examples/seed-public-records.md`](../examples/seed-public-records.md) — also a model of the
  deep-link quality to aim for. Sourced from NCSL's *Public Records Law and State Legislatures*.
