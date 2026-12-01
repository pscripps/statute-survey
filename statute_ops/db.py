import hashlib
import json
import sqlite3
import threading
from pathlib import Path

from .constants import STATUS_ENUM


def snapshots_intact(conn, state, run, result):
    needed = {result["start_of_act_url"], *result["operative_section_urls"]}
    for digest, path, capture in conn.execute(
        "SELECT sha256,path,capture FROM snapshots WHERE run=? AND state=?",
        (run, state),
    ):
        saved = json.loads(capture)
        if not saved["usability_ok"]:
            continue
        try:
            disk = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return False
        if not isinstance(disk, dict) or disk.pop("sha256", None) != digest:
            return False
        if (
            hashlib.sha256(json.dumps(disk, sort_keys=True).encode()).hexdigest()
            != digest
        ):
            return False
        needed.difference_update((disk["requested_url"], disk["final_url"]))
    return not needed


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

    def start(self, brief, states):
        self.brief = brief
        with self.lock, self.conn:
            self.run = self.conn.execute(
                "INSERT INTO runs(brief,states) VALUES (?,?)",
                (brief, json.dumps(states)),
            ).lastrowid

    def verify_found_states(self):
        states = self.conn.execute(
            "SELECT state FROM state_results WHERE brief=? AND status='found'",
            (self.brief,),
        ).fetchall()
        for (state,) in states:
            self.finished(state)

    def finished(self, state):
        row = self.conn.execute(
            "SELECT run,status,result FROM state_results WHERE brief=? AND state=?",
            (self.brief, state),
        ).fetchone()
        if row is None or row[1] != "found":
            return row is not None
        if snapshots_intact(self.conn, state, row[0], json.loads(row[2])):
            return True
        # The runner also exports on interruption. Retire the invalid checkpoint
        # before fetching its replacement, while preserving its audit trail.
        with self.lock, self.conn:
            self.conn.execute(
                "DELETE FROM state_results WHERE brief=? AND state=?",
                (self.brief, state),
            )
        return False

    def capture(self, snapshot, path):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO snapshots VALUES (?,?,?,?,?)",
                (
                    snapshot["sha256"],
                    self.run,
                    snapshot["state"],
                    str(path.resolve()),
                    json.dumps(snapshot),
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
