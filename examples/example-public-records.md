# Worked example — public records (universal topic)

A small, illustrative run showing the shape of a real output. Topic = **public records / FOIA**;
universality = **UNIVERSAL** (every U.S. jurisdiction has a public-records law); scope = 5 states
(AL, CA, MI, PA, TX) for brevity; output = live table. Values below are **illustrative formatting
samples**, not verified citations — a real run retrieves and verifies each.

---

## Unreachable (1)
- **PA** · https://www.legis.state.pa.us · official site JS-gated and Chrome MCP not connected this run.

## Results

| ST | Outcome | Source tier | Consulted deep link | Exact citation | Confidence | Notes |
|----|---------|-------------|---------------------|----------------|------------|-------|
| AL | has | official | (exact §-level URL retrieved) | Ala. Code § 36-12-40 | High | Inspection right; some exemptions in related §§. |
| CA | has | official | (exact §-level URL on leginfo) | Cal. Gov. Code § 7920 et seq. | Medium (recodification) | CPRA recodified former § 6250 series in 2023; confirm cross-refs. |
| MI | has | official | (exact §-level URL via Chrome) | Mich. Comp. Laws § 15.231 et seq. | High | Retrieved via Chrome (site headless-hostile). |
| PA | blocked_needs_browser | — | — | — | — | Needs browser access. |
| TX | has | official | (exact §-level URL on statutes.capitol) | Tex. Gov't Code § 552.001 et seq. | High | Retrieved via Chrome (site headless-hostile). |

## How this run would read against the rubric
- **AL / TX** — official source, cite matches, section substantively grants the inspection right → **High**.
- **MI** — same, but only obtainable via Chrome; still official source → **High** (Chrome is transport,
  not a downgrade).
- **CA** — substance holds, but the 2023 recodification is a real currency wrinkle → **Medium** with the
  reason stated.
- **PA** needs browser access before a citation can enter the results.

## Notes for a patchwork topic (contrast)
If this were biometrics (PATCHWORK), a state with no biometric-privacy statute after a clean negative
search would be `Outcome: none`, with a Medium/High confidence on the *absence* — distinct from PA's
`blocked_needs_browser` above, which means "we couldn't look," not "there is none."
