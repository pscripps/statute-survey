import hashlib
import json
import os
import re
import select
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import certifi
import httpx
from bs4 import BeautifulSoup
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from . import constants as C
from .deadline import bounded_timeout, pause_deadline
from .sources import is_gated_portal, is_official_url, load_routes

DASHES = str.maketrans({code: "-" for code in range(0x2010, 0x2015)})


def search_lexis_section(page, state, tokens):
    match = re.search(
        r"\b\d+[A-Za-z]*(?:-\d+[A-Za-z]*)+", " ".join(tokens).translate(DASHES)
    )
    if not match:
        return False
    target = match.group()
    box = page.locator(
        ':is(input[placeholder*="Enter search terms" i], input[aria-label*="search" i], input[type="search"]):visible'
    ).first
    if not box.is_visible():
        return False

    print(
        f"{state}: searching Lexis for {target}...",
        file=sys.stderr,
        flush=True,
    )
    box.fill(target)
    box.press("Enter")
    result = (
        page.locator(
            "a:visible, button:visible, [role=link]:visible, [role=button]:visible"
        )
        .filter(has_text=re.compile(r"(?<![\w-])" + re.escape(target) + r"(?![\w-])"))
        .first
    )
    result.click(timeout=1000 * bounded_timeout(10))
    return True


def section_patterns(tokens):
    for token in tokens:
        # A citation can include a numeric title before the section number.
        citation = token.translate(DASHES).rsplit("§", 1)[-1]
        match = re.search(r"\d+[A-Za-z]*(?:[.:-][\dA-Za-z]+)*", citation)
        if match:
            # Inline HTML spans on some state sites (e.g. IN Title_35.html)
            # glue a 3+ letter heading word directly onto a digit-ending section number.
            trailing = (
                r"(?!\d|_|[A-Za-z]{1,2}(?![A-Za-z])|[.:-][\da-zA-Z])"
                if match[0][-1].isdigit()
                else r"(?!\w|[.:-][\da-zA-Z])"
            )
            yield r"(?<!\w)(?<!\d[.:-])" + re.escape(match[0]) + trailing


def validate_snapshot_text(
    http_status, text, url, expected_cite_tokens=None, *, human=False
):
    if http_status == 0 or 500 <= http_status < 600:
        return False, "unreachable"
    lower = " ".join(text.lower().split())
    if (not human and urlsplit(url).hostname == "advance.lexis.com") or re.search(
        r"captcha|verify you are human|pawfirstdocaccess", lower
    ):
        return False, "lexis-captcha"
    if re.search(
        r"access denied|cloudflare|(?:please |must |to continue.{0,10})(?:log ?in|sign in)|login required",
        lower,
    ):
        return False, "bot-block"
    if http_status != 200:
        return False, "bot-block" if http_status in (401, 403, 429) else "HTTP error"
    if re.search(
        r"section not found|page not found|be it enacted by the legislature|(?:house|senate) bill no\.|a bill for an act",
        lower,
    ):
        return False, "bill or missing section"
    if not lower or re.search(r"enable javascript|loading(?:\.{3}|…)", lower):
        return False, "js-required"
    if not re.search(
        r"§\s*\d|\b(?:section|sec\.|chapter|rcw|article)\s+\d|\b\d+[a-z]*:\d+[a-z]*-\d+[a-z]*\b|penal law|code of alabama|\((?:1|a)\)",
        lower,
    ):
        return False, "js-required"
    if re.search(
        r"\b(navigation|loading|javascript|sign in|search statutes|menu)\b", lower
    ) and not re.search(
        r"\b(shall|means|includes|may|must|person|prohibited|offense|offence|punishable|defined)\b",
        lower,
    ):
        return False, "js-required"
    if urlsplit(url).hostname == "alison.legislature.state.al.us":
        _, toc, content = text.partition("Table of Contents")
        if toc:
            content = content.partition("\nAlabama Legislature")[0]
            lines = [line.strip() for line in content.splitlines() if line.strip()]
            entry = r"^(?:Title|Chapter|Article|Part|Section)\s+\d"
            prose = [line for line in lines if not re.match(entry, line, re.IGNORECASE)]
            if (
                len(lines) - len(prose) > 0.4 * len(lines)
                and sum(
                    len(sentence.split()) >= 5
                    for line in prose
                    for sentence in re.findall(r"[^.!?]+[.!?]", line)
                )
                < 2
            ):
                return False, "navigation-only"
    nav = r"\b(?:home|index|title|previous|next|table of contents|back to top)\b"
    if len(re.findall(nav, lower)) >= 3:
        remainder = re.sub(nav, "|", lower)
        if not any(
            len(re.findall(r"\b[a-z]+\b", part)) >= 8 for part in remainder.split("|")
        ):
            return False, "navigation-only"
    if len(text.strip()) < C.MIN_STATUTE_TEXT_CHARS:
        return False, "short section"
    if expected_cite_tokens and not any(
        re.search(pattern, lower.translate(DASHES), re.IGNORECASE)
        for pattern in section_patterns(expected_cite_tokens)
    ):
        return False, "missing expected section"
    return True, "usable"


def amendment_markup(soup):
    body = soup.body or soup
    return any(
        node.get_text(strip=True)
        for node in body.select("del,s,strike,ins")
        if node.find_parent(["head", "nav", "header", "footer", "script", "style"])
        is None
    )


def content_hash(text):
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


# NXT sometimes exposes the end of a script as text. Match only known
# statements, including the two optional helper functions before the comment end.
_WRITE = r"""win\.document\.write\((?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^;"'])*?\);"""
_POPUP = re.compile(
    rf'(?:"\);\s*)?{_WRITE}(?:\s*{_WRITE})*'
    r"(?:\s*\})?(?:\s*function\s+open(?:Object|NamedPopup)\([^)]*\)\s*\{[^{}]*\})*"
    r"(?:\s*//\s*-->)?"
)
_ANNOTATIONS = {
    "CO": (
        re.compile(r"\bANNOTATION\b"),
        # Older saved windows sometimes split a heading at the first hyphen.
        re.compile(
            r"(?<!\S)(?:\d+[A-Za-z]?-(?:\n\[…\]\n)?[\d.]+-\d+(?:\.\d+)*\.(?=\s|$)"
            r"|(?:PART|ARTICLE)\s+\d+\b)"
        ),
    ),
    "KS": (
        re.compile(
            r"\b(?:CASE ANNOTATIONS\b|Attorney General['’]s Opinions:|Law Review and Bar Journal References:)"
        ),
        re.compile(r"(?<!\S)\d+[a-z]?-[\da-z,]+\.(?=\s|$)"),
    ),
}
_REFERENCE = re.compile(
    r"(?:§+|\bsections?|\bK\.S\.A\.(?:\s+\d{4}\s+Supp\.)?"
    r"|\bAttorney\s+General\s+Opinion\s+No\.)\s*$",
    re.IGNORECASE,
)


def sanitize_text(text, state):
    text = _POPUP.sub("", text.replace("\ufeff", ""))
    if state not in _ANNOTATIONS:
        return text
    marker, heading = _ANNOTATIONS[state]
    parts = []
    start = 0
    while note := marker.search(text, start):
        parts.append(text[start:note.start()].rstrip())
        for match in heading.finditer(text, note.end()):
            # A citation in a note can wrap onto its own line.
            if not _REFERENCE.search(text, note.end(), match.start()):
                start = match.start()
                if parts[-1]:
                    parts.append("\n" if text[start - 1] in "\r\n" else " ")
                break
        else:
            return "".join(parts)
    return "".join(parts) + text[start:]


def block_text(soup):
    for node in soup.find_all(
        [
            "address",
            "article",
            "aside",
            "blockquote",
            "br",
            "div",
            "dl",
            "dt",
            "dd",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "li",
            "p",
            "pre",
            "section",
            "table",
            "tr",
            "td",
            "hr",
        ]
    ):
        node.insert(0, "\n")
        node.append("\n")
    return "\n".join(
        line.strip() for line in soup.get_text().splitlines() if line.strip()
    )


def is_windowed(snapshot):
    # Legacy single slices can reach the cap without a separator.
    text = snapshot["cleaned_text"]
    return (
        snapshot.get("windowed")
        or "[…]" in text
        or len(text) >= C.MAX_SECTION_TEXT_CHARS
    )


_STATE_CODE_PREFIX = (
    r"\b(?:"
    r"(?:RCW|NRS|IC|ORS|MCL|ARS|CRS|HRS|KRS|OCGA|KSA|MSA|NMSA|NDCC|ORC|SDCL|TCA|UCA|VSA|WSA|RSA|CGS|GS|RS)\b"
    r"|(?:A\.R\.S|A\.S|C\.G\.S|C\.R\.S|H\.R\.S|I\.C|K\.R\.S|K\.S\.A|M\.C\.L|M\.S\.A|N\.D\.C\.C|N\.M\.S\.A|N\.R\.S|O\.C\.G\.A|O\.R\.C|O\.R\.S|R\.C\.W|R\.S|S\.D\.C\.L|T\.C\.A|U\.C\.A|V\.S\.A|W\.S\.A|W\.S)\."
    r")(?:[^\S\n]*§+[^\S\n]*|[^\S\n]+)"
)


def heading_patterns(pattern):
    marker = r"(?:\bsection\b|\bsec\.|§+)[\s\u00a0\u2002\u2003\u2009]*"
    return (
        rf"^[^\S\n]*(?:{marker}|{_STATE_CODE_PREFIX})?{pattern}",
        marker + pattern,
    )


def section_window(text, tokens):
    limit = C.MAX_SECTION_TEXT_CHARS
    windowed = len(text) > limit
    normalized = text.translate(DASHES)
    matches = {}
    for token in dict.fromkeys(tokens):
        pattern = next(section_patterns([token]), None)
        if not pattern:
            continue
        if not windowed:
            match = re.search(pattern, normalized, re.IGNORECASE)
            if match:
                matches[token] = match.start()
            continue
        # Prefer line headings over later inline cross-references. Some PDF
        # extractors preserve a section marker but lose the preceding break.
        for heading in heading_patterns(pattern):
            for match in re.finditer(heading, normalized, re.IGNORECASE | re.MULTILINE):
                matches[token] = match.start()
            if token in matches:
                break
    if windowed:
        # Coalesce neighboring headings before allocating the remaining context.
        centers = sorted(set(matches.values()))
        separator = "\n[…]\n"
        width = max(
            1, (limit + len(separator)) // max(1, len(centers)) - len(separator)
        )
        groups = []
        for center in centers:
            if groups and center - groups[-1][-1] <= width:
                groups[-1].append(center)
            else:
                groups.append([center])
        intervals = []
        for group in groups:
            size = width * len(group)
            start = max(0, min(group[0] - min(1000, width // 4), len(text) - size))
            stop = start + size
            if intervals and start <= intervals[-1][1]:
                left, right = intervals.pop()
                start, stop = left, max(right, stop)
            intervals.append((start, stop))
        # A single slice has no separator. Fill the cap so reruns can
        # recognize it even when several neighboring headings coalesced.
        if len(intervals) == 1:
            start = min(intervals[0][0], len(text) - limit)
            text = text[start : start + limit]
        elif intervals:
            text = separator.join(text[a:b] for a, b in intervals)
        text = text[:limit]
    return text, {
        "windowed": windowed,
        "matched_tokens": list(matches),
        "missing_tokens": [t for t in tokens if t not in matches],
    }


def pdf_text(body):
    with tempfile.TemporaryDirectory(prefix="statute_pdf_") as tmp:
        path = Path(tmp) / "source.pdf"
        try:
            path.write_bytes(body)
            proc = subprocess.run(
                [shutil.which("pdftotext") or "pdftotext", "-layout", str(path), "-"],
                capture_output=True,
                check=True,
                timeout=bounded_timeout(C.HTTP_TIMEOUT_SECONDS),
            )
            return proc.stdout.decode("utf-8", "replace").strip()
        finally:
            path.unlink(missing_ok=True)


class RestrictedRedirect(ValueError):
    """The publisher redirected outside the state registry."""


class HumanSkipped(Exception):
    """The operator declined this capture."""


class SnapshotFetcher:
    def __init__(
        self,
        snapshots_dir,
        on_capture=None,
        *,
        visible_browser=False,
        interactive_captcha=False,
    ):
        self.root = Path(snapshots_dir)
        self.on_capture = on_capture
        self.visible_browser = visible_browser
        self.interactive_captcha = interactive_captcha
        self.last = {}
        self.host_locks = {}
        self.human_prompt_lock = threading.Lock()
        self.registry_lock = threading.Lock()

    def _host_lock(self, url):
        host = urlsplit(url).hostname.rstrip(".")
        with self.registry_lock:
            return self.host_locks.setdefault(host, threading.Lock())

    @contextmanager
    def _request_slot(self, url):
        lock = self._host_lock(url)
        if not lock.acquire(timeout=bounded_timeout(threading.TIMEOUT_MAX)):
            raise TimeoutError("State deadline exceeded waiting for publisher")
        try:
            self._pace(url)
            yield
        finally:
            lock.release()

    def _pace(self, url):
        host = urlsplit(url).hostname.rstrip(".")
        delay = self.last.get(host, 0) + C.HOST_POLITENESS_SECONDS - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last[host] = time.monotonic()

    def _http(self, route, url):
        try:
            ctx = ssl.create_default_context(cafile=certifi.where())
        except (OSError, ssl.SSLError):
            ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
        with httpx.Client(
            verify=ctx, timeout=bounded_timeout(C.HTTP_TIMEOUT_SECONDS)
        ) as client:
            for _ in range(6):
                if not is_official_url(route.state, url):
                    raise RestrictedRedirect("Unofficial redirect")
                if is_gated_portal(route, url):
                    return httpx.Response(0, request=httpx.Request("GET", url))
                with self._request_slot(url):
                    res = client.get(url)
                if not res.is_redirect:
                    return res
                url = urljoin(url, res.headers["location"])
        raise RestrictedRedirect("Excess redirects")

    def _browser(self, route, url, tokens, human=False):
        active = {}
        try:
            with sync_playwright() as pw:
                return self._render(pw, route, url, tokens, human, active)
        finally:
            for lock in active.values():
                lock.release()

    def _render(self, pw, route, url, tokens, human, active):
        browser = pw.chromium.launch(
            channel="chrome",
            headless=not (self.visible_browser or human),
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = browser.new_page(service_workers="block")
        page.set_default_timeout(1000 * bounded_timeout(C.PLAYWRIGHT_TIMEOUT_MS / 1000))

        gated_navigation = False

        def intercept(request):
            nonlocal gated_navigation
            dest = request.request.url
            official = is_official_url(route.state, dest)
            if request.request.is_navigation_request() and (
                (
                    not official
                    and (not human or request.request.frame == page.main_frame)
                )
                or (not human and is_gated_portal(route, dest))
            ):
                gated_navigation |= is_gated_portal(route, dest)
                return request.abort()
            if official:
                lock = self._host_lock(dest)
                # Pump Chrome events while waiting so completed requests can release their slot.
                while not lock.acquire(blocking=False):
                    page.wait_for_timeout(1000 * bounded_timeout(0.025))
                active[request.request] = lock
                self._pace(dest)
            request.continue_()

        def release(request):
            lock = active.pop(request, None)
            if lock is not None:
                lock.release()

        page.on("requestfinished", release)
        page.on("requestfailed", release)
        page.route("**/*", intercept)
        status = 0

        def document_response(response):
            nonlocal status
            if (
                response.request.is_navigation_request()
                and response.frame == page.main_frame
            ):
                status = response.status

        page.on("response", document_response)
        try:
            res = page.goto(url, wait_until="domcontentloaded")
        except BrowserError:
            if gated_navigation:
                return url, 0, "", "", "lexis-captcha"
            raise
        status = res.status if res else 0

        def prompt():
            page.bring_to_front()
            cite_hint = f" (target: {', '.join(tokens[:3])})" if tokens else ""
            print(
                f"\n{route.state}: Opened {page.url}{cite_hint}\n"
                f"  Complete any CAPTCHA or navigate to the statute in Chrome, then press Enter to capture (or type skip): ",
                file=sys.stderr,
                end="",
                flush=True,
            )
            with pause_deadline():
                while not select.select([sys.stdin], [], [], 0)[0]:
                    page.wait_for_timeout(100)
                try:
                    answer = input().strip().lower()
                except EOFError:
                    answer = "skip"
            if answer:
                raise HumanSkipped()

        if human:
            prompt()
        search_attempted = False
        document_prompt_available = False
        deadline = time.monotonic() + min(12, C.PLAYWRIGHT_TIMEOUT_MS / 1000)
        retried_navigation = False
        while True:
            if gated_navigation and not human:
                return url, 0, "", "", "lexis-captcha"
            try:
                text, markup = page.evaluate("""() => [
                document.body?.innerText || "",
                document.body?.querySelector("del,s,strike,ins") ? document.body.outerHTML : ""
            ]""")
            except BrowserError as exc:
                if (
                    retried_navigation
                    or "execution context was destroyed" not in str(exc).lower()
                ):
                    raise
                retried_navigation = True
                page.wait_for_load_state("domcontentloaded")
                continue
            text = sanitize_text(text, route.state)
            ok, reason = validate_snapshot_text(
                status, text, page.url, tokens, human=human
            )
            if reason == "lexis-captcha" and document_prompt_available:
                document_prompt_available = False
                prompt()
                deadline = time.monotonic() + 12
                continue
            if reason in {"lexis-captcha", "bot-block"}:
                return page.url, status, page.title(), text, reason
            if (
                human
                and not ok
                and not search_attempted
                and urlsplit(page.url).hostname == "advance.lexis.com"
            ):
                search_attempted = True
                if search_lexis_section(page, route.state, tokens):
                    document_prompt_available = True
                    deadline = time.monotonic() + 12
                    continue
            if markup and amendment_markup(BeautifulSoup(markup, "html.parser")):
                return (
                    page.url,
                    status,
                    page.title(),
                    text,
                    "non_codified_bill_markup",
                )
            remaining = deadline - time.monotonic()
            if ok or remaining <= 0:
                return page.url, status, page.title(), text
            page.wait_for_timeout(min(500, remaining * 1000))

    def _save(
        self,
        state,
        url,
        final,
        status,
        tier,
        mime,
        title,
        text,
        tokens,
        reason=None,
        *,
        human=False,
    ):
        if not is_official_url(state, final):
            raise RestrictedRedirect("Unofficial capture destination")
        text = sanitize_text(text, state)
        text, window = section_window(text, tokens)
        ok, why = validate_snapshot_text(status, text, final, tokens, human=human)
        if why not in {"unreachable", "bot-block", "lexis-captcha"} or (
            status == 0 and reason == "lexis-captcha"
        ):
            why = reason or why
        record = {
            "state": state,
            "requested_url": url,
            "final_url": final,
            "http_status": status,
            "fetch_tier": tier,
            "fetch_barrier": why if why in C.FETCH_BARRIER_ENUM else "none",
            "content_type": mime,
            "title": title,
            "cleaned_text": text,
            "char_count": len(text),
            "usability_ok": ok and not reason,
            "usability_reason": why,
            "captured_at_utc": datetime.now(UTC).isoformat(),
        }
        digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
        record["sha256"] = digest
        folder = self.root / state
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (digest[:12] + ".json")
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as f:
            json.dump(record, f, ensure_ascii=False)
        os.replace(f.name, path)
        if self.on_capture:
            self.on_capture(record, path)
        return dict(record, **window, content_sha256=content_hash(text))

    def _human_capture(self, route, url, tokens):
        with ExitStack() as session:
            with pause_deadline():
                session.enter_context(self.human_prompt_lock)
            final, status, title, text, *reasons = self._browser(
                route, url, tokens, human=True
            )
        return self._save(
            route.state,
            url,
            final,
            status,
            "live_browser",
            "text/html",
            title,
            text,
            tokens,
            *reasons,
            human=True,
        )

    def fetch(self, state, url, expected_cite_tokens=None):
        tokens = expected_cite_tokens or []
        route = load_routes()[state]
        if not is_official_url(state, url):
            raise ValueError("Unofficial URL")
        if is_gated_portal(route, url):
            if self.interactive_captcha:
                return self._human_capture(route, url, tokens)
            return self._save(
                state, url, url, 0, "direct_http", "", "", "", tokens, "lexis-captcha"
            )
        try:
            res = self._http(route, url)
        except (httpx.HTTPError, ssl.SSLError, OSError):
            record = self._save(
                state, url, url, 0, "direct_http", "", "", "", tokens, "unreachable"
            )
        else:
            mime = res.headers.get("content-type", "")
            final = str(res.url)
            reason = "lexis-captcha" if is_gated_portal(route, final) else None
            tier, title = "direct_http", ""
            if (
                "application/pdf" in mime.lower()
                or res.content.startswith(b"%PDF")
                or (
                    urlsplit(final).path.lower().endswith(".pdf")
                    and "html" not in mime.lower()
                )
            ):
                tier = "official_pdf"
                try:
                    text = pdf_text(res.content)
                except (OSError, subprocess.SubprocessError):
                    text = ""
            else:
                encoding = route.encoding or res.charset_encoding or "utf-8"
                if encoding.lower() in {"iso-8859-1", "latin1"}:
                    encoding = "windows-1252"
                html = res.content.decode(encoding, "replace")
                soup = BeautifulSoup(html, "html.parser")
                title = soup.title.get_text(strip=True) if soup.title else ""
                for node in soup.select("script,style,nav,header,footer"):
                    node.decompose()
                if amendment_markup(soup):
                    reason = "non_codified_bill_markup"
                text = block_text(soup)
            record = self._save(
                state,
                url,
                final,
                res.status_code,
                tier,
                mime,
                title,
                text,
                tokens,
                reason,
            )
        barrier = record["fetch_barrier"]
        if self.interactive_captcha and barrier in {"lexis-captcha", "bot-block"}:
            return self._human_capture(route, url, tokens)
        if (
            barrier in {"js-required", "unreachable", "bot-block"}
            or record["usability_reason"] == "navigation-only"
            and record["fetch_tier"] == "direct_http"
        ) and record["http_status"] in (0, 403, 200, 502, 503, 504):
            if (
                not self.visible_browser
                and barrier == "bot-block"
                and (
                    record["http_status"] != 403
                    or re.search(
                        r"cloudflare|access denied|log in|sign in",
                        record["cleaned_text"],
                        re.IGNORECASE,
                    )
                )
            ):
                return record
            for _ in range(C.MAX_RETRIES_PER_URL):
                try:
                    final, status, title, text, *reasons = self._browser(
                        route, url, tokens
                    )
                    break
                except BrowserError:
                    continue
            else:
                return record
            record = self._save(
                state,
                url,
                final,
                status,
                "live_browser",
                "text/html",
                title,
                text,
                tokens,
                *reasons,
            )
        if self.interactive_captcha and not record["usability_ok"]:
            return self._human_capture(route, url, tokens)
        return record
