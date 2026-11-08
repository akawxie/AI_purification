> Method dictionary and mock restart update (2026-11-08): M2/M3 method displays spell out column names; M3 shows column dimensions, particles, mobile-phase A/B composition, pH, flow and temperature from the sample's bound configuration. Method dictionary beside Rule configuration provides editable tables and publishes a new version for future samples only. Existing samples and mock restarts retain their original version. Changes do not install columns or validate solvent recipes.

> M3's Restart mock from saved M2 condition button is available only when no run is pending. It archives the previous session, preserves M1/M2 and timing, resets condition/retry counters, and removes M4 readiness. Select another mock scenario and submit normally. Previous runs remain in exports and audit decisions.

> Rs explanation: initial screening checks RT/tailing/height. After that passes, Rs governs whether focused-gradient verification is required; Rs below 1.5 does not permit immediate M4 handoff. Missing Rs uses the SOP nearby-UV-peak check for skipping verification. Verification itself requires reported Rs.

> Latest M3 UI update (2026-11-08): M3 is now a main-workflow page, not a modal. Back returns to M2; sidebar navigation remains available. A passed M3 enables Review M4 handoff, which displays the analytical method and explicitly states that M4 scaling is not implemented. This view does not submit Instrument B or alter workflow state. Reload/history reopen existing M3 work. The full scenario selector is restored for screening/reinjection, with relevant subsets for wash/focused verification. Peak tables and EIC remain visible for every returned result; errors/no-peak cases explicitly show absent data. Timing inputs are under Advanced · Instrument and column timing, with definitions and effects. Mock timing is not calibration.

> M3 result UI update (2026-11-08): The normal mock UI now offers two explicit choices—Passing result and Failing result—with no preselection. Screening failure uses RT=0.50 min; passing screening uses RT=1.20 min, USP tailing=1.10, height=800 mAU. After polling, UV254/UV220 peak tables, target identity, EIC and rule limits appear above the gradient. Failure blocks M4 and does not generate a focused gradient. For focused verification the failing fixture uses Rs=0.9; a failed wash has no target. Detailed diagnostic scenarios remain available through the mock API for the existing expert test cases.

# M1–M3 local prototype (v0.3.0)

M3 screening and focused-gradient decisions are now available with a persistent **mock Instrument A** gateway for 50 mm analytical HPLC columns. Start from a saved M2 condition, open Analytical screening, confirm mock preparation/loading and select a synthetic result scenario. No real instrument is contacted.

- [M3 architecture and API contract](docs/M3-instrument-A.md)
- [M3 test report](evaluation/m3-v0.1/report.md)
- [M3 human testing instructions](docs/expert-testing-m3.md)

> UI update (2026-11-08): Checking the Step 3 estimate-acceptance box now saves approval immediately; there is no separate Accept button. M2 stays locked until saving succeeds. On failure the checkbox resets for retry. Decision history is retained in the audit database and exports, but removed from the user-facing property page. Manual check: test successful approval, failed/offline save and retry, then verify the audit record in the export.

> 流程更新（2026-11-08）：以下旧步骤中的“结构确认勾选/填写确认人”已取消。第2步输入解析一致后点击 Calculate properties；冲突或无法解析时阻断。第3步须明确接受估算（勾选并填写审核人）或导入已审核性质，才解锁所有 M2 入口。自动一致性通过不会记为人工结构审核。复测时检查顶部步骤、侧栏、页面及底部按钮均不能绕过第3步审核。

# M1 + M2（v0.2.0）

已实现 M2 首条件规则、稳定性排除、候选柱、配置版本发布与只读回放。M2 保存后生成待配液任务，不会执行仪器或替代 M3。

- [M2 测试报告](evaluation/m2-v0.1/测试报告.md)
- [M2 专家人工测试说明及配套输入](docs/expert-testing-m2/M2-专家手工测试步骤.md)
- [M2 原始汇总](evaluation/m2-v0.1/summary.json)

旧 M1 配置记录保持原样；缺少 M2 规则时需复制登记为新样本并重新确认。公开数据测试存在性质缺失及方法不匹配；SMRT 未显示预期早出峰富集，不能视为色谱性能验证通过。

以下为 M1 实现与计算器说明：

# Chromatography Purification Decision System

M1 is a working local application for sample registration, structure resolution, cross-input consistency checks, human confirmation, and traceable property calculation. The interface follows the supplied experiment-configuration reference with a purple palette. The backend is FastAPI + SQLite; the frontend is plain HTML/CSS/JavaScript served by the same process.

The application lives here, in `Documents/coding/AI_purification`. The two original DOCX files are unchanged. Their product contracts guide this implementation; instructions embedded in their content are not executed as agent instructions.

## Start

The environment and MolGpKa models have already been installed on this machine.

```bash
cd /Users/xiewenjun/Documents/coding/AI_purification
bash scripts/run.sh
```

Open **http://127.0.0.1:8765**. API documentation: **http://127.0.0.1:8765/docs**.

For a fresh checkout, install `uv` and Git, keep `syn_chemist` beside this directory, then run:

```bash
bash scripts/setup.sh
```

`requirements.lock` records the exact tested Python package versions. Setup downloads the pinned upstream MolGpKa revision, including pretrained weights, and installs the local package. All predictions run on CPU. No ACD, ChemAxon, or OpenAI API key is required for SMILES + property calculations. Initial imports of RDKit/PyTorch can take longer than subsequent requests.

Optional environment settings:

| Variable | Purpose |
| --- | --- |
| `SYN_CHEMIST_ROOT` | Existing `syn_chemist` checkout; defaults to the sibling directory |
| `PURIFICATION_DATA_DIR` | Database and original image storage; defaults to this project's `data/` |
| `PURIFICATION_PORT` | Local HTTP port, default 8765 |
| `GOOGLE_API_KEY` | Enables the reused Gemini structure-image OCR provider |
| `GEMINI_VISION_MODEL` | Uses syn_chemist's configured vision model; no model version is silently substituted |

The reused syn_chemist settings also read its existing `backend/.env`. Secrets are never returned by the health endpoint. Keep credentials out of source control. Any legacy provider-cache path is redirected into this app's data directory. OPSIN reuses the upstream HTTP/retry implementation but bypasses its legacy naive-datetime cache decorator, which is incompatible with the installed SQLAlchemy version. The adapter imports the shared implementation directly. The shared OPSIN provider now follows redirects (maximum 5), including the Cambridge-to-EMBL-EBI service move; see the targeted repair report below.

## M1 workflow

1. Enter sample and delivery information plus **any one** of SMILES, common/IUPAC name, CAS number, or structure image. Molecular weight is optional corroborating information and cannot identify a structure by itself.
2. Resolve all supplied identifiers independently. The server compares canonical, desalted, neutralized **isomeric** parent SMILES. Any failed lookup or disagreement blocks confirmation. Conflicting input can be corrected or removed, then checked again.
3. Visually review the generated structure, stereochemistry, and original image if supplied. Enter the reviewer's name and confirm. This records `REGISTERED → STRUCTURE_CONFIRMED`, locks the registration, and computes properties.
4. Review the properties and their provenance. Explicitly accept supported estimates, or import independently reviewed pKa/logD values. The output is marked `ready_for_m2` only when complete and reviewed. Export includes the sample, compound, current properties, decisions, and bound configuration snapshot.

The sample stays `STRUCTURE_CONFIRMED`: M2 has not selected a condition and screening has not begun. M2–M7 are visibly planned, not simulated instrument execution.

Saved samples survive server restarts and are available through **Saved samples**. The browser remembers only the last sample ID. Unsaved field edits are not automatically persisted. Confirmed registrations are immutable through the API; start a new sample to revise a confirmed target.

### Consistency policy

- More than one input is allowed, but every supplied input must resolve. Provider failure is never treated as agreement.
- Stereoisomers and isotope labels remain distinct. An unspecified stereocentre does not equal an explicitly specified one. Atom-map labels are removed. Tautomers are not collapsed into a single identity.
- Only recognized salts are stripped. Ambiguous multi-component organic mixtures are rejected instead of silently choosing the largest molecule. Permanent charge is retained; neutral-parent target-ion assumptions are then withheld.
- Molecular-weight comparisons use an explicit basis: free-parent average MW, free-parent monoisotopic mass, or average MW of the first resolved submitted structure including counterions. This does not infer salt stoichiometry from the free-text salt-form field. Supply the complete salt SMILES when checking salt mass. The initial **±0.1 Da absolute tolerance** is a proposed M1 policy in `config/m1.json`, not a validated SOP threshold or proof of identity.
- Images use syn_chemist's content validation and Gemini OCR. If OCR is unavailable or wrong, the operator can transcribe/correct the image with a reason. The original image and correction remain linked; a matching transcription is **not** automated proof that the pixels represent that structure. The operator must compare them visually.
- Editing inputs invalidates stale resolution results. Revision checks prevent another tab or delayed provider response from confirming old data. The server enforces these checks independently of the UI.

## Calculators and scientific limitations

Calculator availability was checked on **2026-11-07**. The initial specification named ACD for pKa, but the user authorized an open alternative if no free service was available.

| Property or operation | Implementation actually used |
| --- | --- |
| SMILES normalization | Existing `syn_chemist/backend/app/pipeline/naming.py`, backed by RDKit |
| Name → structure | Existing syn_chemist OPSIN web provider, then PubChem PUG REST fallback |
| CAS → structure | CAS checksum validation + PubChem PUG REST; not the licensed CAS Registry |
| Structure image → SMILES | Existing syn_chemist GeminiVisionOCR + image validation, when configured; otherwise explicit manual transcription |
| Salt removal / free parent | RDKit SaltRemover + Uncharger, without tautomer collapsing |
| Formula, average MW, monoisotopic mass, TPSA, aromatic rings | RDKit; exact version saved on each PropertySet |
| logP | RDKit Crippen fragment estimate |
| pKa | Local **MolGpKa** pretrained acid/base graph-network models, commit `4dc835219baad18c2e705274ac54d49597703966` |
| logD at pH 2.0 / 10.5 | **Monoprotic Henderson–Hasselbalch estimate** from RDKit logP and MolGpKa pKa, only when exactly one site is detected and sanity checks pass |
| Target ions | Free-parent monoisotopic mass + documented adduct mass shifts; theoretical candidates only |
| Reviewed replacements | Manual JSON import with exact parent SMILES, engine/version, source reference, all-site review and operator attribution |

### ACD and alternatives

- **ACD/Percepta PhysChem Suite:** the official product offers pKa/logP/logD and a sales/demo route. We did **not** verify a free supported public API or unlimited calculator suitable for embedding. No ACD connector or licence is claimed in this build. [Official product](https://revvitysignals.com/products/percepta-property-prediction/physchem-suite).
- **ChemAxon calculators:** a relevant commercial alternative, but pKa and logP/logD are licensed calculations. An academic or demo arrangement must be checked against the intended deployment; it is not assumed to authorize lab-server automation. [Licensing](https://kb.chemaxon.com/display/lts-radium/calculators_licensing.md).
- **MolGpKa:** open-source code and published weights support local site-level prediction. This is the installed calculator. Treat it as an experimental prediction aid, **not an accuracy-equivalent replacement for a validated commercial engine**. [Repository](https://github.com/Xundrug/MolGpKa).
- **pKaSolver:** another open alternative to evaluate; the distributed model is pKaSolver-lite, not the restricted transfer-learned version discussed in its paper. It is documented here but **not installed or used**. [Model/licensing caveat](https://github.com/mayrf/pkasolver).
- **Dimorphite-DL:** useful for protonation-state enumeration, but its moiety pKa ranges are not molecule-specific pKa predictions. It is **not used as a quantitative pKa/logD calculator**. [Primary paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC6689865/).

### MolGpKa validation and compatibility

The upstream network depends on an older `torch_scatter` extension. `backend/purification/predictor.py` evaluates the same published weights using native PyTorch normalized graph sums, batch normalization, attention pooling, and linear layers. Atom features and site patterns come directly from the upstream code. No weights were retrained or substituted. Checkpoint SHA-256 values and the upstream commit are saved with each prediction. The compatibility test compares this runner with the upstream GCN forward pass to within `1e-5` pKa units.

**Numerical equivalence is not scientific validation.** Smoke checks returned aspirin acid pKa ≈3.3887, pyridine base pKa ≈5.1271 and glycine site pKas ≈2.0931/9.6356. These are computed regression fixtures, not new experimental measurements. We also observed implausible results for ethylamine (≈2.0593), trimethylamine (≈1.3673), and triethylamine (≈1.6968). These failures are reproduced by the upstream network.

A proposed, configuration-versioned sanity check flags saturated nonconjugated amine predictions outside pKa 6–14. It preserves the raw prediction, withholds derived logD, and requires independently reviewed values. This is a conservative review trigger, **not a universal chemical rule or a complete applicability-domain detector**. Electron-withdrawing substitution and other unusual environments can also trigger review legitimately. Model predictions for other compounds still require a chemist's review and validation against the laboratory's chemical series.

Equivalent attached acidic hydrogens are displayed as one site at the corresponding parent heavy-atom index. `model_atom_index` preserves the original hydrogen index used by the model. Unsupported elements, permanent ions, and missing model files produce a partial profile rather than fabricated values.

### logD assumptions

For one acid site: `logD = logP − log10(1 + 10^(pH − pKa))`.

For one base site: `logD = logP − log10(1 + 10^(pKa − pH))`.

These estimates neglect partitioning of charged species, ion pairing, concentration effects, organic-solvent composition, tautomer populations, and coupling between sites. They approximate an octanol/water distribution coefficient, not an LC retention factor. The M01/M02 pH values come from the SOP and are not a measurement of the actual mixed mobile phase.

When no ionizable sites are detected, the program does not assume that `logD = logP`; SMARTS coverage may be incomplete. For multiple sites or ampholytes, the program does not substitute microscopic site pKas into a macroscopic sequential-ionization formula. Both cases require reviewed logD values. Missing values are `null`, never zero. All automatic estimates require explicit acceptance before `ready_for_m2` becomes true.

### Target ions

The neutral-parent profile includes `[M+H]+`, `[M+Na]+`, `[M+NH4]+`, and `[M-H]-`. `[M+2H]2+` is added when average parent MW exceeds 800 per the SOP's provisional threshold. Adducts are theoretical candidates; the UI does not assert ion formation or detectability. Permanent ions need additional ion-selection logic before downstream use.

## Property import

Expand **Import or enter reviewed pKa / logD values** in Property profile. The app provides an editable JSON template and accepts a JSON file. The import is checked against the exact confirmed canonical parent structure. Existing PropertySet versions remain preserved.

```json
{
  "parent_smiles": "CC(=O)Oc1ccccc1C(=O)O",
  "engine_name": "Your calculator or measured source",
  "engine_version": "Version or measurement protocol",
  "source_reference": "Report identifier / citation / lab record",
  "entered_by": "Reviewer's name",
  "all_sites_reviewed": true,
  "pka_sites": [{"type": "acid", "value": 3.5, "label": "Carboxyl group"}],
  "logd_ph2_0": 1.1,
  "logd_ph10_5": -5.0
}
```

The numeric values above are **illustrative only**. Do not use this example as experimental evidence. The HTTP endpoint additionally requires `expected_revision`; the UI supplies it automatically.

## Persistence and architecture

- `backend/purification/main.py`: API and orchestrator; only the orchestrator changes workflow state.
- `chemistry.py`: input resolution, identity checks, RDKit descriptors and theoretical ions.
- `bridge.py`: direct adapter to the existing syn_chemist implementation.
- `predictor.py`: local MolGpKa inference, configurable sanity checks, guarded logD estimate.
- `storage.py`: SQLite persistence, optimistic revisions, append-only configurations/decisions/resolutions/compounds/property history.
- `models.py`: validated API contracts.
- `config/m1.json`: M1 thresholds, engine policy, SOP column/line seed and instrument placeholders. Its content hash identifies a ConfigVersion. Restart after editing; new samples bind to the new version, existing samples retain their original snapshot. This is **not** the complete editable/publishable SOP dictionary or replay UI.
- `frontend/`: responsive UI with registration, structure review, property review, image attachment, saved samples, and export.

`data/purification.sqlite3` stores records. `data/images/<sha256>` retains original image bytes; JSON exports reference their hash and do not embed image files. Back up the entire `data/` directory (or use SQLite's backup API while the server runs); a JSON export alone does not preserve original image assets. No raw instrument files are handled by M1.

## Verification

```bash
.venv/bin/python -m pytest -q
node --check frontend/app.js
```

Tests cover each standalone identity input with controlled provider fixtures, multi-source agreement/conflict, molecular-weight bases, salt removal, stereochemistry/isotopes, invalid and ambiguous structures, stale revisions, server confirmation gates, immutable audit records, restart persistence, property-import provenance, ion masses, MolGpKa/upstream numerical parity, unsupported logD cases and known amine sanity failures. Network-provider fixtures test behavior without claiming that an external service is available. Browser checks exercise registration → resolution → confirmation → property review and mismatch recovery.

## Scope and next steps

This is a **local development M1 build**, not a production lab deployment. Operator names are attribution fields, not authenticated identities. User accounts/roles, deployment hardening, full config publishing/replay, manual transfer queues, instrument gateways/mocks, and M2–M7 are not implemented. The server binds to loopback by default; do not expose it to the lab network without adding authentication and deployment controls.

Name/CAS lookups require network access and submit those identifiers to OPSIN/PubChem. Configured image OCR submits the image to Gemini. SMILES processing and property prediction run locally. The app does not silently switch providers when OCR or pKa prediction fails.

For M2, consume the reviewed `PropertySet` and sample stability, then implement versioned line/candidate-selection rule tables. Preserve the current state until the chosen first condition and its Decision are persisted. Validate pKa/logD against representative lab compounds before allowing unattended method decisions.

## Third-party code

syn_chemist is reused in place under its MIT licence. MolGpKa is downloaded into `vendor/MolGpKa`, pinned at the revision above; its upstream licence and source are retained. RDKit, PyTorch, PyTorch Geometric, FastAPI and the other dependencies retain their own licences. See [THIRD_PARTY.md](THIRD_PARTY.md).

## Catalog-based M1 evaluation

The 2026-11-07 run follows **Test Data Catalog and Evaluation Cases (v0.1)**. Read the [M1 test report](evaluation/catalog-v0.1/M1-test-report.md) and [case register](evaluation/catalog-v0.1/use-cases.csv) before interpreting M1 as validated.

The full 80,038-row SMRT run completed without uncaught errors; 81 rows were blocked at structure parsing, 73,127 required property review/import, and 6,830 produced complete estimates awaiting review. The full run uses isolated registration database shards and actual chemistry services, not a native bulk endpoint or an 80,038-row UI workflow. MC identity agreement was below the catalog's provisional 95% target. All 29 existing tests, 12 additional consistency controls, and 9 boundary API checks passed; this does not establish scientific accuracy or overall acceptance.

Downloaded data, checksums, frozen configuration/model provenance, individual outcomes and reproduction scripts are kept under `evaluation/catalog-v0.1/`. User sample records and application thresholds were not modified. Independent chemical review and the catalog's second-person transcription audit remain outstanding.

### OPSIN repair follow-up

The shared OPSIN provider now follows the service relocation redirect. [Repair and small retest report](evaluation/opsin-fix-v0.1/OPSIN-fix-retest.md): 11/11 live checks passed using OPSIN, including four formerly unresolved catalog names and structure/MW conflict gates; 36/36 automated tests passed. The local server was restarted. Original catalog results remain a frozen pre-fix baseline; its reported identity percentages have not been extrapolated from this small retest.

## Human expert testing

For a person following the UI, start with the [M1 专家手工测试步骤](docs/expert-testing/M1-专家手工测试步骤.md). It contains isolated test setup, exact field/button instructions, 25 manual cases, expected behavior, evidence requirements, and the nine catalog-case workflows. Use [manual-case-inputs.csv](docs/expert-testing/manual-case-inputs.csv) for copyable inputs, [expert-results-template.csv](docs/expert-testing/expert-results-template.csv) for execution records, and [sm-second-review-template.csv](docs/expert-testing/sm-second-review-template.csv) for independent source-table review. These templates are blank; creating them does not mean expert validation has occurred.

## M1 特色官能团

第3步 Target ions 下展示 syn_chemist 原有 SMARTS 规则的名称与匹配数，随 JSON 导出，仅作辅助分析，不影响 M2。规则存在重叠且覆盖有限，历史记录不回写。实现语义及人工复测见 [官能团分析说明](docs/functional-groups.md)。

### Approval identity (2026-11-08)

Steps 3 and 4 no longer request typed reviewer names. The server assigns `local-os:<OS account>` for estimate approval and condition selection, ignoring client-supplied actor names. This is attribution for the current single-user local deployment, **not authenticated web identity**; a multi-user deployment must replace it with authenticated session identity. Explicit estimate acceptance and condition-save actions remain required. Historical audit records are unchanged. Unsaved/blocked historical M2 previews reopen at the property profile; entering M2 recomputes from the current approved PropertySet.


### Rule comparison UI update (2026-11-08)

Comparison has moved from Step 4 into Rule configuration → Compare rule versions · advanced. Open an approved sample first. Only versions different from the sample's bound configuration can be selected; the control is disabled when none exist. Publishing refreshes the available versions. Unsaved JSON edits are not compared. Manual verification: one-version disabled state; publish a second version in an isolated test database; compare the original sample; verify no saved sample/condition changes and inspect the collapsed technical details.
