# OPSIN redirect fix and small retest

Date: 2026-11-07. Result: **11/11 live checks passed; 36/36 automated tests passed** (29 existing + 7 redirect regressions; four pre-existing deprecation warnings). The seven new tests also pass when run alone.

## Fix

The Cambridge OPSIN endpoint returns HTTP 301 to EMBL-EBI. The shared provider previously did not follow redirects and returned no result, causing M1 to fall back to PubChem. In `syn_chemist/backend/app/pipeline/naming.py`, `OpsinWebProvider` now creates its HTTP client with `follow_redirects=True, max_redirects=5`. The existing timeout, retry, configurable endpoint and PubChem fallback remain in use. This repairs the shared provider directly; there is no application-wide HTTP monkey patch.

HTTPX documents redirect following as an explicit option: [HTTPX redirects](https://www.python-httpx.org/quickstart/#redirection-and-history).

## Small live retest

The same frozen ConfigVersion **CFG-1abade075226** and local models were used. All 11 name inputs were actually resolved by **syn_chemist / OPSIN**, with no PubChem fallback. Eight name-only checks cover ethanol, pyridine, benzoic acid, MCMRT row 1, and four previously failed MC-02 names (rows 28, 50, 61, 177). All eight match their full reference InChIKey. The four previously failed cases now resolve successfully. This selected sample is not a revised 343-row accuracy estimate.

Three additional checks use ethanol name plus supplied evidence: matching structure/MW passes; conflicting structure or molecular weight remains blocked, and a confirmation attempt returns HTTP 409. All dataset records remain REGISTERED; no human review or property acceptance is asserted.

| Case | Result | Evidence |
|---|---|---|
| basic-ethanol | PASS | OPSIN resolved; full reference InChIKey matches |
| basic-pyridine | PASS | OPSIN resolved; full reference InChIKey matches |
| basic-benzoic-acid | PASS | OPSIN resolved; full reference InChIKey matches |
| MC-02-1 | PASS | OPSIN resolved; full reference InChIKey matches |
| MC-02-28 | PASS | OPSIN resolved; full reference InChIKey matches |
| MC-02-50 | PASS | OPSIN resolved; full reference InChIKey matches |
| MC-02-61 | PASS | OPSIN resolved; full reference InChIKey matches |
| MC-02-177 | PASS | OPSIN resolved; full reference InChIKey matches |
| gate-agree | PASS | OPSIN resolved; full reference InChIKey matches |
| gate-structure-conflict | PASS | E01 / confirmation HTTP 409 |
| gate-mass-conflict | PASS | E01 / confirmation HTTP 409 |

## Automated regression coverage

The new `backend/tests/test_opsin_redirect.py` exercises actual HTTP-level mocked redirects through M1 and the shared provider: HTTP 301/302/307/308 reach OPSIN successfully, a redirected 404 still reaches PubChem fallback, and structure/MW conflicts still fail. The mock transport supplies responses only; it does not replace the name resolver or assume a resolved result. Full suite: 36 passed in 2.03 s. Standalone new file: 7 passed in 0.63 s.

## Provenance and limits

Original catalog results under `evaluation/catalog-v0.1/` are retained unchanged. This follow-up has its own cases, results, SQLite database, log and source/config SHA-256 manifest (`summary.json`). Required sample quantities are synthetic API scaffolding, matching the original evaluation convention. No production samples were changed. The running local app was restarted to load the repair.

No full catalog/SMRT rerun was performed. Existing source-reference disagreements, incomplete pKa/logD coverage and human-review requirements remain outside this targeted repair. The small live sample validates the redirect fix, not overall M1 scientific acceptance.

Reproduce from the AI_purification root:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python evaluation/opsin-fix-v0.1/retest.py
```

Live retest uses isolated storage and makes public OPSIN/PubChem requests. A rerun overwrites this follow-up's result files and appends isolated test registrations; copy the folder first to retain multiple dated runs.
