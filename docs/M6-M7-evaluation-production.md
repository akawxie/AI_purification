# M6 evaluation and M7 production simulation

M5–M7 now use one continuous qualification-production workflow. There is no separate non-delivery pre-run and no per-tube physical drying or recovered-mass entry. The first load is 1% of the preparative dictionary reference; every accepted passing fraction counts toward delivery. Fraction mass is a low-confidence planning estimate. The first physical mass record is the final pooled dry weight.

## Load and mass policy

Method dictionary holds preparative column dimensions, reference single-injection crude load in mg and maximum injection volume in µL. Users maintain these values without mandatory status labels. Seed profiles use 100 mg / 800 µL for 100 mm columns and 150 mg / 1200 µL for the 150 mm column; see [source basis](Prep-column-defaults.md). First load is 1% of the reference, limited by unreserved sample, maximum injection volume multiplied by concentration, and remaining target need. No assumed analytical-column capacity, risk score or minimum-load floor is used. The volume setting is configurable, not a universal instrument limit.

After a passing first run, enter `ready_for_production`. Plan the formal load as the minimum of remaining target / estimated yield, dictionary reference crude load, injection-volume limit × concentration and unreserved crude. The candidate carries `requires_qualification=true`: its own B/C result must pass M6 review before `ready_to_lock`. Lock the recipe and retain the actual qualification load as evidence. Each production injection is recalculated from dictionary limits and remaining need, independently of the preceding manual edit. An explicit reviewed overload ceiling remains binding. If the initial injection already meets the target, it can be locked directly for pooling.

In M5, an unsubmitted initial/production load may be replanned with a sample-specific maximum injection volume or by explicitly adopting the latest published dictionary load settings. A reason and confirmation are required. Old unsubmitted sessions are marked superseded; pending tasks receive cancellation records. Completed runs and original M4/config snapshots remain unchanged. An old lock based only on the initial 1% run is archived and replaced by a production candidate requiring its own qualification. Historical qualification loads remain evidence and do not become permanent production limits.

For each completed B/C cycle:

`injected total mass = registered total-material concentration × actual B injection volume`

`expected target mass = injected total mass × saved M4 UV target fraction × saved recovery fraction`

Passing fractions share this expected target mass using collected volume, final C peak height normalized by dilution and C injection volume, and minimum measured purity. This allocation is explicitly low confidence: it is not an assay, balance measurement or substitute for a calibrated concentration detector.

## Workflow

1. M5 starts a qualification-production run at the automatically selected load. Instrument B performs preparative LC-MS collection and C tests every collected fraction on the saved purity profile.
2. M6 displays the automatic estimate and source purity evidence. The operator reviews the diagnosis, but does not enter three recovered masses. Accepted `none` or `edge_impurities` passing fractions enter the delivery ledger immediately.
3. After the initial accepted run, choose **Plan formal production load**. In M5 review the candidate and configured volume limit, then complete B/C. After that candidate passes, continue to M7 and lock the recipe, retaining its actual qualification load as evidence.
4. Production repeats B/C as needed and routine results are reviewed in M7. Each next injection starts from dictionary reference and volume limits, then shrinks to remaining target/sample need. Method, collection and purity settings remain locked. An explicit reviewed overload ceiling remains binding.
5. Overload halves the current load. Coelution first halves the focused gradient and returns to A; repeated coelution requests another permitted selectivity. Low-recovery diagnosis reviews collection settings and does not add that run's estimate to qualified material. Optimization uses the saved round budget.
6. When the estimated qualified ledger reaches the registered target, select qualified tubes and confirm transfer to a receiving vessel. Failed and indeterminate material remains separate.
7. Dry the pooled material and enter one measured final dry mass. The dry mass must meet the delivery target, but it is not capped by the low-confidence estimate. The record stores variance from the pooled estimate. Salt-form and conversion gates remain unchanged.

## Stop and escalation rules

- E08: optimization-round limit or no unused compatible selectivity.
- E09: no positive or sufficient unreserved crude load.
- E10: persistent UV peak without MS-triggered collection.
- E11: reviewed degradation.
- E12: RT drift or two consecutive locked production runs without passing fractions.
- `M6_DATA_REVIEW`: indeterminate or unsupported evaluation evidence.
- `M7_METHOD_MISMATCH`: method/collection/purity settings changed or submitted load exceeds dictionary or reviewed overload limits.

## API

All writes require the current sample revision.

- `GET /api/samples/{sid}/m6`: current sample, M5 session, workflow ledger, automatic mass estimate, remaining crude and `mass_accounting`. Its rows show saved B request volumes and sum accepted ledger masses without capping to the goal.
- `POST .../m6/review`: current session ID, reviewed diagnosis, evidence note and `estimate_reviewed=true`. Manual fraction masses are rejected.
- `POST .../m6/advance`: confirm the calculated next qualification/production cycle; collection-review routes may update delay, window and threshold.
- `POST .../m6/replan-load`: only an unsubmitted initial/production session; `parameters_reviewed=true`, `change_reason`, optional positive `max_injection_uL` (≤1,000,000 software request limit) and/or `use_current_dictionary=true`. This replaces the unsubmitted plan without dispatching.
- `POST .../m7/review`: review production under a locked recipe; initial/formal qualification is rejected here. Normal production is audited in M7 and optimization returns to M6. The old `/m6/review` route remains compatible.
- `POST .../m7/lock`: lock method, collection and purity profile; retain the actual qualification load as evidence and any reviewed overload ceiling.
- `POST .../m7/pool`: unique qualified tube IDs, receiving vessel and transfer confirmation.
- `POST .../m7/deliver`: final dry mass, drying method, registered salt form, conversion confirmation when needed, evidence note and weighing confirmation.
- `GET .../m7/report.docx`: a read-only download of a genuine editable Word document generated from the same report content, with native headings/tables, linked contents, repeated table headers and page-number fields. No office installation is needed on the server. The completion page offers this as its primary report action.
- `GET .../m7/report`: a read-only A4 document with Download Word (.docx) and Print / Save PDF buttons, contents, page numbers, repeated table headers, and readable locked-method, pooling and delivery paragraphs. It includes saved A screening/verification methods, B preparations, C purity attempts/retests, archived and failed trials, exact method settings and gradients, acceptance criteria, mass accounting and evidence notes. Historical settings are read from their saved configurations; missing results are not invented.

## M6 to M7 handoff

Initial and formal qualification reviews belong to M6. A passing formal-load review offers **Continue to M7 · production & delivery**. After locking, routine production reviews, planning, pooling and delivery remain in M7. Optimization diagnoses return to M6. Opening saved samples selects the stage from their current workflow. Explicitly returning to M6 during production shows evaluation history and a handoff back to M7.

## Completed-sample navigation

The delivered page explicitly states that M1–M7 is complete and no further instrument cycle is required. It offers a primary Word-report download, an online final-report link, complete JSON evidence download, a new-sample button using the existing registration reset, and a saved-samples button using the existing history dialog. Starting a new sample does not delete the completed record.

## Boundaries

This remains a local simulated prototype. The UV content proxy, recovery assumption and response-weighted allocation are not scientifically validated. There is no calibrated detector response, raw-data parser, real instrument gateway, automated stability diagnosis, electronic signature, authenticated role control or customer certificate. Hardware deployment must validate minimum detectable load, injection-volume limits, column capacity, MS trigger behavior, response linearity and recovery against representative compounds.

## Verification

The backend suite covers dictionary load calculation, volume and material caps, formal-load qualification, explicit replan/legacy recovery, automatic mass allocation, optimization, locked lower-load production, crude depletion, pooling, final weighing and persistence. A dedicated isolated-database test runs the API from M1 registration through M7 delivery. Frontend tests cover escaped ledgers, saved criteria, history integrity and stale-response isolation.

Verification is recorded in the implementation test suite, including a complete registration-to-delivery journey.

The automatic recommendation is distinct from the allowed maximum. Remaining target need and estimated yield reduce the recommendation only. M4 planning, M5 editing/submission, M6 replanning and M7 review share one hard-limit policy: dictionary reference mass, configured injection volume, unreserved crude, available vial volume at submission, and explicit reviewed overload ceilings. A reasoned manual increase may exceed the recommendation within that maximum. All accepted estimated mass is counted; reaching or exceeding the goal stops further production planning. Explicit dictionary adoption/replanning cannot erase an overload ceiling.
