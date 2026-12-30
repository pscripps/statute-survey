# Statute Survey

Read `SPEC.md` and `FAILURES.md` before making changes.

- **Check command:** `./scripts/check.sh`
- **GitHub:** Public PR-gated repo; push code changes on a branch and run Codex review before merging to `main`.
- **Public repo hygiene:** Keep private run databases, local snapshots, and personal filesystem paths out of git.
- **Before finishing:** Record newly discovered failure modes in `FAILURES.md` and remove anything fixed in code or tests.

## Code Review Rules

- Challenge hollow tests, missing real-input outcome proof, and narrow pinpoint patches that ignore pipeline, database, or downstream impact.
