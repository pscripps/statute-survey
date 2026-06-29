# Batch-extraction macro (busywork automator)

This is a time-saver for the residual, NOT the skill's primary retrieval path. Most retrieval
should happen automatically in the skill workflow (official-first, Chrome fallback). This macro is
for when you've **already gathered a batch of statutes by hand** and just want the manual extraction
clicked through for you.

## What it is
1. **You assemble the batch first.** Locate and save the relevant statutes into one place — a Westlaw
   folder, a set of saved browser tabs, or a folder of saved pages. This is the part only you can do
   well (you know which sections matter).
2. **You activate the macro.** Claude-in-Chrome then does the busywork over the assembled queue:
   open each item → extract/export its text → **pause a randomized 2–7 seconds** → next item →
   **stop when none remain**.

It does not discover statutes and does not learn a per-site pattern. It drains a queue you built.

## Driver
Use the **Claude-in-Chrome MCP** (`mcp__Claude_in_Chrome__*`) — it's DOM-aware and runs in your real,
logged-in browser session. Note: under the computer-use MCP, browsers are read-tier (clicks/typing
blocked), so computer-use is the wrong tool here; Chrome-MCP is the right one.

Per item, the macro uses whichever fits the source:
- `navigate` / `find` / `get_page_text` to pull the section text from a saved page, or
- click the source's **native export/download** button where one exists.
Between items, insert a randomized 2–7s delay (vary it per index; don't use a fixed interval).

## Westlaw note (your TOS call)
When the saved batch lives in Westlaw, the macro clicks Westlaw's **native export** — cleaner than
scraping, but automating Westlaw may breach its terms of service (the LegalQuants community debate on
automating licensed databases is unresolved; there's a real account-termination chilling effect).
Free official sources remain preferred; use this for whatever batch you've already assembled, and
treat the Westlaw path as a deliberate, opt-in choice.

## Prototype before relying on it
The exact record/replay ergonomics depend on the source's DOM. On first use, run it against a small
folder (3–5 statutes), confirm it extracts cleanly, paces correctly, and halts at the end, before
pointing it at a full batch.
