import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tabs,
  Tag,
  Upload,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  FileSpreadsheet,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { request, requestUpload } from "@/api/request";
import { useServerTimezone } from "@/hooks/useServerTimezone";
import { formatServerDateTime } from "@/utils/formatMessageTime";
import styles from "./index.module.less";

interface OntoClass {
  id: string;
  uri: string;
  upper_module: string;
  parent_class: string;
  label_zh: string;
  label_en: string;
  definition_zh: string;
  synonyms?: string[];
  key_properties?: string[];
}

interface BsddTrade {
  trade_id: string;
  bsdd_uri: string;
  national_code: string;
  name_zh: string;
  name_en: string;
  aliases: string[];
  requires_special_cert: boolean;
  daily_wage_min: number;
  daily_wage_max: number;
  ambiguous_requires_review?: boolean;
  ontostudio_certified?: boolean;
  certified_by?: string;
}

interface CertifiedMetric {
  id: string;
  label_zh: string;
  formula_spec: string;
  anti_hallucination_rules: string[];
}

interface AuditLogRow {
  audit_id: string;
  project_id: string;
  audit_kind: string;
  conforms: boolean;
  violation_count: number;
  warning_count: number;
  created_at: number;
}

interface OntoStudioPayload {
  ontology_id: string;
  version: string;
  standards_alignment: string[];
  quality_gate: {
    passed: boolean;
    oops_critical_pitfalls: string[];
    oops_important_pitfalls: string[];
    stats: {
      upper_module_count: number;
      class_count: number;
      object_property_count: number;
      certified_metric_count: number;
      shacl_shape_count: number;
      bsdd_trade_count: number;
      competency_question_count: number;
      cq_grounding_coverage: number;
    };
  };
  upper_modules: Array<{ id: string; label_zh: string; definition_zh: string }>;
  classes: OntoClass[];
  certified_metrics: CertifiedMetric[];
  bsdd_trades: BsddTrade[];
  shacl_shapes: Array<{
    shape_id: string;
    target_class: string;
    severity: string;
    name_zh: string;
    description_zh: string;
  }>;
  competency_questions: Array<{
    cq_id: string;
    domain: string;
    question_zh: string;
    target_classes: string[];
    kinetic_tool: string;
  }>;
  certifications: Array<{
    cert_id: string;
    cert_kind: string;
    target_key: string;
    status: string;
    certified_by: string;
    notes: string;
    updated_at: number;
  }>;
  recent_audits: AuditLogRow[];
}

interface BootstrapResult {
  source_name: string;
  inferred_ontology_class: string;
  class_confidence: number;
  certification_state: string;
  column_coverage_ratio: number;
  property_mappings: Array<{
    source_column: string;
    canonical_field: string;
    ontology_property: string;
    confidence: number;
  }>;
  unmapped_columns: string[];
  join_strategy: { tier: string; keys: string[]; note_zh: string };
  bsdd_trade_previews: Array<{
    raw_trade: string;
    normalized_trade_zh: string | null;
    bsdd_uri: string | null;
    requires_special_cert: boolean;
    ambiguous_requires_review: boolean;
  }>;
}

interface VisaAuditResponse {
  summary: {
    project_name: string;
    attendance_fetch_status: string;
    item_count: number;
    total_claimed_workdays: number;
    total_approved_workdays: number;
    total_deducted_workdays: number;
    total_claimed_amount_cny: number;
    total_approved_amount_cny: number;
    total_deducted_amount_cny: number;
    recommended_deduction_rate_pct: number;
  };
  items: Array<{
    visa_no: string;
    visa_date: string;
    crew_name: string;
    person_name: string;
    normalized_trade_zh: string;
    claimed_workdays: number;
    approved_workdays: number;
    claimed_amount_cny: number;
    deducted_amount_cny: number;
    audit_status: string;
    status_label_zh: string;
    finding_zh: string;
  }>;
}

interface ImpactSimResponse {
  event_label_zh: string;
  affected_zone: string;
  normalized_trade_zh: string;
  four_dimensional_impact: {
    schedule: { estimated_delay_days: number; assessment_zh: string };
    safety: { risk_level: string; assessment_zh: string };
    labor_payroll: { estimated_settlement_exposure_cny: number; assessment_zh: string };
    commercial_claim: { estimated_claim_exposure_cny: number; assessment_zh: string };
  };
  recommended_expert_teams: string[];
}

interface FileIngestResult {
  filename: string;
  row_count: number;
  projected_count: number;
  ingested_entities: number;
  bootstrap: BootstrapResult;
  shacl_report: {
    conforms: boolean;
    violation_count: number;
    warning_count: number;
  };
}

interface SiteEntityRow {
  entity_uid: string;
  project_id: string;
  ontology_cls: string;
  canonical_key: string;
  display_name: string;
  source_uri: string;
  fetch_status: string;
  confidence: number;
  valid_from: string;
  updated_at: number;
}

interface EntitySubgraphResponse {
  project_id: string;
  entity_count: number;
  link_count: number;
  entities: SiteEntityRow[];
}

const SAMPLE_VISA_PAYLOAD = {
  project_name: "贵阳某医疗健康产业园二期项目",
  visa_claims: [
    {
      visa_no: "QZ-101",
      visa_date: "2026-10-18",
      building_zone: "3#楼二层",
      visa_reason: "设计变更砌体拆除",
      crew_name: "砌筑一班",
      person_name: "张建国",
      trade_name: "瓦工",
      claimed_workdays: 1.0,
      claimed_unit_rate: 400,
    },
    {
      visa_no: "QZ-102",
      visa_date: "2026-10-18",
      building_zone: "5#楼一层",
      visa_reason: "零星修补重复报工",
      crew_name: "砌筑一班",
      person_name: "张建国",
      trade_name: "瓦工",
      claimed_workdays: 1.0,
      claimed_unit_rate: 400,
    },
    {
      visa_no: "QZ-103",
      visa_date: "2026-10-18",
      building_zone: "3#楼外架",
      visa_reason: "外架局部改搭",
      crew_name: "外架班",
      person_name: "李空挂",
      trade_name: "外架工",
      claimed_workdays: 1.0,
      claimed_unit_rate: 460,
    },
    {
      visa_no: "QZ-104",
      visa_date: "2026-10-18",
      building_zone: "现场办公区",
      visa_reason: "施工协调配合",
      crew_name: "项目部",
      person_name: "王施工员",
      trade_name: "普工",
      claimed_workdays: 1.0,
      claimed_unit_rate: 300,
    },
    {
      visa_no: "QZ-105",
      visa_date: "2026-10-18",
      building_zone: "地下室",
      visa_reason: "积水清理杂工",
      crew_name: "普工班",
      person_name: "赵杂工",
      trade_name: "小工",
      claimed_workdays: 1.0,
      claimed_unit_rate: 580,
    },
  ],
  attendance_records: [
    {
      work_date: "2026-10-18",
      person_name: "张建国",
      crew_name: "砌筑一班",
      person_type: "03",
      verified_workdays: 1.0,
    },
    {
      work_date: "2026-10-18",
      person_name: "赵杂工",
      crew_name: "普工班",
      person_type: "03",
      verified_workdays: 1.0,
    },
  ],
  roster_records: [
    {
      person_name: "王施工员",
      crew_name: "项目部",
      person_type: "01",
      trade_name: "施工员",
    },
  ],
};

export default function OntoStudioPage() {
  const { t } = useTranslation();
  const serverTimezone = useServerTimezone();
  const [data, setData] = useState<OntoStudioPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);

  // bSDD trade filter & certification modal state
  const [tradeQuery, setTradeQuery] = useState("");
  const [certTrade, setCertTrade] = useState<BsddTrade | null>(null);
  const [certForm] = Form.useForm<{
    extra_aliases: string;
    daily_wage_min: number;
    daily_wage_max: number;
    notes: string;
  }>();
  const [certSaving, setCertSaving] = useState(false);

  // AutoOntology bootstrapper & real Excel/CSV file ingest state
  const [bootSource, setBootSource] = useState("3#楼10月零星用工签证申报台账.xlsx");
  const [bootCols, setBootCols] = useState(
    "签证单号,用工日期,楼栋部位,所属班组,工人姓名,作业工种,签证工天,计日工单价",
  );
  const [bootSampleTrades, setBootSampleTrades] = useState("外架工,泥瓦工,小工,其它");
  const [bootRunning, setBootRunning] = useState(false);
  const [bootResult, setBootResult] = useState<BootstrapResult | null>(null);
  const [ingestProjectId, setIngestProjectId] = useState("default");
  const [ingestPersist, setIngestPersist] = useState(true);
  const [ingestUploading, setIngestUploading] = useState(false);
  const [ingestResult, setIngestResult] = useState<FileIngestResult | null>(null);

  // Live project entity graph viewer state
  const [entityProjectId, setEntityProjectId] = useState("default");
  const [entityClsFilter, setEntityClsFilter] = useState("");
  const [entityLoading, setEntityLoading] = useState(false);
  const [entityGraph, setEntityGraph] = useState<EntitySubgraphResponse | null>(null);

  // Visa cross-audit sandbox state
  const [visaFetchStatus, setVisaFetchStatus] = useState<"success" | "failed">("success");
  const [visaRunning, setVisaRunning] = useState(false);
  const [visaResult, setVisaResult] = useState<VisaAuditResponse | null>(null);

  // 4D Impact Simulator state
  const [simEvent, setSimEvent] = useState<
    "crew_mass_exit" | "weather_stoppage" | "special_cert_expiry" | "wage_account_shortfall"
  >("crew_mass_exit");
  const [simTrade, setSimTrade] = useState("外架工");
  const [simWorkers, setSimWorkers] = useState<number>(21);
  const [simDays, setSimDays] = useState<number>(3);
  const [simBalance, setSimBalance] = useState<number>(120000);
  const [simRunning, setSimRunning] = useState(false);
  const [simResult, setSimResult] = useState<ImpactSimResponse | null>(null);

  const loadStudio = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await request<OntoStudioPayload>("/ext/ontology/studio");
      setData(resp);
    } catch {
      message.error(t("ontoStudio.loadFailed", "加载语义本体工作台失败"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  const loadEntities = useCallback(
    async (projId?: string, clsFilter?: string) => {
      const targetProj = (projId ?? entityProjectId).trim() || "default";
      const targetCls = (clsFilter ?? entityClsFilter).trim();
      setEntityLoading(true);
      try {
        const params = new URLSearchParams({ project_id: targetProj, limit: "100" });
        if (targetCls) {
          params.set("ontology_cls", targetCls);
        }
        const res = await request<EntitySubgraphResponse>(
          `/ext/ontology/entities?${params.toString()}`,
        );
        setEntityGraph(res);
      } catch {
        message.error("加载项目实体图谱失败");
      } finally {
        setEntityLoading(false);
      }
    },
    [entityClsFilter, entityProjectId],
  );

  useEffect(() => {
    void loadStudio();
    void loadEntities("default", "");
  }, [loadEntities, loadStudio]);

  const handleProactiveScan = async () => {
    setScanning(true);
    try {
      const res = await request<{
        scanned_projects: number;
        total_violations: number;
        total_warnings: number;
      }>("/ext/ontology/proactive-scan", {
        method: "POST",
        body: JSON.stringify({ project_id: "" }),
      });
      message.success(
        `主动巡检完成：扫描 ${res.scanned_projects} 个项目图谱，违规 ${res.total_violations} 项，预警 ${res.total_warnings} 项`,
      );
      void loadStudio();
    } catch {
      message.error("主动巡检执行失败");
    } finally {
      setScanning(false);
    }
  };

  const openCertifyModal = (trade: BsddTrade) => {
    setCertTrade(trade);
    certForm.setFieldsValue({
      extra_aliases: "",
      daily_wage_min: trade.daily_wage_min,
      daily_wage_max: trade.daily_wage_max,
      notes: "按本项目所在地住建市场指导价校准认证",
    });
  };

  const handleSaveCertify = async () => {
    if (!certTrade) return;
    const vals = await certForm.validateFields();
    setCertSaving(true);
    try {
      const extraAliases = (vals.extra_aliases || "")
        .split(/[,，、\s]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      await request("/ext/ontology/certify", {
        method: "POST",
        body: JSON.stringify({
          cert_kind: "trade_alias_override",
          target_key: certTrade.trade_id,
          status: "certified",
          payload: {
            extra_aliases: extraAliases,
            daily_wage_min: vals.daily_wage_min,
            daily_wage_max: vals.daily_wage_max,
          },
          notes: vals.notes || "",
        }),
      });
      message.success(`已完成「${certTrade.name_zh}」OntoStudio 人机认证签发`);
      setCertTrade(null);
      void loadStudio();
    } catch {
      message.error("认证签发失败");
    } finally {
      setCertSaving(false);
    }
  };

  const handleRunBootstrap = async () => {
    setBootRunning(true);
    try {
      const cols = bootCols
        .split(/[,，\n]+/)
        .map((c) => c.trim())
        .filter(Boolean);
      const tradeCol = cols.find((c) => c.includes("工种")) || "作业工种";
      const sampleRows = bootSampleTrades
        .split(/[,，、]+/)
        .map((s) => s.trim())
        .filter(Boolean)
        .map((tr) => ({ [tradeCol]: tr }));
      const res = await request<BootstrapResult>("/ext/ontology/bootstrap", {
        method: "POST",
        body: JSON.stringify({
          source_name: bootSource.trim() || "未命名台账.xlsx",
          columns: cols,
          sample_rows: sampleRows,
        }),
      });
      setBootResult(res);
    } catch {
      message.error("AutoOntology 表头自举推断失败");
    } finally {
      setBootRunning(false);
    }
  };

  const handleCertifyBootstrap = async () => {
    if (!bootResult) return;
    try {
      await request("/ext/ontology/certify", {
        method: "POST",
        body: JSON.stringify({
          cert_kind: "schema_mapping_cert",
          target_key: bootResult.source_name,
          status: "certified",
          payload: {
            inferred_ontology_class: bootResult.inferred_ontology_class,
            property_mappings: bootResult.property_mappings,
            join_strategy: bootResult.join_strategy,
          },
          notes: "由 OntoStudio 业务专家确认字段映射并签发认证",
        }),
      });
      message.success("已将该异构表映射签发认证至 OntoStudio");
      void loadStudio();
    } catch {
      message.error("签发失败");
    }
  };

  const handleIngestFile = async (file: File) => {
    setIngestUploading(true);
    try {
      const targetProj = ingestProjectId.trim() || "default";
      const formData = new FormData();
      formData.append("file", file);
      formData.append("project_id", targetProj);
      formData.append("persist_entities", ingestPersist ? "true" : "false");
      const res = await requestUpload<FileIngestResult>("/ext/ontology/ingest-file", formData);
      setIngestResult(res);
      setBootResult(res.bootstrap);
      setBootSource(res.filename);
      message.success(
        `解析完成：共 ${res.row_count} 行，识别为 ${res.bootstrap.inferred_ontology_class}，已入图 ${res.ingested_entities} 条实体`,
      );
      if (res.ingested_entities > 0) {
        setEntityProjectId(targetProj);
        void loadStudio();
        void loadEntities(targetProj, entityClsFilter);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "上传解析失败";
      message.error(msg);
    } finally {
      setIngestUploading(false);
    }
  };

  const handleRunVisaSandbox = async () => {
    setVisaRunning(true);
    try {
      const res = await request<VisaAuditResponse>("/ext/ontology/audit/visa-attendance", {
        method: "POST",
        body: JSON.stringify({
          project_id: "ontostudio-sandbox",
          ...SAMPLE_VISA_PAYLOAD,
          attendance_fetch_status: visaFetchStatus,
          persist_audit: true,
        }),
      });
      setVisaResult(res);
      void loadStudio();
    } catch {
      message.error("签证反虚报沙盒演练失败");
    } finally {
      setVisaRunning(false);
    }
  };

  const handleRunImpactSim = async () => {
    setSimRunning(true);
    try {
      const res = await request<ImpactSimResponse>("/ext/ontology/simulate-impact", {
        method: "POST",
        body: JSON.stringify({
          project_name: "贵阳某医疗健康产业园二期项目",
          event_type: simEvent,
          affected_workers: simWorkers,
          duration_days: simDays,
          trade_name: simTrade,
          building_zone: "3#楼主体结构",
          dedicated_account_balance_cny: simBalance,
        }),
      });
      setSimResult(res);
    } catch {
      message.error("四维连锁推演失败");
    } finally {
      setSimRunning(false);
    }
  };

  const filteredTrades = useMemo(() => {
    if (!data) return [];
    const q = tradeQuery.trim().toLowerCase();
    if (!q) return data.bsdd_trades;
    return data.bsdd_trades.filter((tr) =>
      [tr.name_zh, tr.name_en, tr.national_code, tr.bsdd_uri, ...tr.aliases]
        .join(" ")
        .toLowerCase()
        .includes(q),
    );
  }, [data, tradeQuery]);

  const tradeColumns: ColumnsType<BsddTrade> = [
    {
      title: "标准工种（bSDD）",
      dataIndex: "name_zh",
      render: (val: string, row) => (
        <Space size={6} wrap>
          <strong>{val}</strong>
          {row.requires_special_cert && <Tag color="red">特种持证</Tag>}
          {row.ambiguous_requires_review && <Tag color="orange">兜底复核</Tag>}
          {row.ontostudio_certified && <Tag color="blue">已认证覆写</Tag>}
        </Space>
      ),
    },
    {
      title: "国家职业分类编码",
      dataIndex: "national_code",
      width: 140,
    },
    {
      title: "现场俗称别名映射",
      dataIndex: "aliases",
      render: (aliases: string[]) => (
        <div className={styles.chipRow}>
          {aliases.map((a) => (
            <Tag key={a} bordered={false}>
              {a}
            </Tag>
          ))}
        </div>
      ),
    },
    {
      title: "日薪指导区间（元/工日）",
      key: "wage",
      width: 170,
      render: (_, row) => `${row.daily_wage_min} ~ ${row.daily_wage_max}`,
    },
    {
      title: "OntoStudio 认证",
      key: "action",
      width: 130,
      render: (_, row) => (
        <Button size="small" onClick={() => openCertifyModal(row)}>
          校准认证
        </Button>
      ),
    },
  ];

  const auditColumns: ColumnsType<AuditLogRow> = [
    { title: "审计编号", dataIndex: "audit_id", width: 150 },
    { title: "项目范围", dataIndex: "project_id", width: 150 },
    { title: "核验引擎", dataIndex: "audit_kind", width: 190 },
    {
      title: "SHACL 状态",
      dataIndex: "conforms",
      width: 110,
      render: (ok: boolean) =>
        ok ? <Tag color="green">合规通过</Tag> : <Tag color="red">发现异常</Tag>,
    },
    {
      title: "违规 / 预警",
      key: "counts",
      width: 120,
      render: (_, r) => `${r.violation_count} / ${r.warning_count}`,
    },
    {
      title: "记录时间",
      dataIndex: "created_at",
      render: (ts: number) => formatServerDateTime(ts, serverTimezone),
    },
  ];

  const entityColumns: ColumnsType<SiteEntityRow> = [
    {
      title: "工程实体类",
      dataIndex: "ontology_cls",
      width: 170,
      render: (cls: string) => <Tag color="blue">{cls}</Tag>,
    },
    {
      title: "展示名称 / 业务键",
      key: "name",
      render: (_, r) => (
        <div>
          <strong>{r.display_name || r.canonical_key}</strong>
          <div style={{ fontSize: 11, color: "var(--fn-text-tertiary)" }}>{r.canonical_key}</div>
        </div>
      ),
    },
    {
      title: "三态采集状态",
      dataIndex: "fetch_status",
      width: 115,
      render: (st: string) => (
        <Tag color={st === "success" ? "green" : st === "failed" ? "red" : "orange"}>{st}</Tag>
      ),
    },
    {
      title: "溯源 URI",
      dataIndex: "source_uri",
      ellipsis: true,
    },
    {
      title: "生效期",
      dataIndex: "valid_from",
      width: 115,
      render: (v: string) => v || "—",
    },
    {
      title: "入图时间",
      dataIndex: "updated_at",
      width: 165,
      render: (ts: number) => formatServerDateTime(ts, serverTimezone),
    },
  ];

  if (loading && !data) {
    return (
      <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <Spin />
      </div>
    );
  }

  if (!data) {
    return (
      <div className={styles.studioRoot}>
        <Alert type="error" showIcon message="无法加载 OntoStudio 语义本体工作台数据" />
      </div>
    );
  }

  const st = data.quality_gate.stats;

  return (
    <div className={styles.studioRoot}>
      <div className={styles.heroBar}>
        <div className={styles.heroTitleBlock}>
          <div className={styles.heroTitle}>
            <Cpu size={18} style={{ color: "#1677ff" }} />
            <span>OntoStudio · 工程现场语义本体工作台</span>
            <Tag color={data.quality_gate.passed ? "green" : "red"}>
              {data.quality_gate.passed
                ? "OntoFlow 质量门禁通过 · OOPS! 0 缺陷"
                : "门禁待修复"}
            </Tag>
          </div>
          <div className={styles.heroSub}>
            对齐 ISO 19650 / DiCon 0.5 / buildingSMART ifcOWL &amp; bSDD / W3C SHACL / AutoOntology MCP 标准（版本 {data.version}）
          </div>
        </div>
        <div className={styles.heroActions}>
          <Button
            icon={<Activity size={14} />}
            loading={scanning}
            onClick={() => void handleProactiveScan()}
          >
            执行主动 SHACL 巡检
          </Button>
          <Button icon={<RefreshCw size={14} />} onClick={() => void loadStudio()}>
            刷新本体状态
          </Button>
        </div>
      </div>

      <div className={styles.statGrid}>
        <div className={styles.statCard}>
          <span className={styles.statLabel}>DiCon 工程实体类</span>
          <span className={styles.statValue}>{st.class_count}</span>
          <span className={styles.statHint}>{st.upper_module_count} 大上层模块 · {st.object_property_count} 关系边</span>
        </div>
        <div className={styles.statCard}>
          <span className={styles.statLabel}>bSDD 标准建筑工种</span>
          <span className={styles.statValue}>{st.bsdd_trade_count}</span>
          <span className={styles.statHint}>已认证覆写 {data.certifications.length} 项</span>
        </div>
        <div className={styles.statCard}>
          <span className={styles.statLabel}>W3C SHACL 闭合规则</span>
          <span className={styles.statValue}>{st.shacl_shape_count}</span>
          <span className={styles.statHint}>三态零误报 + 特种持证 + 反虚报</span>
        </div>
        <div className={styles.statCard}>
          <span className={styles.statLabel}>ISO 19650 能力问题覆盖</span>
          <span className={styles.statValue}>{Math.round(st.cq_grounding_coverage * 100)}%</span>
          <span className={styles.statHint}>共 {st.competency_question_count} 项 CQs 100% 锚定本体</span>
        </div>
      </div>

      <Tabs
        defaultActiveKey="model"
        items={[
          {
            key: "model",
            label: (
              <Space size={6}>
                <Database size={14} />
                <span>本体模型与防幻觉口径</span>
              </Space>
            ),
            children: (
              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                <Card size="small" title="认证确定性指标与零幻觉红线" className={styles.panelCard}>
                  <div className={styles.sectionGrid}>
                    {data.certified_metrics.map((m) => (
                      <div key={m.id} className={styles.entityCard}>
                        <div className={styles.entityName}>{m.label_zh}</div>
                        <Tag color="blue" bordered={false} style={{ alignSelf: "flex-start" }}>
                          {m.id}
                        </Tag>
                        <div className={styles.entityDesc}>
                          {m.anti_hallucination_rules.map((r, i) => (
                            <div key={i}>• {r}</div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>

                <Card size="small" title={`工程现场核心实体类（共 ${data.classes.length} 类）`} className={styles.panelCard}>
                  <div className={styles.sectionGrid}>
                    {data.classes.map((cls) => (
                      <div key={cls.id} className={styles.entityCard}>
                        <div className={styles.entityCardHeader}>
                          <span className={styles.entityName}>{cls.label_zh}</span>
                          <Tag bordered={false}>{cls.upper_module}</Tag>
                        </div>
                        <div style={{ fontSize: 11, color: "var(--fn-text-tertiary)" }}>
                          {cls.uri} ← {cls.parent_class}
                        </div>
                        <div className={styles.entityDesc}>{cls.definition_zh}</div>
                        <div className={styles.chipRow}>
                          {(cls.key_properties ?? []).map((p) => (
                            <Tag key={p} bordered={false} style={{ fontSize: 11 }}>
                              {p}
                            </Tag>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>
              </div>
            ),
          },
          {
            key: "trades",
            label: (
              <Space size={6}>
                <ShieldCheck size={14} />
                <span>bSDD 工种词典与人机认证</span>
              </Space>
            ),
            children: (
              <Card
                size="small"
                title="buildingSMART bSDD 建筑工种词典（支持 OntoStudio 在线校准认证）"
                extra={
                  <Input
                    size="small"
                    allowClear
                    placeholder="搜索工种名、俗称（如外架工/瓦工）…"
                    style={{ width: 260 }}
                    value={tradeQuery}
                    onChange={(e) => setTradeQuery(e.target.value)}
                  />
                }
              >
                <Table
                  rowKey="trade_id"
                  size="small"
                  columns={tradeColumns}
                  dataSource={filteredTrades}
                  pagination={{ pageSize: 10 }}
                />
              </Card>
            ),
          },
          {
            key: "bootstrap",
            label: (
              <Space size={6}>
                <Sparkles size={14} />
                <span>AutoOntology 实表入图</span>
              </Space>
            ),
            children: (
              <Space direction="vertical" style={{ width: "100%" }} size={16}>
                <Card
                  size="small"
                  title="真实 Excel (.xlsx) / CSV 工地台账直传解析与自动入图"
                >
                  <Space wrap align="center">
                    <Input
                      style={{ width: 220 }}
                      addonBefore="归属项目"
                      value={ingestProjectId}
                      onChange={(e) => setIngestProjectId(e.target.value)}
                      placeholder="default 或项目编号"
                    />
                    <Space size={6}>
                      <span>同步入图：</span>
                      <Switch checked={ingestPersist} onChange={setIngestPersist} />
                    </Space>
                    <Upload
                      accept=".xlsx,.csv"
                      showUploadList={false}
                      beforeUpload={(file) => {
                        void handleIngestFile(file);
                        return false;
                      }}
                    >
                      <Button
                        type="primary"
                        icon={<FileSpreadsheet size={14} />}
                        loading={ingestUploading}
                      >
                        上传 Excel / CSV 台账并解析入图
                      </Button>
                    </Upload>
                  </Space>

                  {ingestResult && (
                    <Alert
                      style={{ marginTop: 12 }}
                      type={ingestResult.shacl_report.conforms ? "success" : "warning"}
                      showIcon
                      message={`已解析「${ingestResult.filename}」：共读取 ${ingestResult.row_count} 行，标准投影 ${ingestResult.projected_count} 条，写入项目实体图谱 ${ingestResult.ingested_entities} 条`}
                      description={`W3C SHACL 闭合校验：${ingestResult.shacl_report.conforms ? "全部合规" : `违规 ${ingestResult.shacl_report.violation_count} 项`}，预警 ${ingestResult.shacl_report.warning_count} 项。可直接在下方查看字段映射或切换至“实体图谱”页签检索。`}
                    />
                  )}
                </Card>

                <Card size="small" title="AutoOntology 表头自举推断与认证签发（Generation-Certification Loop）">
                  <Space direction="vertical" style={{ width: "100%" }} size={12}>
                  <Space wrap>
                    <Button
                      size="small"
                      onClick={() => {
                        setBootSource("3#楼10月零星用工签证申报台账.xlsx");
                        setBootCols("签证单号,用工日期,楼栋部位,所属班组,工人姓名,作业工种,签证工天,计日工单价");
                        setBootSampleTrades("外架工,泥瓦工,小工,其它");
                      }}
                    >
                      载入样板：现场签证表
                    </Button>
                    <Button
                      size="small"
                      onClick={() => {
                        setBootSource("10月农民工工资专户代发汇总表.xlsx");
                        setBootCols("发放月份,身份证号,工人姓名,所属班组,作业工种,考勤天数,实发金额");
                        setBootSampleTrades("钢筋班,模板工,焊工");
                      }}
                    >
                      载入样板：工资代发册
                    </Button>
                    <Button
                      size="small"
                      onClick={() => {
                        setBootSource("特种作业人员持证上岗台账.xlsx");
                        setBootCols("身份证号,姓名,作业工种,特种证号,有效期至");
                        setBootSampleTrades("塔吊司机,外架工,临电电工");
                      }}
                    >
                      载入样板：特种证台账
                    </Button>
                  </Space>
                  <Input
                    addonBefore="数据源/台账名"
                    value={bootSource}
                    onChange={(e) => setBootSource(e.target.value)}
                  />
                  <Input.TextArea
                    rows={2}
                    value={bootCols}
                    onChange={(e) => setBootCols(e.target.value)}
                    placeholder="输入逗号分隔的 Excel/CSV 列名"
                  />
                  <Input
                    addonBefore="样板工种值"
                    value={bootSampleTrades}
                    onChange={(e) => setBootSampleTrades(e.target.value)}
                  />
                  <Space>
                    <Button
                      type="primary"
                      icon={<Play size={14} />}
                      loading={bootRunning}
                      onClick={() => void handleRunBootstrap()}
                    >
                      运行 AutoOntology 推断
                    </Button>
                    {bootResult && (
                      <Button
                        icon={<CheckCircle2 size={14} />}
                        onClick={() => void handleCertifyBootstrap()}
                      >
                        认证签发至 OntoStudio
                      </Button>
                    )}
                  </Space>

                  {bootResult && (
                    <Alert
                      type="info"
                      showIcon
                      message={`推断目标工程实体类：${bootResult.inferred_ontology_class}（置信度 ${Math.round(bootResult.class_confidence * 100)}%，列映射覆盖率 ${Math.round(bootResult.column_coverage_ratio * 100)}%）`}
                      description={
                        <div style={{ marginTop: 6 }}>
                          <div>
                            <strong>主键对齐策略：</strong>
                            {bootResult.join_strategy.note_zh}
                          </div>
                          <div style={{ marginTop: 6 }} className={styles.chipRow}>
                            {bootResult.property_mappings.map((m) => (
                              <Tag key={m.source_column} color="blue">
                                {m.source_column} → {m.ontology_property}
                              </Tag>
                            ))}
                          </div>
                        </div>
                      }
                    />
                  )}
                  </Space>
                </Card>
              </Space>
            ),
          },
          {
            key: "visa",
            label: (
              <Space size={6}>
                <Wrench size={14} />
                <span>签证反虚报沙盒</span>
              </Space>
            ),
            children: (
              <Card size="small" title="商务×劳资跨界：现场签证与实名考勤穿透反虚报演练">
                <Space wrap style={{ marginBottom: 12 }}>
                  <span>考勤数据源状态（三态闭合测试）：</span>
                  <Select
                    size="small"
                    style={{ width: 220 }}
                    value={visaFetchStatus}
                    onChange={(v) => setVisaFetchStatus(v)}
                    options={[
                      { value: "success", label: "完整成功采集（执行全项审减）" },
                      { value: "failed", label: "接口采集失败（验证三态防冤判）" },
                    ]}
                  />
                  <Button
                    type="primary"
                    icon={<Play size={14} />}
                    loading={visaRunning}
                    onClick={() => void handleRunVisaSandbox()}
                  >
                    运行 5 笔典型签证穿透审计
                  </Button>
                </Space>

                {visaResult && (
                  <Space direction="vertical" style={{ width: "100%" }} size={12}>
                    <Alert
                      type={visaResult.summary.total_deducted_amount_cny > 0 ? "warning" : "success"}
                      showIcon
                      message={`申报 ${visaResult.summary.total_claimed_workdays} 工日（¥${visaResult.summary.total_claimed_amount_cny.toLocaleString()}） → 建议核定 ${visaResult.summary.total_approved_workdays} 工日，建议审减 ${visaResult.summary.total_deducted_workdays} 工日 / ¥${visaResult.summary.total_deducted_amount_cny.toLocaleString()}（审减率 ${visaResult.summary.recommended_deduction_rate_pct}%）`}
                    />
                    <Table
                      rowKey="visa_no"
                      size="small"
                      pagination={false}
                      dataSource={visaResult.items}
                      columns={[
                        { title: "签证单号", dataIndex: "visa_no", width: 95 },
                        { title: "班组/人员", key: "who", width: 150, render: (_, r) => `${r.crew_name} / ${r.person_name}` },
                        { title: "标准工种", dataIndex: "normalized_trade_zh", width: 95 },
                        { title: "申报→核定工日", key: "days", width: 120, render: (_, r) => `${r.claimed_workdays} → ${r.approved_workdays}` },
                        { title: "建议审减(元)", dataIndex: "deducted_amount_cny", width: 110 },
                        {
                          title: "核查结论",
                          dataIndex: "status_label_zh",
                          render: (lbl: string, r) => (
                            <div>
                              <Tag color={r.audit_status === "verified_consistent" ? "green" : r.audit_status === "pending_attendance_evidence" ? "blue" : "red"}>
                                {lbl}
                              </Tag>
                              <div style={{ fontSize: 12, color: "var(--fn-text-secondary)" }}>{r.finding_zh}</div>
                            </div>
                          ),
                        },
                      ]}
                    />
                  </Space>
                )}
              </Card>
            ),
          },
          {
            key: "impact",
            label: (
              <Space size={6}>
                <Activity size={14} />
                <span>四维推演·实体图谱·审计轨迹</span>
              </Space>
            ),
            children: (
              <Space direction="vertical" style={{ width: "100%" }} size={16}>
                <Card size="small" title="工程现场突发事件四维连锁推演（Kinetic Impact Simulator）">
                  <Space wrap>
                    <Select
                      value={simEvent}
                      style={{ width: 220 }}
                      onChange={(v) => setSimEvent(v)}
                      options={[
                        { value: "crew_mass_exit", label: "班组异常集中退场" },
                        { value: "weather_stoppage", label: "极端暴雨气象停工" },
                        { value: "special_cert_expiry", label: "特种作业无证/逾期停工" },
                        { value: "wage_account_shortfall", label: "农民工工资专户余额预警" },
                      ]}
                    />
                    <Input
                      style={{ width: 150 }}
                      addonBefore="工种"
                      value={simTrade}
                      onChange={(e) => setSimTrade(e.target.value)}
                    />
                    <InputNumber
                      min={1}
                      max={500}
                      addonBefore="波及人数"
                      value={simWorkers}
                      onChange={(v) => setSimWorkers(Number(v || 1))}
                    />
                    <InputNumber
                      min={1}
                      max={60}
                      addonBefore="持续天数"
                      value={simDays}
                      onChange={(v) => setSimDays(Number(v || 1))}
                    />
                    <InputNumber
                      min={0}
                      step={50000}
                      addonBefore="专户余额(元)"
                      value={simBalance}
                      onChange={(v) => setSimBalance(Number(v || 0))}
                    />
                    <Button
                      type="primary"
                      icon={<Play size={14} />}
                      loading={simRunning}
                      onClick={() => void handleRunImpactSim()}
                    >
                      执行四维推演
                    </Button>
                  </Space>

                  {simResult && (
                    <div className={styles.impactGrid}>
                      <Card size="small" title="1. 关键线路工期影响">
                        <Tag color="purple">预计滞后 {simResult.four_dimensional_impact.schedule.estimated_delay_days} 天</Tag>
                        <p style={{ marginTop: 8, fontSize: 12 }}>
                          {simResult.four_dimensional_impact.schedule.assessment_zh}
                        </p>
                      </Card>
                      <Card size="small" title="2. 现场安全 HSE 风险">
                        <Tag color="red">风险等级：{simResult.four_dimensional_impact.safety.risk_level}</Tag>
                        <p style={{ marginTop: 8, fontSize: 12 }}>
                          {simResult.four_dimensional_impact.safety.assessment_zh}
                        </p>
                      </Card>
                      <Card size="small" title="3. 劳资专户与欠薪预警">
                        <Tag color="blue">
                          结清参考敞口 ¥{simResult.four_dimensional_impact.labor_payroll.estimated_settlement_exposure_cny.toLocaleString()}
                        </Tag>
                        <p style={{ marginTop: 8, fontSize: 12 }}>
                          {simResult.four_dimensional_impact.labor_payroll.assessment_zh}
                        </p>
                      </Card>
                      <Card size="small" title="4. 商务签证反索赔敞口">
                        <Tag color="gold">
                          签证争议参考 ¥{simResult.four_dimensional_impact.commercial_claim.estimated_claim_exposure_cny.toLocaleString()}
                        </Tag>
                        <p style={{ marginTop: 8, fontSize: 12 }}>
                          {simResult.four_dimensional_impact.commercial_claim.assessment_zh}
                        </p>
                      </Card>
                    </div>
                  )}
                </Card>

                <Card
                  size="small"
                  title="项目双时态实体图谱浏览器（Project Entity Graph）"
                  extra={
                    <Space size={8} wrap>
                      <Input
                        size="small"
                        style={{ width: 150 }}
                        addonBefore="项目"
                        value={entityProjectId}
                        onChange={(e) => setEntityProjectId(e.target.value)}
                      />
                      <Select
                        size="small"
                        style={{ width: 180 }}
                        value={entityClsFilter}
                        onChange={(v) => setEntityClsFilter(v)}
                        options={[
                          { value: "", label: "全部工程实体类" },
                          { value: "SiteVisaEvent", label: "SiteVisaEvent（现场签证）" },
                          { value: "SiteWorker", label: "SiteWorker（实名工人）" },
                          { value: "SpecialOperationCert", label: "SpecialOperationCert（特种证）" },
                          { value: "WageDisbursementBatch", label: "WageDisbursementBatch（工资代发）" },
                          { value: "AttendanceRecord", label: "AttendanceRecord（考勤记录）" },
                          { value: "WorkTask", label: "WorkTask（进度任务）" },
                        ]}
                      />
                      <Button
                        size="small"
                        type="primary"
                        loading={entityLoading}
                        onClick={() => void loadEntities()}
                      >
                        检索图谱
                      </Button>
                    </Space>
                  }
                >
                  <Space style={{ marginBottom: 10 }}>
                    <Tag color="blue">实体节点：{entityGraph?.entity_count ?? 0}</Tag>
                    <Tag color="purple">语义关系边：{entityGraph?.link_count ?? 0}</Tag>
                  </Space>
                  <Table
                    rowKey="entity_uid"
                    size="small"
                    loading={entityLoading}
                    columns={entityColumns}
                    dataSource={entityGraph?.entities ?? []}
                    pagination={{ pageSize: 8 }}
                  />
                </Card>

                <Card size="small" title="最近 SHACL 校验、签证审减与主动巡检轨迹">
                  <Table
                    rowKey="audit_id"
                    size="small"
                    columns={auditColumns}
                    dataSource={data.recent_audits}
                    pagination={{ pageSize: 8 }}
                  />
                </Card>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={!!certTrade}
        title={certTrade ? `OntoStudio 工种词典校准认证 · ${certTrade.name_zh}` : ""}
        onCancel={() => setCertTrade(null)}
        onOk={() => void handleSaveCertify()}
        confirmLoading={certSaving}
        okText="签发认证"
      >
        <Form form={certForm} layout="vertical">
          <Form.Item name="extra_aliases" label="追加本地施工俗称别名（逗号分隔）">
            <Input placeholder="例如：高空架工, 悬挑架子工" />
          </Form.Item>
          <Space>
            <Form.Item name="daily_wage_min" label="日薪指导底线（元）" rules={[{ required: true }]}>
              <InputNumber min={50} max={2000} />
            </Form.Item>
            <Form.Item name="daily_wage_max" label="日薪指导上限（元）" rules={[{ required: true }]}>
              <InputNumber min={50} max={3000} />
            </Form.Item>
          </Space>
          <Form.Item name="notes" label="认证说明（依据文件/区域指导价）">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
