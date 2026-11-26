# Preparative column default-value basis

Reviewed 2026-11-26. Scope: small-molecule reversed-phase gradient purification on the existing 21.2 mm ID, 5 µm preparative profiles. These editable planning values describe total crude mass per injection and a chromatographic volume ceiling. They do not specify the installed injector's capacity.

| Dictionary column | Length mm | Reference crude mg | Max injection µL | First B crude mg |
|---|---:|---:|---:|---:|
| C01 Kinetex EVO C18 | 100 | 100 | 800 | 1 |
| C02 Luna Omega Polar C18 | 150 | 150 | 1200 | 1.5 |
| C03 Kinetex Phenyl-Hexyl | 100 | 100 | 800 | 1 |
| C04 Kinetex C8 | 100 | 100 | 800 | 1 |
| C05 Gemini NX-C18 | 100 | 100 | 800 | 1 |
| C06 Gemini C6-Phenyl | 100 | 100 | 800 | 1 |

## Evidence and inference

1. [Waters OBD preparative-column guide, 720008381, section 7](https://www.waters.com/content/dam/waters/en/library/brochures/2024/waters-brochure-WatersOBDPreparativeColumnsOrderingInformation-720008381.pdf) gives approximate small-molecule mass loads of 90 mg for 19 × 100 mm and 135 mg for 19 × 150 mm. Scaling column cross-sectional area from 19 to 21.2 mm gives 112.05 and 168.07 mg. The application rounds these down to 100 and 150 mg. This transfers a general dimensional estimate across brands; it is not a phase-specific manufacturer rating.
2. [Waters' mass-loading guide](https://www.waters.com/content/dam/waters/en/library/catalogs/2023/720007439en_chapter_5m.pdf) ties the 350 µL example for 19 mm ID to a 50 mm length and relatively strong sample solvent. Geometric extrapolation gives approximately 872 µL at 21.2 × 100 mm and 1307 µL at 21.2 × 150 mm. [Phenomenex's Axia page](https://www.phenomenex.com/products/axia-preparative-lc-column) independently illustrates 420 µL DMSO on 21.2 × 50 mm, corresponding to 840 and 1260 µL when extrapolated by length. The application uses rounded lower values of 800 and 1200 µL. These extrapolations are planning choices, not experimentally established maxima.
3. [Phenomenex's June-2025-series technical tip](https://discover.phenomenex.com/preparative-lc-technical-tip-en-0625) explains that a loading study with collected-fraction purity measurements establishes usable loading. Its 1% rule refers to crude mass per stationary-phase mass. That rule is distinct from this application's user-selected first-injection policy of 1% of dictionary reference load.
4. [Waters, 2025-10-17, polar-compound purification study](https://www.waters.com/nextgen/dk/en/library/application-notes/2025/retention-without-compromise-waters-xselect-hss-t3-obd-preparative-column-for-polar-compounds.html) uses a 30 × 150 mm column, a 5000 µL sample loop and at-column dilution for a 2 mL DMSO injection. It supports distinguishing injector capacity from chromatographic volume tolerance; that setup does not establish a 5 mL default for our 21.2 mm columns.

The public evidence does not establish separate universal capacities for all six phases. Equal-size profiles therefore share dimensional defaults; they are not assigned invented phase-specific multipliers. Reference values remain user-maintained without extra mandatory status labels. Geometry and other existing method parameters are unchanged. No at-column-dilution hardware is assumed.

## Planning consequences

At 10 mg/mL, the 800 µL ceiling limits a 100 mm column to 8 mg crude per formal injection, even though its reference mass is 100 mg. With a 0.68 target-yield proxy and a 20 mg target, the passing path is 1 → 8 → 8 → 8 → 4.411765 mg crude (five B injections). At a hypothetical, experimentally achievable 50 mg/mL, the same limits allow 1 → 28.411765 mg (two injections, formal volume 568.235 µL). The application does not automatically change a registered concentration or imply that a compound is soluble at 50 mg/mL.

M4 now includes the initial 1% injection and volume-limited formal injections in its count. M5 and M6 plan from the remaining target, reference load, volume ceiling and unreserved crude. A formal candidate requires its own purity review before its recipe is locked; its actual load remains evidence. Each later production injection starts from dictionary limits, not the preceding manual edit. An explicit overload reduction remains binding. Routine production review stays in M7. The final injection shrinks to the estimated remaining need.

New seeds and missing-profile defaults use this table. Only the exact prior bundled seed is automatically superseded; user-published settings and sample snapshots are retained. For an existing sample, M5 can explicitly adopt the current published load settings when replanning an unsubmitted injection. Completed runs are preserved.
