# Confidence rubric

Scores each jurisdiction row. Grounded in the legal-tech community's citation-hallucination
taxonomy and "trust but verify" posture — there is no off-the-shelf statute-confidence rubric to
lift wholesale, so this adapts the closest established practice. The governing principle, ported
from cite-checking: **the nuance isn't whether the section exists — it's whether the section
substantively supports the proposition you're citing it for.**

## Tiers

**High** — ALL of:
- Retrieved from the **official** state code (not a backup/aggregator).
- The section number/text **matches the citation** (verbatim sub-check passes).
- The section **substantively supports** the proposition it's cited for.
- Current / in-force (no unresolved amendment or effective-date question).

**Medium** — substantive support holds, but one provenance/currency weakness:
- Official source was down/blocked and the section was confirmed via a **trustworthy backup**
  (Justia, Cornell LII), OR
- Minor effective-date / recent-amendment ambiguity that doesn't change the substance.
- State the specific weakness in the row.

**Low** — any of:
- Official source inaccessible and **only** an aggregator was available.
- **Cite / section mismatch** (the citation points somewhere other than the supporting text).
- The section **supports something narrower or different** than what it's cited for — the insidious
  case below. Text matched, support did not.
- A **confirmed absence** asserted without a clean negative search.
- State the specific reason in the row.

## The failure modes to catch (statute analogs of the 8-type cite taxonomy, plus one of our own)
Ranked roughly easiest → hardest to detect. The dangerous ones are at the bottom.
1. **Fabricated cite** — section doesn't exist. (Easy; never let this reach the table.)
2. **Right number, wrong code** — e.g. a Penal vs Government Code mix-up.
3. **Right code, wrong section number.**
4. **Conflated provisions** — two real sections mashed into one claim.
5. **Correct law, invented sub-section/clause** — the clause cited isn't in the section.
6. **Real section, misstated effect** — the section is real but does something other than claimed.
7. **Misleading paraphrase** — summary subtly rewrites what the statute says.
8. **Superseded/repealed text treated as current** — right text, wrong point in time. Includes the
   reverse: session-law/bill text (amendment markups, enacted-not-yet-codified acts) treated as the
   codified statute — code only from codified text; a pending codification is a flagged gap.

9. **Right quote, wrong column** (coding surveys) - the quote is real, verbatim, and faithful to
   the statute, but filed under a dimension whose question it does not answer (a who-is-covered
   definition filed as a permitted-use answer), so the table asserts the wrong thing while every
   presence check passes. Invisible to modes 1-8 and to substantive support; caught only by the
   dimension-fit gate (coding-surveys done-gate 2).

Types 5–8 are why "string matches" ≠ "High." The substantive-support check exists to catch them.
Type 9 is why "every quote verifies" ≠ "the table is right" - fit is checked per column, not per quote.

## When the statute face is not the operative rule (coding surveys)
The eight modes above are about representing the *statute* faithfully. A different divergence a High
score does not catch: the section is retrieved and read correctly, but controlling case law construes
it against its plain words, so the real operative rule differs from the text (a one-party-on-its-face
statute that courts read all-party). When a survey codes, this must be surfaced — never coded
silently from the face. The compact decision format and the sourced-or-UNVERIFIED rule for case law:
[reference/coding-surveys.md](reference/coding-surveys.md).

## Calibration sanity check
Across a real run, expect a spread — mostly High on universal topics with good official sites,
a handful of Medium/Low concentrated in the headless-hostile jurisdictions and fast-moving areas.
If everything scores High, the substantive-support check probably isn't actually running.
