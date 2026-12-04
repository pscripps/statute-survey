import re

from . import constants as C
from .sources import is_official_url

QUOTE_TRANSLATION = str.maketrans("‘’“”\u00a0‐‑‒–", "''\"\" ----", "\u200b")


def normalize(text):
    return " ".join(text.translate(QUOTE_TRANSLATION).split())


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
    combined = " ".join(texts[url] for url in urls if url in texts)
    raw_citation = re.sub(r"[–—]", " ", row["exact_citation"])
    citation = re.sub(r"\(\s*\d{4}\s*\)", "", normalize(raw_citation))
    # A section marker or code name can follow a standalone title number.
    citation = re.split(
        r"§+|\bsections?\b|\bsecs?\.", citation, maxsplit=1, flags=re.IGNORECASE
    )[-1]
    citation = re.sub(r"^\s*\d+[A-Za-z]*\s+(?=[A-Z])", "", citation)
    tokens = re.findall(r"\d+[A-Za-z]*(?:[.:/\-][\dA-Za-z]+)*", citation)
    if not any(
        re.search(
            r"(?<![\w.\-])" + re.escape(section) + r"(?!\w|[.\-]\d)",
            combined,
            re.IGNORECASE,
        )
        for token in tokens
        for section in {token, re.split(r"[:/]", token)[-1]}
    ):
        errors.append("Citation section missing from saved text")

    def prose(text, cap, label):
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
            and value not in spec.allowed_values
            and not (spec.allow_other and value in {"other", "not_in_section"})
        ):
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
