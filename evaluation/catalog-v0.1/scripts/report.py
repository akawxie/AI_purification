import json,csv,collections,statistics,hashlib,datetime
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def js(p):return json.loads((R/p).read_text())
def jl(p):return [json.loads(l) for l in (R/p).read_text().splitlines()]
raw=jl('results/identity.jsonl');eligible={x['id'] for x in js('fixtures/chi.json')};records=[];excluded=[]
for x in raw:
 if x['case']=='CHI-01' and x['source_id'] not in eligible:excluded.append(x);continue
 if x['outcome']=='EVALUATION_ERROR' and 'consistent' in x:
  x['evaluation_reference_error']=x.pop('error');x['original_harness_outcome']=x['outcome'];x['outcome']='E01_BLOCKED' if not x['consistent'] else 'RESOLVED_REFERENCE_NOT_EVALUABLE'
 records.append(x)
records+=jl('results/vl.jsonl')
(R/'results/identity-final.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in records));(R/'results/chi-ineligible-tested.json').write_text(json.dumps(excluded,indent=2))
by={case:[x for x in records if x['case']==case] for case in ['MC-01','MC-02','KW-01','CHI-01','VL-01']}
smrt=js('results/smrt-analysis.json');timing=js('results/smrt-full/summary.json');stereo=js('results/mc-stereo.json');sm=jl('results/sm.jsonl');smd=jl('results/sm-diprotic.jsonl');controls=js('results/controls.json');edges=js('results/edge-api.json')
summary={}
for case,rows in by.items():
 summary[case]={'tested':len(rows),'outcomes':dict(collections.Counter(x['outcome'] for x in rows)),'resolved':sum(x.get('consistent',False) for x in rows),'reference_parent_match':sum(x.get('identity_match') is True for x in rows),'reference_connectivity_match':sum(x.get('connectivity_match') is True for x in rows),'reference_full_inchi_match':sum(x.get('full_source_inchi_match') is True for x in rows),'human_confirmed':0,'nonregistered_states':sum(x.get('state')!='REGISTERED' for x in rows)}
summary['MC-03']={'tested':len(stereo),'outcomes':dict(collections.Counter(x['outcome'] for x in stereo)),'connectivity_matches':sum(x.get('connectivity_match',False) for x in stereo),'stereo_preserved':sum(x.get('stereo_preserved',False) for x in stereo),'source_multifragment_rows':sum('.' in x['input_smiles'] for x in stereo)}
chi=by['CHI-01'];summary['CHI-01']['property_statuses']=dict(collections.Counter(x.get('properties',{}).get('status','unavailable') for x in chi));summary['CHI-01']['app_propertyset_persisted']=False
summary['SMRT-01']=smrt;summary['SMRT-01']['timing']=timing
summary['SM-02']={'source_compounds':len(sm)+len(smd),'resolved':sum(x['consistent'] for x in sm+smd),'monoprotic_reference_pairs':len(sm),'diprotic_compounds':len(smd),'same_type_single_site_comparisons':sum('predicted_minus_mixed' in x for x in sm),'independent_transcription_review':False,'reference_shift_by_type':{k:{'n':len(v:=[x['mixed_minus_aqueous'] for x in sm if x['type']==k]),'median':statistics.median(v),'min':min(v),'max':max(v)} for k in ['acid','base']},'reference_cross_5':sum(x['threshold_cross_5'] for x in sm),'reference_cross_6':sum(x['threshold_cross_6'] for x in sm)}
summary['SUP']={'passed':sum(x['pass'] for x in controls),'tested':len(controls)};summary['SMRT-03']={'passed':sum(x['pass'] for x in edges),'tested':len(edges),'source_examples':6,'synthetic_probes':3}
summary['SM-02']['provisional_model_comparison_by_type']={k:{'n':len(v:=[x for x in sm if x['type']==k and 'predicted_minus_aqueous' in x]),'median_absolute_difference_aqueous':statistics.median(abs(x['predicted_minus_aqueous']) for x in v),'median_absolute_difference_mixed':statistics.median(abs(x['predicted_minus_mixed']) for x in v)} for k in ['acid','base']}
(R/'results/summary.json').write_text(json.dumps(summary,indent=2))
# Reviewer-friendly individual identity issues.
with (R/'results/identity-review-queue.csv').open('w') as f:
 w=csv.DictWriter(f,fieldnames=['case','source_id','input','outcome','reference_parent_key','resolved_parent_key','reference_inchi_key','full_source_inchi_match','checks','evaluation_reference_error']);w.writeheader()
 for x in records:
  if x.get('identity_match') is not True or x['case'].startswith('MC') and x.get('full_source_inchi_match') is not True:
   w.writerow({k:json.dumps(x[k],ensure_ascii=False) if isinstance(x.get(k),list) else x.get(k,'') for k in w.fieldnames})
case_rows=[]
for case in ['MC-01','MC-02']:
 v=summary[case];n=v['tested'];matches=v['reference_full_inchi_match'];case_rows.append([case,n,f'{v["resolved"]} resolved; {matches}/{n} full reference InChIKey matches ({100*matches/n:.2f}%); {v["reference_parent_match"]} parent-SMILES-reference key matches','BELOW PROVISIONAL 95% IDENTITY TARGET' if matches/n<.95 else 'PROVISIONAL TARGET MET'])
v=summary['MC-03'];case_rows.append(['MC-03',v['tested'],f'{v["connectivity_matches"]} connectivity matches; {v["stereo_preserved"]} stereo-preserving parses; 10 source SMILES/InChI disagreements; 1 E01','PARTIAL; SOURCE QC REQUIRED'])
v=summary['KW-01'];case_rows.append(['KW-01',v['tested'],f'{v["resolved"]} resolved; {v["reference_parent_match"]} match author SMILES parent; no human confirmations','IDENTITY REVIEW REQUIRED'])
v=summary['CHI-01'];case_rows.append(['CHI-01',v['tested'],f'{v["resolved"]} resolved; property statuses: {v["property_statuses"]}','COMPLETE PROPERTY/HANDOFF TARGET NOT MET'])
v=summary['VL-01'];case_rows.append(['VL-01',v['tested'],f'{v["resolved"]} resolved; {v["tested"]-v["resolved"]} E01; no independent structure reference','RESOLUTION TESTED; CORRECTNESS NOT EVALUATED'])
v=summary['SM-02'];case_rows.append(['SM-02',v['source_compounds'],f'{v["resolved"]} resolved; 57 mono + 9 diprotic; {v["same_type_single_site_comparisons"]} provisional site comparisons','PROVISIONAL; SECOND REVIEW/M2 DECISION NOT EVALUATED'])
case_rows.append(['SMRT-01',smrt['rows'],f'{smrt["registered_in_sqlite"]} registered; 81 E01; 73127 E02; 6830 estimated; no uncaught errors','ROBUSTNESS PASS AT SERVICE LEVEL; SINGLE-DB/END-TO-END SCALE NOT EVALUATED'])
case_rows.append(['SMRT-03',len(edges),'6 observed category representatives + 3 synthetic unsupported chemistry probes; all API blocking checks passed','9/9 PASS'])
case_rows.append(['SUP-01…12',len(controls),'Input choice, mass basis, image transcription consistency, invalid CAS, confirmation gates','12/12 PASS'])
with (R/'use-cases.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['case_id','records_or_checks','observed_result','verdict']);w.writerows(case_rows)
baseline=js('baseline.json');cfg=js('config-snapshot.json') if (R/'config-snapshot.json').exists() else {};confid=records[0].get('config_id','')
rowsmd='\n'.join('| '+' | '.join(map(str,row))+' |' for row in case_rows)
report=f'''# M1 catalog evaluation report

Run date: 2026-11-07 (Asia/Shanghai). Catalog: **Test Data Catalog and Evaluation Cases (v0.1).docx**. Application: **0.1.0**, ConfigVersion **CFG-1abade075226**, frozen source manifest `{baseline['code_snapshot_sha256']}`. Automated reviewer: Codex; **no independent human chemical confirmation or second-person transcription review**.

## Conclusion

M1 completed all 80,038 SMRT source rows without uncaught errors, and its negative API gates passed. This is **not an overall M1 acceptance pass**: CAS/name identity agreement falls below the catalog's provisional 95% reference-key target, many reference fields disagree or are missing, and only 6,830/80,038 SMRT records (8.53%) obtain complete local pKa/logD estimates. Those estimates still require explicit review. Most compounds need external property evidence before M2.

No application, model, or threshold was tuned during this evaluation. Baseline source hashes were rechecked unchanged. Original source documents remain unchanged.

## Case register and results

| Case | Records/checks | Observed result | Verdict |
|---|---:|---|---|
{rowsmd}

The 95% target is a **provisional catalog target**, not a subsequently negotiated acceptance gate. Full source InChIKey agreement is the primary MC metric. Parent-normalized agreement is separately reported and is not substituted to make the target pass. InChIKeys are **derived by the evaluation harness**, because M1 does not currently persist/expose them.

## Data and provenance

| Dataset | Local acquisition and scope | Version/license evidence |
|---|---|---|
| MCMRT | All 30 XLSX files; 343 unique MCMRT IDs; zero cross-file identity-field conflicts | [ScienceDB DOI](https://doi.org/10.57760/sciencedb.15823); repository metadata declares CC0 |
| KW | Author GitHub Data directory, including names, SMILES, ACD values and LC CSV; 301 distinct nonblank names, all tested | [Author repository](https://github.com/wiczling/lcms), tree `cd4b74634f73a5c3e922abc9f6d386e82c4d60e6`; BSD-3-Clause repository LICENSE |
| CHI | ChEMBL 37; 102 description-matching assays screened; target-pH activity exports; 16 eligible paired compounds | [ChEMBL API](https://www.ebi.ac.uk/chembl/api/data/status.json); raw files and release snapshot retained; catalog specifies CC BY-SA 3.0 |
| VL | System 1 Summary.xlsx: 2,771 observations, 97 distinct names; metadata for all three catalog systems | [Mendeley System 1](https://data.mendeley.com/datasets/csm5gsmr5t/1); version 1, CC BY 4.0. Other systems have no root Summary.xlsx in their downloaded listings; raw DAD files unnecessary for M1 and not downloaded |
| SM | Author accepted manuscript, Tables 2–4; all 66 names; 57 single and 9 dual pKa reference rows | [Author manuscript](https://hdl.handle.net/2445/162027); repository marks CC BY-NC-ND. Values extracted into evaluation fixtures with page/footnote provenance |
| SMRT | Full original CSV, 80,038 rows / 80,019 distinct InChI strings; 19 repeated InChI rows retained | [Figshare 8038913](https://doi.org/10.6084/m9.figshare.8038913), version 1; API declares Apache 2.0 |

`raw/*.source.json` records URL, retrieval time and SHA-256. All 45 available publisher checksum/Git-blob checks passed (30 MCMRT + 1 SMRT + 1 VL + 13 KW). `source-integrity.json` contains actual and expected hashes. Initial network/DNS/TLS failures are retained as acquisition logs; successful files and validated checksums supersede those failed attempts.

CHI selection uses numerical exact-relation **raw CHI**, excludes descriptions explicitly reporting logD/logP or a CHI difference, requires pH 2.0/2.6 paired with 10.5, and takes within-pH medians. Two additional records were initially exercised but subsequently excluded from the scored set because their assay descriptions say logD despite `standard_type=CHI`; both original outcomes and the exclusion list are retained. CHI is not treated as measured logD or pKa. No assay conditions were filled by interpolation.

## Evidence labels and test boundaries

- **Source metadata:** CAS, IUPAC/trivial names, SMILES/InChI, compound IDs. These are reference claims, not necessarily internally consistent ground truth.
- **Measured/fitted source data:** RT/CHI and mixed-solvent fitted pKa; water-phase pKa is cited literature or explicitly estimated according to table footnotes. Retention values were not used as pKa training labels.
- **Derived:** free-parent structures, comparison InChIKeys, RDKit descriptors, MolGpKa microscopic pKa, monoprotic HH logD, comparison metrics.
- **Synthetic scaffolding:** 100 mg crude, 10 mg/mL DMSO, 95% target purity, 10 mg delivery and unknown stability only satisfy registration schema. They are not measured sample information. Supplemental unsupported structures and the known ethanol image are clearly marked synthetic.
- **Human actions:** production sample data were untouched. Dataset records remain REGISTERED. Nine disposable API edge tests explicitly use an AUTOMATED TEST ACTOR to simulate confirmation; this is not chemical review. No estimates were accepted for a real sample. Image controls exercise uploaded-image linkage and explicit transcription consistency; live OCR recognition accuracy is NOT EVALUATED.

The 80,038-row run calls the real registration orchestrator and the actual resolution/property services for every row, using four worker processes. It stores registrations in 81 SQLite shards of at most 1,000 rows and stores checks/properties in compressed JSONL. **It does not demonstrate an 80,038-row single-database UI/API workflow, durable PropertySet history for the entire batch, or a native bulk endpoint.** Sharding bounds the current unindexed history lookups. Full-batch registration was verified by counting SQLite rows: 80,038, zero registration errors. Wall time {timing['wall_seconds']:.2f} s includes startup, registration and full inference; this is local throughput, not deployment capacity.

The SMRT harness assigns deterministic InChI-hash partitions before calculating each row: 56,052 development and 23,986 held-out-label rows. No tuning was performed. All results were inspected, so these labels do **not** establish a still-blind future acceptance set. Other catalog datasets were used in full for verification, not for model fitting; a genuinely untouched 70/30 evaluation must be designed before future tuning.

## Important findings

1. **CAS/IUPAC resolution requires chemical review.** MC-01 resolved 335/343; 310/343 (90.38%) match the supplied full InChI reference. MC-02 resolved 324/343; 323/343 (94.17%) match it. Both have 318/343 (92.71%) agreement against the source-SMILES-derived parent key. All remain REGISTERED. KW has 274/301 resolved, 204 exact parent-key matches, 60 mismatches (54 retain connectivity and differ in stereo/other InChI layers), and 10 unparseable author reference SMILES. These differences require curation and cannot all be attributed to resolver error. A single identifier cannot detect disagreement with an unsubmitted external structure. Cross-input controls verify that conflicting supplied evidence cannot be confirmed.
2. **Reference QC affects interpretation.** Among 103 MC stereo/multifragment records, 102 parsed with stereochemistry preserved and all 102 match reference parent connectivity; 10 disagree in full stereochemical InChIKey between source SMILES and source InChI. The sole multifragment record is vitamin B12 and is blocked as multiple non-salt components. This dataset contains no ordinary hydrochloride/free-base salt pair; synthetic salt controls cover that behavior but are not presented as empirical MC salt coverage. CAS fields 286 and 310 are missing; 209 contains a trailing semicolon and is blocked without silent correction.
3. **Automatic property coverage is limited.** Of SMRT's 73,127 partial property records, 69,061 have multiple microscopic sites, 2,941 have no detected site, 1,117 hit pKa sanity flags, and 8 have unavailable/out-of-domain prediction. All 81 E01 rows fail parsing. No partial property record was declared ready for M2. Complete numerical estimates are not scientific validation of their accuracy.
4. **Provider errors are safely blocking but not diagnostic enough.** Failed PubChem queries combine not-found, availability and other HTTP failures in one message. The benchmark records outcomes as observed; it cannot reliably distinguish all network failures from unsupported nomenclature. All 1,024 successful live CAS/name resolutions in the scored identity set came from PubChem; there were no successful OPSIN outputs, so these results must not be described as validation of OPSIN performance. Generic E02 also hides the detailed predictor exception. A three-name diagnostic found the old OPSIN URL returns HTTP 301 to `https://www.ebi.ac.uk/opsin/ws/`; the reused provider does not follow redirects and treats 301 as no result. This is a concrete integration defect, documented in `results/opsin-probe.json`, and was deliberately left unchanged to preserve this baseline. Updating the endpoint/redirect policy and rerunning name cases is the first repair priority. More precise provider/error provenance is also needed.
5. **Missing product/evaluation contracts.** No persisted InChIKey, bulk endpoint, independently reviewed reference identity set, or full-batch persisted PropertySet confirmation is available. ChEMBL complete-handoff requirements are not met by merely parsing its SMILES. M2 is not implemented; no actual route-decision accuracy is claimed.

## SM-02 pKa condition sensitivity

All 66 source compounds were attempted; {summary['SM-02']['resolved']} resolved. Tables 2–3 provide 57 monoprotic rows (37 acids, 20 bases). Median mixed-solvent minus aqueous reference shift is **{summary['SM-02']['reference_shift_by_type']['acid']['median']:.2f} pKa for acids** and **{summary['SM-02']['reference_shift_by_type']['base']['median']:.2f} for bases**. {summary['SM-02']['reference_cross_5']} rows cross the strict `<5` threshold between these two source conditions; {summary['SM-02']['reference_cross_6']} cross `<6`. Threshold crossings are sensitivity indicators, not M2 line decisions.

The harness records {summary['SM-02']['same_type_single_site_comparisons']} provisional model/reference comparisons where exactly one model site has the source acid/base type. Names/site mapping have not received independent chemical review. Other monoprotic cases and all 9 diprotic rows have no valid unambiguous microscopic-to-macroscopic comparison; those comparisons are NOT EVALUATED. Source tables are retained as text and rendered pages, with estimated-water-pKa footnotes preserved. The required second person's 10% transcription audit remains **NOT EVALUATED**; agent visual checks are not counted as a second person. Among the 41 provisionally mapped sites, median absolute model-versus-aqueous difference is 0.0944 pKa for 25 acids and 0.1921 for 16 bases; versus mixed-solvent fitted values it is 1.1745 and 1.1570 respectively. These are descriptive statistics on a selected, unreviewed subset, not evidence of general accuracy, training-set independence, or correct macro/micro site mapping. This run is not a validated pKa accuracy benchmark.

## Reproduction and artifacts

Run from the application root with its `.venv/bin/python`; the bundled document Python is used only for PDF extraction/rendering. Network acquisition and live identifier tests need internet access.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python evaluation/catalog-v0.1/scripts/prepare.py
.venv/bin/python evaluation/catalog-v0.1/scripts/identity_run.py
.venv/bin/python evaluation/catalog-v0.1/scripts/identity_run.py vl
.venv/bin/python evaluation/catalog-v0.1/scripts/mc_stereo.py
.venv/bin/python evaluation/catalog-v0.1/scripts/controls.py
.venv/bin/python evaluation/catalog-v0.1/scripts/smrt_run.py
.venv/bin/python evaluation/catalog-v0.1/scripts/analyze_smrt.py
.venv/bin/python evaluation/catalog-v0.1/scripts/edge_api.py
.venv/bin/python evaluation/catalog-v0.1/scripts/report.py
```

Use a fresh copy of the evaluation folder for a new run. `identity_run.py` resumes by case/source ID; other scripts overwrite result files and may append new isolated database records. Live resolver outputs may change; preserved results are the evidence for this date. Raw-record harness classification was corrected during report generation when an invalid **reference** structure caused an evaluator exception after the application's E01 outcome; original logs remain intact and `evaluation_reference_error` retains the reason. No app exception was hidden as a pass.

- `plan.md`, `baseline.json`, `config-snapshot.json`, `reused-code-hashes.json`: scope and frozen provenance.
- `use-cases.csv`: compact case register and verdicts.
- `results/summary.json`: machine-readable aggregates.
- `results/identity-final.jsonl`, `results/identity-review-queue.csv`: individual lookup outcomes, mismatch/blocked review queue.
- `results/mc-stereo.json`, `results/controls.json`, `results/edge-api.json`: structure, consistency and workflow evidence.
- `results/smrt-full/records.jsonl.gz`: all 80,038 per-row inputs, checks, property predictions, provenance and timing.
- `results/smrt-full/registrations-*.sqlite3`: actual isolated registrations; `results/smrt-analysis.json` and `results/smrt-edge-examples.json`: failures and categories.
- `results/sm.jsonl`, `results/sm-diprotic.jsonl`: pKa evidence and comparison eligibility.
- `results/pytest-baseline.txt`: **29 passed**, four upstream deprecation warnings.

Follow-up priorities: repair the confirmed OPSIN redirect integration; curate identity-reference disagreements; improve ambiguity/error provenance and persist InChIKeys; add a scientifically validated multi-site pKa/logD route; validate database/index/bulk behavior separately; obtain the catalog's independent human review before claiming acceptance.
'''
(R/'M1-test-report.md').write_text(report)
print(json.dumps({k:v for k,v in summary.items() if not k.startswith('SMRT')},indent=2))
