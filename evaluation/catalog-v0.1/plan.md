# Frozen M1 evaluation plan

Created before evaluation. Scope: MC-01/02/03, KW-01, CHI-01, VL-01, SM-02, SMRT-01/03 from the supplied Test Data Catalog v0.1.

No tuning, no threshold changes, no invented scientific fields. Use the current configuration snapshot and record code/model hashes. The catalog's 95% MC identity target is reported as a provisional target, not an agreed acceptance gate. Automated identity agreement is distinct from human chemical confirmation; the evaluator never impersonates a chemist.

Download available source files, preserve their hashes and metadata. Report inaccessible datasets or missing fields as NOT EVALUATED, not pass. Exercise isolated test databases rather than the user's application records. Any registration quantities needed solely to call the API are labelled synthetic scaffolding, not measured data. Name-only datasets cannot establish correct identity without an independent reference; report resolution and manual-review gates separately.

Record per-record JSONL results and aggregate case coverage, failures and timing. SMRT full-scale and complete-property coverage must be distinguished; sampling cannot be reported as an 80,038-record full run. Retention measurements must not be used as aqueous pKa ground truth. No M2/M3 performance claims in this M1 evaluation.
