# Instrument A UV detector amendment

Confirmed 24 November 2026. Instrument A has UV detection only. “Largest peak” means largest integrated peak area returned by the instrument, not peak height. The wavelength defaults to 254 nm and is editable at initialization and again on “Review the method to send” before the first submission of each experimental round. The selected wavelength is frozen into the submitted method and retained in results, subsequent trials and exports. The application compares reported areas; it does not integrate chromatograms. Missing channels, invalid areas, tied maxima and absent peaks must not become an arbitrary target assignment. Main-peak assignment is a presumed target, not chemical identity confirmation.

## SOP replacement specification

Apply to SOP v0.1 -3: scope/core principle, instrument routing in steps 1–3, §4 introduction and §4.1, §4.3 F4, §4.4 F5, §4.6, §5.7, §7 and Appendices C–F. A is LC-UV. Replace EIC matching and UV–MS delay with the selected-wavelength largest-area rule. F4 retains one bounded injection adjustment then manual review; no implicit channel switch. F5 permits one UV wash diagnosis; absent UV cannot establish absence of target or an MS-specific cause. Remove A's ESI scan configuration and UV–EIC pairing requirement. Do not assume a DAD or simultaneous channels. Describe §5.7 content as presumed-target UV area fraction, a proxy.

## System specification replacement

§7.3: A methods carry `detection.uv_nm: [254]` and `target_basis: largest_uv_area`; each returned peak supplies its integrated `area`. A does not require targets, EIC, MS confirmation or UV–MS delay. Align §4 PeakTable, §9 fixtures and §11 open questions. Instrument B MS collection and M1 target-ion calculations remain unchanged.

## Compatibility and scope

New A sessions use UV-only rules. Stored sessions and requests without the new detection marker retain legacy interpretation for audit/replay. Legacy request fields remain accepted but are not used to assign peaks in new UV-only rounds. The app input bounds 190–400 nm are validation limits, not a claim about installed detector capability. The original Word files have not been rewritten; this amendment records their required revisions. The Markdown MVP PRD and in-app Help are updated.

The method review and completed-run summaries display UV wavelength alongside flow and temperature. Submission persists the edited wavelength in both the current and screening method snapshots before dispatch. Wavelength is read-only after the first run in the round; changing it requires a new round so focused verification cannot silently reuse a peak assignment made at a different wavelength. Real instrument execution remains adapter integration work; the method payload already includes detection.uv_nm.
