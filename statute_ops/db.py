import hashlib
import json
import sqlite3
import threading
from pathlib import Path

from .constants import MAX_OPERATIVE_SNAPSHOTS_PER_STATE, STATUS_ENUM
from .snapshot import content_hash
from .sources import is_official_url


def read_result(data):
    # Older checkpoints contain annotations outside the statutory survey.
    result = json.loads(data)
    result.pop("settled_status", None)
    result.pop("open_question_flags", None)
    return result


def valid_capture(record, state, digest):
    if not isinstance(record, dict) or record.get("sha256") != digest:
        return False
    payload = record.copy()
    del payload["sha256"]
    return (
        payload.get("state") == state
        and payload.get("usability_ok")
        and all(
            is_official_url(state, payload.get(k, ""))
            for k in ("requested_url", "final_url")
        )
        and hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        == digest
    )


def verified_bundle(conn, state, run, result):
    # Reused bundles may span runs. Old results implicitly reference their run.
    ids = result.get("snapshot_ids", [])
    if len(ids) > MAX_OPERATIVE_SNAPSHOTS_PER_STATE:
        return []
    condition = "sha256 IN (" + ",".join("?" for _ in ids) + ")" if ids else "run=?"
    bundle = []
    for digest, path in conn.execute(
        "SELECT sha256,path FROM snapshots WHERE state=? AND "
        + condition
        + " AND json_extract(capture,'$.usability_ok')=1 ORDER BY rowid",
        (state, *(ids or [run])),
    ):
        try:
            disk = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return []
        if not valid_capture(disk, state, digest):
            return []
        bundle.append(
            dict(disk, sha256=digest, content_sha256=content_hash(disk["cleaned_text"]))
        )
    if len(bundle) > MAX_OPERATIVE_SNAPSHOTS_PER_STATE or (
        ids and len(bundle) != len(ids)
    ):
        return []
    urls = {s[k] for s in bundle for k in ("requested_url", "final_url")}
    needed = set(result.get("operative_section_urls", []))
    if "start_of_act_url" in result:
        needed.add(result["start_of_act_url"])
        needed.update(c["source_url"] for c in result["columns"])
    return bundle if needed <= urls else []


def snapshots_intact(conn, state, run, result):
    return bool(verified_bundle(conn, state, run, result))


class SurveyDB:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, brief TEXT NOT NULL, states TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS state_results (
                brief TEXT NOT NULL, state TEXT NOT NULL, run INTEGER REFERENCES runs,
                status TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(brief,state));
            CREATE TABLE IF NOT EXISTS snapshots (
                sha256 TEXT PRIMARY KEY, run INTEGER REFERENCES runs, state TEXT,
                path TEXT NOT NULL, capture TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY, run INTEGER REFERENCES runs, state TEXT, stage TEXT, detail TEXT);
        """)

        with self.conn:
            for table, column, kind in (
                ("runs", "wall_elapsed_s", "REAL"),
                ("runs", "sum_state_elapsed_s", "REAL"),
                ("snapshots", "content_sha256", "TEXT"),
            ):
                if column not in {
                    r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")
                }:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

    def record_times(self, wall, total):
        with self.conn:
            self.conn.execute(
                "UPDATE runs SET wall_elapsed_s=?, sum_state_elapsed_s=? WHERE id=?",
                (wall, total, self.run),
            )

    def start(self, brief, states):
        self.verified = {}
        self.previous = {}
        self.finished_states = set()
        self.brief = brief
        with self.lock, self.conn:
            self.run = self.conn.execute(
                "INSERT INTO runs(brief,states) VALUES (?,?)",
                (brief, json.dumps(states)),
            ).lastrowid

    def verify_found_states(self):
        rows = self.conn.execute(
            "SELECT state,run,status,result FROM state_results WHERE brief=?",
            (self.brief,),
        ).fetchall()
        for state, run, status, data in rows:
            result = read_result(data)
            if status == "found":
                bundle = verified_bundle(self.conn, state, run, result)
                if not bundle:
                    with self.conn:
                        self.conn.execute(
                            "DELETE FROM state_results WHERE brief=? AND state=?",
                            (self.brief, state),
                        )
                    continue
                self.verified[state] = bundle
                self.previous[state] = result
            self.finished_states.add(state)

    def finished(self, state):
        return state in self.finished_states

    def track1_key(self, state, legacy_key):
        # Match only the input scope and column schema for evidence reuse.
        # Approved answers still require the exact current brief.
        with self.lock:
            for (key,) in self.conn.execute(
                "SELECT brief FROM state_results WHERE state=? ORDER BY run DESC",
                (state,),
            ):
                saved = json.loads(key)
                if any(
                    "boundary_examples" in col or "require_in_section" in col
                    for col in saved["columns"]
                ):
                    continue
                for col in saved["columns"]:
                    col.pop("core", None)
                    col.pop("baseline_rule", None)
                if saved == json.loads(legacy_key):
                    return key

    def prior_bundle(self, state, legacy_key):
        if state in self.verified:
            return self.verified[state]
        with self.lock:
            row = self.conn.execute(
                "SELECT run,result FROM state_results WHERE state=? AND brief IN (?,?) ORDER BY brief=? DESC LIMIT 1",
                (state, self.brief, legacy_key, self.brief),
            ).fetchone()
            if row:
                bundle = verified_bundle(self.conn, state, row[0], json.loads(row[1]))
                if bundle:
                    return bundle
            latest = self.conn.execute(
                "SELECT max(s.run) FROM snapshots s JOIN runs r ON r.id=s.run "
                "WHERE s.state=? AND r.brief IN (?,?) AND json_extract(s.capture,'$.usability_ok')=1",
                (state, self.brief, legacy_key),
            ).fetchone()[0]
            return verified_bundle(self.conn, state, latest, {}) if latest else []

    def discovery_urls(self, state, legacy_key):
        with self.lock:
            last = self.conn.execute(
                "SELECT max(run) FROM attempts JOIN runs ON runs.id=attempts.run "
                "WHERE state=? AND brief IN (?,?) AND stage='discovery_result'",
                (state, self.brief, legacy_key),
            ).fetchone()[0]
            return [
                url
                for (detail,) in self.conn.execute(
                    "SELECT detail FROM attempts WHERE state=? AND run=? AND stage='discovery_result'",
                    (state, last),
                )
                for url in json.loads(detail).get("official_urls", [])
            ]

    def hints(self, state, legacy_key):
        with self.lock:
            hints = []
            for (detail,) in self.conn.execute(
                "SELECT detail FROM attempts JOIN runs ON runs.id=attempts.run "
                "WHERE state=? AND brief IN (?,?) AND stage IN ('discovery_result','completeness_result') ORDER BY attempts.id DESC",
                (state, self.brief, legacy_key),
            ):
                tokens = json.loads(detail).get("expected_cite_tokens")
                if tokens:
                    hints.extend(tokens)
        return list(dict.fromkeys(hints))

    def capture(self, snapshot, path):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO snapshots(sha256,run,state,path,capture,content_sha256) VALUES (?,?,?,?,?,?)",
                (
                    snapshot["sha256"],
                    self.run,
                    snapshot["state"],
                    str(path.resolve()),
                    json.dumps(snapshot),
                    content_hash(snapshot["cleaned_text"]),
                ),
            )

    def capture_barriers(self, state):
        return {
            barrier
            for (barrier,) in self.conn.execute(
                "SELECT DISTINCT json_extract(capture, '$.fetch_barrier') "
                "FROM snapshots WHERE run=? AND state=?",
                (self.run, state),
            )
        }

    def attempt(self, state, stage, detail=None):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO attempts(run,state,stage,detail) VALUES (?,?,?,?)",
                (self.run, state, stage, json.dumps(detail)),
            )

    def finish(self, state, status, data):
        if status not in STATUS_ENUM:
            raise ValueError(status)
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO state_results VALUES (?,?,?,?,?)",
                (self.brief, state, self.run, status, json.dumps(data)),
            )
