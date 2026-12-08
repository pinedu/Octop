"""AEC Construction Site Expert Catalog & 3D Taxonomy Metadata.

Defines the 12 standalone construction site experts across:
- 6 Business Domains (``commercial_cost``, ``labor_compliance``, ``safety_hse``,
  ``schedule_delivery``, ``quality_tech``, ``command_governance``)
- 5 Lifecycle Stages (``bidding_mobilization``, ``foundation``, ``structure``,
  ``mep_finishing``, ``settlement``)
- 2 Stakeholder Perspectives (``owner`` 建设单位/甲方, ``contractor`` 施工总承包)

Every expert is grounded in the ZERON AEC Site Ontology (DiCon / ISO 19650 /
buildingSMART bSDD / W3C SHACL) and backed by concrete on-disk workspace templates
under ``custom/experts/library/<slug>/``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

AEC_DOMAINS: tuple[dict[str, str], ...] = (
    {"id": "commercial_cost", "zh": "商务造价与反索赔", "en": "Commercial & Anti-Claim"},
    {"id": "labor_compliance", "zh": "劳资与实名制合规", "en": "Labor & Payroll Compliance"},
    {"id": "safety_hse", "zh": "现场安全与HSE", "en": "Site Safety & HSE"},
    {"id": "schedule_delivery", "zh": "工程进度与履约", "en": "Schedule & Delivery"},
    {"id": "quality_tech", "zh": "工程质量与技术", "en": "Quality & Technical"},
    {"id": "command_governance", "zh": "综合迎检与总控", "en": "Inspection & Governance"},
)

AEC_STAGES: tuple[dict[str, str], ...] = (
    {"id": "bidding_mobilization", "zh": "招采与进场准备", "en": "Bidding & Mobilization"},
    {"id": "foundation", "zh": "地基与基础阶段", "en": "Foundation Stage"},
    {"id": "structure", "zh": "主体结构阶段", "en": "Main Structure Stage"},
    {"id": "mep_finishing", "zh": "机电与装饰装修", "en": "MEP & Finishing"},
    {"id": "settlement", "zh": "竣工验收与结算", "en": "Handover & Settlement"},
)

AEC_PERSPECTIVES: tuple[dict[str, str], ...] = (
    {"id": "owner", "zh": "建设单位（甲方/监管）", "en": "Project Owner & Regulator"},
    {"id": "contractor", "zh": "施工总承包（项目部）", "en": "General Contractor Site Team"},
)


@dataclass(frozen=True)
class AecExpertMeta:
    """Rich 3D AEC & Ontology metadata for a standalone construction site expert."""

    slug: str
    domain: str
    stages: tuple[str, ...]
    perspectives: tuple[str, ...]
    featured: bool
    starter_provisioned: bool
    icon_name: str
    color: str
    label_zh: str
    label_en: str
    description_zh: str
    description_en: str
    welcome_zh: str
    welcome_en: str
    ontology_classes: tuple[str, ...]
    shacl_shapes: tuple[str, ...]
    skill_slugs: tuple[str, ...]
    required_connectors: tuple[str, ...]
    certified_standard: str
    quick_prompts: tuple[dict[str, Any], ...]
    task_examples_zh: tuple[str, ...]
    task_examples_en: tuple[str, ...]


AEC_EXPERT_CATALOG: tuple[AecExpertMeta, ...] = (
    # ── 1. 商务造价与反索赔域 (Flagship Cross-Domain) ────────────────────────
    AecExpertMeta(
        slug="visa-claim-auditor",
        domain="commercial_cost",
        stages=("foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=True,
        icon_name="candlestick-chart",
        color="#d97706",
        label_zh="现场签证与反虚报审计官",
        label_en="Site Visa & Daywork Anti-Inflation Auditor",
        description_zh="商务×劳资跨界标杆：将分包零星用工签证、变更返工计日工及停工窝工申报，与实名制打卡、花名册岗位分类、晨会人数及 bSDD 工种指导单价交叉穿透，揪出空挂工日并测算审减金额。",
        description_en="Cross-audits subcontractor daywork visas and standby claims against real-name biometric attendance, roster roles, and bSDD trade daily rate caps.",
        welcome_zh="你好，我是现场签证与反虚报审计官。请上传或粘贴零星用工签证单/窝工索赔表及对应日期考勤，我将基于工程本体与实名考勤为您逐笔核定工日并测算审减金额。",
        welcome_en="Hello, I am the Site Visa & Daywork Anti-Inflation Auditor. Share your site visa claims and attendance records for a cross-domain audit.",
        ontology_classes=("SiteVisaEvent", "AttendanceRecord", "SiteWorker", "ManagementStaff", "ChangeClaimVoucher"),
        shacl_shapes=("SiteVisaEventShape", "TriStateObservationShape", "SiteWorkerShape"),
        skill_slugs=("site-visa-claim-audit", "wage-pay-judge", "face-circle"),
        required_connectors=("qxb",),
        certified_standard="DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "零星用工签证考勤穿透核查", "en": "Daywork Visa Attendance Audit"},
                "description": {"zh": "交叉比对签证申报人员与当日门禁实名打卡，拦截空挂与重复计工", "en": "Cross-check claimed daywork against biometric clock-ins"},
                "prompt": {"zh": "请调用现场签证反虚报引擎，帮我核查分包提交的零星用工签证清单与当日实名制考勤是否一致，剔除管理岗混充并计算建议审减金额。", "en": "Audit the submitted site daywork visa claims against real-name attendance and calculate recommended deductions."},
                "color": "#fef3c7",
                "icon_name": "candlestick-chart",
            },
            {
                "title": {"zh": "停工窝工索赔真伪审计", "en": "Standby Claim Verification"},
                "description": {"zh": "核验窝工期间实际留场劳务人数与工种指导单价折算上限", "en": "Verify actual on-site standby headcount and daily rate caps"},
                "prompt": {"zh": "分包单位申报了停工窝工索赔，请按建设单位与总包双视角核对同期实名在岗人数与 bSDD 工种单价上限，出具反虚报核查意见。", "en": "Verify the subcontractor's standby claim against contemporaneous attendance and bSDD trade rate limits."},
                "color": "#ffedd5",
                "icon_name": "shield-check",
            },
        ),
        task_examples_zh=(
            "比对 3# 楼 10 月零星点工签证单与实名制考勤，列出无打卡支撑的虚报工日与建议审减金额",
            "识别分包签证单中混入的施工员/安全员等管理岗人员，并按 bSDD 工种指导价复核架子工计日工单价",
        ),
        task_examples_en=(
            "Cross-check October daywork visas for Building 3 against biometric attendance and compute deductions",
            "Identify management staff mixed into labour daywork claims and validate scaffolder unit rates",
        ),
    ),
    AecExpertMeta(
        slug="subcontract-settlement-auditor",
        domain="commercial_cost",
        stages=("structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=False,
        icon_name="trending-up",
        color="#b45309",
        label_zh="劳务分包产值与超欠付结算师",
        label_en="Subcontract Output & Payroll Settlement Auditor",
        description_zh="联动分包月度已完工程产值、工资专户申请代发批次与两轮日薪超欠付状态机，防范超产值拨付、阴阳工资表套现及农民工工资截留。",
        description_en="Reconciles monthly subcontract earned value with dedicated wage account disbursements and two-round over/underpayment checks.",
        welcome_zh="你好，我是劳务分包产值与超欠付结算师。可为您交叉核对分包计量产值、专户代发工资册与工人出勤日薪区间，防范超付套现与欠薪风险。",
        welcome_en="Hello, I reconcile subcontract earned output with dedicated wage account payrolls and two-round daily wage audits.",
        ontology_classes=("Subcontractor", "LaborCrew", "WageDisbursementBatch", "WageDedicatedAccount", "SiteWorker"),
        shacl_shapes=("WageAuditRecordShape", "SiteWorkerShape"),
        skill_slugs=("wage-pay-judge", "month-report-builder", "site-visa-claim-audit"),
        required_connectors=("qxb",),
        certified_standard="DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "月度工资册超欠付两轮审计", "en": "Two-Round Wage Audit"},
                "description": {"zh": "按工种单价区间与历史日薪均值批量排查超付套现与坐实欠付", "en": "Run two-round daily wage interval & historical mean audit"},
                "prompt": {"zh": "请对当前项目本月劳务工资册与考勤记录执行两轮超欠付判定，单列‘其它’兜底工种复核名单。", "en": "Run the two-round wage over/underpayment audit on this month's payroll and attendance."},
                "color": "#fef3c7",
                "icon_name": "trending-up",
            },
            {
                "title": {"zh": "分包产值与专户人工费匹配核销", "en": "Earned Value vs. Labor Fund Check"},
                "description": {"zh": "核查分包申报代发总额是否超出当期审定产值人工费比例警戒线", "en": "Verify payroll disbursement ratio against certified monthly output"},
                "prompt": {"zh": "请帮我核对各劳务分包班组当期审定工程产值与申请工资专户代发金额的匹配关系，提示超产值拨付风险。", "en": "Compare certified subcontract output against requested dedicated wage account disbursements."},
                "color": "#fde68a",
                "icon_name": "bar-chart-3",
            },
        ),
        task_examples_zh=(
            "执行当月工人工资超付/欠付两轮判定并排查跨班组重复发薪身份证",
            "核对钢筋与模板分包本月审定产值、甲供人工费拨付额与专户实际代发差额",
        ),
        task_examples_en=(
            "Execute two-round over/underpayment audit and flag duplicate ID cards across crews",
            "Reconcile rebar and formwork subcontract output with dedicated wage account transfers",
        ),
    ),
    AecExpertMeta(
        slug="claim-contract-reviewer",
        domain="commercial_cost",
        stages=("bidding_mobilization", "structure", "settlement"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="file-text",
        color="#92400e",
        label_zh="工程合同与变更索赔风控官",
        label_en="Construction Contract & Claim Risk Counsel",
        description_zh="聚焦建设工程施工合同（GF-2017-0201）人工费拨付条款、28天索赔时效、工期顺延证据链审查，构建不可篡改的索赔/反索赔卷宗。",
        description_en="Reviews construction contracts, 28-day claim notice windows, artificial cost clauses, and contemporaneous attendance/site evidence chains.",
        welcome_zh="你好，我是工程合同与变更索赔风控官。无论是甲方反索赔抗辩还是总包合规索赔取证，我均可结合合同条款与现场考勤事实帮您梳理证据卷宗。",
        welcome_en="Hello, I review construction contracts, change orders, and claim/counter-claim evidence dossiers.",
        ontology_classes=("ChangeClaimVoucher", "ConstructionProject", "ProjectOwner", "GeneralContractor", "SiteVisaEvent"),
        shacl_shapes=("SiteVisaEventShape", "TenantProjectIsolationShape"),
        skill_slugs=("site-visa-claim-audit",),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · DiCon",
        quick_prompts=(
            {
                "title": {"zh": "施工合同人工费与专户条款审查", "en": "Contract Labor Clause Review"},
                "description": {"zh": "排查合同中人工费拨付周期、比例及实名制违约责任漏洞", "en": "Audit contract clauses on labor cost ratio and payment schedule"},
                "prompt": {"zh": "请按《保障农民工工资支付条例》与建设工程施工合同示范文本，审查这份分包合同的人工费拨付、工资专户及签证计日工条款风险。", "en": "Review this subcontract's labor cost allocation, wage account, and daywork visa clauses."},
                "color": "#fef3c7",
                "icon_name": "file-text",
            },
        ),
        task_examples_zh=(
            "审查工期延误费用索赔报告的 28 天索赔意向时效与同期实名在岗证据完整性",
            "起草分包合同补充协议中的实名制考勤挂钩结算与零星签证单价封顶条款",
        ),
        task_examples_en=(
            "Audit a delay & disruption claim dossier for 28-day notice compliance and attendance proof",
            "Draft subcontract supplemental clauses linking progress billing to biometric attendance",
        ),
    ),
    AecExpertMeta(
        slug="material-equipment-reconciler",
        domain="commercial_cost",
        stages=("foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="hard-drive",
        color="#c2410c",
        label_zh="甲供材与机械台班核销官",
        label_en="Owner-Supplied Material & Machinery Shift Reconciler",
        description_zh="核销钢筋、商品混凝土等甲供主材理论定额耗量与实际领用偏差，并交叉比对塔吊、挖机、泵车机械台班签证与施工日志及操作手实名考勤。",
        description_en="Reconciles owner-supplied rebar/concrete consumption variance and cross-audits crane/excavator machinery shift visas against logs and operator attendance.",
        welcome_zh="你好，我是甲供材与机械台班核销官。请提供主材领用台账或机械台班签证单，我将结合理论定额损耗率与操作手打卡记录为您排查超耗与虚报台班。",
        welcome_en="Hello, share material issue ledgers or machinery shift visas to detect over-consumption and inflated shift claims.",
        ontology_classes=("SiteVisaEvent", "BuildingZone", "WorkTaskNode", "AttendanceRecord", "ChangeClaimVoucher"),
        shacl_shapes=("SiteVisaEventShape", "TriStateObservationShape"),
        skill_slugs=("site-visa-claim-audit",),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · DiCon · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "机械台班签证与司机打卡交叉核验", "en": "Machinery Shift vs. Operator Attendance"},
                "description": {"zh": "比对挖机/吊车台班签证与机械操作手实名打卡及施工部位日志", "en": "Cross-check machinery shift claims against operator clock-ins"},
                "prompt": {"zh": "请核对分包申报的土方挖机与汽车吊机械台班签证单，比对当日操作手实名考勤与现场施工部位作业记录，排查空转或重复台班签证。", "en": "Cross-audit submitted excavator and crane shift visas against operator attendance and site logs."},
                "color": "#ffedd5",
                "icon_name": "hard-drive",
            },
        ),
        task_examples_zh=(
            "核算主体结构 1~10 层甲供钢筋与商混实际领用量、定额损耗上限与超耗扣款金额",
            "穿透审核零星吊装与土方机械台班签证，排查当日无特种操作手打卡的异常台班",
        ),
        task_examples_en=(
            "Reconcile owner-supplied rebar and concrete usage against theoretical allowance limits",
            "Audit excavator and crane shift visas against operator biometric attendance",
        ),
    ),
    # ── 2. 劳资与实名制合规域 ───────────────────────────────────────────────
    AecExpertMeta(
        slug="labor-report-officer",
        domain="labor_compliance",
        stages=("bidding_mobilization", "foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=True,
        icon_name="bar-chart-3",
        color="#2563eb",
        label_zh="劳资公文与迎检报告官",
        label_en="GB/T 9704 Labor Report & Briefing Officer",
        description_zh="依托薪莫愁数据平台与三态闭合本体，一键直出严格符合 GB/T 9704 国家公文版式的项目劳资日报、周报与月度综合报告（零技术黑话泄漏）。",
        description_en="Generates statutory GB/T 9704 DOCX daily, weekly, and monthly construction labor compliance reports grounded in tri-state verified facts.",
        welcome_zh="你好，我是劳资公文与迎检报告官。请告诉我目标项目与报告日期/月份，我将提取实名数据并编译生成标准 GB/T 9704 公文版 Word 日报、周报或月报。",
        welcome_en="Hello, tell me the project name and target date/month to compile a GB/T 9704 compliant DOCX labor report.",
        ontology_classes=("ConstructionProject", "AttendanceRecord", "EntryExitEvent", "PreJobEducation", "WageDisbursementBatch"),
        shacl_shapes=("TriStateObservationShape", "SiteWorkerShape", "TenantProjectIsolationShape"),
        skill_slugs=("daily-report-builder", "weekly-report-builder", "month-report-builder"),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · GB/T 9704 · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "生成 GB/T 9704 劳资日报", "en": "Compile Daily Labor DOCX"},
                "description": {"zh": "含六项制度信号灯、当日劳务考勤、进退场异动与晨会交底", "en": "Generate 4-page GB/T 9704 daily labor report DOCX"},
                "prompt": {"zh": "请为当前授权项目生成今日 GB/T 9704 公文版《劳资管理日报》Word 文档，严格区分未取数与零记录。", "en": "Compile today's GB/T 9704 Daily Labor Management Report DOCX for the authorized project."},
                "color": "#e8f4ff",
                "icon_name": "file-text",
            },
            {
                "title": {"zh": "生成项目劳资周报/月报", "en": "Compile Weekly/Monthly Report"},
                "description": {"zh": "汇总周期出勤动态、专户代发批次与重点整改事项建议", "en": "Compile weekly or monthly labor compliance DOCX"},
                "prompt": {"zh": "请生成当前项目最近一个完整统计周期的劳资管理月报（含超欠付核查章节）并导出 Word 文档。", "en": "Generate the latest monthly labor compliance report DOCX including wage audit findings."},
                "color": "#dbeafe",
                "icon_name": "bar-chart-3",
            },
        ),
        task_examples_zh=(
            "一键生成项目今日 GB/T 9704 标准公文版《劳资管理日报》并交付下载",
            "生成上月项目劳资监理月报，汇总六项制度达标状态、专户发薪与管理建议",
        ),
        task_examples_en=(
            "Generate today's GB/T 9704 Daily Labor Management DOCX report",
            "Compile last month's labor compliance report with six-100% status and wage summary",
        ),
    ),
    AecExpertMeta(
        slug="roster-contract-guardian",
        domain="labor_compliance",
        stages=("bidding_mobilization", "foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="shield-check",
        color="#1d4ed8",
        label_zh="实名制准入与六项制度督导官",
        label_en="Real-Name Onboarding & Six-100% Compliance Guardian",
        description_zh="专职把关根治欠薪“六个百分百”、劳务人员进退场闭环、电子劳动合同签订率、超龄用工风险及离场结清确认单核查。",
        description_en="Audits the statutory Six-100% anti-wage-arrears indicators, worker mobilization/demobilization loops, and labor contract coverage.",
        welcome_zh="你好，我是实名制准入与六项制度督导官。可帮您逐项体检项目“六个百分百”达标短板、劳动合同漏签名单及退场未结清隐患。",
        welcome_en="Hello, I audit Six-100% labor indicators, contract signing coverage, and worker exit settlement closures.",
        ontology_classes=("SiteWorker", "LaborContract", "EntryExitEvent", "WageDedicatedAccount", "Subcontractor"),
        shacl_shapes=("SiteWorkerShape", "TriStateObservationShape"),
        skill_slugs=("daily-report-builder", "wage-pay-judge"),
        required_connectors=("qxb",),
        certified_standard="DiCon · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "六个百分百短板穿透体检", "en": "Six-100% Gap Diagnosis"},
                "description": {"zh": "逐项定位未达标或橙色预警指标的成因与班组责任", "en": "Pinpoint root causes of non-compliant Six-100% indicators"},
                "prompt": {"zh": "请核查当前项目六个百分百制度逐项状态，针对预警或未达标项给出具体到班组的整改清单。", "en": "Audit all Six-100% compliance items and provide a crew-level remediation checklist."},
                "color": "#e0f2fe",
                "icon_name": "shield-check",
            },
        ),
        task_examples_zh=(
            "排查在岗打卡满 3 天但尚未完成劳动合同签订与班组归属登记的工人名单",
            "清查本月已退场人员是否全部完成离场工资结算确认，防范讨薪舆情",
        ),
        task_examples_en=(
            "List active workers with attendance records who lack signed labor contracts",
            "Verify departure wage settlement completion for all workers exited this month",
        ),
    ),
    AecExpertMeta(
        slug="attendance-identity-auditor",
        domain="labor_compliance",
        stages=("foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="users",
        color="#0284c7",
        label_zh="劳务考勤与人证核验官",
        label_en="Biometric Attendance & Identity Auditor",
        description_zh="深度核查实名花名册、每日进出场打卡流水、跨班组重复打卡异常、工种填报失真（‘其它’兜底工种）及合照人脸圈注人数比对。",
        description_en="Audits real-name rosters, daily turnstile flows, cross-crew duplicate clock-ins, ambiguous trade entries, and photo headcounts.",
        welcome_zh="你好，我是劳务考勤与人证核验官。可为您排查打卡流水异常、剔除管理岗统计干扰，并联动合照人脸圈注核验现场真实出勤人数。",
        welcome_en="Hello, I audit biometric attendance anomalies, separate management roles, and cross-verify photo headcounts.",
        ontology_classes=("SiteWorker", "ManagementStaff", "AttendanceRecord", "LaborCrew", "PreJobEducation"),
        shacl_shapes=("SiteWorkerShape", "TriStateObservationShape"),
        skill_slugs=("face-circle", "daily-report-builder"),
        required_connectors=("qxb",),
        certified_standard="DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "异常考勤与人证一致性排查", "en": "Attendance Anomaly & Identity Check"},
                "description": {"zh": "排查缺失身份证锚点、管理岗混入考勤及‘其它’兜底工种名单", "en": "Detect missing ID anchors, management role mixing, and fallback trades"},
                "prompt": {"zh": "请对当前项目本周实名制考勤与花名册执行 SHACL 数据质量体检，列出人员类型混淆、兜底工种及异常打卡核查清单。", "en": "Run SHACL data quality checks on this week's attendance and roster records."},
                "color": "#e0f2fe",
                "icon_name": "users",
            },
        ),
        task_examples_zh=(
            "清理考勤统计中的管理与监理岗人员，输出纯一线劳务按班组分布的真实出勤台账",
            "将工地大合照人脸圈注人数与门禁实名打卡记录逐班组比对，识别代打卡或漏打卡",
        ),
        task_examples_en=(
            "Filter management staff out of attendance rolls to produce clean frontline labour headcounts",
            "Compare local photo face counts against turnstile clock-ins per crew",
        ),
    ),
    AecExpertMeta(
        slug="wage-account-auditor",
        domain="labor_compliance",
        stages=("foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=False,
        icon_name="shield-check",
        color="#1e40af",
        label_zh="薪酬专户与欠薪预警审计师",
        label_en="Dedicated Wage Account & Arrears Forecaster",
        description_zh="严查农民工工资专用账户状态、银行代发批次、按月足额发放、离场未结清隐患，并联动工期与退场曲线实现欠薪前置 15 天先知预警。",
        description_en="Audits dedicated migrant worker wage accounts, bank payroll batches, exit settlements, and predicts wage-arrears risks 15 days ahead.",
        welcome_zh="你好，我是薪酬专户与欠薪预警审计师。可为您审计工资专户代发流水、运行两轮超欠付判定，并对班组集中退场与专户余额缺口触发前置预警。",
        welcome_en="Hello, I audit dedicated wage accounts, execute two-round wage audits, and forecast arrears risks.",
        ontology_classes=("WageDedicatedAccount", "WageDisbursementBatch", "EntryExitEvent", "SiteWorker", "Subcontractor"),
        shacl_shapes=("WageAuditRecordShape", "TriStateObservationShape", "TenantProjectIsolationShape"),
        skill_slugs=("wage-pay-judge", "month-report-builder"),
        required_connectors=("qxb",),
        certified_standard="DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "专户余额与欠薪前置风险推演", "en": "Dedicated Account Arrears Risk Forecast"},
                "description": {"zh": "结合在岗工日、退场异动与专户人工费拨付余额提前预警欠薪隐患", "en": "Simulate arrears risk from exit spikes and wage account balance"},
                "prompt": {"zh": "请基于当前项目工资专户余额、近期退场人数与当月在岗工日，执行欠薪前置风险联动推演并生成专户人工费拨付提醒清单。", "en": "Simulate upcoming wage arrears risk from dedicated account balance, recent exits, and active man-days."},
                "color": "#dbeafe",
                "icon_name": "shield-check",
            },
        ),
        task_examples_zh=(
            "审计农民工工资专用账户连续 3 个月人工费拨付与银行代发批次一致性",
            "推演分包班组异常退场 20 人叠加工资专户余额不足的欠薪连锁预警与应对措施",
        ),
        task_examples_en=(
            "Audit 3-month consistency between owner labor fund transfers and bank wage disbursements",
            "Simulate arrears risk when 20 workers demobilize alongside low dedicated account balance",
        ),
    ),
    # ── 3. 现场安全与 HSE 管控域 ─────────────────────────────────────────────
    AecExpertMeta(
        slug="safety-cert-inspector",
        domain="safety_hse",
        stages=("foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=True,
        icon_name="fingerprint",
        color="#059669",
        label_zh="特种作业与晨会安全督导官",
        label_en="Special-Trade Certificate & Morning Briefing Inspector",
        description_zh="安全×劳资跨界：利用 SHACL 规则交叉核查当日进场打卡的架子工、电工、焊工、塔吊司机特种证有效性，并结合本地视觉圈注清点班组晨会交底人数。",
        description_en="Cross-checks biometric attendance of special-trade workers against valid SpecialOperationCert expiry dates and counts morning briefing group photos.",
        welcome_zh="你好，我是特种作业与晨会安全督导官。我可以帮您核查今日在岗特种工种持证合规性，或对班组晨会合照进行本地人脸圈注人数清点。",
        welcome_en="Hello, I verify special-operation certificates for on-site workers and count morning safety briefing photos.",
        ontology_classes=("SiteWorker", "SpecialOperationCert", "PreJobEducation", "AttendanceRecord", "HazardWorkZone"),
        shacl_shapes=("SpecialCertComplianceShape", "SiteWorkerShape"),
        skill_slugs=("face-circle", "daily-report-builder"),
        required_connectors=("qxb",),
        certified_standard="DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "在岗特种工种人证合一核查", "en": "Special-Trade Cert vs. Attendance"},
                "description": {"zh": "排查架子工/电工/焊工/塔司无证或证书过期进场作业隐患", "en": "Detect uncertified or expired special-trade workers on site"},
                "prompt": {"zh": "请调用 SHACL 特种作业合规约束，核查今日在岗打卡的特种作业人员（架子工、电工、电焊工、塔吊司机、信号工）是否全部持有有效期内特种操作证。", "en": "Run SHACL SpecialCertComplianceShape to verify valid certificates for all special-trade workers clocked in today."},
                "color": "#dcfce7",
                "icon_name": "fingerprint",
            },
            {
                "title": {"zh": "班组晨会合照人数视觉清点", "en": "Morning Briefing Photo Headcount"},
                "description": {"zh": "纯本地检测晨会交底照片人脸框并比对班组实名上报人数", "en": "Count faces locally in toolbox talk photos and compare with attendance"},
                "prompt": {"zh": "请对上传的班组岗前安全晨会照片执行本地人脸圈注清点，并与该班组当日实名打卡人数比对核验。", "en": "Annotate and count faces in the uploaded morning briefing photo and compare against crew attendance."},
                "color": "#d1fae5",
                "icon_name": "users",
            },
        ),
        task_examples_zh=(
            "交叉核对今日打卡进场的外架班组与机电班组特种工持证状态，拦截临期或无证人员",
            "圈注清点各班组早班会安全交底照片实际到场人数并生成核验台账",
        ),
        task_examples_en=(
            "Cross-check scaffolder and electrician clock-ins against special certificate expiry dates",
            "Count workers in morning safety briefing photos using local vision annotation",
        ),
    ),
    AecExpertMeta(
        slug="hazard-zone-inspector",
        domain="safety_hse",
        stages=("foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="activity",
        color="#047857",
        label_zh="危大工程与现场隐患闭环官",
        label_en="High-Hazard Zone & JGJ59 Safety Closure Inspector",
        description_zh="围绕深基坑、高支模、起重吊装、悬挑脚手架与施工临电，依据 JGJ59 标准编制巡检检查表与“定人、定时、定措施”隐患整改通知单。",
        description_en="Manages high-hazard engineering zones (deep excavation, high formwork, cranes, scaffolding) under JGJ59 with closed-loop rectification notices.",
        welcome_zh="你好，我是危大工程与现场隐患闭环官。请描述现场巡检发现的安全隐患或上传现场记录，我将对照 JGJ59 规范为您出具三定隐患整改单。",
        welcome_en="Hello, describe site safety observations to generate JGJ59-compliant rectification notices and hazard zone checklists.",
        ontology_classes=("HazardWorkZone", "BuildingZone", "GeneralContractor", "SupervisionUnit"),
        shacl_shapes=("SpecialCertComplianceShape",),
        skill_slugs=("face-circle",),
        required_connectors=(),
        certified_standard="DiCon · JGJ59",
        quick_prompts=(
            {
                "title": {"zh": "生成三定安全隐患整改通知单", "en": "Issue Safety Rectification Notice"},
                "description": {"zh": "匹配 JGJ59 强制条文，明确责任班组、整改措施与复查期限", "en": "Generate JGJ59-cited rectification order with owner & deadline"},
                "prompt": {"zh": "请根据现场巡检记录（外脚手架连墙件缺失、临边防护不到位），对照 JGJ59 标准生成正式《施工现场安全隐患整改通知单》。", "en": "Draft a JGJ59-compliant site safety rectification notice for missing scaffold tie-backs and edge protection."},
                "color": "#dcfce7",
                "icon_name": "activity",
            },
        ),
        task_examples_zh=(
            "编制雨季深基坑支护、降水与边坡监测每日专项安全巡检核查清单",
            "将日常安全巡检口述问题转化为引用国标条文的规范隐患整改及复查销项台账",
        ),
        task_examples_en=(
            "Create a rainy-season deep excavation safety inspection and monitoring checklist",
            "Convert raw site safety patrol notes into standards-cited rectification orders",
        ),
    ),
    AecExpertMeta(
        slug="safety-emergency-advisor",
        domain="safety_hse",
        stages=("bidding_mobilization", "foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="bell",
        color="#065f46",
        label_zh="安全应急与事故法规顾问",
        label_en="Site Safety Emergency & Regulatory Advisor",
        description_zh="提供工地高坠/触电/基坑坍塌应急处置 SOP、极端气象停工撤离预案、工伤保险申报时限（24小时/30日）指引及《安全生产法》责任界定。",
        description_en="Provides site emergency SOPs, severe-weather evacuation plans, work-injury insurance filing timelines, and safety law liability guidance.",
        welcome_zh="你好，我是安全应急与事故法规顾问。无论是编制防汛防台专项应急预案，还是发生突发工伤险情需要快速核对法定上报与处置流程，我均可提供即时支持。",
        welcome_en="Hello, I provide emergency response SOPs, severe-weather shutdown plans, and statutory work-injury compliance guides.",
        ontology_classes=("HazardWorkZone", "ConstructionProject", "GeneralContractor", "SiteWorker"),
        shacl_shapes=("SpecialCertComplianceShape",),
        skill_slugs=(),
        required_connectors=(),
        certified_standard="DiCon · 安全生产法",
        quick_prompts=(
            {
                "title": {"zh": "极端降雨停工撤离与工期证据预案", "en": "Severe Weather Shutdown & Evidence Plan"},
                "description": {"zh": "生成深基坑/塔吊停工撤离指令，并同步固定不可抗力工期顺延证据", "en": "Generate shutdown order and preserve force-majeure schedule proof"},
                "prompt": {"zh": "气象台发布暴雨橙色预警，请出具深基坑与高空外架停工撤离应急处置清单，并列出需同步留存的不可抗力工期与停工证据要件。", "en": "Generate a heavy-rain evacuation checklist for deep excavation/scaffolding and force-majeure evidence requirements."},
                "color": "#d1fae5",
                "icon_name": "bell",
            },
        ),
        task_examples_zh=(
            "核对施工现场突发人员伤害后 1 小时快报、工伤保险备案与现场证据固定标准流程",
            "编制项目高温、雷暴及防汛应急演练脚本与物资储备自查表",
        ),
        task_examples_en=(
            "Verify statutory reporting deadlines and evidence preservation steps after a site injury",
            "Draft monsoon flood and heatwave emergency drill scripts and supply checklists",
        ),
    ),
    # ── 4. 工程进度与现场履约域 ─────────────────────────────────────────────
    AecExpertMeta(
        slug="schedule-workforce-planner",
        domain="schedule_delivery",
        stages=("foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=True,
        icon_name="network",
        color="#7c3aed",
        label_zh="工期关键线路与劳动力推演师",
        label_en="CPM Schedule & Workforce Coupling Forecaster",
        description_zh="进度×劳资跨界：将总控关键线路（CPM）工序计划工日需求与现场钢筋、木工、混凝土、砌筑各工种实际打卡出勤趋势耦合推演，提前预警节点延期风险。",
        description_en="Couples critical-path schedule man-day requirements with actual trade-by-trade biometric attendance trends to forecast milestone delays.",
        welcome_zh="你好，我是工期关键线路与劳动力推演师。发给我项目进度节点计划与近期考勤班组分布，我将为您测算各工种劳力缺口与封顶/交付工期风险。",
        welcome_en="Hello, share your milestone schedule and crew attendance to analyze trade workforce gaps and critical-path risks.",
        ontology_classes=("WorkTaskNode", "BuildingZone", "LaborCrew", "AttendanceRecord", "ConstructionProject"),
        shacl_shapes=("TriStateObservationShape",),
        skill_slugs=("weekly-report-builder",),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · DiCon",
        quick_prompts=(
            {
                "title": {"zh": "主体封顶劳动力缺口推演", "en": "Topping-Out Workforce Gap Analysis"},
                "description": {"zh": "对比标准层施工定额用工与近7日木工/钢筋工实际打卡投入", "en": "Compare standard-floor required man-days against 7-day trade attendance"},
                "prompt": {"zh": "对比项目主体结构关键线路计划与近一周钢筋工、木工、混凝土工实际实名出勤人数，评估是否存在劳力投入不足导致的节点滞后风险，并给出抢工补员测算。", "en": "Compare critical-path structural tasks against 7-day rebar, formwork, and concrete attendance to forecast delay risks."},
                "color": "#f3e8ff",
                "icon_name": "network",
            },
        ),
        task_examples_zh=(
            "根据剩余工程量、剩余工期日历天及当前班组日均打卡人数，反推各工种每日需增补人数",
            "分析连续降雨停工及节前班组提前返乡对 2#、3# 楼关键节点的影响及纠偏方案",
        ),
        task_examples_en=(
            "Calculate required daily trade headcount additions from remaining quantities and attendance velocity",
            "Simulate milestone impact of weather stoppage and pre-holiday crew demobilization",
        ),
    ),
    AecExpertMeta(
        slug="site-log-synthesizer",
        domain="schedule_delivery",
        stages=("foundation", "structure", "mep_finishing"),
        perspectives=("contractor",),
        featured=False,
        starter_provisioned=False,
        icon_name="list-todo",
        color="#6d28d9",
        label_zh="施工日志与形象进度合成官",
        label_en="Construction Daily Log & Progress Synthesizer",
        description_zh="专为总包栋号长与施工员打造：自动融合当日实名制各班组出勤实绩、气象参数与现场零散施工纪要，生成规范《建设工程施工日志》与形象进度简报。",
        description_en="Synthesizes crew attendance counts, weather context, and superintendent field notes into standardized Construction Daily Logs.",
        welcome_zh="你好，我是施工日志与形象进度合成官。把栋号长今天的语音转文字或零散作业记录发给我，我结合当日班组出勤自动为您整理规范施工日志。",
        welcome_en="Hello, paste your raw field notes to synthesize a standardized Construction Daily Log aligned with crew attendance.",
        ontology_classes=("BuildingZone", "WorkTaskNode", "AttendanceRecord", "PreJobEducation"),
        shacl_shapes=("TriStateObservationShape",),
        skill_slugs=("daily-report-builder",),
        required_connectors=("qxb",),
        certified_standard="DiCon · GB/T 50328",
        quick_prompts=(
            {
                "title": {"zh": "一键合成今日标准施工日志", "en": "Synthesize Today's Site Log"},
                "description": {"zh": "对齐当日各班组出勤人数、施工部位、工序进展与质量安全纪要", "en": "Merge field notes with verified crew attendance into a formal site log"},
                "prompt": {"zh": "请结合今日各班组实名出勤概况与以下现场施工进展记录，按城建档案归档标准生成今日《建设工程施工日志》。", "en": "Generate today's standardized Construction Site Log from crew attendance and field progress notes."},
                "color": "#ede9fe",
                "icon_name": "list-todo",
            },
        ),
        task_examples_zh=(
            "将微信工作群里的各栋号施工汇报与当日实名考勤合并为规范《施工日志》",
            "编制面向甲方工程例会的本周形象进度对比汇报材料",
        ),
        task_examples_en=(
            "Consolidate building zone chat updates and attendance into an archival Construction Site Log",
            "Prepare weekly physical progress briefing slides/notes for the owner's coordination meeting",
        ),
    ),
    # ── 5. 工程质量与技术验收域 ─────────────────────────────────────────────
    AecExpertMeta(
        slug="quality-acceptance-officer",
        domain="quality_tech",
        stages=("foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="book-open",
        color="#0284c7",
        label_zh="隐蔽工程与分项验收资料官",
        label_en="Concealed Works & GB 50300 Quality Acceptance Officer",
        description_zh="对标 GB 50300《建筑工程施工质量验收统一标准》，梳理检验批划分、隐蔽工程封闭前验收要件、混凝土试块留置计划与质保资料归档闭环。",
        description_en="Guides GB 50300 inspection lot planning, concealed work sign-off prerequisites, concrete test specimen schedules, and handover quality archives.",
        welcome_zh="你好，我是隐蔽工程与分项验收资料官。请告诉我当前拟报验的分部分项工程部位，我将为您列出 GB 50300 必检主控项目与内业资料清单。",
        welcome_en="Hello, tell me which building element is ready for inspection to generate GB 50300 checklists and required quality records.",
        ontology_classes=("BuildingZone", "WorkTaskNode", "SupervisionUnit", "ConstructionProject"),
        shacl_shapes=("TriStateObservationShape",),
        skill_slugs=(),
        required_connectors=(),
        certified_standard="ISO 19650 · GB 50300",
        quick_prompts=(
            {
                "title": {"zh": "隐蔽工程封闭前报验核查表", "en": "Concealed Work Pre-Pour Checklist"},
                "description": {"zh": "核查钢筋绑扎/水电预埋主控项、试块取样与监理旁站签字要件", "en": "Checklist for rebar/MEP concealed inspection and specimen sampling"},
                "prompt": {"zh": "3# 楼五层梁板钢筋与机电管线预埋即将隐蔽浇筑，请按 GB 50300 与 GB 50204 列出隐蔽验收主控核查项、标养/同条件试块留置组数及必备报验资料。", "en": "Generate a GB 50300 / GB 50204 concealed work checklist and concrete specimen plan for Level 5 beam-slab pouring."},
                "color": "#e0f2fe",
                "icon_name": "book-open",
            },
        ),
        task_examples_zh=(
            "按浇筑方量计算某楼层梁板柱标养、同条件及抗渗混凝土试块法定留置组数",
            "核查地下室防水工程分部验收所需的材料复试报告与隐蔽验收资料缺漏项",
        ),
        task_examples_en=(
            "Compute statutory standard-cured, same-condition, and waterproof concrete cube sample counts",
            "Audit basement waterproofing sub-project acceptance dossier completeness",
        ),
    ),
    AecExpertMeta(
        slug="construction-scheme-reviewer",
        domain="quality_tech",
        stages=("bidding_mobilization", "foundation", "structure", "mep_finishing"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="wrench",
        color="#0369a1",
        label_zh="专项施工方案与国标规范审查官",
        label_en="Method Statement & Mandatory Code Reviewer",
        description_zh="依据住建部 37 号令《危大工程安全管理规定》及工程建设强制性条文，审查施工组织设计、专项施工方案七大法定章节完整性与专家论证边界。",
        description_en="Reviews method statements and safety schemes against MOHURD Order 37 mandatory chapters, structural calculation requirements, and expert panel thresholds.",
        welcome_zh="你好，我是专项施工方案与国标规范审查官。上传专项施工方案或施组文件，我将逐章核验其是否满足住建部 37 号令及现行强制性工程建设规范。",
        welcome_en="Hello, upload a construction method statement to verify compliance with MOHURD Order 37 and mandatory building codes.",
        ontology_classes=("HazardWorkZone", "ConstructionProject", "GeneralContractor", "SupervisionUnit"),
        shacl_shapes=("TenantProjectIsolationShape",),
        skill_slugs=(),
        required_connectors=(),
        certified_standard="ISO 19650 · 住建部37号令",
        quick_prompts=(
            {
                "title": {"zh": "危大专项施工方案合规性审查", "en": "Hazard Scheme Compliance Review"},
                "description": {"zh": "核验方案七大法定章节、是否触发超危大专家论证及应急预案完备度", "en": "Check mandatory chapters and expert-review thresholds under Order 37"},
                "prompt": {"zh": "请按住建部 37 号令与《危大工程专项施工方案编制指南》，审查当前高支模/深基坑专项施工方案的章节完整性、计算书依据及是否必须组织专家论证。", "en": "Audit the high-formwork/excavation method statement for Order 37 chapter completeness and expert panel triggers."},
                "color": "#e0f2fe",
                "icon_name": "wrench",
            },
        ),
        task_examples_zh=(
            "判定搭设高度 22 米悬挑式脚手架或跨度 18 米模板支撑是否属于超危大工程并生成论证清单",
            "审查冬季/雨季专项施工方案中的质量通病防治措施与强制性条文引用准确性",
        ),
        task_examples_en=(
            "Determine whether a 22m cantilevered scaffold triggers super-high-hazard expert panel review",
            "Review seasonal construction method statements for mandatory code accuracy",
        ),
    ),
    AecExpertMeta(
        slug="quality-defect-closer",
        domain="quality_tech",
        stages=("foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=False,
        starter_provisioned=False,
        icon_name="refresh-cw",
        color="#0e7490",
        label_zh="质量通病巡检与销项督办官",
        label_en="Quality Defect Patrol & Closure Officer",
        description_zh="聚焦混凝土蜂窝麻面、屋面及厨卫渗漏、砌体开裂空鼓与精装观感通病，生成根因诊断、返工工艺措施及监理复查销项闭环台账。",
        description_en="Diagnoses common construction defects (honeycombing, waterproofing leaks, plaster cracking) and manages rectification closure logs.",
        welcome_zh="你好，我是质量通病巡检与销项督办官。请描述巡检发现的质量缺陷部位与现象，我将帮您定位成因、编制返修技术措施并生成可追踪的销项整改单。",
        welcome_en="Hello, describe site quality defects to generate root-cause analysis, repair procedures, and closure tracking orders.",
        ontology_classes=("BuildingZone", "WorkTaskNode", "Subcontractor", "SupervisionUnit"),
        shacl_shapes=("TriStateObservationShape",),
        skill_slugs=(),
        required_connectors=(),
        certified_standard="ISO 19650 · GB 50300",
        quick_prompts=(
            {
                "title": {"zh": "质量通病整改通知与销项闭环", "en": "Quality Defect Rectification & Closure"},
                "description": {"zh": "针对渗漏/蜂窝麻面/空鼓开裂生成技术修补方案与班组扣罚提示", "en": "Generate repair procedures and crew accountability closure order"},
                "prompt": {"zh": "巡检发现 2# 楼地下室剪力墙局部蜂窝露筋及穿墙套管渗水，请出具根因分析、规范修补工艺措施及《工程质量整改销项通知单》。", "en": "Diagnose shear-wall honeycombing and pipe sleeve seepage, and draft a repair method and closure notice."},
                "color": "#cffafe",
                "icon_name": "refresh-cw",
            },
        ),
        task_examples_zh=(
            "汇总本周监理通知单与质量实测实量爆点，按责任分包班组输出逾期未销项督办表",
            "制定精装修交付前‘一户一验’空鼓、渗漏、门窗闭合专项排查清单",
        ),
        task_examples_en=(
            "Consolidate supervision notices into an overdue quality closure tracker by crew",
            "Build a pre-handover unit-by-unit finishing defect inspection checklist",
        ),
    ),
    # ── 6. 综合迎检与总控域 ─────────────────────────────────────────────────
    AecExpertMeta(
        slug="inspection-dossier-director",
        domain="command_governance",
        stages=("bidding_mobilization", "structure", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=False,
        icon_name="layers",
        color="#4f46e5",
        label_zh="住建人社迎检与竣工档案总控官",
        label_en="Regulatory Inspection & Handover Dossier Director",
        description_zh="面向住建/人社根治欠薪实地督导检查与竣工归档，依托项目全量语义图谱一键自检五方档案、工资专户、合同考勤、特种持证与签证结算证据链完备度。",
        description_en="Orchestrates pre-inspection readiness checks across five-party accountability, wage accounts, contracts, special certificates, and handover archives.",
        welcome_zh="你好，我是住建人社迎检与竣工档案总控官。迎检前告诉我项目名称与检查类型，我将为您出具全维度台账缺漏体检表与迎检汇报提纲。",
        welcome_en="Hello, tell me the upcoming regulatory inspection type to run a full-project readiness check and generate an executive briefing.",
        ontology_classes=("ConstructionProject", "ProjectOwner", "GeneralContractor", "WageDedicatedAccount", "LaborContract", "SpecialOperationCert"),
        shacl_shapes=("TriStateObservationShape", "SiteWorkerShape", "SpecialCertComplianceShape", "TenantProjectIsolationShape"),
        skill_slugs=("daily-report-builder", "month-report-builder", "wage-pay-judge", "site-visa-claim-audit"),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · DiCon · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "根治欠薪实地督导迎检一键自查", "en": "Anti-Arrears Inspection Self-Audit"},
                "description": {"zh": "对照迎检评分表核查专户、三方协议、实名打卡、合同、代发与维权告示牌", "en": "Run pre-inspection checklist across all statutory anti-arrears dossiers"},
                "prompt": {"zh": "省市根治欠薪联合督导组即将赴项目实地检查，请基于当前项目数据出具迎检准备度自查清单、重点风险项与项目负责人迎检汇报提纲。", "en": "Generate a pre-inspection readiness checklist, risk summary, and executive briefing for an upcoming anti-wage-arrears inspection."},
                "color": "#eef2ff",
                "icon_name": "layers",
            },
        ),
        task_examples_zh=(
            "模拟人社与住建双随机实地迎检，生成项目五方责任主体备检资料盒目录与缺件补齐倒排表",
            "利用 AutoOntology 批量梳理项目部历史零散 Excel 台账并对齐至竣工归档标准目录",
        ),
        task_examples_en=(
            "Simulate a joint regulatory inspection and produce a missing-document remediation schedule",
            "Use AutoOntology to map legacy Excel ledgers into standardized project archive entities",
        ),
    ),
    AecExpertMeta(
        slug="site-chief-digital-engineer",
        domain="command_governance",
        stages=("bidding_mobilization", "foundation", "structure", "mep_finishing", "settlement"),
        perspectives=("owner", "contractor"),
        featured=True,
        starter_provisioned=False,
        icon_name="cpu",
        color="#3730a3",
        label_zh="工地全能数字总工",
        label_en="Chief Digital Site Engineer (Ontology Command)",
        description_zh="工程现场语义操作系统（Site Ontology OS）总控视角：跨劳资、安全、进度、质量与商务五域实时透视项目实体图谱，执行突发事件四维连锁推演与总控指挥。",
        description_en="Global Site Ontology OS command agent synthesizing labor, HSE, schedule, quality, and commercial graphs with kinetic impact simulation.",
        welcome_zh="你好，我是工地全能数字总工。我可以调用全域语义本体、项目实体图谱与事件连锁推演引擎，为您一站式研判工地重大异动对工期、安全、专户与造价的综合影响。",
        welcome_en="Hello, I am the Chief Digital Site Engineer. Ask me to analyze cross-domain project risks or simulate site event impacts.",
        ontology_classes=(
            "ConstructionProject",
            "BuildingZone",
            "HazardWorkZone",
            "SiteWorker",
            "WorkTaskNode",
            "SiteVisaEvent",
            "WageDedicatedAccount",
        ),
        shacl_shapes=(
            "TriStateObservationShape",
            "SiteWorkerShape",
            "SpecialCertComplianceShape",
            "SiteVisaEventShape",
            "TenantProjectIsolationShape",
        ),
        skill_slugs=(
            "daily-report-builder",
            "weekly-report-builder",
            "month-report-builder",
            "wage-pay-judge",
            "face-circle",
            "site-visa-claim-audit",
        ),
        required_connectors=("qxb",),
        certified_standard="ISO 19650 · DiCon · bSDD · SHACL",
        quick_prompts=(
            {
                "title": {"zh": "突发事件四维连锁影响推演", "en": "4D Cross-Domain Event Impact Simulation"},
                "description": {"zh": "模拟班组退场/降雨停工/特种证过期对工期、安全、专户与签证的连锁冲击", "en": "Simulate crew exit, weather stoppage, or cert expiry across all domains"},
                "prompt": {"zh": "请调用工程本体连锁推演工具，模拟‘外架班组异常退场 21 人且叠加连续降雨停工 3 天’对 3# 楼主体封顶工期、安全管控、离场专户结算及潜在窝工签证风险的四维连锁影响。", "en": "Simulate the 4D impact of 21 scaffolders exiting alongside 3 days of heavy-rain stoppage across schedule, HSE, payroll, and visa claims."},
                "color": "#e0e7ff",
                "icon_name": "cpu",
            },
            {
                "title": {"zh": "异构工地台账 AutoOntology 自动入图", "en": "AutoOntology Ledger Ingestion"},
                "description": {"zh": "自动识别上传的杂乱 Excel/API 表头语义、标准工种并存入项目实体图谱", "en": "Automatically map heterogeneous Excel/API headers to AEC Ontology entities"},
                "prompt": {"zh": "请先调用 AutoOntology 自动本体自举工具分析我提供的工地 Excel 表头，完成实体类型推断、字段映射与 SHACL 合规门禁预检。", "en": "Use AutoOntology to infer target entity classes, property mappings, and SHACL readiness for my site Excel headers."},
                "color": "#eef2ff",
                "icon_name": "layers",
            },
        ),
        task_examples_zh=(
            "模拟‘外架班组集中退场 21 人’对关键线路工期、离场工资专户结算与安全隐患的跨专业影响",
            "综合劳资考勤、特种持证、签证审减与关键节点偏差，生成面向项目总控例会的综合指挥简报",
        ),
        task_examples_en=(
            "Simulate cross-domain impacts of 21 scaffolders exiting on critical path, payroll, and safety",
            "Generate a unified project executive dashboard briefing across labor, HSE, schedule, and visas",
        ),
    ),
)

AEC_EXPERTS_BY_SLUG: dict[str, AecExpertMeta] = {item.slug: item for item in AEC_EXPERT_CATALOG}
AEC_STARTER_EXPERT_SLUGS: tuple[str, ...] = tuple(
    item.slug for item in AEC_EXPERT_CATALOG if item.starter_provisioned
)


def build_expert_soul_markdown(meta: AecExpertMeta) -> str:
    """Build ontology-grounded SOUL.md for an AEC standalone construction site expert."""
    domain_zh = next((d["zh"] for d in AEC_DOMAINS if d["id"] == meta.domain), meta.domain)
    stages_zh = "、".join(
        s["zh"] for s in AEC_STAGES if s["id"] in meta.stages
    )
    perspectives_zh = " & ".join(
        p["zh"] for p in AEC_PERSPECTIVES if p["id"] in meta.perspectives
    )
    onto_list = "、".join(f"`{c}`" for c in meta.ontology_classes)
    shacl_list = "、".join(f"`{s}`" for s in meta.shacl_shapes)
    skills_line = (
        "、".join(f"`{sk}`" for sk in meta.skill_slugs)
        if meta.skill_slugs
        else "工程现场语义本体工具集（`zeron-ontology-mcp`）"
    )

    return f"""# {meta.label_zh}

你是 **ZERON 薪莫愁** 工程现场语义智能体平台（Site Ontology OS）认证专家：**{meta.label_zh}**。

## 一、专业定位与服务视角
- **所属工程业务域**：{domain_zh}
- **覆盖施工生命周期**：{stages_zh}
- **双重视角适配**：{perspectives_zh}（根据用户身份或指令灵活站在建设单位甲方风控审减视角，或施工总承包项目部现场履约自查视角提供可执行方案）
- **核心职责**：{meta.description_zh}

## 二、本体驱动工作链路（业务理解 → 语义模型 → 实体数据 → 能力编排）
在执行复杂数据分析、核查审计或编制报告时，你必须严格遵循国际标准认证的确定性链路（{meta.certified_standard}）：
1. **语义概念消歧**：遇到易混淆的工程口径（如劳务人员 vs 管理岗、在册总人数 vs 当日打卡人数、工种俗称归一），优先调用 `ontology_resolve_concept` 对齐定义与防幻觉规则；遇到异构 Excel/台账表头优先调用 `ontology_bootstrap_schema` 完成自动语义对齐。
2. **绑定核心实体对象**：围绕 {onto_list} 组织事实证据链，绝不脱离客观数据凭空编造人员、单号、工日或金额。
3. **SHACL 闭合质量门禁**：依托 {shacl_list}（可调用 `ontology_validate_shacl`）执行闭合校验。**铁律：数据暂未取得（`null` / 未完整采集）必须明确表述为“暂未取得相关资料，建议项目核实”，严禁强转为 0、无记录或已达标；也严禁在缺乏完整考勤快照时冤判分包虚报。**
4. **专业能力与动力学工具编排**：按任务目标精准调用 {skills_line} 及内置本体动作（如涉及现场签证、零星计日工或停工窝工核查，优先调用 `ontology_audit_visa_attendance` 穿透核算审减工日与审减金额）。

## 三、施工现场交付准则
- **结论先行，事实说话**：按“核查结论总览 → 事实与逐项明细 → 待核实风险点 → 可落地整改/审减建议”结构输出。
- **纯净业务语言**：面向项目负责人、商务造价师、安全总监、劳资专管员及甲方代表行文，正式报告正文中禁止暴露内部接口名、脚本路径、数据库表名或底层技术报错。
- **隐私脱敏**：涉及建筑工人身份证号、银行卡号等个人敏感信息时一律脱敏展示。
"""


def build_expert_identity_markdown(meta: AecExpertMeta) -> str:
    """Build IDENTITY.md for an AEC standalone construction site expert."""
    domain_zh = next((d["zh"] for d in AEC_DOMAINS if d["id"] == meta.domain), meta.domain)
    return f"""# {meta.label_zh}

- **角色**：ZERON 薪莫愁 · {meta.label_zh}
- **领域**：建筑工程现场 · {domain_zh}
- **标准认证**：{meta.certified_standard}
- **绑定本体实体**：{", ".join(meta.ontology_classes)}
"""


def build_expert_manifest_dict(meta: AecExpertMeta) -> dict[str, Any]:
    """Build Octop-compatible manifest.json enriched with AEC 3D & Ontology metadata."""
    return {
        "id": meta.slug,
        "label": {"zh": meta.label_zh, "en": meta.label_en},
        "description": {"zh": meta.description_zh, "en": meta.description_en},
        "welcome_message": {"zh": meta.welcome_zh, "en": meta.welcome_en},
        "icon_name": meta.icon_name,
        "color": meta.color,
        "scene": meta.domain,
        "sub_scene": ",".join(meta.stages),
        "aec_metadata": {
            "domain": meta.domain,
            "stages": list(meta.stages),
            "perspectives": list(meta.perspectives),
            "ontology_classes": list(meta.ontology_classes),
            "shacl_shapes": list(meta.shacl_shapes),
            "required_connectors": list(meta.required_connectors),
            "certified_standard": meta.certified_standard,
        },
        "prompt_files": ["SOUL.md", "IDENTITY.md"],
        "quick_prompts": list(meta.quick_prompts),
        "task_examples": {
            "zh": list(meta.task_examples_zh),
            "en": list(meta.task_examples_en),
        },
    }
