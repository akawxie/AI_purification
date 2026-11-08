# M3 workflow rebuild — test report

Date: 2026-11-08. Scope: the local prototype's M3 orchestration and UI; synthetic Instrument A only. No real HPLC data or hardware were used. Tests were run against an isolated SQLite fixture, leaving user samples unchanged.

## What changed

The screen previously combined the completed run's method/results with the next recommendation, and required a separate manual poll. M3 now has three views: prepare the recommended method, wait automatically for the submitted run, and review that completed run plus its decision. Each view contains exactly one full method card. On failure, a compact next-action summary opens a separate preparation view; old measurements keep their original method and run ID. On success, M4 handoff becomes available.

The mock result now reports `executed_method`. Orchestration checks the returned run ID, full request and reported method against the persisted submission before applying chemistry rules. A mismatch escalates and blocks M4. No real adapter is implemented; matching mock data does not establish hardware method compliance.

HTML/JS/CSS use no-store caching and a new asset version. Reload the existing local app once to obtain the rebuilt interface.

## Executed checks

| Check | Result | Evidence |
|---|---|---|
| Complete backend suite | PASS: 115 tests, 4 dependency deprecation warnings | [pytest.txt](pytest.txt) |
| Recommended → submitted → executed method, four paths | PASS: early-elution switch, focused verification, weak-UV reinjection, wash diagnosis | `test_recommended_sent_and_returned_method_match_each_run` |
| Incorrect method / executed method / run ID / sample ID / injection | PASS: all five block M4 with M3_METHOD_MISMATCH | `test_mismatched_instrument_response_blocks_m4` |
| Rendering and automatic polling | PASS: one card per view; previous result hidden while new run is prepared/pending; automatic completion, navigation cancellation, transient retry, stale-response rejection | [ui-check.txt](ui-check.txt), [script](check-ui.cjs) |
| Browser: restart successful saved M3 | PASS: M1/M2 preserved, M4 disabled, C01 preparation restored | Isolated sample S-12baf79be8aa |
| Browser: C01 early scenario | PASS: one click submits; automatic result has RT 0.50, rule F1; compact C02 next recommendation; M4 blocked | Run A-MOCK-0e15ae88a4bc |
| Browser: review next recommendation | PASS: C02 only, no old C01 peak table; new scenario and loading confirmation required | C02 preparation view |
| Browser: C02 pass scenario | PASS: waiting and returned method both C02; RT 1.20, tailing 1.10, height 800, Rs 2.00; M4 enabled | Run A-MOCK-7a0dd1c6eac8; screenshots below |
| Browser: M4 handoff and reload | PASS: handoff uses C02 and its source run; reload restores same result/revision 16 | [browser-run-evidence.json](browser-run-evidence.json) |
| Live application restart | PASS: port 8765 health, HTML and current JS return 200; no-store headers present; manual poll label absent | Verified after restart |
| JS syntax / whitespace | PASS: node --check frontend/app.js; git diff --check | Local CLI |

Browser tests used normal approximately three-second mock lifecycle, not the zero-delay gateway used by unit tests. The simulated scenario affects detector results, not the submitted recommendation. The browser test exercised UI controls; network-failure and stale-response behavior were verified in the JS harness rather than by disconnecting the user's computer.

## Reproduce

From the project root:

```sh
.venv/bin/python -m pytest -q
node evaluation/m3-v0.1/workflow-rebuild/check-ui.cjs
node --check frontend/app.js
```

Follow the updated [expert manual](../../../docs/expert-testing-m3.md), especially the mandatory C01 early → C02 pass check and the focused-gradient check. The manual distinguishes agent-executed regression results from future independent expert testing.

![One completed-method card](browser-c02-method.png)

![C02 peak tables and enabled M4 handoff](browser-c02-pass.png)
