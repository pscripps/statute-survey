# The entry lifecycle - how anything becomes a row in a 50-state survey

Every step produces an artifact, and every artifact has a check. Nothing enters the published
survey on a model's say-so: trust is a check that has run and passed (deterministic wherever
possible), or Peter's pattern-level ratification - never an agent's "looks good".

| # | Step | Artifact | Check |
|---|---|---|---|
| 1 | Seed names the target | seed row (citation per state, e.g. examples/seed-alpr.md) | provenance header; a seed citation is a claim to verify, never a fact |
| 2 | Fetch + freeze | corpus snapshot .json (sha256, URL, access path) | size/slice guards; session-law refusal; every attempt in the fetch log; digest consulted first |
| 3 | Select the relevant parts | basis[] + operative_quote + supporting_quotes[] per dimension | containment + char-range + quote-shape; declaration-section tell; dimension fit - the quote answers the dimension's question (coding-surveys gate 2) |
| 4 | Extract the core facts | claims bundle per cell - atomic assertions written FROM the quotes | hop 1 tether: every checkable token in every claim text-matches a visible quote; traceable claim -> quote -> snapshot file -> URL |
| 5 | Cross-state pattern review | registry dimensions (each with the question it answers) + categories + canonical sentences | the one human checkpoint: Peter ratifies the taxonomy pattern-level (yes/no), never per-entry |
| 6 | Draft prose from the bundle | finding/value/caveat/rationale | hop 2 contract (no invented tokens, no lost tokens) + label conformity + canonical rows + civics/meta tells + voice lint |
| 7 | Re-draft (voice iterations) | edited prose, in the data JSON only | hop 2 re-runs on every build; substance drift holds the row |
| 8 | Render | build output from a hash-pinned template | corpus-integrity failures are build-fatal; grounding violations HOLD the state row (withheld from render, listed in held-rows.json, surfaced in the page) - loud, never fatal to other rows |

Rules the lifecycle enforces by construction:
- **A specific you cannot tether at write time does not get written.** No number, dollar amount,
  penalty class, or day-count enters a claim or prose unless it text-matches captured statutory
  text the reader can see. "I remember the statute says" is not a source.
- **A derived legal conclusion is labeled.** Where a classification follows from the text rather
  than appearing in it (a five-year maximum graded as a felony), the claim carries a `derived`
  note stating why - machine-checked to exist, visible in the data.
- **Where things live (the medium rule, extended).** corpus/ snapshots are frozen once written
  (append-only; a re-snapshot is a new fetch); drafts/ is the free working area; the data JSON
  is canonical and entered only via the emission script (regime-atlas: make-cells.py). Substance
  edits flow data -> build; cosmetics template -> pin-template; rendered HTML is never
  hand-edited (hook-guarded, drift-detected). Full standard - tree, git mapping, never-edit
  list: [project-structure.md](project-structure.md).
- **Presence is not support.** The tether proves shown-text presence, not entailment. The
  dimension-assignment slice of that gap has a real gate now - dimension fit (coding-surveys
  gate 2): the quote must answer its dimension's question, checked against the registry's
  categories and signatures where they exist. The entailment residue that remains is governed
  by quote-first drafting, canonical phrasings, and the bundle being the only drafting source.
