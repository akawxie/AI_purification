# Shared trial-history UI pattern

Applies to M3 now and every future module that tests alternative conditions (including focused verification, preparative trials and optimization). Later modules must include this panel at the bottom of their condition-testing page; they must not replace earlier results with the latest recommendation.

`frontend/trial-history.js` provides `renderTrialHistory(rows, title)`. Module-specific adapters supply chronological rows with:

- `session_label`, `run_id` (absent before submission).
- `method`: column ID/name/dimensions, mobile-phase ID, flow, temperature and gradient; `phase_name`, `phase_a`, `phase_b`.
- `run_kind`, `injection_uL`, optional mock `scenario`.
- `result_summary`, `outcome`, `reason`, generated from that run's recorded evidence.

The renderer only displays escaped content and expandable method details. It does not infer chemistry, poll instruments, change workflow state or enable navigation. Each future adapter must retain its own instrument result identity and decision provenance. Additional method fields should be added explicitly when preparative/optimization modules are implemented.

M3's `m3TrialRows(record, session, dictionary)` projects existing session run IDs and stored audit snapshots. Recommendations remain linked to the persisted submission, even if a mismatched response is returned. Archived sessions are visibly separate. The active recommendation appears without measurements until submitted; it becomes a run row, rather than creating a duplicate. Never use a previous successful row to satisfy the current module's readiness gate. Unexecuted M4 handoff predictions are not M3 instrument trials.

Required verification for every adopting module: multiple conditions with distinct results, same-column/different-gradient trials, pending and failed/cancelled runs, unrun recommendation, restart/resume preservation, mismatched response, and unchanged readiness after viewing history.

Evaluation records now include `output.submitted_run_id`, and their input run reference points to the submitted trial. The response retains its original returned ID in `output.run`. The adapter supports older records by correlating with the preceding submission; it never replaces the submitted identity with a rejected response ID. Rejected response payloads are not parsed into peak summaries. Failed and cancelled runs have explicit result labels.

Run regression checks with `node --test frontend/tests/*.test.cjs`; these also verify that projecting history leaves saved inputs unchanged.
