# Coding surveys - the interpret-and-code branch

Loaded only when the survey **codes** (assigns each jurisdiction a category per dimension), not when
it merely retrieves and tabulates. The retrieve-verify-tabulate core in SKILL.md still runs first;
this adds the coding layer on top of verified primary text, plus the discipline for surfacing the
judgment calls coding creates.

The one rule that governs everything here: **a surfaced decision must let a real attorney decide from
the block alone, in plain language, with every fact - statute text and case law alike - backed by a
verifiable link, never the model's say-so.**

## The dimension registry (author it before coding anything)
A coded survey runs on a closed dimension set, authored at intake (SKILL.md input 7) and
ratified pattern-level (entry-lifecycle step 5). Each dimension carries `id`, `label`, `tier`,
the one-line **question** it answers, and - where categories are fixed - `categories` with
`{label, role, value_regex?, text_signatures?}`. Field shape + reference implementation:
[project-structure.md](project-structure.md) and regime-atlas `data/regime-registry.json`.

**The filing rule: a quote files under the dimension whose question it answers.** A quote that
defines a term, names who is covered or bound, or sets scope answers a scope-type question -
never a use/retention/sharing question, however close it sits to that topic in the statute.
(Canonical violation, ALPR run: "means any lawfully established department, agency or
entity..." - a who-is-covered definition - filed under `permitted_use` in three cells; every
presence gate passed and the table asserted the wrong thing.) A quote no dimension fits is a
registry change via ratification - never an inline invention, never a new free-form key.

## The coded cell
**Coding order is quote -> claims -> prose.** Select the operative text first; write the claims
bundle (short atomic assertions, one fact each) FROM the quotes; then draft the finding/value from
the bundle alone. The snapshot chooses quotes - it never drafts prose. A specific you cannot tether
to a visible quote at write time does not get written; a derived legal conclusion (five-year
maximum graded as felony) is a claim with a `derived` note, never a bare assertion. The full
lifecycle with each step's check: [entry-lifecycle.md](entry-lifecycle.md).

Each jurisdiction gets one cell per dimension. A cell is done only when it carries:
- **category value** - the plain answer for that dimension (the reader-facing label).
- **verbatim quote** - the operative words, copied as an exact substring of the retrieved primary
  text (the containment gate below depends on this being an unaltered substring).
- **exact citation** - the most specific subsection the value rests on.
- **best-URL deep link** - the exact section URL actually retrieved (per SKILL.md's deep-link rule),
  not a homepage, a survey, or a guess. Every citation in the output carries its own link; a cell
  that rests on two sections gets a link per section.

No verbatim quote -> the cell is not coded. It is either a retrieval gap to close or an explicit
`unknown` - never a guess dressed as a value.

## Done-gates (how the skill knows a phase is finished)
Three checks. They are the completion signal - do not surface or emit until all pass. If the
project has tooling for them, use it (regime-atlas: drafts enter the data ONLY through
`scripts/make-cells.py`, which re-runs containment at ingestion; `build.py check` runs
containment plus the quality gates - vocabulary, label/category conformity, quote completeness,
meta-ban, cite grounding, voice lint; `build.py coverage` runs the coverage gate); otherwise
apply them directly.

**1. Containment (a cell is done).** Every coded value is backed by a verbatim quote that appears as
an exact substring of the retrieved text for that section. If you cannot quote it, you have not
retrieved enough to code it. Quick direct check: `grep -F "<quote>" <retrieved-text-file>` must hit.
- **Fetch definitions first (hard gate).** If a dimension turns on a defined term (e.g. whether
  "oral communication" carries an expectation-of-privacy clause), the cell may not be coded until
  the definitions section is a frozen snapshot. Unobtainable -> the cell is `unknown (not
  retrieved)` plus a triage line - never a silent code. A value inferred from a definition you
  never retrieved is a gap, not a code - this is the failure that mis-coded several states in the
  wiretapping run.

**2. Dimension fit (the cell is in the right column).** The quote must ANSWER the dimension's
question, not merely appear in or near text about the topic. Mechanical floor, where the
registry authors it: the value conforms to the dimension's categories (label byte-match or
`value_regex` - `build.py check`), and a category's `text_signatures`, where present, appear in
the operative quote. Self-check at write time, always: *does this quote answer this dimension's
question, or does it merely appear in a section about it?* A definition ("means...") answers a
scope question, never a use question. A misfit re-files to the dimension whose question it
answers (auto-resolved, logged); a quote no dimension fits is a registry change - trigger (e).

**3. Coverage (the survey is done).** Every required dimension for every in-scope jurisdiction is
either a real value (with quote) or an explicit, searched `unknown`/absence. No blanks. Clean
coverage is the signal that coding is complete and ready to surface.

## Surface only what needs a human (the triage)
Most cells the text decides outright - code them and move on. Surface a call to the human **only if
resolving it would change a published category AND at least one of these observable triggers fires:**
- **(a) Survey divergence** - the coded category differs from the seed survey's value for that cell.
- **(b) Case-law overlay** - a flagged or known controlling case flips the plain-text reading.
- **(c) Internal conflict** - two operative sections in the cell's basis support different categories
  (a medium split, or a which-statute-governs precedence question).
- **(d) Under-determined** - no single verbatim quote decides the category (the deciding term is a
  definition you have not retrieved, or the value is inferred across sections). Fetch the missing
  text first; surface only if the text still cannot resolve it.
- **(e) Rule blast-radius** - the decision is a coding *rule* that re-codes more than one cell (a
  regime-wide categorization choice), not a single cell's value.

Everything else **auto-resolves**: a self-deciding quote fixes the value; a model coding error caught
against the text; a clean-search `not_present`; the mechanical application of an already-ratified
rule. Apply these and record them in a compact **Auto-resolved (N)** log - never as a decision.

Two honest limits, stated so the reader is not misled: these triggers make the *routing* checkable,
not the underlying legal call - which category is right is still the human's judgment. And (b) only
catches case law the seed survey flagged or the model already knows; unknown case law is a blind spot
(a CourtListener-style lookup would close it - a fair future addition).

## Placement - never lost in the middle
Surfaced calls go in a **Decisions needed (N)** block at the **top** of the output, counted, above the
results table - the same front-loaded shape as the Unreachable block. In an interactive run, present
that block and **hold for ratification** before finalizing the coded survey. Do not scatter decisions
through the output or trail them after the table.

## The decision block (plain language, every fact sourced)
Each surfaced call, in reader-facing plain English - **no dimension names, no category codes**:
1. **Plain framing** - what the research concluded and the tension, in a sentence or two.
2. **Generous verbatim statute excerpt + deep link** for each operative section - enough text to
   actually convey the rule, not a clipped fragment.
3. **Plain reading** - what the text actually says, in ordinary words. No logic-jargon ("conjunctive").
4. **Case law, sourced or flagged** - any case named must carry a real link (pull one with
   WebSearch/WebFetch at surface-time: Justia, CourtListener, Google Scholar). If none can be found,
   label it **UNVERIFIED - model recollection, confirm before relying**. Never present a case as fact
   on the model's word alone.
5. **The choice, plainly** - the two (or more) ways to code it, with a recommendation and why.

The framing and plain-reading lines are general-audience legal translation - draft them to the
**`plain-legal-voice`** standard (register, person, how an absence reads); that voice governs how it
reads, never what the statute says.

### Worked example - Nevada record-consent
*Format illustration; the statute excerpts are drawn from the wiretapping run's frozen NV snapshot.*
```
Nevada - record-consent: code as one-party, or mixed?
Research came out ONE-PARTY from the statute's plain words. But Nevada case law may make phone
calls ALL-PARTY - so this one needs your decision.

Phone - Nev. Rev. Stat. § 200.620   [https://www.leg.state.nv.us/nrs/nrs-200.html#NRS200Sec620]
  "... unlawful ... unless: (a) [the interception] is made with the prior consent of one of the
   parties to the communication; and (b) an emergency situation exists ... [and] it is not
   reasonably practicable to obtain a court order ..."
  What it says: a recording is lawful only if a party consented AND it was an emergency. Because it
  takes both, one person agreeing is not enough on its own - the wording courts used to require
  everyone's consent for calls.

In person - Nev. Rev. Stat. § 200.650   [https://www.leg.state.nv.us/nrs/nrs-200.html#NRS200Sec650]
  "... a person shall not ... surreptitiously ... record ... a private conversation ... unless
   authorized to do so by one of the persons engaging in the conversation."
  What it says: in person, one participant's consent is enough.

Case law that may flip the phone rule:
  Lane v. Allstate, 114 Nev. 1176 (1998)   [pull a real Justia/CourtListener link at surface-time]
  Read § 200.620 to require ALL parties' consent for phone calls.
  (If no source link can be pulled: UNVERIFIED - model recollection, confirm before relying.)

Your call:
  A) one-party - faithful to the statute's literal words.
  B) mixed - phone all-party, in-person one-party.   <- recommended if the atlas should reflect how
     Nevada actually treats calls.
```

## Interpretation principles (draw the value from the text, do not compute it)
- **Code the operative prohibition, not the purpose clause.** The category comes from the section a
  person is actually prosecuted or sued under, not a findings/policy preamble. The same rule governs
  the finding's prose: never open with the preamble's civics (see copy-standards.md, hard bans).
- **Read the terms of art precisely.** "Party"/"participant" vs "person not present"; "oral" vs
  "wire" vs "electronic"; "private"/"confidential" as a limiting term. The value turns on these, not
  on the survey's label.
- **Scope each axis separately.** Criminal grade, civil right, and consent rule can each differ - one
  cell each; a split in one does not move another.
- **A narrow carve-out does not change the top category.** An all-party state with a one-party
  crime-evidence exception stays all-party; the carve-out lives in the detail, not the headline value.
- **Statute-first.** Code the statute's own rule; a case-law shift is *surfaced* (trigger b), not
  silently coded into the value.

## Scaling a large coded survey (token-tiered; the default at 50-state scale)
For a full 50-state coded survey, divide the work by cost, not evenly:
- **Retrieval** is mechanical - fan it out across cheap, parallel agents, batched by access tier
  (headless / PDF / Chrome-required), each freezing verbatim snapshots.
- **Coding** carries the judgment - run it with fewer, more careful agents; isolate the contested
  states (the ones likely to trip a trigger) to their own agent.
- **Run the two done-gates after each merge batch**, not just at the end, so a containment or
  coverage failure surfaces early.
- **A targeted definitions-fetch pass** closes the gaps the first retrieval skipped (see gate 1).

A smaller survey can code in a single pass; at 50-state scale, tier-batched fan-out is the default.
