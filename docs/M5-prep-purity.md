# M5 preparation, collection and fraction purity

Implemented 2026-11-08 in v0.5.0 from supplied SOP §6 and system specification §§7.4–7.5 and 8. M5 connects the saved M4 plan to persistent **mock** B/C gateways, manual task confirmations and per-tube verdicts. No real instrument is contacted. Reports contain synthetic structured evidence, not customer chromatograms.

## User workflow

1. Save a ready M4 plan, then choose **Continue to M5** or **Prep & purity**.
2. Initialize the session with mock collector delay. Low-load first injection is enabled by default: if registered crude ≥ 2 × nominal M4 load, inject 1%; otherwise use nominal load. This does not implement M7 load escalation.
3. Confirm solution preparation at the registered concentration/solvent, B vial and rack position, and sufficient available volume. “Sample solution available in vial (mL)” is the remaining prepared solution volume, not the requested injection volume; the form displays the registered concentration and required injection volume. No vial dead-volume allowance is included. Select a synthetic B scenario and submit. The UI polls automatically while M5 is visible.
4. B returns run-scoped tube IDs, rack positions, collection intervals, volumes and MS trigger evidence. Every collected tube requires a confirmed aliquot and a unique C position before submission.
5. C tests two illustrative selectivities and returns both UV220 and UV254 purity values, USP tailing and height. The review summary counts current passing, failed, indeterminate, retest and pending tubes. Displayed acceptance limits come from the saved session rules. Inspect each tube's verdict and expandable evidence. Download a synthetic report JSON per tube/attempt. **Open printable results report** shows the saved session, method, criteria, fraction verdicts and every purity attempt in a browser page; use browser Print to save a PDF. Reports are explicitly synthetic and do not certify yield or authorize pooling.
6. Confirm required signal retests. When every tube has a terminal verdict, the sample enters EVALUATING for M6. Passing tubes are listed, but no pooling, production or delivery occurs.

Reopening a saved sample resumes M5. Leaving the page stops browser polling; returning recovers pending dispatch/runs. It is not a background worker. Bottom-of-page trial history retains B/C submissions, outcomes, pending recommendations and earlier sessions using the shared renderer.

## Scientific rules and explicit policies

- Purity ≥ registered target in **both channels on both mock columns**. The specification leaves cross-column combination open; requiring all columns to pass is a conservative provisional implementation policy recorded in `m5-1.1`.
- USP tailing 0.8–1.8 inclusive; height >300 and ≤2000 mAU. Exactly 300 triggers retest to match the stated >300 acceptance criterion.
- Low signal: double injection once (5 → 10 µL). Saturation: twofold dilution once. Persistent out-of-range signal becomes indeterminate. A shared single-retest limit and dilution factor are explicit bounded policies; the SOP does not specify a dilution retry cap.
- Only affected tubes are retested. Passing/failed tubes keep their prior evidence. Conflicting low and saturated signals across columns require review rather than incompatible adjustments.
- Missing/invalid columns, channels or peak measurements make a tube indeterminate. A per-tube instrument failure does not fail other tubes. A whole instrument failure or source/method mismatch escalates the workflow.
- UV without MS collection permits one reviewed B retry. The retry form exposes collector delay, m/z window and intensity threshold; prior requests remain unchanged. Targets retain the M1 theoretical adduct list. Persistent no-collection yields E10. No UV and no collection uses provisional `M5_NO_TARGET`.
- Default 5 mL tubes, ±0.5 m/z matching and mock software intensity threshold. Collector delay shifts synthetic collection intervals and is checked against trigger evidence. PC1/PC2 are illustrative C18/phenyl profiles, not installed or validated columns.

The synthetic gateway scenarios verify software behavior, not recovery, actual separation, purity assay accuracy or MS trigger suitability. TFA suppression, calibrated delay/thresholds, pressure and injection limits, validated C methods, raw chromatograms and customer charts remain real-integration work.

## State, tasks and persistence

`PREP_PLANNED → PREP_RUNNING → PURITY_TESTING → EVALUATING`. Starting M5 creates a pending B task while leaving PREP_PLANNED unchanged. B dispatch follows confirmation. Collection creates a pending C aliquot/position task; C dispatch follows its confirmation. Retests create new tasks. Failures escalate; a first no-collection result returns to PREP_PLANNED for one reviewed retry.

Tasks are append-only: each confirmation has a new event ID referencing `confirms_task_id`. The current session carries the active task. Old tasks remain attributable to their original session after mock restart.

M5 sessions retain the M4 plan, `m5-1.1` rules, collection configuration, purity profile, requests, original responses, fractions and all attempts. Every transition also writes an immutable M5 Decision snapshot. A fraction's identity includes its B run ID; its purity request includes that same source run. No accepted measurements are inferred from a mismatched response.

Dispatch intent and task confirmation persist before gateway submission. Stable UUID request keys permit recovery after a process interruption; identical requests return the original run and changed bodies conflict. Optimistic sample revisions prevent duplicate result application. Failed/cancelled B submissions conservatively reserve their nominal crude load; the total is retained across restarted sessions and an over-budget submission is rejected with E09 in its error message. There is no automatic material refund or measured mass balance.

M3 mock restart remains unavailable while sample state is PREP_RUNNING or PURITY_TESTING. If restarted from an allowed idle/escalated state, earlier M5 sessions remain historical and cannot be used with a new M4 plan. EVALUATING opens M6 recovery review; see [M6/M7](M6-M7-evaluation-production.md).

## API

- `GET /api/samples/{id}/m5`: current session, earlier sessions, current M4 plan and sample-bound dictionary.
- `POST .../m5/start`: revision, low-load preference and collector delay; optional m/z window and intensity threshold.
- `POST .../m5/submit-b`: revision, preparation/loading confirmations, vial/rack, available volume and mock scenario. A no-collection retry also requires collection review; collection settings may be changed explicitly.
- `POST .../m5/submit-c`: revision, aliquot-transfer confirmation, exact tube-to-position mapping and mock scenario.
- `POST .../m5/poll`: recover dispatch or retrieve/apply results; terminal polling is idempotent.
- `GET .../m5/sessions/{session_id}/report`: read-only printable HTML report for a sample-owned current or historical session; no-store response.
- `GET .../m5/reports/{run_id}/{tube_id}`: recorded synthetic per-attempt report JSON.
- Sample export includes `m5` and `m5_history`, alongside M1–M4 evidence.
- `GET /mock/instrument-{b|c}/api/v1/runs/{run_id}`: inspect persistent mock run evidence. B/C submission is intentionally exposed only through M5's task gates; these are not complete hardware gateway implementations.

## Verification

Automated coverage includes low-load thresholds, purity/height/tailing boundaries, missing data, all-column/all-channel policy, transfer mapping, per-tube failure, one signal retest, selective retesting, reviewed collection retry and E10, changed retry settings, budget retention across failed sessions, durable dispatch recovery, method/source/run identity mismatches, duplicate/missing tubes, report export, persistence and current-plan gates.

Historical browser verification (before the 1% revision) used a temporary isolated database: loaded a saved M4 plan; initialized a 25% first injection; confirmed B preparation/loading; observed three collected tubes; confirmed C transfer with `low_signal`; observed a 5 → 10 µL retest request; confirmed the retest; verified three passing tubes and both attempts; reloaded and confirmed the EVALUATING handoff. User sample data was not modified.

Run checks from the project root:

```sh
.venv/bin/python -m pytest -q
node --test frontend/tests/*.test.cjs
node --check frontend/m5.js
```

Final counts and screenshot are in `evaluation/m5-v0.1/`. Four existing Python dependency warnings remain. M6 decisions and simulated production/pooling are now implemented; customer charts and real B/C integration remain unimplemented. See the M6/M7 documentation.
