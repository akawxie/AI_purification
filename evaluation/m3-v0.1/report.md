# M3 test report

2026-11-08 · app 0.3.0 · SOP §4 / system specification §7.3.

Evidence is synthetic. This report does not claim real Instrument A connectivity or experimental separation accuracy. Existing M1/M2 datasets and historical evaluation outputs are unchanged.

Automated suite: 102 passed, 4 upstream dependency warnings (pytest.txt). Tests cover F1–F6, boundaries, pure-function non-mutation, Rs fallback, focused-gradient math and halving, condition/reinjection/wash caps, compatible-condition filtering, instrument errors, task gates, request idempotency, restart persistence, duplicate polling, and interrupted-dispatch recovery. Executable tests: backend/tests/test_m3.py, alongside M1/M2 regressions.

15 synthetic gateway scenario fixtures and their decisions are recorded in fixtures.json / cases.csv. Regenerate using `PYTHONPATH=backend .venv/bin/python evaluation/m3-v0.1/evaluate.py`. Code hashes are in manifest.json. A fixed request_id is deliberately used in request-example.json to demonstrate duplicate-submit behavior; change it for a distinct run.

Browser smoke test (isolated database on port 8768): loaded the prepared M2 test sample, entered M3, initialized timing, confirmed preparation/loading, submitted pass, polled to PREP_PLANNED. Verified C01/M01, one condition, elution estimate 41.9%B and 5.6-min focused gradient. Screenshot: ui-pass.png. No real user sample was used. Further independent human testing remains pending; see docs/expert-testing-m3.md.

Material limitations: no measured pressure or hardware interlocks; no real peak picking, raw-file importer or callback sender; no automatic degradation-product inference; M3 rules are frozen per-session SOP defaults, not published via the M2 editor; saturation cap and no-candidate/data-review codes are proposed extensions. No M4 execution or preparative injection. See docs/M3-instrument-A.md for details.
