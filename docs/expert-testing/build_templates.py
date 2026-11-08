"""Generate human-readable inputs and blank review sheets, not test verdicts."""
import csv,json
from pathlib import Path
R=Path(__file__).resolve().parent
cases=[
('H01','必填与数值约束','CCO','','','','Free parent · average MW','分次删除 Salt form；Crude loading amount=0；Target purity=101；Delivery amount=101（crude=100）','不能保存/推进；恢复合法值后可保存'),
('H02','仅 SMILES','CCO','','','','Free parent · average MW','仅填写 SMILES，其余标识留空','结构为乙醇；consistent=true；确认前 REGISTERED'),
('H03','仅名称 / OPSIN','','ethanol','','','Free parent · average MW','其余标识留空；查看 JSON 的 evidence.source','乙醇；来源 syn_chemist / OPSIN；不是仅看到成功就算 OPSIN 通过'),
('H04','仅 CAS','','','64-17-5','','Free parent · average MW','其余标识留空','乙醇；来源 PubChem PUG REST'),
('H05','多输入一致','CCO','ethanol','64-17-5','46.069','Free parent · average MW','全部字段同时填写','所有标识和 MW 均通过；仍需人工确认'),
('H06','仅 MW 不足以识别','','','','46.069','Free parent · average MW','所有结构标识和图片留空','E01；不能确认'),
('H07','结构与名称冲突','CCN','ethanol','','','Free parent · average MW','同时提供乙胺结构与乙醇名称','E01；不能确认'),
('H08','额外的无效 CAS','CCO','','64-17-6','','Free parent · average MW','有效结构也不能覆盖无效 CAS','E01；CAS 校验失败；不能确认'),
('H09','MW 冲突、编辑后重算','CCO','','','180.16','Free parent · average MW','先解析；Back to details 改为 46.069；重新 Resolve & review','先 E01；编辑后旧结果失效；重算后通过'),
('H10','盐型与质量口径','CC[NH3+].[Cl-]','','','81.54','Submitted structure · average MW','Salt form=HCl；再切换 Free parent · average MW 重算；最后 MW=45.085 重算','盐结构口径通过；错误母体口径失败；45.085 母体口径通过；母体 CCN'),
('H11','立体化学冲突','C[C@H](O)C(=O)O','','','','Free parent · average MW','上传 lactic-opposite.png；按图转录 C[C@@H](O)C(=O)O；填写转录理由','各来源单独有效，但异构体不一致；E01；不能确认'),
('H12','同位素保留','[13CH3]CO','','','','Free parent · average MW','解析并确认；与另建 CCO 样品对比','输出保留 13C；分子式/精确质量体现标记；不能等同未标记乙醇'),
('H13','图片单独输入，手工转录','','','','','Free parent · average MW','上传 ethanol.png；转录 CCO 并填写理由；其他标识留空','可解析；保留原图和转录来源；仍需人眼核图；不计为 OCR 准确率'),
('H14','图片转录与结构冲突','CCN','','','','Free parent · average MW','上传 ethanol.png；转录 CCO，填写理由','E01；不能确认'),
('H15','实时 OCR 能力','','','','','Free parent · average MW','上传 ethanol.png；不填转录；先查看 health 中 image_ocr_configured','未配置时阻断并提供手工转录路径；OCR 识别准确性 NOT EVALUATED；已配置时逐项人工比图'),
('H16','图片转录缺理由','','','','','Free parent · average MW','上传 ethanol.png；填转录 CCO；理由留空','不能成功保存/解析，提示缺少理由'),
('H17','混合物与不确定结构','CCO.CCN','','','','Free parent · average MW','分别另建 CC* 和 CC>>CO；三条分别记录','三条都 E01，不能选择最大组分或伪造结构'),
('H18','确认前置与记录锁定','CC(=O)Oc1ccccc1C(=O)O','','','','Free parent · average MW','未勾选/无姓名时分别观察按钮；核图后填真实测试人员姓名并确认；再返回编辑','缺确认条件时按钮禁用；确认后 STRUCTURE_CONFIRMED；原始登记锁定'),
('H19','性质、质量及理论离子','CC(=O)Oc1ccccc1C(=O)O','','','','Free parent · average MW','另建阿司匹林样品，确认后逐项核对；导出 JSON','C9H8O4；MW约180.159；mono_mass约180.042259；TPSA63.60；芳环1；[M+H]+约181.049535'),
('H20','完整估算的审核门槛','O=C(O)c1ccccc1','','','','Free parent · average MW','确认苯甲酸；查看 pKa/logD；审核前后分别保存 JSON；专家同意后才接受估算','有完整估算仍 ready_for_m2=false；合格审核后才 true；不等于 M2 已运行'),
('H21','多位点性质不完整','NCC(=O)O','','','','Free parent · average MW','确认甘氨酸，记录位点、警告和缺失值','多微观位点时 logD 留空并需复核；不能用一组微观 pKa 直接代替宏观常数'),
('H22','永久电荷 / 金属','C[N+](C)(C)C','','','','Free parent · average MW','另建 C[Mg]Br；分别核图后确认，记录性质警告','永久电荷的中性母体离子不应生成；不支持的预测应 E02/partial，不能宣称可交接'),
('H23','性质导入的绑定及溯源','CC(=O)Oc1ccccc1C(=O)O','','','','Free parent · average MW','按手册使用明确标注的合成合同样例，先填错误 parent，再空缺来源，最后完整导入','错误母体/缺来源失败；正确合同可保存并留来源和审核者；仅测流程，不作为科学值'),
('H24','保存、恢复、导出','CCO','','','','Free parent · average MW','保存后刷新；Saved samples 重开；确认并导出；协助者重启同一测试数据库后重开','Sample ID、输入、状态、历史、配置保持；导出字段齐全；不可把新建数据库当丢失数据'),
('H25','两窗口旧版本','CCO','','','','Free parent · average MW','保存并在 A/B 两标签打开同一 ID；A 保存修改；B 保存自己的旧编辑','B 的旧版本被拒绝，要求重载；不能静默覆盖'),
]
headers=['case_id','title','smiles','compound_name','cas','molecular_weight','weight_basis','additional_actions','expected_behavior']
with (R/'manual-case-inputs.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(headers);w.writerows(cases)
columns=['run_id','case_id','source_row_id','sample_id','tester','reviewer','test_datetime','app_and_dependency_hash_manifest','config_version_id','reference_source_and_condition','expected_behavior','actual_behavior','resolver_source','state_before','state_after','functional_verdict','scientific_verdict','reference_qc_verdict','screenshot_path','record_json_path','defect_id','notes']
with (R/'expert-results-template.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=columns);w.writeheader()
 for c in cases:
  w.writerow({'case_id':c[0],'expected_behavior':c[-1],'functional_verdict':'NOT RUN','scientific_verdict':'NOT RUN','reference_qc_verdict':'NOT RUN'})
 for c in ['MC-01','MC-02','MC-03','KW-01','CHI-01','VL-01','SM-02','SMRT-01','SMRT-03']:
  w.writerow({'case_id':c,'functional_verdict':'NOT RUN','scientific_verdict':'NOT RUN','reference_qc_verdict':'NOT RUN','notes':'每个 source_row_id 复制一行；不要仅记一个整体 PASS'})
with (R/'sm-second-review-template.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['source_id','compound','pdf_page','table','water_pka_transcribed','water_footnote_measured_or_estimated','mixed_pka_transcribed','mixed_sd','site_mapping','first_transcriber','second_reviewer','independent_review_date','matches_source','correction','evidence_path'])
 for name in ['sm-monoprotic.json','sm-diprotic.json']:
  for x in json.loads((R.parents[1]/'evaluation/catalog-v0.1/fixtures'/name).read_text()):w.writerow([x['id'],x['name'],x['page'],x['table'],'','','','','','','','','','',''])
from rdkit import Chem
from rdkit.Chem import Draw
for name,smi in [('ethanol','CCO'),('lactic-opposite','C[C@@H](O)C(=O)O')]:
 Draw.MolToImage(Chem.MolFromSmiles(smi),size=(500,300)).save(R/f'{name}.png')
print('Created 25 manual cases, 34 blank result rows, 66 blank source-review rows and 2 known-structure images.')
