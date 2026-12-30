# Statute Survey

Read `SPEC.md` and `FAILURES.md` before making changes.

- **Offline tests:** `python3 -m unittest discover -s tests`
- **Check command:** `./scripts/check.sh`
- **GitHub:** Public PR-gated repo; push code changes on a branch and run Codex review before merging to `main`.
- **Public repo hygiene:** Keep private run databases, local snapshots, and personal filesystem paths out of git.
- **Before finishing:** Record newly discovered failure modes in `FAILURES.md` and remove anything fixed in code or tests.
