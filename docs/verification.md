# M1 verification — 2026-11-07

- 29 automated tests passed. Upstream packages emit deprecation warnings; no test failures.
- Frontend JavaScript syntax check passed.
- Local MolGpKa inference matches upstream GCN output within 1e-5 for tested acid/base sites.
- Live public-name lookup: ethanol resolved to CCO using PubChem fallback.
- Live CAS lookup: 50-78-2 resolved to aspirin using PubChem.
- Browser: example registration → resolve → visual confirmation → computed properties → explicit estimate acceptance completed successfully.
- Browser: incorrect aspirin MW 46.07 blocked confirmation; correcting to 180.16 restored consistent status.
- Browser: saved records reopened after server restart; reviewed status and audit history persisted.
- Browser: exported JSON downloaded and parsed, retaining the bound configuration snapshot and reviewed PropertySet.
- Desktop and narrow layouts inspected. No automatic image-OCR call was tested because no Gemini credential was configured; image failure/mismatch paths are covered with controlled fixtures.

`m1-preview.jpg` captures the working purple property-review screen. Browser test records are labelled “Aspirin · example registration”; they are software validation examples, not real laboratory jobs.

Scientific validation remains separate: the model's documented amine failures demonstrate that numerical parity does not establish prediction accuracy. See the calculator notes and limitations in the README.
