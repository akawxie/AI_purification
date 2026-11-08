> Method display correction (2026-11-08): Show the tested method once with its result. Before any result exists, show the condition to run. After a verdict requests another run, show a separate next-run section; repeat full column/mobile-phase details only if those hardware/phase settings change. Reinjection and gradient-only changes show a compact difference. A passed terminal result has no duplicate current-method card. Manual regression: successful run → one card; changed column → labelled tested/next cards; reinjection → one card plus changed injection volume; pending next run → prior result remains explicitly labelled.

> Method dictionary and mock restart update (2026-11-08): M2/M3 method displays spell out column names; M3 shows column dimensions, particles, mobile-phase A/B composition, pH, flow and temperature from the sample's bound configuration. Method dictionary beside Rule configuration provides editable tables and publishes a new version for future samples only. Existing samples and mock restarts retain their original version. Changes do not install columns or validate solvent recipes.

> M3's Restart mock from saved M2 condition button is available only when no run is pending. It archives the previous session, preserves M1/M2 and timing, resets condition/retry counters, and removes M4 readiness. Select another mock scenario and submit normally. Previous runs remain in exports and audit decisions.

> Rs explanation: initial screening checks RT/tailing/height. After that passes, Rs governs whether focused-gradient verification is required; Rs below 1.5 does not permit immediate M4 handoff. Missing Rs uses the SOP nearby-UV-peak check for skipping verification. Verification itself requires reported Rs.

> Latest M3 UI update (2026-11-08): M3 is now a main-workflow page, not a modal. Back returns to M2; sidebar navigation remains available. A passed M3 enables Review M4 handoff, which displays the analytical method and explicitly states that M4 scaling is not implemented. This view does not submit Instrument B or alter workflow state. Reload/history reopen existing M3 work. The full scenario selector is restored for screening/reinjection, with relevant subsets for wash/focused verification. Peak tables and EIC remain visible for every returned result; errors/no-peak cases explicitly show absent data. Timing inputs are under Advanced · Instrument and column timing, with definitions and effects. Mock timing is not calibration.

> M3 result UI update (2026-11-08): The normal mock UI now offers two explicit choices—Passing result and Failing result—with no preselection. Screening failure uses RT=0.50 min; passing screening uses RT=1.20 min, USP tailing=1.10, height=800 mAU. After polling, UV254/UV220 peak tables, target identity, EIC and rule limits appear above the gradient. Failure blocks M4 and does not generate a focused gradient. For focused verification the failing fixture uses Rs=0.9; a failed wash has no target. Detailed diagnostic scenarios remain available through the mock API for the existing expert test cases.

# M3 screening and mock Instrument A

Implemented 2026-11-08, app v0.3.0. M3 applies SOP §4 to software-reported peaks, chooses subsequent conditions, calculates a focused gradient, verifies when needed, and stops at PREP_PLANNED for M4. All instrument data in this release is synthetic. No network/hardware gateway is enabled.

## Use in the application

Complete M1 approval and save an M2 condition. Choose **Continue to M3 · mock Instrument A** or **Analytical screening** in the sidebar. Initialize timing, confirm preparation and vial placement, select a synthetic scenario, submit, then click **Check instrument status & evaluate result**. Repeat only when M3 requests another run. Export includes the M3 session, rules/timing snapshot, instrument results, and append-only decisions.

Each session freezes SOP rule defaults (`m3-1.0`) separately from its original M1/M2 ConfigVersion, preserving existing samples. These M3 defaults are currently code-defined, not editable through the M2 configuration JSON editor. The snapshot and engine version are exported. M2 threshold publication/replay does not retrospectively change an M3 session.

States: SCREENING → FOCUSING if verification needed → PREP_PLANNED on pass; condition changes return to SCREENING; stop conditions lead to ESCALATED. When verification is skipped, the calculation and transition to PREP_PLANNED occur in one decision. M4 execution is not implemented.

## Mock gateway contract

Gateway base: `http://127.0.0.1:8765/mock/instrument-a`.

- `POST /api/v1/runs` returns HTTP 202 with run_id/status.
- `GET /api/v1/runs/{run_id}` returns queued → running → processing → completed, or failed/cancelled. Mock stages last approximately one second each; polling observes elapsed time, rather than advancing the run.
- Request fields: UUID request_id, sample_id, run_kind (screening/reinject/wash_diagnosis/focused_verify), attempt_no, vial, injection_uL, method, targets, and the mock-only scenario selector. See `evaluation/m3-v0.1/request-example.json` and `/docs` for schema.
- Same request_id and identical body return the original run, including after restart. Different body with the same key returns 409. Run IDs persist in SQLite.
- 50 mm analytical columns only; 0–100% B, increasing time points, 0–2 mL/min flow (positive), 15–60°C, positive injection up to 100 µL. Unknown columns or incompatible alkaline-column pairing produce I-002. Instrument failure is I-001, independent of workflow E codes.
- Results contain peak_tables, eic, target_peak, raw_files, software and synthetic=true. `mock://…` raw references are synthetic trace identifiers, not real instrument files.
- Callbacks are intentionally unsupported (only null accepted). Polling is the implemented contract. No caller-controlled outbound HTTP requests are made.

Example (run server first, from project directory):

```sh
curl -X POST http://127.0.0.1:8765/mock/instrument-a/api/v1/runs \
  -H 'Content-Type: application/json' \
  --data-binary @evaluation/m3-v0.1/request-example.json
# Substitute returned run_id:
curl http://127.0.0.1:8765/mock/instrument-a/api/v1/runs/A-MOCK-REPLACE
```

Direct gateway calls are for integration testing and do not mutate a sample workflow. To exercise workflow/task gates, use `/api/samples/{id}/m3/start`, `/submit`, `/poll`, and GET `/m3`. POST submit records preparation/load confirmations before dispatch. A persisted dispatching state can be recovered by poll, reusing the stable request key. Revision guards prevent duplicate result application. There is no automatic background polling; the UI has an explicit check button.

## Decisions and limits

SOP thresholds: RT 0.8–1.8 min inclusive, USP tailing 0.5–2 inclusive, height >500 and ≤2000 mAU. F5 precedes retention failures, then shape, then low height. Saturation is checked after retention/shape. Rs is not a screening pass criterion. EIC fallback pairs within 0.05 min after the supplied UV–MS delay; ambiguous assignment escalates. Asymmetry is not silently treated as USP tailing.

Three distinct column/line conditions maximum; injection adjustment and wash do not consume that budget. F1/F2 and F3 use SOP routing, stability exclusion, pH compatibility and tried-condition exclusion. Missing F3 candidates escalate with proposed `M3_NO_CANDIDATE` rather than inventing a column order. Fronting/weak UV permit one reinjection per condition. Low-height retry doubles volume, then checks already acquired UV220 data; persistent weakness is E04. One wash per condition; no target after wash is E07. Adducts and both polarities are included in requests. Degradation products cannot be identified from the synthetic summary; the E07 decision explicitly requests manual degradation/solubility review.

Saturation dilution is capped at one retry per condition (`M3_SATURATION`, proposed) to prevent an unbounded loop. Missing/ambiguous required data produces proposed `M3_DATA_REVIEW`. These are documented application extensions, not original E-code definitions.

Focused gradient uses corrected RT, ±10% B clipped to 5–95%, 1% B/dead-volume and a final 95% B wash of 3 dead volumes. A 0.1-min ramp to wash is an implementation default. Measured timing is required for real use; UI values 0.28 min / 0.15 mL / 0.02 min are illustrative mock values. Verify if Rs<1.5, or if Rs unavailable and another peak lies within ±0.2 min. Focused verification requires reported Rs, with one slope-halving retry before trying another compatible condition. Method re-equilibration and hardware-specific pressure/interlock mapping are not validated by this mock.

The optional legacy direct-3-min-gradient scale-up mode, raw-file manual adapter, automated degradation identification, real gateway connection and M4–M7 are not implemented. Public retention datasets do not provide this full UV/MS/peak-shape contract; synthetic tests verify software behavior, not scientific method performance.

## Timing ownership for real integration

Dead time depends on column mobile-phase volume and flow; dwell volume is the mixing-point-to-column-inlet volume (gradient delay = volume/flow); UV–MS delay aligns detector signals according to plumbing/flow. Maintain these in validated instrument/column profiles, normally by the lab administrator, rather than requiring routine users to retype them. A real gateway may supply them if its software exposes them; otherwise an administrator must calibrate and configure them. Real integration is not yet implemented. Values and provenance must remain available in exports.

Current effects: dead time and dwell volume change estimated elution %B and focused-gradient duration; dead time also affects the near-void EIC branch. UV–MS delay affects fallback target pairing when no software assignment exists. They do not change the configured screening RT, height or USP tailing limits. See [Waters dwell-volume definition](https://support.waters.com/KB_Chem/Other/WKB50711_What_is_system_dwell_volume) and [method-development guidance](https://www.waters.com/waters/en_US/Method-Development-Considerations/nav.htm?cid=134929200).
