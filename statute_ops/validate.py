import re

from . import constants as C
from .snapshot import DASHES, heading_patterns, is_windowed
from .sources import is_official_url

QUOTE_TRANSLATION = str.maketrans("‘’“”\u00a0‐‑‒–", "''\"\" ----", "\u200b")


def normalize(text):
    return " ".join(text.translate(QUOTE_TRANSLATION).split())


def citation_tokens(citation, evidence=""):
    # Preserve hyphens within identifiers, expand abbreviated range endpoints.
    # Some publishers print an en dash inside the section identifier.
    # Treat it as an internal hyphen only when the full identifier is present.
    citation = re.sub(
        r"\b\d+[A-Za-z]*–\d+[A-Za-z]*\b",
        lambda m: (
            normalize(m[0]) if section_present(normalize(m[0]), evidence) else m[0]
        ),
        citation,
    )
    citation = normalize(re.sub(r"[–—]|\s+-\s+", " through ", citation))
    citation = re.sub(r"\(\s*(?:[a-zA-Z0-9]+|\d{4}[-/]\d{2,4})\s*\)", "", citation)
    # In a dotted range the separator can also be an ASCII hyphen.
    citation = re.sub(r"(\d+\.\d+(?:\.\d+)*?)-(?=\d+\.\d+)", r"\1 through ", citation)
    for part in citation.split(";"):
        previous = ""
        part = re.sub(
            r"\b(?:tit(?:le)?\.?|ch(?:apter)?\.?|laws)\s+\d+[A-Za-z]*",
            "",
            part,
            flags=re.IGNORECASE,
        )
        part = re.sub(
            r"^\s*\d+[A-Za-z]*\s+(?=[A-Z][A-Za-z.]*\s*(?:§|\d|[A-Z]))", "", part
        )
        for match in re.finditer(
            r"(?<!\w)\.?\d+[A-Za-z]*(?:[.:/\-][\dA-Za-z]+)*", part
        ):
            token = match[0]
            if token.startswith(".") and "." in previous:
                token = previous.rsplit(".", 1)[0] + token
            elif (
                token.isdigit()
                and "-" in previous
                and re.search(
                    r"(?:\bthrough|\bto|-)\s*$",
                    part[: match.start()],
                    re.IGNORECASE,
                )
            ):
                token = previous.rsplit("-", 1)[0] + "-" + token
            previous = token
            yield token.casefold()


def section_present(token, text, *, heading=False):
    variants = {token}
    if "/" in token or (":" in token and "-" not in token.split(":")[0]):
        variants.add(re.split(r"[:/]", token)[-1])
    for variant in variants:
        trailing = (
            r"(?!\d|_|[A-Za-z]{1,2}(?![A-Za-z])|[.\-:/]\d)"
            if variant[-1].isdigit()
            else r"(?!\w|[.\-:/]\d)"
        )
        pattern = r"(?<![\w.\-:/])" + re.escape(variant) + trailing
        patterns = heading_patterns(pattern) if heading else (pattern,)
        if any(re.search(p, text, re.IGNORECASE | re.MULTILINE) for p in patterns):
            return True
    return False


def uncovered_sections(tokens, snapshots):
    remaining = set(tokens)
    for snap in snapshots:
        if not remaining:
            break
        text = snap["cleaned_text"].translate(DASHES)
        windowed = is_windowed(snap)
        missed = {
            token
            for hint in snap.get("missing_tokens", [])
            for token in citation_tokens(hint, text)
        }
        # Recheck the actual slice, including targets first named after capture.
        # A cross-reference alone cannot establish coverage in a sliced title.
        remaining -= {
            token
            for token in remaining - missed
            if section_present(token, text, heading=windowed)
        }
    return remaining


ABSENT_TEXT = re.compile(
    r"\b(?:"
    r"(?:not (?:included |present |available |captured )?in|absent from|missing from|omitted from) "
    r"(?:the |this |saved |captured )*(?:snapshot|capture|excerpt)s?"
    r"|(?:snapshot|capture|excerpt)s? (?:omit(?:s|ted)?|(?:did|does|do) not (?:include|capture|contain)) "
    r"(?:the |any )?(?:operative |relevant |statutory |full )*(?:text|sections?|provisions?|language)"
    r"|(?:text|sections?|provisions?|language) (?:is |are |was |were |has been |have been )?"
    r"(?:omitted|absent|missing|unavailable|not (?:included|captured|provided))"
    r")\b",
    re.IGNORECASE,
)


def validate_row(row, brief, route, snapshots):
    errors = []
    texts = {
        url: normalize(s["cleaned_text"])
        for s in snapshots
        if s["usability_ok"] and is_official_url(route.state, s["final_url"])
        for url in (s["requested_url"], s["final_url"])
    }
    urls = row["operative_section_urls"]
    if not 1 <= len(set(urls)) == len(urls) <= C.MAX_OPERATIVE_SNAPSHOTS_PER_STATE:
        errors.append("Expected 1-5 distinct operative URLs")
    for url in [*urls, row["start_of_act_url"]]:
        if not is_official_url(route.state, url):
            errors.append(f"Unofficial URL {url}")
    if row["start_of_act_url"] not in texts:
        errors.append("Unfetched start_of_act_url")
    for url in urls:
        if url not in texts:
            errors.append(f"Unfetched operative URL {url}")
    combined = " ".join(dict.fromkeys(texts.values()))
    tokens = set(citation_tokens(row["exact_citation"], combined))
    if not tokens or not all(section_present(t, combined) for t in tokens):
        errors.append("Citation section missing from saved text")
    usable = [s for s in snapshots if s["usability_ok"] and s["final_url"] in texts]
    if any(
        is_windowed(s) or s.get("missing_tokens") for s in usable
    ) and uncovered_sections(tokens, usable):
        errors.append("Cited section missing from captured window")

    def prose(text, cap, label):
        if ABSENT_TEXT.search(normalize(text)):
            errors.append(f"{label}: operative text absent")
        if not text.strip() or len(text.split()) > cap or "—" in text:
            errors.append(f"Invalid {label} prose")

    prose(row["overview"], C.OVERVIEW_MAX_WORDS, "overview")
    specs = {col.name: col for col in brief.columns}
    names = [c["name"] for c in row["columns"]]
    if sorted(names) != sorted(specs):
        errors.append("Columns must match locked names exactly once")
    for col in row["columns"]:
        name, value, url = col["name"], col["value"], col["source_url"]
        spec = specs.get(name)
        if (
            spec
            and spec.require_in_section
            and brief.universality == "universal"
            and value == "not_in_section"
        ):
            errors.append(f"{name}: required core rule missing from captured section")
        if spec and value not in spec.buckets:
            errors.append(f"{name}: invalid value {value}")
        if not is_official_url(route.state, url) or url not in texts:
            errors.append(f"{name}: unsupported source URL")
        quote = normalize(col["verbatim_quote"])
        if value not in {"not_in_section", "not_addressed"} and not quote:
            errors.append(f"{name}: missing quote")
        if quote and quote.lower() not in texts.get(url, "").lower():
            errors.append(f"{name}: quote differs from source")
        prose(col["finding"], C.FINDING_MAX_WORDS, name)
    return errors


def compute_schema_drift_warnings(rows, brief):
    found = [r for r in rows if r["status"] == "found"]
    warnings = []
    for spec in brief.columns:
        count = sum(
            any(c["name"] == spec.name and c["value"] == "other" for c in r["columns"])
            for r in found
        )
        if found and count / len(found) > C.SCHEMA_DRIFT_THRESHOLD:
            warnings.append(f"{spec.name}: {count}/{len(found)} found rows use other")
    return warnings
