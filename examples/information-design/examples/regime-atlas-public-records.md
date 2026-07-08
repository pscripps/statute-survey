# Example: Regime Atlas public-records (2026-07) - survey archetype, BUILT

**Artifact:** an interactive 50-state public-records statutory comparison. **Archetype:** multi-item survey.
The built proof of the wiretapping-survey prescription, plus one lesson that prescription missed.

## Before -> after, per move

- **Move 3 (uniform units / small-multiples) + the archetype note.**
  *Before:* one rolled-up permissive/moderate/restrictive **verdict map**.
  *After:* a **trio of small-multiple maps**, one per axis that actually varies - who can request
  (any person 43 / residents 8), response deadline (fixed 35 / prompt 16), fees (copy-cost 15 /
  staff-time 35). The glance layer encodes the differentiating axes, never a rolled-up verdict.

- **Move 6 (encode in structure; CVD-safe).**
  *Before:* status by hue (green/gold/red), color-only.
  *After:* each map is **dark teal ● vs light sand ▲** - distinct by luminance AND shape, so it reads
  in grayscale. No red/green ramp.

- **NEW LESSON - a rolled-up verdict that is not reproducible must go, not just be re-encoded.**
  The permissive/moderate/restrictive tier was real attorney judgment, but it folded in factors the
  reader could not see (exemption breadth, penalties, fee-shift detail). Proof: states with an
  *identical* three-axis profile got opposite tiers (open-access-only was "moderate" in AK/AZ/FL/IA
  but "permissive" in HI/NC/ND/TX). An opaque rollup the reader can't reconstruct fails the archetype
  note AND the transparency goal - so it was **removed**, and the per-axis maps + per-dimension facts
  carry it. (Earlier attempts to *re-encode* the tier CVD-safely were the wrong fix; the right fix was
  to delete it.)

- **Moves 1 & 4 (lead with the answer; layer) + the copy binder.**
  *Before:* a 3-column grid of 7 equal prose blocks, every finding always visible (the "wall of prose
  you diff by hand").
  *After:* per dimension a terse headline value; the plain finding one click down; the verbatim statute
  one click beneath that. Copy re-voiced to the `plain-legal-voice` tight hybrid. Plus per-entry and
  per-state copy-to-clipboard (narrative + statute + citation + URL).

## WCAG / CVD note
Axis tiles are luminance-distinct (dark teal vs light sand) + a shape glyph, legible in grayscale and
for color-blind readers; the removed tier had been a color-only green/gold/red ramp.

*The example is the per-move diagnosis above. The live artifacts stand in for static shots:
**after** = the built working copy at `~/Desktop/ClaudeItems/atlas-proof/` (open `design-a.html`);
**before** = the original single-verdict-map + prose-grid tool at `lq-ai-notes/tools/regime-atlas/`.
No PNGs captured this session (the preview tool renders but does not save to disk).*
