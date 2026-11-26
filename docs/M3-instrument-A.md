# M3 screening and mock Instrument A

Implemented 2026-11-08, app v0.3.0. M3 applies SOP §4 to software-reported peaks, chooses subsequent conditions, calculates a focused gradient, verifies when needed, and stops at PREP_PLANNED for M4. All instrument data in this release is synthetic. No network/hardware gateway is enabled.

## Use in the application

Complete M1 approval and save an M2 condition. Choose **Continue to M3 · mock Instrument A** or **Analytical screening** in the sidebar. Initialize timing, confirm preparation and vial placement, review the recommended method, select a synthetic scenario, and click **Send recommended method & run simulation**. The page retrieves and evaluates results automatically. Repeat only when M3 requests another run. Export includes the M3 session, rules/timing snapshot, instrument results, and append-only decisions.

Each session freezes SOP rule defaults (`m3-1.1`) separately from its original M1/M2 ConfigVersion, preserving existing samples. These M3 defaults are currently code-defined, not editable through the M2 configuration JSON editor. The snapshot and engine version are exported. M2 threshold publication/replay does not retrospectively change an M3 session.

States: SCREENING → FOCUSING if verification needed → PREP_PLANNED on pass; condition changes return to SCREENING; stop conditions lead to ESCALATED. When verification is skipped, the calculation and transition to PREP_PLANNED occur in one decision. M4 execution is not implemented.

## Mock gateway contract

Gateway base: `http://127.0.0.1:8765/mock/instrument-a`.

- `POST /api/v1/runs` returns HTTP 202 with run_id/status.
- `GET /api/v1/runs/{run_id}` returns queued → running → processing → completed, or failed/cancelled. Mock stages last approximately one second each; polling observes elapsed time, rather than advancing the run.
- Request fields: UUID request_id, sample_id, run_kind (screening/reinject/wash_diagnosis/focused_verify), attempt_no, vial, injection_uL, method, targets, and the mock-only scenario selector. See `evaluation/m3-v0.1/request-example.json` and `/docs` for schema.
- Same request_id and identical body return the original run, including after restart. Different body with the same key returns 409. Run IDs persist in SQLite.
- 50 mm analytical columns only; 0–100% B, increasing time points, 0–2 mL/min flow (positive), 15–60°C, positive injection up to 100 µL. Unknown columns or incompatible alkaline-column pairing produce I-002. Instrument failure is I-001, independent of workflow E codes.
- Results contain executed_method (the exact simulated method), peak_tables, eic, target_peak, raw_files, software and synthetic=true. `mock://…` raw references are synthetic trace identifiers, not real instrument files.
- Callbacks are intentionally unsupported (only null accepted). Polling is the implemented contract. No caller-controlled outbound HTTP requests are made.

Example (run server first, from project directory):

```sh
curl -X POST http://127.0.0.1:8765/mock/instrument-a/api/v1/runs \
  -H 'Content-Type: application/json' \
  --data-binary @evaluation/m3-v0.1/request-example.json
# Substitute returned run_id:
curl http://127.0.0.1:8765/mock/instrument-a/api/v1/runs/A-MOCK-REPLACE
```

Direct gateway calls are for integration testing and do not mutate a sample workflow. To exercise workflow/task gates, use `/api/samples/{id}/m3/start`, `/submit`, `/poll`, and GET `/m3`. POST submit records preparation/load confirmations before dispatch. A persisted dispatching state can be recovered by poll, reusing the stable request key. Revision guards prevent duplicate result application. The M3 page polls automatically while visible, using a single timer. It retries transient status errors with a bounded backoff (up to 10 seconds), never resubmitting a run. Leaving M3 stops page polling; reopening it resumes the saved run. This is browser polling, not a server background worker. Revision guards and stable request IDs retain the existing duplicate-run protection.

## User workflow and method ownership

1. **Review and prepare:** one Recommended method card shows the sample-bound column and mobile phase. Confirm vial preparation/loading and choose the mock-only response scenario. Scenario selection controls synthetic detector data; it never overrides the method or rule verdict.
2. **Submit and wait:** the operator can edit the Instrument A injection volume before each submission. It starts at 5 µL; later recommendations reflect the previous result. The backend checks the positive volume against the mock gateway's 100 µL limit and available vial volume, saves it in the preparation confirmations and run request, and uses it for subsequent automatic injection adjustments. Omitting the optional `injection_uL` submission field retains the saved recommendation for older clients. Completed requests and results retain their submitted values. The page shows Method sent to Instrument A and waits automatically.
3. **Review the completed run:** one Method used for this result card accompanies that run ID's UV254/UV220 tables, EIC and decision. Its technical payload is also that completed method, not the next recommendation.
4. **If another run is required:** a compact Next action names the recommendation and explicitly says it has not run. **Review & run this recommendation →** opens a separate preparation view. **Review previous result and decision** returns to the evidence. Sending this new method produces a new run ID and new results. Results from C01 must never be relabelled C02.
5. **On qualified success:** show the focused-gradient prediction and enable Review M4 handoff. M4 now calculates and saves the preparative plan; see [M4 method transfer](M4-method-transfer.md). Instrument B execution remains unimplemented.

Restart mock from saved M2 condition is available only when idle. It preserves M1/M2 and the original configuration/timing, archives the old session, resets counters and M4 readiness, and permits another scenario without a new sample. Earlier measurements remain in the audit/export.

Before chemistry evaluation, orchestration compares returned run ID, full request and reported executed method with the persisted submission. A completed response must include explicit `result.executed_method`; missing evidence is rejected rather than inferred from the request. A discrepancy escalates as `M3_METHOD_MISMATCH` and blocks M4. The result view labels rejected responses as execution unverified and withholds their peak table. Exports preserve the original response alongside the submitted run ID. This verifies the mock contract; a future real adapter must return actual executed-method evidence and implement instrument-side acknowledgement/interlocks. A requested method is not proof that real hardware executed it.

UI assets are versioned and served with Cache-Control: no-store so older HTML/JavaScript do not conceal the updated workflow after reload.

## Trial history

A compact panel at the bottom of M3 lists every submitted trial and the current unrun recommendation, oldest first. It preserves archived mock sessions and unrun recommendations abandoned by restart. Each row shows the column/phase, run type, injection, instrument run ID, target RT/height/USP tailing/Rs and rule outcome. Method details expand to show column dimensions, solvent A/B, flow, temperature and the gradient. Pending and unrun rows never show invented measurements. A focused prediction for M4 that is not scheduled for verification remains in the handoff section; it is not an instrument trial.

History is reconstructed from persisted M3 sessions and audit snapshots, so existing samples work without migration and reading history never polls or resubmits the instrument. It does not affect readiness. The underlying evidence remains in JSON exports. This is a user-facing trial summary, not the previously removed raw decision log.

All future modules that try alternative conditions must use the [shared trial-history pattern](trial-history.md).

M2's lower-right button changes from Save first-condition decision to Continue to M3 once a condition is saved. If M2 escalates without an eligible condition, it remains blocked with Manual review required; the separate export button remains available.

## Decisions and limits

SOP thresholds: RT 0.8–1.8 min inclusive, USP tailing 0.5–2 inclusive, height >500 and ≤2000 mAU. F5 precedes retention failures, then shape, then low height. Saturation is checked after retention/shape. Rs is not a screening pass criterion. EIC fallback pairs within 0.05 min after the supplied UV–MS delay; ambiguous assignment escalates. Asymmetry is not silently treated as USP tailing.

Three distinct column/line conditions maximum; injection adjustment and wash do not consume that budget. F1/F2 and F3 use SOP routing, stability exclusion, pH compatibility and tried-condition exclusion. Missing F3 candidates escalate with proposed `M3_NO_CANDIDATE` rather than inventing a column order. Fronting/weak UV permit one reinjection per condition. Low-height retry doubles volume, then checks already acquired UV220 data; persistent weakness is E04. One wash per condition; no target after wash is E07. Adducts and both polarities are included in requests. Degradation products cannot be identified from the synthetic summary; the E07 decision explicitly requests manual degradation/solubility review.

Saturation dilution is capped at one retry per condition (`M3_SATURATION`, proposed) to prevent an unbounded loop. Missing/ambiguous required data produces proposed `M3_DATA_REVIEW`. These are documented application extensions, not original E-code definitions.

Focused gradient uses corrected RT, −20/+10% B clipped to 5–95%, 1% B/dead-volume and a final 95% B wash of 3 dead volumes. A 0.1-min ramp to wash is an implementation default. Measured timing is required for real use; UI values 0.28 min / 0.15 mL / 0.02 min are illustrative mock values. Verify if Rs<1.5, or if Rs unavailable and another peak lies within ±0.2 min. Focused verification requires reported Rs, with one slope-halving retry before trying another compatible condition. Method re-equilibration and hardware-specific pressure/interlock mapping are not validated by this mock.

The optional legacy direct-3-min-gradient scale-up mode, raw-file manual adapter, automated degradation identification, real gateway connection and M5–M7 are not implemented. Public retention datasets do not provide this full UV/MS/peak-shape contract; synthetic tests verify software behavior, not scientific method performance.

## Timing ownership for real integration

Dead time depends on column mobile-phase volume and flow; dwell volume is the mixing-point-to-column-inlet volume (gradient delay = volume/flow); UV–MS delay aligns detector signals according to plumbing/flow. Maintain these in validated instrument/column profiles, normally by the lab administrator, rather than requiring routine users to retype them. A real gateway may supply them if its software exposes them; otherwise an administrator must calibrate and configure them. Real integration is not yet implemented. Values and provenance must remain available in exports.

Current effects: dead time and dwell volume change estimated elution %B and focused-gradient duration; dead time also affects the near-void EIC branch. UV–MS delay affects fallback target pairing when no software assignment exists. They do not change the configured screening RT, height or USP tailing limits. See [Waters dwell-volume definition](https://support.waters.com/KB_Chem/Other/WKB50711_What_is_system_dwell_volume) and [method-development guidance](https://www.waters.com/waters/en_US/Method-Development-Considerations/nav.htm?cid=134929200).
