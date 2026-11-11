# M3 人工测试说明

日期：2026-11-08。测试对象为模拟仪器与软件决策，不执行真实 HPLC。请将“软件规则通过”与“实验色谱性能”分开记录；后者本版本未验证。

## 环境与操作

1. 使用独立数据库：在项目目录运行 `PURIFICATION_DATA_DIR=/tmp/purification-m3-expert .venv/bin/uvicorn purification.main:app --host 127.0.0.1 --port 8786`。不要在真实样本上制造模拟运行。打开 http://127.0.0.1:8786/ 。
2. 新建 aspirin 示例，解析一致后计算性质；第3步审核并勾选接受估算。第4步保存首条件。进入 Continue to M3 · mock Instrument A。
3. 初始化时保留模拟时序 t0=0.28 min、dwell=0.15 mL、UV–MS delay=0.02 min。记录这些是模拟输入，并非测量值。
4. 先检查 Recommended method：只能有一张条件卡，核对柱名/尺寸、流动相 A/B、pH、流速、温度及进样体积。先选择场景但不勾选“Solution prepared / Vial loaded”，点击提交：必须阻断，不能有新运行。再填写位置 P1-A1、1 mg/mL、1 mL，勾选两项，点击 Send recommended method & run simulation。
5. 不要再点击任何检查按钮。页面应自动显示 Method sent to Instrument A，约3–5秒后显示 Completed run and decision、该次运行的 Method used for this result、UV254/UV220 峰表与判定。正常通过只能有一张完整条件卡。记录样本ID、run_id、条件计数、规则、下一步、截图及导出文件。
6. 失败后，在结果页看到旧运行的实际条件和 Next action 推荐摘要。点击 Review & run this recommendation →，才进入新条件的准备页；此页应显示新条件，不能混入旧峰表。可点击 Review previous result and decision 返回核对。后续每针都重新选择场景并确认准备/装载。
7. 重载/离开再进入 M3，应恢复同一 pending run 并自动读取；不能产生新 run_id。断网后恢复，应自动重试状态读取，不重新进样。终态重载不能重复追加评价。
8. 通过后 Review M4 handoff 可用；失败、等待或验证未通过时不可用。成功后可点击 Restart mock from saved M2 condition，再选失败场景；M1/M2不重做，M4锁定，旧证据仍保留。

## 必测的条件对应关系

先用 early → pass 连续两针：第一针 C01/M01 返回 RT=0.50，F1 推荐 C02/M01；第一针结果只能标为 C01。进入推荐准备页核对 C02；提交后等待页、第二针结果页、导出 last_run.request.method 和 last_run.result.executed_method 必须全为 C02，第二针 RT=1.20，允许 M4。两针 run_id 必须不同。任何把旧 C01 结果标为 C02、同页重复完整条件卡、需要手动点击状态按钮的情况均判 FAIL。

再用 poor_resolution → pass 验证：下一针柱/流动相可能相同，但梯度应从 screening 换成 focused_verify；检查导出中的 gradient 与该次推荐完全一致。不能只比较 C/M 编号。

## 场景表（每条先 Restart mock，除非明确连续运行）

|用例|输入场景|预期|
|---|---|---|
|A01|pass|C01/M01，直接 PREP_PLANNED；41.9%B估算洗脱、21.9–51.9%B窗口、8.4min斜坡|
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
|A14|poor_resolution → poor_resolution → pass|一次斜率减半，16.8min窗口；第三针通过|
|A15|poor_resolution 连续3针|减半仍失败，取兼容候选；aspirin 无候选则转人工|
|A16|no_rs|无邻近峰则允许跳过验证，仍计算聚焦梯度|
|A17|ambiguous|EIC/UV配对不唯一，M3_DATA_REVIEW|
|A18|instrument_failure / cancelled|I-001 / I-CANCELLED，不作为化学条件失败计数|

## API 与持久化复核

在 /docs 或按 docs/M3-instrument-A.md 请求样例测试网关。同一 request_id/同一正文返回同一 run_id；换正文返回409；length_mm=100或非递增梯度返回422。合法但未安装column_id产生I-002。每阶段状态属于同一run_id。重启服务后原请求仍指向原运行。

导出检查：m3.rules、timing、config_id、property_set_id、method、runs、last_run、last_decision 都存在；所有模拟数据有明确标记。准备和装载的 Task 确认早于 SUBMIT_MOCK_A 决定。当前确认身份来自 local-os，非网页登录认证。历史Task为追加事件，早期pending记录保留，后续confirmed证明已确认。

重复计算测试见 backend/tests/test_m3.py；执行 `.venv/bin/python -m pytest -q`。断点恢复自动测试模拟“网关已受理但进程中断”，再次poll只能恢复同一运行。手工审查结果请记录到 evaluation/m3-v0.1/manual-results-template.csv，填写PASS/FAIL/BLOCKED、实际结果、证据路径及执行人。该模板目前未由独立专家执行。


## 新增：试验记录与 M2 导航（2026-11-08）

1. 第4步 M2 保存首条件后，右下角应显示 Continue to M3 →；点击必须进入 M3，不应下载 JSON，也不应自动进样。尚未保存时仍是 Save first-condition decision；无可用条件并升级人工处理时不能进入 M3。
2. M3 初始化后，滚到页面末尾：M3 trial history 应有一条 Recommended · not run，结果为 Not run。提交后同一推荐显示 In progress / Awaiting instrument result，不能重复增加一条未运行记录。
3. 连续 early → pass：记录应按顺序保留 C01/M01 的 RT=0.50/F1 和 C02/M01 的 RT=1.20/通过。中间失败后、尚未发送 C02 时应有单独的 C02 未运行行。核对每行 run_id 对应导出中的结果。
4. 展开 Method details，核对柱尺寸、流速、温度、A/B 配方及梯度；聚焦验证/重进样即使柱号相同，也必须以不同运行记录保留梯度/进样量。
5. Restart mock 后，旧行标注 archived，新会话有新的未运行推荐，M4仍须重新通过。刷新后记录不丢失、不重复。
6. 仪器失败、取消、无目标峰及方法不匹配不能显示为通过；不匹配的响应不得替换原始推荐方法或被当作有效测量。历史通过记录不能解锁当前未通过的会话。

自动化与浏览器复测证据：[trial-history-update/report.md](../evaluation/m3-v0.1/trial-history-update/report.md)。
