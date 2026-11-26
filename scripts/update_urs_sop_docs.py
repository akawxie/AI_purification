"""Apply the approved M5-M7 load and mass policy to the URS and SOP DOCX files."""
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parents[1]
URS=ROOT/'Chromatography Purification Decision System — System Specification (v0.1).docx'
SOP=ROOT/'自动化色谱分离方法决策循环 SOP（v0.1）-3.docx'


def set_paragraph(document, index, text):
    paragraph=document.paragraphs[index]
    paragraph.text=text
    return paragraph


def set_cell(table, row, column, text):
    cell=table.rows[row].cells[column]
    first=cell.paragraphs[0]
    first.text=text
    for extra in cell.paragraphs[1:]:
        extra._element.getparent().remove(extra._element)


def ensure_cjk_font(document):
    """Use an installed CJK face instead of a theme font missing on this host."""
    for style in document.styles:
        rpr=style.element.get_or_add_rPr()
        fonts=rpr.find(qn('w:rFonts'))
        if fonts is None:
            fonts=OxmlElement('w:rFonts');rpr.insert(0,fonts)
        fonts.set(qn('w:eastAsia'),'STHeiti')
        fonts.attrib.pop(qn('w:eastAsiaTheme'),None)
    for fonts in document.element.xpath('//w:rFonts'):
        fonts.set(qn('w:eastAsia'),'STHeiti')
        fonts.attrib.pop(qn('w:eastAsiaTheme'),None)


def math_run(value):
    run=OxmlElement('m:r');text=OxmlElement('m:t');text.text=value;run.append(text);return run


def sub(base, index):
    result=OxmlElement('m:sSub')
    for tag,value in [('m:e',base),('m:sub',index)]:
        item=OxmlElement(tag);item.append(math_run(value));result.append(item)
    return result


def frac(numerator, denominator):
    result=OxmlElement('m:f')
    for tag,items in [('m:num',numerator),('m:den',denominator)]:
        item=OxmlElement(tag)
        for child in items:item.append(child)
        result.append(item)
    return result


def equation(document,index,items):
    paragraph=document.paragraphs[index];paragraph.clear()
    result=OxmlElement('m:oMath')
    for item in items:result.append(item)
    paragraph._p.append(result)


def update_urs():
    doc=Document(URS)
    set_paragraph(doc,1,'Nov 26, 2026 · @Wenjun Xie')
    set_paragraph(doc,13,'M2 and M4 are pure calculations with no instrument or database access. M3, M5, M6 and M7 keep their calculation and verdict logic in pure functions; the orchestrator persists evidence, updates the ledger and submits instrument work. This separates replayable decisions from instrument control.')
    set_paragraph(doc,22,'Rule and source entries retain their existing status tags. User-maintained preparative dimensions, reference load and injection-volume limit do not require additional status labels.')
    set_paragraph(doc,45,'''{
  "request_id": "9a2e…",
  "sample_id": "S-2026-0012",
  "run_kind": "qualification_production",
  "injection_no": 1,
  "sample": {"position": "B-01", "conc_mg_mL": 50, "injection_mL": 0.02, "load_mg": 1.0},
  "method": {"…": "Method: prep column 21.2 × 100 mm, 32 mL/min, with isocratic hold"},
  "collection": {
    "trigger": "ms_target_ion",
    "targets": [{"adduct": "[M+H]+", "mz": 215.5}],
    "mz_window": 0.5,
    "intensity_threshold": null,
    "require_uv": false,
    "uv_nm": 254,
    "tube_volume_mL": 5,
    "rack": "R1"
  },
  "callback_url": "https://app.local/api/callbacks/runs"
}''')
    set_paragraph(doc,46,'run_kind: qualification_production for the first B injection at 1% of the dictionary reference; production for the formal candidate and subsequent repeats. The formal candidate passes its own C purity review in M6 before recipe locking in M7. Routine production reviews stay in M7; optimization returns to M6. Each production injection starts from saved dictionary reference and volume limits, remaining target need and available crude. A manual volume edit applies only to its current injection, not future runs; an explicit reviewed overload ceiling remains binding. The final recommendation shrinks to remaining target need; this does not set the editable hard maximum. The shared hard maximum uses dictionary reference mass, configured injection volume, unreserved crude, declared vial volume and explicit reviewed overload ceilings. A reasoned edit may exceed the recommendation within that maximum. Accepted mass counts in full; reaching or exceeding the goal stops further production planning. Replanning cannot erase an overload ceiling. Per-run accounting shows actual saved B request volumes, expected and accepted mass, and cumulative accepted mass, without capping totals to the goal. Seed defaults are 100 mg / 800 µL for 100 mm columns and 150 mg / 1200 µL for the 150 mm column, inferred for small-molecule RP purification from manufacturer guidance (see Help). Limits are editable in the dictionary or for an unsubmitted M5 plan with a reason. Explicit dictionary adoption never rewrites completed runs. A defaults to 5 µL and is editable before submission. User-maintained prep fields need no mandatory status labels.')
    set_paragraph(doc,66,'Delivery report: pooled tube identities and source purity evidence, low-confidence estimated target mass and its basis, final measured pooled dry mass, variance from estimate, drying method and salt form.')

    modules=doc.tables[0]
    set_cell(modules,6,2,'Decision engine + low-confidence mass estimate')
    set_cell(modules,7,2,'Method lock, target-aware scheduling and delivered-mass record')

    contracts=doc.tables[1]
    set_cell(contracts,5,1,'Prep method, target m/z list, purity method, user-maintained prep reference load and volume limit, registered concentration and remaining delivery target')
    set_cell(contracts,5,2,'First qualification-production load at 1% of dictionary reference; Instrument B Fraction list; Instrument C purity and verdict per tube')
    set_cell(contracts,6,1,"This round's Fraction verdicts and chromatographic evidence, actual injection volume, M4 target-content and recovery assumptions, qualified ledger and history")
    set_cell(contracts,6,2,'Low-confidence target-mass estimate and allocation trace; accepted fractions added to delivery; next action: plan formal production load / lock recipe with actual formal-load evidence / repeat / adjust load or collection / return to M3 / escalate')
    set_cell(contracts,7,1,'Locked recipe, dictionary load/volume limits, actual qualification-load evidence, explicit overload ceiling if any, estimated remaining delivery mass, unreserved crude, stability')
    set_cell(contracts,7,2,'Target-aware production Runs and Fractions, pooling list, estimated pooled mass, drying method, final measured dry mass and estimate variance')

    entities=doc.tables[2]
    set_cell(entities,9,1,'fraction_id, run_id, rack, position, t_start_min, t_end_min, volume_mL, trigger{mz, intensity}, purity_run_id, purity_pct, tailing, height_mAU, verdict, estimated_target_mg, mass_confidence, merge_batch_id')
    set_cell(entities,9,2,'One collected tube; estimated_target_mg is a low-confidence planning value, not a weighing record')
    set_cell(entities,12,1,'batch_id, sample_id, fraction_ids[], estimated_mg, mass_confidence, dry_method(rotovap / lyophilize), final_mg, variance_vs_estimate_mg, delivered_at')
    set_cell(entities,12,2,'Pooling and delivery; final_mg is the first physical mass record in the unattended workflow')

    states=doc.tables[3]
    set_cell(states,11,1,'Accepted initial review plans a formal candidate; accepted formal-load purity review allows locking the recipe with actual load retained as evidence')
    set_cell(states,11,2,'EVALUATING / PRODUCTION')
    set_cell(states,13,1,'Cumulative accepted estimated target mass ≥ delivery mass')

    tasks=doc.tables[7]
    set_cell(tasks,5,3,'Pooled tube identities and vessel; estimated mass retained as planning evidence')
    set_cell(tasks,6,3,'Drying method and one final measured pooled mass')
    doc.save(URS)


def update_sop():
    doc=Document(SOP)
    set_paragraph(doc,1,'Nov 26, 2026 · @Wenjun Xie')
    set_paragraph(doc,18,"MS 引导制备与馏分纯度复测：仪器 B 首针按字典中制备柱参考单针载量的 1% 运行；按目标离子收集并在 C 测各管纯度，合格产物计入交付。")
    set_paragraph(doc,17,'分析 → 制备方法转换：同填料制备柱，换算流速和梯度；参考载量读取制备柱字典。')
    set_paragraph(doc,69,"仪器 A 初始进样体积默认 5 µL，每次提交前可编辑；实际体积随运行请求保存。制备 B 的参考单针载量直接从 method dictionary 读取，不使用假定的分析柱容量。首轮同时收集和检测，合格组分从首轮计入交付。")
    set_paragraph(doc,71,'合格的分析方法向制备柱转移时，换算流速和梯度；参考载量直接读取用户维护的制备柱字典。')
    set_paragraph(doc,77,'5.3 制备柱参考单针载量')
    set_paragraph(doc,78,'参考载量以总粗品 mg 表示，由用户维护在 method dictionary 中。')
    set_paragraph(doc,79,'不从分析柱假定容量或仪器 A 实际进样质量推算制备柱容量。')
    set_paragraph(doc,80,'首次 B 载量取参考值的 1%，并检查样品和进样体积限制。')
    set_paragraph(doc,81,'进样体积（mL）等于本针粗品质量（mg）除以登记浓度（mg/mL）。')
    set_paragraph(doc,94,'5.7 制备针数与所需粗品估算【建议新增】')
    set_paragraph(doc,95,'所需粗品 = 交付量 ÷（目标物含量 × 回收率）。预计总针数 = 1 + ceil［max（0，所需粗品 − 首针粗品）÷ min（字典参考载量，体积上限 × 浓度）］；假设每针通过，含首针 1% 进样。')
    set_paragraph(doc,96,'目标物含量按粗筛 UV 面积百分比估算；回收率默认 80%。参考针数只作计划。第一针 B 取参考载量的 1%；首针通过后规划正式针。正式针通过自身纯度审核后锁定方法，实际载量保留为证据。后续每针重新按字典参考载量、进样体积上限、剩余目标与粗品规划，末针推荐量按需缩小。剩余目标只影响推荐量，不限制手动输入上限；硬上限取字典参考载量、进样体积上限、剩余粗品、小瓶体积及明确过载审核上限的最小值。填写原因后可在上限内调高，超出目标的合格估算量完整记账，达到或超过目标停止追加生产。手动改量仅对本针有效；重新规划也保留过载上限。粗品不足停止并报 E09。')
    set_paragraph(doc,100,"6.1 制备柱字典载量与首次进样")
    set_paragraph(doc,101,"用户在 method dictionary 维护每根制备柱的规格、参考单针载量（mg 总粗品）和允许进样体积（µL），无需额外状态标记。首次计划载量为参考值的 1%；实际取该值、剩余粗品、进样体积上限乘登记浓度和剩余目标所需粗品量的最小值。默认参考值：100 mm 柱为 100 mg / 800 µL，150 mm 柱为 150 mg / 1200 µL；由厂家公开资料推算为小分子反相起点（依据见 Help），并非各固定相的实测满载量，可在字典中维护；M5 对尚未提交的首针或生产针也可填写样品专用上限，或显式采用最新字典。变更须填写原因并确认；旧的未提交计划标为被替代，已完成运行不改写。首针通过后，正式针取剩余目标所需粗品、字典参考值、体积上限乘浓度、剩余粗品的最小值。小瓶实际体积须覆盖进样；取消风险评分档位。")
    set_paragraph(doc,109,'合格管保持在原收集架中并进入待合并清单；全部结果交第六步评价。运行期间不要求逐管干燥称重。')
    set_paragraph(doc,112,'App 根据登记总物质浓度、实际提交给 B 的体积、M4 的目标 UV 比例和回收率生成低置信度估算，按通过管体积与归一化最终 C 响应及纯度分配。无需填写各管 recovered mass。M6 审核初次和正式资格确认；通过后进入 M7 锁定方法。常规生产结果审核与下一针规划均留在 M7，优化诊断才返回 M6。逐针台账列出实际 B 进样体积、粗品质量、预期与计入量、累计量。累计使用原始精度求和，不按交付目标截断。B 体积、收集管体积与 C 检测进样量须区分。')
    set_paragraph(doc,115,'锁定方法后，M7 每针重新按字典限制和剩余目标规划制备并审核纯度。手动改变本针体积不影响下一针默认值。通过管的低置信度估算量累计达到交付量时停止，合并后去溶剂；最终汇集干燥物称重是本流程的第一条真实质量记录。')
    set_paragraph(doc,117,'确定上样量：首针取参考载量的 1%，受体积、目标与样品限制。正式针通过自身纯度审核后锁定方法并保留实际载量证据。每一生产针重新取字典参考载量、体积上限乘浓度、剩余目标所需粗品与剩余粗品的最小值；不继承上一针手动减量。末针推荐量可缩小且无最低量强制抬高。剩余目标不作为手动输入硬上限；硬上限统一按字典载量、体积、剩余粗品、小瓶体积及过载审核限制计算。填写原因后可在上限内增量，合格估算质量完整累计；达标即停止追加。过载时当前量减半并重新确认，重新规划也须保留该审核上限。')
    set_paragraph(doc,118,'锁定方法：记录柱、流动相、流速、梯度、等度保持、MS 触发 m/z 与阈值、资格确认的实际载量，生成方法编号。方法和收集参数保持锁定；资格确认载量作为历史证据，不自动成为永久生产上限。生产量按已保存字典和剩余需求逐针重算；明确的过载上限除外。')
    set_paragraph(doc,119,'重复制备：每针 MS 触发收集的每一管都在仪器 C 测纯度【原文】；App 按低置信度估算的合格量和剩余交付目标计算下一针，达到交付量即停止。RT 漂移明显或连续 2 针无合格管 → 暂停，报 E12，转人工【待优化】。')
    set_paragraph(doc,120,'合并：只合并判定为“合格”的管；合并后一般不再复测，因为每管都已测过【原文】。“次级馏分”和“无法判定”的管单独存放。合并前使用逐管低置信度估算判断是否达到目标，不要求逐管物理干燥。')
    set_paragraph(doc,121,'去溶剂与交付：热稳定的样品旋蒸，热不稳定的冻干【原文】（按登记的稳定性自动选择）；只对最终汇集干燥物称重，记录其与计划估算的偏差，并连同各管纯度图交付客户。最终干质量须达到登记交付量，但不以低置信度估算值作为上限。酸性线得到的是 TFA 盐；若登记要求游离碱或其他盐型，需要额外的盐型转换【建议新增】。')

    variables=doc.tables[10]
    set_cell(variables,5,3,'由实际进样体积与浓度记录')
    set_cell(variables,5,4,'用户维护字典参考值；不从分析柱换算')
    loading=doc.tables[12]
    set_cell(loading,1,0,'首针进入条件')
    set_cell(loading,1,1,'M4 计划就绪且有正的可用样品；无 2 倍满载条件')
    set_cell(loading,1,2,'体积、目标与物料检查')
    set_cell(loading,2,1,'首针推荐为字典参考载量的 1%，按目标需求缩小；允许上限按字典、体积、物料及过载审核计算')
    set_cell(loading,2,2,'固定首针计划比例')
    set_cell(loading,3,0,'可用样品较少时')
    set_cell(loading,3,1,'减小首针，不直接按参考满载上样')
    set_cell(loading,3,2,'无最低载量强制抬高')
    worked=doc.tables[11]
    set_cell(worked,6,0,'参考单针载量（字典示例）')
    set_cell(worked,6,1,'100 mg；首针 1 mg')
    set_cell(worked,6,2,'150 mg；首针 1.5 mg')
    decisions=doc.tables[16]
    set_cell(decisions,1,0,'通过管估算量达到本针预期')
    set_cell(decisions,1,1,'低置信度计划估算与纯度证据均已审核')
    set_cell(decisions,1,2,'首针通过后规划正式载量；正式针通过后锁定方法并保留实际载量证据；每针按字典重算；达到目标则合并')
    set_cell(decisions,6,0,'通过管存在但低回收诊断成立')
    set_cell(decisions,6,1,'计划估算与触发、延迟或溶解度证据不一致')
    set_cell(decisions,6,2,'该轮不计入合格量；检查 6.2 参数后重试')

    params=doc.tables[20]
    screening=doc.tables[19]
    set_cell(screening,5,1,'默认 1 mg/mL，5 µL；每次提交前可编辑体积')
    set_cell(screening,5,2,'实际浓度与进样体积随运行请求保存；峰高判据须结合实际进样审阅')
    set_cell(params,13,0,'仪器 A 初始进样体积')
    set_cell(params,13,1,'默认 5 µL，每次提交前可编辑')
    set_cell(params,13,2,'4.6')
    set_cell(params,13,3,'随运行请求记录实际值')
    set_cell(params,15,0,'制备柱参考单针载量')
    set_cell(params,15,1,'用户在 method dictionary 维护，单位 mg 总粗品')
    set_cell(params,15,2,'6.1')
    set_cell(params,15,3,'用户维护，无额外状态标记')
    set_cell(params,16,0,'首次进样比例')
    set_cell(params,16,1,'参考单针载量的 1%')
    set_cell(params,16,2,'6.1')
    set_cell(params,16,3,'固定首针计划比例；非永久生产上限')
    # Preserve editable Word math rather than shipping raw LaTeX commands.
    equation(doc,63,[sub('%B','e'),math_run(' ≈ '),sub('%B','0'),math_run(' + Δ%B × '),
        frac([sub('t','R'),math_run(' − '),sub('t','0'),math_run(' − '),sub('t','D')],[sub('t','G')])])
    equation(doc,76,[sub('F','prep'),math_run(' = '),sub('F','ana'),math_run(' × ('),
        frac([sub('ID','prep')],[sub('ID','ana')]),math_run(')²')])
    equation(doc,85,[sub('V','c'),math_run(' = π (ID/2)² L ε;  '),sub('t','G,prep'),math_run(' = '),
        sub('t','G,ana'),math_run(' × '),frac([frac([sub('V','c,prep')],[sub('F','prep')])],
        [frac([sub('V','c,ana')],[sub('F','ana')])])])
    equation(doc,87,[sub('t','G,prep'),math_run(' = '),sub('t','G,ana'),math_run(' × '),
        frac([sub('L','prep')],[sub('L','ana')])])
    equation(doc,92,[sub('t','hold'),math_run(' = '),frac([sub('V','D,ana')],[sub('V','c,ana')]),
        math_run(' × '),frac([sub('V','c,prep')],[sub('F','prep')]),math_run(' − '),
        frac([sub('V','D,prep')],[sub('F','prep')])])
    ensure_cjk_font(doc)
    doc.save(SOP)


if __name__=='__main__':
    update_urs()
    update_sop()
