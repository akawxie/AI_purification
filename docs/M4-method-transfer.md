# M4 preparative method transfer

Implemented 2026-11-08 in v0.4.0 (M5 mock integration added in v0.5.0), following the supplied SOP §5, Appendix A and system specification M4 contract. This is simulation planning from mock M3 evidence. M4 itself calls no Instrument B gateway. Continue to [M5](M5-prep-purity.md) for the mock preparation and purity loop.

## Workflow

1. Complete M3, including focused verification if requested. Open **Method transfer** or **Calculate M4 method**.
2. Enter Instrument B dwell volume explicitly (0–100 mL accepted for simulation). Instrument A dwell comes from the saved M3 timing. Real deployment requires calibrated system profiles.
3. Review the assumed recovery (80% provisional default), then calculate. Preview does not write audit records or change state.
4. Review column, flow, gradient, load, material estimate and assumptions. Check the review box, then save the plan. E09 previews instead offer **Record E09 and request manual review**.
5. Export the sample to obtain `m4`, `m4_history`, the complete calculation trace and append-only M4 decisions. Reopening the sample restores the saved plan.

One M4 decision is saved per M3 mock session. Restarting M3 preserves earlier plans but makes them historical; another passing session is required for a new active plan. Historical plans are expandable below the current view. M4 plans are unexecuted calculations, so they are not presented as measured trials in the M3 trial-history panel.

## Calculations and evidence

- Flow = analytical flow × (prep ID / analytical ID)².
- Preparative reference load and maximum injection volume are read directly from the user-maintained preparative profile in Method dictionary. Flow and gradient timing still use geometric scaling; load does not depend on an assumed analytical-column capacity.
- All focused-gradient timestamps, including wash, scale by prep length / analytical length, assuming equal porosity and equal linear velocity. M4 uses the final M3 focused gradient even when verification was skipped; a halved gradient remains halved.
- Signed hold = (analytical dwell volume × bed-volume ratio − prep dwell volume) / prep flow. Positive values insert an initial isocratic hold; negative values add no hold and report the remaining delay.
- Required crude = requested delivery / (target UV area fraction × assumed recovery). Injection count includes a first injection at 1% of reference load, followed by production bounded by reference load and maximum volume × concentration. It assumes all runs pass and the planning yield holds; M6 replans from accepted material.
- E09 blocks a plan when required crude exceeds registered crude. Saving that verdict changes the sample to ESCALATED. Merely previewing it does not.

Target content uses the uniquely assigned target peak in the passing screening run for the final condition and current session. A later focused-verification area does not overwrite this input. Missing, zero or invalid area percentage requires review rather than assuming a value. UV area fraction is a provisional mass-content proxy, not an assay.

Seed column dimensions follow SOP Appendix A: C01 and C03–C06 use 21.2 × 100 mm, 5 µm; C02 uses 21.2 × 150 mm, 5 µm. The user-maintained preparative profile supplies the current dimensions, reference crude load and injection-volume limit. These values are resolved by column ID, so editing a display name does not invalidate the profile.

M4 defaults have a separate engine version (`m4-1.1`), matching M3's approach for existing sample compatibility. Each saved plan freezes its rules, dimensions, inputs, source IDs and computed results. These defaults are not editable through the M2 configuration publisher. Published M2 configurations and historical decisions are not rewritten.

## API and persistence

- `GET /api/samples/{id}/m4`: current plan, earlier plans, sample and recovery default.
- `POST .../m4/preview`: `expected_revision`, `prep_dwell_mL`, optional `recovery_fraction` (0–1, exclusive of zero).
- `POST .../m4/save`: same fields plus `accepted_assumptions: true`. Calculations are rebuilt server-side; clients cannot submit arbitrary results. Revision/state guards prevent stale or duplicate saves.

The method recipe and calculation trace are embedded in the append-only M4 Decision output. No separate mutable recipe table is needed at this stage. Operator identity comes from the existing local OS attribution, not a client name.

A ready save remains PREP_PLANNED, with next action PREPARE_B. The system specification's PREP_RUNNING transition is deferred until M5 actually accepts a run after preparation/loading. This is an explicit implementation boundary: saving a calculation does not imply execution. M5 now creates and confirms preparation/transfer tasks and performs mock dispatch; hardware execution remains unavailable. Pressure/volume limits, re-equilibration, actual capacity/recovery, collection and first-injection validation remain future work.

## Verification

- 19 M4 backend tests passed: both SOP worked examples, signed dwell compensation, monotonic gradient, E09 threshold, invalid area, current-session gates, final focused/halved gradient, source identity, preview immutability, save review requirement, stale revisions, duplicate prevention, persistence, export and restart invalidation.
- Full backend suite: 137 passed, four existing dependency warnings.
- Existing frontend Node regression suite: four passed; JavaScript syntax checks passed.
- Browser test used an isolated temporary database: opened a saved passing sample, entered B dwell 1 mL, calculated C01 at 31.86 mL/min and 21.24 mg, checked the review gate and saved successfully. No user sample data was modified.

Manual checks: repeat with C02 after an early-elution switch; use B dwell 20 mL for a negative-hold case; set recovery 0.1% to trigger E09; change an input after preview and confirm the prior preview/review control clears; reload a saved plan; restart M3 and confirm earlier plans are historical. All results are synthetic software checks, not scientific validation.
