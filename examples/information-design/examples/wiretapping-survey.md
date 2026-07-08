# Example — Wiretapping 50-state survey ("Regime Atlas")

- **Archetype:** multi-item survey (51 jurisdictions × ~11 dimensions).
- **Status:** *before* = the shipped Regime Atlas (audited 2026-07-04). *after* = **prescribed — pending build** (Product C rebuild); replace with built artifact + `wiretapping-survey-before.png` / `-after.png` when it lands.
- **Moves illustrated:** 1, 3, 4, 5, 6, 7 (plus the spine).
- **Note on skin:** the before already used a good skin (practiced-emptiness palette, Inter / IBM Plex Mono) and copy already at the plain-reader standard — proof the failures were *encoding and layering*, not style. This is why the pair is worth keeping.

## Before → After, per move

- **Move 1 (lead with the finding) + Move 3 (small-multiples).** *Before:* one national map colored by a single status token. Wiretapping's status *is* a real axis (one-party / all-party), which is legitimate — but it's the *only* axis shown, while medium, penalty, and civil liability also vary; the lede promised variation the map didn't show. *After:* a row of small-multiple mini-maps, one per differentiating axis (consent, medium, penalty, civil liability), each headlined with its national pattern — which also absorbs the separate "Landscape" section.
- **Move 4 (each level answers a different question).** *Before:* the same fact appears in the status rationale, the cell finding, *and* the operative quote (e.g., "$5,000, no harm needed" in both the rationale and the civil-liability finding). *After:* rationale = the 3–4 features that *set* the status; finding = the plain meaning; quote = the proof. Each distinct; no level restates the one above.
- **Move 5 (one taught vocabulary).** *Before:* three overlapping encodings the reader must learn — status colors, category "role" colors, and `#`/`0`/`?` key letters. *After:* one status vocabulary, taught once in the legend; drop the parallel systems.
- **Move 6 (structural encoding; WCAG/CVD).** *Before:* status is **color-only** (a green→amber→red ramp) on tiles that show only the state abbreviation → fails color-blind readers; and reusing green→red for one-party→all-party imports a false good→bad valence onto a neutral axis. *After:* encode status with fill/shape + a short label, not color alone (reads in grayscale); neutral hues; selected state = a *different token*, not a brighter one.
- **Move 7 (interactivity earns its place).** *Before:* filters trend toward one-per-dimension, and the "role" coloring editorializes neutral categories. *After:* filters limited to the 2–3 axes that decide a matter; neutral encoding; keep compare + export (they earn their place).
- **Spine / focal point (layout).** *Before:* a six-dial "How to read each state" block sits *above* the map (setup before payoff), and Map + Landscape compete as two national layers. *After:* fold the instruction into the legend; the small-multiples are the single focal layer.

## The lesson (one line)

A survey's glance layer must encode the dimensions that *vary*, as small-multiples — never a single rolled-up (often moralized) verdict — and one fact gets one home across the disclosure levels.
