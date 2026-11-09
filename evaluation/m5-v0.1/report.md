# M5 verification — 2026-11-08

- Full Python suite: **179 passed**, four existing dependency warnings (42 new M5 cases).
- Frontend Node suite: **7 passed**, including three new M5 history/polling tests.
- JavaScript syntax: app, M4 and M5 passed.
- `git diff --check`: passed.
- Browser: isolated temporary database, saved M4 plan → low-load B preparation → three collected tubes → C low-signal batch → confirmed double-injection retest → three passing tubes → EVALUATING. Reload restored completed session and both attempts.
- Visual inspection: saved `completed-retest.png`; tube identifiers, verdicts, attempts and history are visible.

Backend tests include mixed/partial results, saturation and persistent signal failures, selective retesting, reviewed collection retry with changed settings, E10, cross-session crude reservation, duplicate/unknown/missing tube IDs, altered method/source/run identity, B/C failures, interrupted dispatch recovery, reports, restart persistence and export.

Browser verification did not validate real instruments, chromatography performance, customer chromatograms, or mobile layouts. All instrument data is synthetic. No user sample data was modified. The temporary test server was stopped after verification.
