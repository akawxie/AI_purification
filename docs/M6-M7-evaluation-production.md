# M6 evaluation and M7 production (simulation)

M6 and M7 extend the saved M5 workflow through measured recovery review, bounded optimization, load qualification, method locking, repeated B/C cycles, manual pooling and simulated delivery. Existing M5 session evidence and reports remain intact. No hardware, real chromatograms, drying equipment or customer delivery is operated.

## Operator workflow

1. Complete M5, including signal retests. Open **Optimization** or **Continue to M6 evaluation**.
2. Enter recovered target mass for every passing tube, a reviewed diagnosis and the measurement source. These are operator observations: UV area percentage and tube volume are not converted into measured mass. Expected recovery uses the saved M4 content proxy × actual injected load × recovery fraction, with that limitation shown explicitly.
3. Save evaluation. The app can qualify the full nominal load after a passing 1% first injection, halve the current load for reviewed overload, return to A with half the gradient slope for coelution, or select the next untried compatible candidate after repeated coelution. A return to A requires another confirmed instrument run and a new M4 plan. Screening attempts are retained.
4. Review collection delay, m/z window, threshold and solubility when recovery is low. The editable collection settings are saved in the next session. Target-ion identity changes require manual review outside this workflow.
5. Optimization retries consume the sample's saved `opt_rounds` budget (default two). Further requests stop at E08. Degradation stops at E11; indeterminate or unsupported diagnoses require manual review. These decisions do not silently certify material.
6. In **Production & delivery**, qualify 100% nominal load. If any tube fails at full load, qualify 50% nominal load. The reduced load must pass before it can be locked. Locking captures column, phase, gradient/hold, flow, temperature, load, collection settings, target ions and purity method.
7. Prepare the next cycle, then open M5 to confirm B loading and C aliquot positions. Every injection gets its own M5 session. Actual submissions reserve crude across all sessions; an unavailable next load stops at E09. Every completed injection requires another M6 review. Locked production parameters are checked before B dispatch; retries cannot change them.
8. Stop at the measured qualified delivery target. RT drift or two consecutive production injections without passing tubes stops at E12. Only passing tubes with accepted mass observations appear in the qualified ledger; failed and indeterminate tubes stay separate.
9. Select qualified tubes and confirm transfer to a named receiving vessel. Selected mass must meet the target. Then record drying and dry mass. Heat-stable registration selects rotary evaporation; sensitive or unknown selects freeze drying (conservative simulation policy). Confirm salt conversion when an acidic TFA-line method must deliver another registered form. Dry mass must meet the target and cannot exceed pooled measured mass.
10. Save the simulated delivery record and print the production report. It links the source M5 reports containing all recorded purity attempts. The JSON sample export includes the production ledger and its immutable decision history.

## API

All writes require the current sample revision. Retries of a recorded review or completed transition cannot duplicate mass, sessions or delivery. Mutations and decision records share a SQLite transaction.

- `GET /api/samples/{sid}/m6`: sample, current M5 session, workflow ledger and remaining crude.
- `POST .../m6/review`: current session ID, one recovered mass per passing tube, diagnosis, evidence note and measurement confirmation.
- `POST .../m6/advance`: confirm next cycle; collection-review routes optionally accept delay, window and threshold.
- `POST .../m7/lock`: lock the qualified current method.
- `POST .../m7/pool`: unique qualified tube IDs, receiving vessel and transfer confirmation.
- `POST .../m7/deliver`: dry mass, drying method, registered salt form, conversion confirmation when needed, evidence note and weighing confirmation.
- `GET .../m7/report`: escaped printable HTML, `Cache-Control: no-store`.

## Boundaries and remaining production work

This is a local simulated prototype, not a validated laboratory deployment. Mass observations and diagnoses are operator-entered and are not authenticated instrument records. There is no automatic overload, degradation or RT-drift diagnosis, validated recovery assay, raw chromatography-file parser, real instrument gateway, customer chromatogram generation, electronic signature, user/role access control or deployment hardening. Secondary-fraction repurification and recovery after a short dry weight need manual handling; the app does not claim a successful delivery in those cases. Pooling is recorded rather than physically performed. TFA conversion is a recorded confirmation, not an implemented chemistry procedure. Provisional scientific rules still require lab calibration.

## Verification

Backend tests cover initial/full/half qualification, repeated production to target, pooling exclusions, dry delivery, stale and duplicate reviews, malformed/nonfinite/missing/excess masses, persistence and exports, optimization limits, analytical requalification/new M4 creation, selectivity routing, crude depletion, degradation/drift, and locked-method dispatch protection. Frontend tests check escaped ledger content and late-response sample isolation. Browser verification uses an isolated database, not existing samples.

Verification on 2026-11-12: **232 backend tests and 15 frontend tests passed** (four existing dependency deprecation warnings). The isolated browser exercised M6 review → full-load scheduling → M5 handoff and M7 navigation without JavaScript errors. Desktop 1280px and mobile 390px layouts had no horizontal page overflow after the responsive fix.
