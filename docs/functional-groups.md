# M1 特色官能团分析

2026-11-07：在 M1 第3步的 Target ions 下增加第04节 Characteristic functional groups，展示规则名称和匹配数量。仅用于后续分析，不参与 M2 线路、风险、候选柱或门禁计算。

直接复用 syn_chemist/backend/app/pipeline/verify.py 中的 detect_functional_groups 和 FUNCTIONAL_GROUPS，不复制或改动上游规则。基于已确认、脱盐后的游离母体，与 M1 性质计算使用相同结构。结果保存于 PropertySet.functional_group_analysis，并随样本 JSON 导出；包含源函数、规则 SHA256、RDKit 版本、母体 SMILES、groups 和 used_for_condition_selection=false。

计数为上游 RDKit GetSubstructMatches 的唯一子结构匹配数。类别可能重叠，不能求和作为独立官能团总数。特别是上游 ketone 模式较宽，可匹配酸、酯等羰基，也可在单个羰基周围产生多个匹配。这里忠实保留上游行为并在界面提示，不宣称它是严格互斥的化学分类。上游 severity 不作为本应用的实验风险判定。当前26条规则不覆盖全部官能团；无命中不等于分子没有官能团。

历史 PropertySet 不回写、不静默重算；页面提示该记录未包含此分析。如需生成，请新建样本并完成结构确认。新版样本导入外部 pKa/logD 时保留已计算的官能团分析。

## 人工复测

1. 在隔离测试环境新建样本，仅填 SMILES OCCO（乙二醇），完成结构核对和确认。
2. 在第3步 Target ions 下确认第04节出现 alcohol，匹配数为2。
3. 导出记录，核对 properties.functional_group_analysis 的母体、规则来源、SHA256、RDKit版本及 groups 与页面一致。
4. 新建 CC（乙烷），确认显示规则库无命中，且明确说明不代表没有官能团。
5. 新建 Nc1ccccc1（苯胺），确认 primary amine 和 aniline 可以同时出现；不能将两者相加解释为两个独立胺基。
6. 打开新增功能前的历史记录，确认显示未计算提示，原始记录不被改写。
7. 完成性质审核后进入 M2，核对仍按原 pKa/logD/TPSA/稳定性规则选择；本节无可改变条件的控制项。

记录执行人、日期、样本ID、规则SHA256、截图和导出路径；实际/预期不符标记失败。独立专家人工复测尚未执行。

自动化覆盖：上游结果一致性、乙二醇计数、空结果、来源指纹，以及添加分析字段后 M2 决策不变。测试文件 backend/tests/test_functional_groups.py。
