# Using Claude-in-Chrome for the hard states

There's nothing wrong with using a real browser — for the `Chrome-required` rows (blocked, timed-out,
or JS-rendered sites) and the no-free-headless states (AR, GA, MS, TN), it's the right tool. A real
browser executes the page's JavaScript and carries your normal logged-in session, so it gets the text
a plain fetch can't, and it can reach a Lexis seat you're entitled to.

## Prerequisites
- The **Claude-in-Chrome MCP** connected (the Chrome extension). If it isn't, the skill should fall
  back to: search→read, the Public.Law/Public.Resource.Org backups where they exist, or simply flag
  the jurisdiction **Unreachable** rather than guess.
- For Lexis-routed states (AR, GA, MS, TN), a logged-in Lexis tab if you have a subscription —
  otherwise use the rendered Justia/FindLaw page in the browser, which is fine for the public-domain
  text (cross-check against the official cite).

## Single-section retrieval (the common case)
1. **Resolve the target.** Get the official host (and pattern, if any) from
   [`state-code-sources.md`](state-code-sources.md). If there's no pattern, do a search for the cite
   first to land on the right page.
2. **Navigate** to the section URL (or search result) with the Chrome MCP `navigate`.
3. **Let it render**, then pull text with `get_page_text` (or `find` to locate the section heading,
   then read the surrounding block). For JS apps (TX, NJ, NM, SD, IN, DC) the text appears only after
   render — that's the whole point of using Chrome.
4. **Capture the consulted deep link** — the actual URL in the address bar after it resolves. That, not
   a constructed guess, is what goes in the results row.
5. **Run the substantive-support check** on the rendered text, same as any other row.

## Batch extraction (when you've pre-gathered statutes)
See [`chrome-extraction.md`](chrome-extraction.md): you assemble a folder/queue (e.g. a Lexis folder),
activate the macro, and it clicks through extracting each with a randomized 2–7s pause until none remain.

## Link safety (applies in the browser too)
- Don't follow links from emails/messages/unknown documents while doing this. You're navigating to
  known official/aggregator hosts — verify the host is what you expect before extracting.
- Prefer typing/navigating to the official host directly over clicking through an unfamiliar redirect.

## When to stop trying Chrome
If a site is down, demands login you don't have, or the rendered page still has no section text, record
it as **Unreachable** with the reason — don't fabricate. A clean "couldn't reach it, here's why" beats
a guessed citation every time.
