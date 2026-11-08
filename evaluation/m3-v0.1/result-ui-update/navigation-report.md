# M3 navigation and scenario update

2026-11-08. Browser read-only verification used an already completed aspirin sample: history reopened M3 in the main workflow; peak tables were visible; Review M4 handoff opened the gated summary; Back returned to M3. No new run or sample mutation was performed. Screenshot: handoff.png.

JavaScript syntax and renderer checks passed. Full Python suite recorded separately in navigation-pytest.txt. Full scenario fixture tests are in test_m3.py. Main-screen M3 preserves returned peak tables and each existing scenario's decision behavior. The M4 screen is a handoff review, not the M4 calculation implementation.

Manual follow-up: verify all screening scenarios, no-result/failure messages, relevant wash/verification subsets, disabled M4 on failure, back navigation to M2, and history reload. Advanced timing defaults remain explicitly synthetic.
