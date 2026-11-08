# M3 evidence integrity — 2026-11-08

Continued the existing M3/trial-history work with these corrections:

- Completed responses missing an executed method or result escalate with `M3_METHOD_MISMATCH`; they cannot unlock M4.
- New decision records explicitly retain the submitted run ID separately from the returned response. Input references identify the submitted trial, while the original response remains intact in audit/export.
- History correlates legacy decisions with their preceding submission, preserving rejected trials after a mock restart even when the returned run ID differs.
- Rejected payloads are not parsed into accepted peak summaries. The result view shows the submitted method as execution unverified and both run IDs; original evidence remains available in exports.
- Failed and cancelled trials have explicit result summaries.

Verification performed in the project environment:

| Check | Result |
| --- | --- |
| `.venv/bin/python -m pytest -q` | 118 passed; four existing dependency deprecation warnings |
| `node --test frontend/tests/*.test.cjs` | 4 passed |
| Existing `evaluation/m3-v0.1/trial-history-update/check-ui.cjs` | Passed history and M2 navigation checks |
| JavaScript syntax checks for app and history scripts | Passed |
| `git diff --check` | Passed |

Regression coverage includes absent response evidence, response/request identity mismatches, unchanged raw export evidence, repeat polling, legacy and new audit correlation after restart, failed/cancelled outcomes, distinct focused gradients on the same column, dispatch recovery, escaping, and read-only history projection.

Frontend checks execute the rendering functions in Node with controlled fixtures; this run did not include a new browser visual inspection. These tests establish software behavior for the mock gateway, not instrument or chromatography validation. M4 remains a handoff view; preparative calculations and Instrument B are still unimplemented.
