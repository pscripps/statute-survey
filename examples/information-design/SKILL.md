---
name: information-design
description: Style-agnostic principles of excellent information design — how to give any artifact a point of view expressed as hierarchy. Use when designing, laying out, writing, or critiquing how information is presented in ANY medium (web page, survey, dashboard, chart, slide, report, diagram, document) — especially when output feels cluttered, generic, flat, or "everything looks equally important." Governs the information, not the skin, so it composes with any color/type/brand system. Triggers on "improve the hierarchy/layout," "make this clearer / less cluttered," "design a survey / comparison / dashboard," or any critique of how information is presented.
user-invocable: true
---

# Information design — the principles

Affirmative, **style-agnostic** rules for making information *good*, not merely *not-bad*. They govern what to say, in what order, and how to encode it — independent of color, type, or brand, so they compose with any skin (a design system is the easy, swappable layer; these are the hard, durable one). Use them two ways: **at design time** (decide structure before rendering) and **as a critique** (score a rendered draft — on its *rendered repeating components*, not just its prose). Sourced from cross-domain masterworks: data journalism, explorable explanations, Swiss typography, wayfinding, reference surfaces.

## The spine

**Excellence is a point of view, expressed as hierarchy.** Decide the one thing the reader should take away first; make it unmistakable; subordinate everything else. The opposite belief — that presenting all information equally *is* the job — produces cluttered, opinion-free work.

## The seven moves

1. **Lead with the answer, not the setup.** Put the *finding* in the headline ("35 states require written consent"), not the topic ("Consent table"); a takeaway trustable in three seconds, its detail one click away. — *Kills:* burying the point under method/preamble. *Lineage:* FT/NYT lead charts; iFixit's inspectable score.
2. **One focal point; hierarchy from type, space, and weight — not decoration.** One thing the eye lands on first; carry the rest with a locked type scale and a grid; color means exactly one thing. — *Kills:* everything equally bold/boxed/colored. *Lineage:* Vignelli; Müller-Brockmann.
3. **Uniform units on a shared scale — comparison by eye, not by reading.** Render every item as the *identical* visual unit so outliers pop without the reader computing anything. — *Kills:* walls of near-identical prose the reader must diff by hand. *Lineage:* FT small multiples; Sports-Reference (row = item, column = dimension).
4. **Layer so each level answers a *different* question.** Glance (what) → plain meaning (what it means for you) → source (prove it). Never restate a level in new words. — *Kills:* the same fact repeated at every level ("one fact, five homes"). *Lineage:* Baseball-Reference career → season → splits → glossary.
5. **A constrained signal vocabulary, taught once by a legend, reused with zero drift.** A handful of tokens, defined once in a key, never redefined; emphasis (bold/color) rare and earned. — *Kills:* a new encoding per element; a filter per field. *Lineage:* AIGA pictograms; "bold only for the leaders."
6. **Encode meaning in structure — position, shape, fill, length — never in glow or decoration.** Status reads in grayscale; selected/active is a *different token*, not a brighter one; pair every color with a non-color cue (survives color-blindness; meets WCAG contrast). — *Kills:* color-only status; red/green ramps that fail color-blind readers. *Lineage:* Beck's diamond-vs-tick.
7. **Interactivity only where the reader's action is the query.** Filter/sort to the 2–3 axes that actually decide the matter; drill on demand; a compare tool where comparison is the job. — *Kills:* interactivity as decoration; one filter per column. *Lineage:* Bret Victor's manipulable models; Sports-Reference's comparison finder.

## Two that bind it

- **Uncertainty and absence are first-class data.** Show "none here" / "low confidence" in compact, consistent notation — a fact about the world, never a blank cell. *Lineage:* the US Census symbol set.
- **Copy delivers the meaning.** Plain reader-meaning, one fact per sentence, verbs doing the work; a "you are here" anchor at every entry point, so a deep-link or search arrival is oriented. *Lineage:* data-journalism annotation; Lynch's *imageability*.

## How to use these

- **At design time:** name the *one* takeaway (spine); pick the archetype (below); rank content by the seven moves; cut anything that doesn't earn its place — "does this need to exist?" Shrinking is not the answer; removing is.
- **As a critique:** run a rendered draft against all nine, checking the *rendered repeating components* (one expanded row, one filter row), not just the static sections — that is where redundancy and heading-drift hide.
- **Style-agnostic:** these say nothing about which colors or fonts to use. Compose them with any skin or brand system.

## Grow this skill (capture a before/after every time it's applied)

This skill gets sharper as it accumulates real before/after pairs — **a required closing step, so it never depends on anyone's memory.** Whenever you apply these principles to a real artifact (a critique or a rebuild):

1. Create `examples/<slug>.md` (e.g., `examples/wiretapping-survey.md`); save before/after screenshots beside it as `<slug>-before.png` / `<slug>-after.png` when they exist.
2. Record, tight: the artifact + archetype; which move(s) it illustrates; **before → after per move**; any WCAG/CVD note.
3. Add a one-line pointer to `examples/INDEX.md`.
4. **Prompt the user to confirm or supply the pair before finishing** — do not skip this.

If the fixed version isn't built yet (mid-project), capture the **before + per-move diagnosis now**, mark the after "prescribed — pending build," and complete it when the fix lands. *(Optional hardening: a Stop-hook that flags "applied information-design, captured no example" makes this run with zero memory required.)*

## Archetype note — which moves dominate

- **Multi-item survey** (e.g., N jurisdictions × M dimensions): the glance layer encodes *the dimensions that actually vary*, as small-multiples (move 3) — one mini-view per differentiating axis — **never** a rolled-up "exists / doesn't" or a moralized verdict. A single status is legitimate only where one clean axis *is* the verdict.
- **Comparison:** row = item, column = dimension, plus a compare-N tool (moves 3, 7).
- **Decision aid:** answer first, then branch only on the few facts that change it (moves 1, 4, 7).
- **Explainer:** progressive build, one idea per beat, interaction that teaches (moves 4, 7).

## The bad pole (calibration)

counselvision.com — every element at equal weight, no hierarchy, no point of view: the exact failure these principles prevent. Keep it as the anti-example a critique scores against.

---
*Provenance: distilled 2026-07-04 from cross-domain design research and validated against a real 50-state statutory survey ("Regime Atlas") audit. Companion skills: `html-explainer` applies these as a build process; `practiced-emptiness-design` is one skin that composes with them.*
