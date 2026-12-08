---
name: site-visa-claim-audit
display_name: "现场签证与考勤反虚报审计"
version: "1.0.0"
description: 商务造价与劳资实名制跨界穿透审计：面向建设单位（甲方）与施工总承包单位，将分包申报的现场零星用工签证单、设计变更计日工或停工窝工索赔清单，与实名制门禁考勤流水、花名册岗位类别（剔除管理与监理岗）、班组晨会视觉核点人数及 bSDD 标准建筑工种日工资指导单价交叉比对，识别不在场空挂工日、跨单重复计工与单价虚高，输出审减工日、审减金额与规范审计报告。
metadata:
  harness:
    emoji: "🧾"
---

# 现场签证与零星用工考勤反虚报审计 Skill

## 一、业务定位与双视角价值

打通建设工程现场**商务合约造价**与**劳资实名制考勤**两大传统孤岛：
- **建设单位（甲方/业主审计）视角**：审核总包或指定分包提交的合同外零星计日工签证、设计变更返工用工及非承包人原因停工窝工索赔，依靠门禁实名打卡客观事实拦截虚列人数、重复计工与超标单价。
- **施工总承包（商务部/项目部）视角**：在分包月度产值结算与零星点工签认前先行穿透自审，确保每一笔签认工日均有当日实名进场打卡、班组晨会交底与合规工种单价支撑，实现商务结算与农民工工资专户代发同源闭环。

## 二、本体驱动五重穿透审计规则（DiCon + bSDD + W3C SHACL）

1. **三态闭合采集中立铁律（严禁冤判）**
   - 当目标签证日期的实名制考勤数据尚未完整取得（`attendance_fetch_status` 非 `success`）时，系统强制将该条目归为 **「考勤资料待核实」**，保留原申报工日待补证，绝不将“未取到考勤”直接等同于“人员缺勤或分包虚报”。
2. **管理与监理岗位剥离（`person_type != '03'`）**
   - 现场施工员、安全员、质检员、劳资专管员及监理人员（`person_type = '01'`）的薪酬已包含在工程企业管理费或监理费中，严禁混入零星劳务计日工重复计费；一经命中建议全额审减该笔工日。
3. **不在场幽灵工日核查（实名打卡零记录）**
   - 在当日考勤数据已完整采集的前提下，若具名申报人员在当日门禁考勤中无任何打卡记录（或按班组批量申报的班组当日实名打卡劳务人数为 0），标记为 **「无当日实名考勤支撑（疑似空挂）」**，建议项目复核监理旁站证据并审减。
4. **单日工日承载上限与跨单重复计工拦截**
   - 自动按人员唯一身份指纹（身份证优先，其次姓名+班组）跨多张签证单累计同一日期已核定工日；当同一人同日在多张签证单累计申报超出单日最高可核定上限（默认 `1.25` 工日，含合理延时折算），或班组批量签证工日超出当日班组实名打卡人数（及晨会合照 `face-circle` 视觉清点人数下限）承载上限时，自动审减超额部分。
5. **bSDD 建筑工种别名归一与指导单价封顶**
   - 自动将“外架工/脚手架工→架子工”“瓦工/砖工→砌筑工”“小工/杂工→普工”等现场俗称归一至 buildingSMART bSDD 标准建筑工种字典；若未传合同约定计日工单价，则以该工种市场指导单价上限的 `1.15` 倍作为预警核定上限，对“其它”兜底工种单列提示结合劳动合同复核。

## 三、调用方式

### 方式一：优先直接调用内置原生本体工具（推荐，零子进程开销）
当工具栏已启用 `zeron-ontology-mcp` 插件时，直接调用：
- `ontology_audit_visa_attendance`：传入 `project_name`、`visa_claims_json`、`attendance_records_json`（及可选 `roster_records_json`、`morning_briefings_json`、`attendance_fetch_status`），一步获得汇总指标、逐项审减明细与完整业务版 Markdown 报告。
- 如遇异构 Excel 签证台账，可先调用 `ontology_bootstrap_schema` 自动对齐列名与工种标准编码，再送入审计工具。

### 方式二：工作空间命令行离线批处理
当需要对工作区本地 JSON 事实包或现场原始 Excel (`.xlsx`) / CSV 台账批量落盘产出报告时，可执行：

```bash
# 方式 2A：直接读取现场原始 Excel / CSV 签证台账与实名制考勤表（AutoOntology 自动映射表头与 bSDD 工种）
python skills/site-visa-claim-audit/scripts/audit_visa.py \
    --project-name "某市医疗健康产业园建设项目" \
    --visa-file 现场零星用工签证台账.xlsx \
    --attendance-file 实名制考勤流水.xlsx \
    --roster-file 人员花名册.csv \
    --json visa_audit_result.json \
    --out 现场签证考勤穿透核查报告.md

# 方式 2B：读取结构化 JSON 事实包
python skills/site-visa-claim-audit/scripts/audit_visa.py \
    --input visa_audit_input.json \
    --json visa_audit_result.json \
    --out 现场签证考勤穿透核查报告.md
```

`visa_audit_input.json` 结构示例：
```json
{
  "project_name": "某市医疗健康产业园建设项目",
  "attendance_fetch_status": "success",
  "visa_claims": [
    {
      "visa_no": "QZ-202610-01",
      "visa_date": "2026-10-18",
      "building_zone": "3#住院楼二层",
      "visa_reason": "设计变更砌体拆除及垃圾清运",
      "crew_name": "砌筑一班",
      "person_name": "张建国",
      "trade_name": "瓦工",
      "claimed_workdays": 1.0,
      "claimed_unit_rate": 420
    }
  ],
  "attendance_records": [
    {
      "work_date": "2026-10-18",
      "person_name": "张建国",
      "crew_name": "砌筑一班",
      "person_type": "03",
      "verified_workdays": 1.0
    }
  ],
  "roster_records": []
}
```

## 四、交付口径铁律

- 面向甲方商务部、项目经理与成本合约工程师输出客观、审慎的业务语言（使用“建议关注”“建议结合监理旁站记录审减核实”），严禁在正式报告中暴露内部接口名、脚本路径、字段变量名或数据库表名。
- 涉及工人身份证号等个人敏感信息一律脱敏展示，严禁明文输出完整身份证号。
