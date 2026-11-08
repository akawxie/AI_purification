# Frozen M2 evaluation plan — 2026-11-07

Scope: M2 rule correctness, state/configuration integration, and available public-data cases MC-04/07, KW-02/03, CHI-02/03, VL-02/03, SM-01, SMRT-02. KW-05/CHI-03 full screening success requires M3 and peak-shape evidence; evaluate only an explicitly labelled retention-window scenario, never full M3 success.

No scientific threshold tuning. Main configuration follows SOP; C-a has configured priority on overlapping high-TPSA/high-logD inputs. Replay candidate changes logD range from [0,5] to [0.5,4.5] solely to exercise differences. It is not an optimized or published production configuration.

SMRT sample: random.Random(20261107), exactly 5,000 source-row indices from all 80,038, frozen before evaluating M2. Earliest decile = first 500 sorted by (source RT, source row); ties broken by row ID. Report enrichment and coverage, including missing-property exclusions.

KW: ACN, 30 min, 25 C; max identification Score per analyte/EXPID (ties first source row); pair nominal pH 2.5 and 10.5. KW-03 early group = lowest quartile of paired high-pH RT, descriptive not acceptance cutoff. VL: system 1, 20 min, target pH 2 and 8 with measured pH retained; median repeated corrected RT. MeOH is a directional proxy only. CHI: previously curated 16 paired raw-CHI structures; preserve pH 2 vs 2.6.

Scientific endpoint: report direction of delta RT/CHI by L1/L2/L3/L4, denominators and disagreements. Neutral 'near zero' has no agreed tolerance, so no neutral accuracy verdict. No prep, height, tailing or instrument-dispatch claims.

Public M1 properties were never human-reviewed. Primary strict M2 gating is run unchanged. For complete estimated M1 property sets only, a separate explicitly synthetic review acknowledgement tests rule output (no production sample writes, no fabricated pKa/logD). Partial sets remain blocked. Diagnostic line classifications may be compared separately even when missing logD blocks an actionable condition; these are not complete M2 decisions.

Absolute screening RT conversion needs target-system hold-up/dwell times, which are unavailable. Record zero-offset illustrative scenarios and a 3x3 MC risk/RT table where calculable, but mark absolute-window chemical accuracy NOT EVALUATED. Source methods are proxies, not exact C01/M01/M02 instrument fixtures. No interpolation across unmeasured source conditions; exact gateway matching would return NO_MATCHING_FIXTURE.

SM source contains fitted retention parameters, not the requested observed pH~3/~11 pairs: SM-01 is NOT EVALUATED without independent paired measurements and second-person transcription review. Do not relabel fitted/extrapolated retention as measured data.
