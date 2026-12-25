import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class StateSourceRoute:
    state: str
    name: str
    official_domains: tuple[str, ...]
    entry_url: str
    url_pattern: str
    mode: str
    known_procedure_notes: str
    encoding: str | None
    instructions: str = ""
    procedure_id: str | None = None


@cache
def load_routes():
    data = json.loads(
        (Path(__file__).resolve().parents[1] / "sources.json").read_text()
    )
    routes = {}
    for item in data["jurisdictions"]:
        state = item["state"]["code"]
        routes[state] = StateSourceRoute(
            state,
            item["state"]["name"],
            tuple(item["official_domains"]),
            item["discovery"]["entry_url"],
            item["retrieval"].get("url_pattern"),
            item["retrieval"]["mode"],
            item["known_procedure_notes"],
            item["normalization"]["encoding"],
            item["discovery"].get("instructions") or "",
            item["retrieval"].get("procedure_id"),
        )
    return routes


def is_official_url(state, url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if (
            parts.scheme not in {"https", "http"}
            or parts.username is not None
            or parts.port not in {None, 80, 443}
            or "\\" in url
        ):
            return False
        return any(
            host == d or host.endswith("." + d)
            for d in load_routes()[state].official_domains
        )
    except (KeyError, ValueError, TypeError):
        return False


def is_lexis_gated(route, url):
    return (
        route.mode == "interactive_browser"
        or urlsplit(url).hostname == "advance.lexis.com"
    )


def is_gated_portal(route, url):
    return (
        is_lexis_gated(route, url)
        or route.procedure_id == "new_mexico_qweri"
        or urlsplit(url).hostname == "nmonesource.com"
    )
