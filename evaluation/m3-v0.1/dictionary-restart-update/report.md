# Method dictionary and mock restart tests

2026-11-08. See pytest.txt for complete results. Regression coverage includes pass → restart → failing result, preservation of original M1 properties and prior run, M4 readiness reset, stale-revision rejection, blocking restart during pending runs, dictionary validation and unchanged configuration binding for existing samples. Renderer checks cover returned peak-table values, target identity and gating text.

Manual test: open a saved passing M3 record, verify the expanded column/mobile-phase details, restart mock, choose Early elution, confirm loading and submit/poll. Expect F1 and no M4 readiness; export must retain the prior passing session. In an isolated test database, publish a dictionary change and confirm only new samples use it. Existing sample detail must still show the bound configuration. Independent human testing pending.
