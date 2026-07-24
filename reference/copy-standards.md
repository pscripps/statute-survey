# Copy standards - every reader-facing word this skill emits

One home for output-copy rules. The regime-atlas build enforces the mechanical slice
(`build.py check`: vocabulary, label conformity, meta-ban, cite grounding, voice lint); these are
the drafting rules that keep output from ever hitting those gates.

## Voice routing (which standard governs what)
- **All reader-facing prose** - findings, rationales, detail lines, decision blocks - drafts to the
  `plain-legal-voice` skill first (it owns the register and the hard boundary: voice never changes
  what the law says - flag substance doubts, never paraphrase them away), then the voice profile:
  `~/.claude/voice/CORE_VOICE_DNA.md` + `~/.claude/voice/overlays/PLAIN_LEGAL_VOICE.md` +
  `~/.claude/voice/canonical-phrasings.md`. Precedence on conflict:
  legal-precision > base-DNA > register formatting.
- **UI surfaces** - field labels, buttons, legend, empty states, pills - follow the
  practiced-emptiness-design README "Content fundamentals": sentence case everywhere, no emoji,
  plain language at every level.
- **Pre-ship:** run `~/.claude/voice/voice_lint.sh` over the emitted brief and resolve FAILs
  (WARN/DRAFT are advisory). When the survey ships as HTML, also run
  `node ~/.claude/skills/html-explainer/scripts/copy-lint.mjs <page.html> --voice` on the built
  page — FAIL blocks (it catches page self-description and interface meta-commentary, the tells
  this file bans, mechanically). JS-rendered pages (regime-atlas) use their own data gate instead.

## Re-drafting (voice iterations reorganize words, never substance)
Re-drafts work FROM the cell's claims bundle - the atomic facts extracted from the quotes at
coding time. Reorganize freely; the build re-checks the prose contract on every edit: a checkable
token (number, $ amount, penalty class, day-count) that appears in no claim, or a claim token
dropped from the finding, HOLDS that state's row until fixed. Presence is not support (the tether
proves the shown text carries the tokens, not entailment) - the qualitative residue is governed by
quote-first drafting and the canonical rows below, not a fake gate.

## Canonical phrasing (one requirement, one sentence)
Semantically identical requirements are stated in identical words across every state. Build from
`~/.claude/voice/canonical-phrasings.md`; `[N]`/`[label]` are the only per-state fills. A
requirement matching a row uses that row verbatim. Genuinely new substance -> draft once, add a row,
and it stays canonical thereafter. Per-regime canonical rows are mirrored into the regime registry
(`categories[].canonical_finding`, `value_regex`) so the build enforces them byte-exact.

## Canonical absence vocabulary
| World state | assessment + qualifier | Short label | Detail line |
|---|---|---|---|
| Statute addresses the dimension | `present` | the value | the finding |
| Statute retrieved, silent on the point | `not_present` + `absence: statute_silent` (requires `basis`) | Not addressed | The statute does not address this. Verified {date}. |
| Clean negative search, no statute | `not_present` + `absence: no_statute` (requires `search_note`) | No statute | No statute found after a full search. Verified {date}. |
| Retrieval failed (technical) | `unknown` + `reason: not_retrieved` (requires `note`) | Not retrieved | Source not reached. A retrieval gap, not an absence finding. |
| Awaiting judgment | `unknown` + `reason: not_assessed` | Pending review | Never rendered as a finding - a work-queue state the coverage report surfaces until a review loop or a human clears it. |

Sync rule: these strings are defined HERE; `template/core.js` (the ABSENT map) and `build.py` (the
vocabulary gate) implement them. Change them in all three places or not at all. The same
define-once rule governs display categories and buckets: they are registry entries (labels,
`value_regex`, bucket mappings) enforced by the build and consumed by the template - never
computed by a separate categorization script over prose (canonical violation: the ALPR run's
`categorize.py`, a regex over finding text with a default arm).

## Hard bans
- **State the rule, never the civics.** Never open or pad a finding with purpose/policy-preamble
  framing ("Open government keeps a democracy accountable" is the canonical violation, from the AR
  public-records run). Describe the operative provision only. Where a declaration section IS the
  coded content (a construction rule courts apply), report it attributed and tight ("The statute
  declares...") and anchor the quote to the operative sentence, not the civics.
- **No meta-commentary about the interface.** Reader copy delivers the finding, never the mechanics
  of the display ("each tile-cartogram encodes one axis" is the canonical violation). The build
  greps for the tells.
- **Retrieved-or-silent.** Every statute named in output has a corpus snapshot behind it. No
  could-apply speculation about laws never retrieved (inventing "a general data privacy law" that
  might reach the topic is the canonical violation).
- **Codified text only.** Never code from a session law or bill. An enacted-not-yet-codified act is
  a flagged gap with its effective date, never a coded value.

## Exemplar - the correction direction (what good looks like)
From `~/.claude/voice/overlays/PLAIN_LEGAL_VOICE.md` (AZ public records, drawn from Peter's own
corrections):
- Rejected: "The command is flat: records and other matters in any officer's custody are open to
  inspection by any person at all times during office hours, with no exception stated in the
  section itself."
- Canonical: "Records in an officer's custody are open to inspection during office hours. Anyone
  may request at any time. No residency requirement. Requestor must state whether use is
  commercial."

Strip the frame. Break the hyphen-bridge into short declaratives. Use the canonical sentences.
