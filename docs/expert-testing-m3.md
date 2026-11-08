> Method display correction (2026-11-08): Show the tested method once with its result. Before any result exists, show the condition to run. After a verdict requests another run, show a separate next-run section; repeat full column/mobile-phase details only if those hardware/phase settings change. Reinjection and gradient-only changes show a compact difference. A passed terminal result has no duplicate current-method card. Manual regression: successful run → one card; changed column → labelled tested/next cards; reinjection → one card plus changed injection volume; pending next run → prior result remains explicitly labelled.

> Method dictionary and mock restart update (2026-11-08): M2/M3 method displays spell out column names; M3 shows column dimensions, particles, mobile-phase A/B composition, pH, flow and temperature from the sample's bound configuration. Method dictionary beside Rule configuration provides editable tables and publishes a new version for future samples only. Existing samples and mock restarts retain their original version. Changes do not install columns or validate solvent recipes.

> M3's Restart mock from saved M2 condition button is available only when no run is pending. It archives the previous session, preserves M1/M2 and timing, resets condition/retry counters, and removes M4 readiness. Select another mock scenario and submit normally. Previous runs remain in exports and audit decisions.

> Rs explanation: initial screening checks RT/tailing/height. After that passes, Rs governs whether focused-gradient verification is required; Rs below 1.5 does not permit immediate M4 handoff. Missing Rs uses the SOP nearby-UV-peak check for skipping verification. Verification itself requires reported Rs.

> Latest M3 UI update (2026-11-08): M3 is now a main-workflow page, not a modal. Back returns to M2; sidebar navigation remains available. A passed M3 enables Review M4 handoff, which displays the analytical method and explicitly states that M4 scaling is not implemented. This view does not submit Instrument B or alter workflow state. Reload/history reopen existing M3 work. The full scenario selector is restored for screening/reinjection, with relevant subsets for wash/focused verification. Peak tables and EIC remain visible for every returned result; errors/no-peak cases explicitly show absent data. Timing inputs are under Advanced · Instrument and column timing, with definitions and effects. Mock timing is not calibration.

> M3 result UI update (2026-11-08): The normal mock UI now offers two explicit choices—Passing result and Failing result—with no preselection. Screening failure uses RT=0.50 min; passing screening uses RT=1.20 min, USP tailing=1.10, height=800 mAU. After polling, UV254/UV220 peak tables, target identity, EIC and rule limits appear above the gradient. Failure blocks M4 and does not generate a focused gradient. For focused verification the failing fixture uses Rs=0.9; a failed wash has no target. Detailed diagnostic scenarios remain available through the mock API for the existing expert test cases.

# M3 人工测试说明

日期：2026-11-08。测试对象为模拟仪器与软件决策，不执行真实 HPLC。请将“软件规则通过”与“实验色谱性能”分开记录；后者本版本未验证。

## 环境与操作

1. 使用独立数据库：在项目目录运行 `PURIFICATION_DATA_DIR=/tmp/purification-m3-expert .venv/bin/uvicorn purification.main:app --host 127.0.0.1 --port 8786`。不要在真实样本上制造模拟运行。打开 http://127.0.0.1:8786/ 。
2. 新建 aspirin 示例，解析一致后计算性质；第3步审核并勾选接受估算。第4步保存首条件。进入 Continue to M3 · mock Instrument A。
3. 初始化时保留模拟时序 t0=0.28 min、dwell=0.15 mL、UV–MS delay=0.02 min。记录这些是模拟输入，并非测量值。
4. 先不勾选“Solution prepared / Vial loaded”，点击提交：必须阻断，不能有新运行。再填写位置 P1-A1、1 mg/mL、1 mL，勾选两项，选择场景并提交。
5. 点击检查状态；不足3秒时可显示 queued/running/processing，之后 completed 并自动评价。记录样本ID、run_id、条件计数、规则、下一步、截图及导出文件。后续每针都重新确认准备/装载。已提交不能再次创建同一针；重复检查终态不能重复增加决定或次数。

## 场景表（每条从新样本开始，除非明确连续运行）

|用例|输入场景|预期|
|---|---|---|
|A01|pass|C01/M01，直接 PREP_PLANNED；41.9%B估算洗脱、31.9–51.9%B窗口、5.6min斜坡|
|A02|early → pass|F1 换 C02/M01，条件计数2，然后成功|
|A03|early → early|aspirin 无强碱性位点；C02 仍早出峰则 E05|
|A04|late → late → late|C01→C04→C03；两种晚出峰备选均失败，E06|
|A05|tailing|aspirin 的 C-b 无既定候选；M3_NO_CANDIDATE 转人工，不能随意选柱|
|A06|fronting → pass|一次半体积重进样，screen_attempts仍1|
|A07|weak_uv → weak_uv|一次2倍体积；UV220仍弱则 E04|
|A08|saturated → saturated|一次半体积；仍饱和则 M3_SATURATION（提议上限）|
|A09|no_peak → no_peak|一次95%B保持3min冲洗，仍无峰 E07；条件计数1|
|A10|no_peak → pass|冲洗出现目标，按 F2 改下一条件；不把冲洗当粗筛通过|
|A11|void_peak|按早出峰 F1|
|A12|ms_only → ms_only|按弱UV，一次重进样后 E04|
|A13|poor_resolution → pass|FOCUSING，验证通过 PREP_PLANNED；不增加条件计数|
|A14|poor_resolution → poor_resolution → pass|一次斜率减半，11.2min窗口；第三针通过|
|A15|poor_resolution 连续3针|减半仍失败，取兼容候选；aspirin 无候选则转人工|
|A16|no_rs|无邻近峰则允许跳过验证，仍计算聚焦梯度|
|A17|ambiguous|EIC/UV配对不唯一，M3_DATA_REVIEW|
|A18|instrument_failure / cancelled|I-001 / I-CANCELLED，不作为化学条件失败计数|

## API 与持久化复核

在 /docs 或按 docs/M3-instrument-A.md 请求样例测试网关。同一 request_id/同一正文返回同一 run_id；换正文返回409；length_mm=100或非递增梯度返回422。合法但未安装column_id产生I-002。每阶段状态属于同一run_id。重启服务后原请求仍指向原运行。

导出检查：m3.rules、timing、config_id、property_set_id、method、runs、last_run、last_decision 都存在；所有模拟数据有明确标记。准备和装载的 Task 确认早于 SUBMIT_MOCK_A 决定。当前确认身份来自 local-os，非网页登录认证。历史Task为追加事件，早期pending记录保留，后续confirmed证明已确认。

重复计算测试见 backend/tests/test_m3.py；执行 `.venv/bin/python -m pytest -q`。断点恢复自动测试模拟“网关已受理但进程中断”，再次poll只能恢复同一运行。手工审查结果请记录到 evaluation/m3-v0.1/manual-results-template.csv，填写PASS/FAIL/BLOCKED、实际结果、证据路径及执行人。该模板目前未由独立专家执行。
