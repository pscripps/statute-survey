import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import certifi
import httpx
from bs4 import BeautifulSoup
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from . import constants as C
from .sources import is_lexis_gated, is_official_url, load_routes


def section_patterns(tokens):
    for token in tokens:
        # A citation can include a numeric title before the section number.
        citation = token.rsplit("§", 1)[-1]
        match = re.search(r"\d+[A-Za-z]*(?:[.:-][\dA-Za-z]+)*", citation)
        if match:
            yield (
                r"(?<!\w)(?<!\d[.:-])" + re.escape(match[0]) + r"(?!\w|[.:-][\da-zA-Z])"
            )


def validate_snapshot_text(http_status, text, url, expected_cite_tokens=None):
    if http_status == 0 or 500 <= http_status < 600:
        return False, "unreachable"
    lower = " ".join(text.lower().split())
    if urlsplit(url).hostname == "advance.lexis.com" or re.search(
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
        r"§\s*\d|\b(?:section|sec\.|chapter|rcw|article)\s+\d|penal law|code of alabama|\((?:1|a)\)",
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
        re.search(pattern, lower, re.IGNORECASE)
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


def section_window(text, tokens):
    if len(text) <= C.MAX_SECTION_TEXT_CHARS:
        return text
    # Prefer a numbered heading over an incidental cross-reference near the end
    # of a title. The last heading usually follows the table of contents.
    centers = set()
    for pattern in section_patterns(tokens):
        headings = re.finditer(r"(?im)^\s*(?:(?:section|sec\.|§)\s*)?" + pattern, text)
        match = next(reversed(list(headings)), None)
        if match is None:
            match = re.search(pattern, text, re.IGNORECASE)
        if match:
            centers.add(match.start())
    centers = sorted(centers)
    if not centers:
        return text[: C.MAX_SECTION_TEXT_CHARS]
    width = (C.MAX_SECTION_TEXT_CHARS - 5 * len(centers)) // len(centers)
    windows = []
    end = 0
    for center in centers:
        start = max(end, center - min(1000, width // 4))
        stop = min(len(text), center + width - min(1000, width // 4))
        windows.append(text[start:stop])
        end = stop
    return "\n[…]\n".join(windows)


def pdf_text(body):
    with tempfile.TemporaryDirectory(prefix="statute_pdf_") as tmp:
        path = Path(tmp) / "source.pdf"
        try:
            path.write_bytes(body)
            proc = subprocess.run(
                [shutil.which("pdftotext") or "pdftotext", "-layout", str(path), "-"],
                capture_output=True,
                check=True,
                timeout=C.HTTP_TIMEOUT_SECONDS,
            )
            return proc.stdout.decode("utf-8", "replace").strip()
        finally:
            path.unlink(missing_ok=True)


class RestrictedRedirect(ValueError):
    """The publisher redirected outside the state registry."""


class SnapshotFetcher:
    def __init__(self, snapshots_dir, on_capture=None):
        self.root = Path(snapshots_dir)
        self.on_capture = on_capture
        self.last = {}

    def _pace(self, url):
        host = urlsplit(url).hostname
        delay = self.last.get(host, 0) + C.HOST_POLITENESS_SECONDS - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last[host] = time.monotonic()

    def _http(self, route, url):
        try:
            ctx = ssl.create_default_context(cafile=certifi.where())
        except (OSError, ssl.SSLError):
            ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
        with httpx.Client(verify=ctx, timeout=C.HTTP_TIMEOUT_SECONDS) as client:
            for _ in range(6):
                if not is_official_url(route.state, url):
                    raise RestrictedRedirect("Unofficial redirect")
                if is_lexis_gated(route, url):
                    return httpx.Response(0, request=httpx.Request("GET", url))
                self._pace(url)
                res = client.get(url)
                if not res.is_redirect:
                    return res
                url = urljoin(url, res.headers["location"])
        raise RestrictedRedirect("Excess redirects")

    def _browser(self, route, url, tokens):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(C.PLAYWRIGHT_TIMEOUT_MS)

            def intercept(request):
                dest = request.request.url
                if request.request.is_navigation_request():
                    if not is_official_url(route.state, dest) or is_lexis_gated(
                        route, dest
                    ):
                        return request.abort()
                    self._pace(dest)
                request.continue_()

            page.route("**/*", intercept)
            res = page.goto(url, wait_until="domcontentloaded")
            status = res.status if res else 0
            deadline = time.monotonic() + min(12, C.PLAYWRIGHT_TIMEOUT_MS / 1000)
            while True:
                text, markup = page.evaluate("""() => [
                    document.body?.innerText || "",
                    document.body?.querySelector("del,s,strike,ins") ? document.body.outerHTML : ""
                ]""")
                ok, reason = validate_snapshot_text(status, text, page.url, tokens)
                if reason in {"lexis-captcha", "bot-block"}:
                    return page.url, status, page.title(), text, reason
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
        self, state, url, final, status, tier, mime, title, text, tokens, reason=None
    ):
        if not is_official_url(state, final):
            raise RestrictedRedirect("Unofficial capture destination")
        text = section_window(text, tokens)
        ok, why = validate_snapshot_text(status, text, final, tokens)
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
        return json.loads(path.read_text())

    def fetch(self, state, url, expected_cite_tokens=None):
        tokens = expected_cite_tokens or []
        route = load_routes()[state]
        if not is_official_url(state, url):
            raise ValueError("Unofficial URL")
        if is_lexis_gated(route, url):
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
            reason = "lexis-captcha" if is_lexis_gated(route, final) else None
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
                html = res.content.decode(
                    res.charset_encoding or route.encoding or "utf-8", "replace"
                )
                soup = BeautifulSoup(html, "html.parser")
                title = soup.title.get_text(strip=True) if soup.title else ""
                for node in soup.select("script,style,nav,header,footer"):
                    node.decompose()
                if amendment_markup(soup):
                    reason = "non_codified_bill_markup"
                text = soup.get_text(" ", strip=True)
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
        if (
            barrier in {"js-required", "unreachable", "bot-block"}
            or record["usability_reason"]
            in {"missing expected section", "navigation-only"}
            and record["fetch_tier"] == "direct_http"
        ) and record["http_status"] in (0, 403, 200, 502, 503, 504):
            if barrier == "bot-block" and (
                record["http_status"] != 403
                or re.search(
                    r"cloudflare|access denied|log in|sign in",
                    record["cleaned_text"],
                    re.IGNORECASE,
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
        return record
