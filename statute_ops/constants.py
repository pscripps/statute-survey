import os

APPROVED_TOTAL_STATE_CAP = 50
MAX_CONCURRENT_STATES = 5
MAX_DISCOVERY_CALLS_PER_STATE = 2
MAX_CANDIDATE_URLS_PER_STATE = 6
MAX_OPERATIVE_SNAPSHOTS_PER_STATE = 5
MAX_RETRIES_PER_URL = 2
HTTP_TIMEOUT_SECONDS = 20
PLAYWRIGHT_TIMEOUT_MS = 25000
HOST_POLITENESS_SECONDS = 0.5
MIN_STATUTE_TEXT_CHARS = 120
MAX_SECTION_TEXT_CHARS = 150_000
OVERVIEW_MAX_WORDS = 90
FINDING_MAX_WORDS = 80
SCHEMA_DRIFT_THRESHOLD = 0.20
DEFAULT_DISCOVERY_MODEL = DEFAULT_DISTILL_MODEL = os.environ.get(
    "STATUTE_OPS_MODEL", "gpt-6-luna"
)
DEFAULT_DISCOVERY_EFFORT = DEFAULT_DISTILL_EFFORT = DEFAULT_JUDGE_EFFORT = "low"
STATUS_ENUM = frozenset(
    {
        "found",
        "confirmed_absence",
        "blocked_needs_browser",
        "unusable_source",
        "site_unreachable",
        "rejected_off_topic",
        "failed_validation",
        "failed_judge",
        "timeout",
        "error",
    }
)
FETCH_TIER_ENUM = frozenset({"direct_http", "official_pdf", "live_browser"})
FETCH_BARRIER_ENUM = frozenset(
    {"none", "js-required", "bot-block", "lexis-captcha", "unreachable"}
)

DEFAULT_JUDGE_MODEL = os.getenv("STATUTE_OPS_JUDGE_MODEL", "gpt-6-luna")
DEFAULT_FLAGGED_JUDGE_MODEL = os.getenv(
    "STATUTE_OPS_FLAGGED_JUDGE_MODEL", "gpt-6.3-astra"
)
DEFAULT_FLAGGED_JUDGE_EFFORT = "low"
SETTLED_STATUSES = (
    "settled",
    "conflicting_provisions",
    "case_law_gloss",
    "scope_gap",
    "no_state_statute",
    "unclear_from_text",
    "unchecked",
)
