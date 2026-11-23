# M1–M7 prototype release check

Verified 15 November 2026, version 0.7.0.

The local simulated workflow covers registration and property review, first-condition selection, analytical screening, preparative transfer, collection/purity testing, bounded recovery optimization, load qualification, method locking, repeated production, manual pooling records and simulated delivery. The Help menu documents the full workflow and its validation gates.

## Final verification

- Backend: 232 tests passed; four existing dependency deprecation warnings.
- Frontend: 15 tests passed.
- Help: 13 sections; every internal navigation link resolves.
- Browser: no horizontal page overflow at 1280px and 390px.
- Running app: main-page Help link serves the complete guide at http://127.0.0.1:8765/.
- Whitespace validation: `git diff --check` passed.

## Run and resume

From the project directory, use `bash scripts/run.sh`, then open http://127.0.0.1:8765/. Reopen work through Saved samples. Do not start a second server on the same port if the app is already running. Saved sample and run evidence remain in the local data directory.

## Scope boundary

This completes the local simulated prototype, not a production laboratory release. Real instrument adapters, raw chromatography data and customer charts, validated recovery/scientific rules, authenticated users/roles, electronic signatures and deployment hardening remain future work. They require laboratory interfaces, validation evidence and deployment requirements. No real hardware or customer delivery was exercised during this verification.

See [M6/M7 workflow and boundaries](M6-M7-evaluation-production.md) and the in-app Help for operator guidance.
