import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { Button, Drawer, Input, Result, Segmented, Select, Spin, Tag, Tooltip } from "antd";
import { message } from "@/utils/antdMessage";
import {
  Bookmark,
  Building2,
  CheckCircle,
  Download,
  FolderKanban,
  HardHat,
  Layers,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import cx from "classnames";
import PillScroller from "@/components/PillScroller";
import { request } from "@/api/request";
import type {
  ExpertHubListResponse,
  ExpertMarketQuickPrompt,
  MarketExpert,
} from "@/api/modules/expertMarket";
import type { PublishedExpert } from "@/api/modules/publishedExperts";
import { PublishedExpertCard } from "@/pages/Experts/components/PublishedExpertCard";
import { OctopEmptyMascot } from "@/components/EmptyState";
import { FadeInImg } from "@/components/FadeInImg";
import { CardSkeleton } from "@/components/Skeleton";
import Markdown from "@/components/Markdown/LazyMarkdown";
import { apiErrorMessage } from "@/utils/apiError";
import { isCatalogNetworkError } from "@/utils/networkError";
import { pickLocale } from "@/utils/localizedText";
import { pastelIconBackground } from "@/utils/pastelIconBackground";
import {
  parseWorkflowFrontmatterMeta,
  splitMarkdownFrontmatter,
} from "@/utils/markdown";
import { iconForName } from "@/pages/Experts/components/iconForName";
import {
  MARKET_SCENE_FEATURED,
  visibleMarketExperts,
} from "@/pages/Experts/components/marketFeatured";
import styles from "@/pages/Experts/index.module.less";

export interface AecMetadata {
  domain?: string;
  stages?: string[];
  perspectives?: string[];
  ontology_classes?: string[];
  shacl_shapes?: string[];
  required_connectors?: string[];
  certified_standard?: string;
}

export interface AecTaxonomyEntry {
  id: string;
  zh: string;
  en: string;
}

export interface AecMarketExpert extends MarketExpert {
  aec_metadata?: AecMetadata;
}

interface AecHubListResponse extends ExpertHubListResponse {
  items: AecMarketExpert[];
  taxonomy?: {
    domains?: AecTaxonomyEntry[];
    stages?: AecTaxonomyEntry[];
    perspectives?: AecTaxonomyEntry[];
  };
}

interface ProjectRecommendationItem {
  project_id: string;
  name: string;
  lifecycle_stage: string;
  perspective: string;
  recommended_experts: Array<{
    slug: string;
    label_zh: string;
    domain: string;
    featured: boolean;
  }>;
}

interface ProjectRecommendationsResponse {
  projects: ProjectRecommendationItem[];
}

interface ExpertMarketTabProps {
  lang: "zh" | "en";
  installedExpertIds: Set<string>;
  onRequestCreate: (expert: MarketExpert) => void;
  publishedExperts: PublishedExpert[];
  publishedLoading: boolean;
  onInstallPublished: (expert: PublishedExpert) => void;
  onPublishedChanged: () => void;
}

const SCENE_ALL = "";
const STAGE_ALL = "";
const PERSPECTIVE_ALL = "";
const SOURCE_REMOTE = "remote";
const SOURCE_PUBLISHED = "published";

const DEFAULT_AEC_STAGES: AecTaxonomyEntry[] = [
  { id: "bidding_mobilization", zh: "招采与进场准备", en: "Bidding & Mobilization" },
  { id: "foundation", zh: "地基与基础阶段", en: "Foundation Stage" },
  { id: "structure", zh: "主体结构阶段", en: "Main Structure" },
  { id: "mep_finishing", zh: "机电与装饰装修", en: "MEP & Finishing" },
  { id: "settlement", zh: "竣工验收与结算", en: "Handover & Settlement" },
];

const DEFAULT_AEC_PERSPECTIVES: AecTaxonomyEntry[] = [
  { id: "owner", zh: "建设单位（甲方/监管）", en: "Project Owner" },
  { id: "contractor", zh: "施工总承包（项目部）", en: "General Contractor" },
];

function descOf(expert: MarketExpert, lang: "zh" | "en"): string {
  return pickLocale(expert.description, lang) || "";
}

function labelOf(expert: MarketExpert, lang: "zh" | "en"): string {
  return pickLocale(expert.label, lang) || expert.slug;
}

function sceneLabel(
  scene: string,
  t: TFunction,
  domainMap: Record<string, AecTaxonomyEntry>,
  lang: "zh" | "en",
): string {
  if (!scene) return t("experts.sceneAll", "全部业务域");
  const entry = domainMap[scene];
  if (entry) return lang === "zh" ? entry.zh : entry.en;
  return t(`experts.scenes.${scene}`, { defaultValue: scene });
}

function promptText(
  prompt: ExpertMarketQuickPrompt,
  lang: "zh" | "en",
  field: "title" | "description",
): string {
  return pickLocale(prompt[field], lang) || "";
}

function taskExampleTexts(expert: MarketExpert, lang: "zh" | "en"): string[] {
  const raw = expert.task_examples;
  if (!raw) return [];
  const primary = lang === "zh" ? raw.zh : raw.en;
  const fallback = lang === "zh" ? raw.en : raw.zh;
  const picked = primary?.length ? primary : fallback;
  return (picked ?? []).map((item) => item.trim()).filter(Boolean);
}

function buildAecHubQuery(query: string, stage: string, perspective: string): string {
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  if (stage.trim()) params.set("stage", stage.trim());
  if (perspective.trim()) params.set("perspective", perspective.trim());
  const qs = params.toString();
  return qs ? `/experts/hub?${qs}` : "/experts/hub";
}

export default function ExpertMarketTab({
  lang,
  installedExpertIds,
  onRequestCreate,
  publishedExperts,
  publishedLoading,
  onInstallPublished,
  onPublishedChanged,
}: ExpertMarketTabProps) {
  const { t } = useTranslation();
  const [items, setItems] = useState<AecMarketExpert[]>([]);
  const [scenes, setScenes] = useState<string[]>([]);
  const [domainsMeta, setDomainsMeta] = useState<AecTaxonomyEntry[]>([]);
  const [stagesMeta, setStagesMeta] = useState<AecTaxonomyEntry[]>(DEFAULT_AEC_STAGES);
  const [perspectivesMeta, setPerspectivesMeta] = useState<AecTaxonomyEntry[]>(
    DEFAULT_AEC_PERSPECTIVES,
  );
  const [activeScene, setActiveScene] = useState<string>( SCENE_ALL );
  const [activeStage, setActiveStage] = useState<string>(STAGE_ALL);
  const [activePerspective, setActivePerspective] = useState<string>(PERSPECTIVE_ALL);
  const [source, setSource] = useState<
    typeof SOURCE_REMOTE | typeof SOURCE_PUBLISHED
  >(SOURCE_REMOTE);
  const [keyword, setKeyword] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [networkFailure, setNetworkFailure] = useState(false);
  const [listQuery, setListQuery] = useState<string | null>(null);
  const listQueryRef = useRef<string | null>(null);
  const reqGen = useRef(0);
  const [selected, setSelected] = useState<AecMarketExpert | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [boundProjects, setBoundProjects] = useState<ProjectRecommendationItem[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [savingLifecycle, setSavingLifecycle] = useState(false);

  const loadProjectRecommendations = useCallback(async () => {
    try {
      const resp = await request<ProjectRecommendationsResponse>(
        "/ext/ontology/projects/recommendations",
      );
      setBoundProjects(resp?.projects ?? []);
    } catch {
      setBoundProjects([]);
    }
  }, []);

  useEffect(() => {
    void loadProjectRecommendations();
  }, [loadProjectRecommendations]);

  const activeBoundProject = useMemo(
    () => boundProjects.find((p) => p.project_id === selectedProjectId) ?? null,
    [boundProjects, selectedProjectId],
  );

  const recommendedSlugSet = useMemo(
    () => new Set((activeBoundProject?.recommended_experts ?? []).map((r) => r.slug)),
    [activeBoundProject],
  );

  const handleSelectBoundProject = (pid: string) => {
    setSelectedProjectId(pid);
    const hit = boundProjects.find((p) => p.project_id === pid);
    if (hit) {
      setActiveStage(hit.lifecycle_stage);
      setActivePerspective(hit.perspective);
      setActiveScene(SCENE_ALL);
    } else {
      setActiveStage(STAGE_ALL);
      setActivePerspective(PERSPECTIVE_ALL);
    }
  };

  const handleSaveProjectStage = async (nextStage: string, nextPersp: string) => {
    if (!activeBoundProject) return;
    setSavingLifecycle(true);
    try {
      await request(
        `/ext/ontology/projects/${encodeURIComponent(activeBoundProject.project_id)}/lifecycle`,
        {
          method: "PUT",
          body: JSON.stringify({
            lifecycle_stage: nextStage || "structure",
            perspective: nextPersp || "owner",
          }),
        },
      );
      await loadProjectRecommendations();
      message.success(t("experts.aecProjectStageSaved", "已保存该项目当前施工阶段与视角并刷新推荐专家"));
    } catch {
      message.error(t("experts.aecProjectStageSaveFailed", "保存项目阶段失败"));
    } finally {
      setSavingLifecycle(false);
    }
  };

  const domainMap = useMemo(() => {
    const map: Record<string, AecTaxonomyEntry> = {};
    for (const d of domainsMeta) map[d.id] = d;
    return map;
  }, [domainsMeta]);

  const stageMap = useMemo(() => {
    const map: Record<string, AecTaxonomyEntry> = {};
    for (const s of stagesMeta) map[s.id] = s;
    return map;
  }, [stagesMeta]);

  const fetchMarket = useCallback(
    async (
      query: string,
      stage: string,
      perspective: string,
      gen: number,
      force = false,
    ) => {
      if (gen !== reqGen.current) return;
      const trimmed = query.trim();
      const filterSig = `${trimmed}|${stage}|${perspective}`;
      if (force) setRefreshing(true);
      else if (listQueryRef.current === null) setLoading(true);
      try {
        const resp = await request<AecHubListResponse>(
          buildAecHubQuery(trimmed, stage, perspective),
        );
        if (gen !== reqGen.current) return;
        setItems(resp?.items ?? []);
        if (Array.isArray(resp?.scenes) && resp.scenes.length > 0) {
          setScenes(resp.scenes);
        }
        if (resp?.taxonomy?.domains?.length) {
          setDomainsMeta(resp.taxonomy.domains);
        }
        if (resp?.taxonomy?.stages?.length) {
          setStagesMeta(resp.taxonomy.stages);
        }
        if (resp?.taxonomy?.perspectives?.length) {
          setPerspectivesMeta(resp.taxonomy.perspectives);
        }
        listQueryRef.current = filterSig;
        setListQuery(filterSig);
        setLoadFailed(false);
        setNetworkFailure(false);
      } catch (err) {
        if (gen !== reqGen.current) return;
        const network = isCatalogNetworkError(err, "NETWORK_ERROR");
        setNetworkFailure(network);
        if (listQueryRef.current === null) {
          setLoadFailed(true);
        } else {
          listQueryRef.current = filterSig;
          setListQuery(filterSig);
          message.error(
            network
              ? t("apiErrors.NETWORK_ERROR")
              : t("experts.marketUnavailable"),
          );
        }
      } finally {
        if (gen === reqGen.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [t],
  );

  useEffect(() => {
    const gen = ++reqGen.current;
    const timer = setTimeout(() => {
      void fetchMarket(keyword, activeStage, activePerspective, gen);
    }, 180);
    return () => clearTimeout(timer);
  }, [keyword, activeStage, activePerspective, fetchMarket]);

  const reloadMarket = useCallback(() => {
    const gen = ++reqGen.current;
    void fetchMarket(keyword, activeStage, activePerspective, gen, true);
  }, [fetchMarket, keyword, activeStage, activePerspective]);

  const openDetail = useCallback(
    async (expert: AecMarketExpert) => {
      setSelected(expert);
      setDetailLoading(true);
      try {
        const detail = await request<AecMarketExpert>(
          `/experts/hub/${encodeURIComponent(expert.slug)}`,
        );
        setSelected(detail);
      } catch (err) {
        message.error(
          apiErrorMessage(err, t("experts.marketDetailLoadFailed"), t),
        );
      } finally {
        setDetailLoading(false);
      }
    },
    [t],
  );

  const openCreate = useCallback(
    (expert: MarketExpert) => {
      setSelected(null);
      onRequestCreate(expert);
    },
    [onRequestCreate],
  );

  const selectedTaskExamples = selected ? taskExampleTexts(selected, lang) : [];

  const visibleItems = useMemo(() => {
    const queryText = keyword.trim();
    const filterSig = `${queryText}|${activeStage}|${activePerspective}`;
    const searching = Boolean(queryText) && listQuery === filterSig;
    return visibleMarketExperts(items, activeScene, searching);
  }, [activeScene, activeStage, activePerspective, items, keyword, listQuery]);

  const sceneOptions = useMemo(
    () => [
      { value: SCENE_ALL, label: sceneLabel(SCENE_ALL, t, domainMap, lang) },
      {
        value: MARKET_SCENE_FEATURED,
        label: t("experts.sceneFeatured", "核心标杆"),
      },
      ...scenes.map((scene) => ({
        value: scene,
        label: sceneLabel(scene, t, domainMap, lang),
      })),
    ],
    [scenes, t, domainMap, lang],
  );

  const workflowDoc = useMemo(() => {
    const raw =
      selected?.content?.[lang] ||
      selected?.content?.zh ||
      selected?.content?.en ||
      "";
    if (!raw.trim()) {
      return {
        body: "",
        meta: parseWorkflowFrontmatterMeta(null),
      };
    }
    const split = splitMarkdownFrontmatter(raw);
    return {
      body: split.body,
      meta: parseWorkflowFrontmatterMeta(split.raw),
    };
  }, [lang, selected]);

  const queryText = keyword.trim();
  const filterSig = `${queryText}|${activeStage}|${activePerspective}`;
  const catalogReady = listQuery !== null;
  const catalogFailed = loadFailed && !catalogReady;
  const initialLoading = loading && !catalogReady;
  const marketAwaiting = catalogReady && listQuery !== filterSig;
  const visiblePublished = useMemo(() => {
    const query = queryText.toLowerCase();
    if (!query) return publishedExperts;
    return publishedExperts.filter((expert) =>
      [expert.name, expert.description, expert.creator_username].some((part) =>
        (part ?? "").toLowerCase().includes(query),
      ),
    );
  }, [publishedExperts, queryText]);

  const publishedOnly = source === SOURCE_PUBLISHED;
  const publishedCards =
    visiblePublished.length > 0 ? (
      <div className={styles.cardGrid}>
        {visiblePublished.map((expert) => (
          <PublishedExpertCard
            key={expert.id}
            expert={expert}
            onInstall={onInstallPublished}
          />
        ))}
      </div>
    ) : null;

  const showSceneTabs =
    source === SOURCE_REMOTE &&
    !catalogFailed &&
    catalogReady &&
    sceneOptions.length > 1;

  return (
    <div className={styles.marketContainer}>
      {!initialLoading && (
        <div className={cx(styles.gridToolbar, styles.marketSourceRow)}>
          <div className={styles.marketSourceTabs} role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={source === SOURCE_REMOTE}
              className={cx(
                styles.marketSourceTab,
                source === SOURCE_REMOTE && styles.marketSourceTabActive,
              )}
              onClick={() => setSource(SOURCE_REMOTE)}
            >
              {t("experts.marketSourceRemote", "建筑工程专家库")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={source === SOURCE_PUBLISHED}
              className={cx(
                styles.marketSourceTab,
                source === SOURCE_PUBLISHED && styles.marketSourceTabActive,
              )}
              onClick={() => setSource(SOURCE_PUBLISHED)}
            >
              {t("experts.published.scene", "企业内网自发布")}
            </button>
          </div>
          <div
            className={cx(styles.gridToolbarRight, styles.marketToolbarRight)}
          >
            <Input
              className={styles.marketSearch}
              prefix={<Search size={14} />}
              allowClear
              value={keyword}
              placeholder={t(
                "experts.marketSearchPlaceholder",
                "搜索工地专家、本体实体（如签证/考勤/特种证）…",
              )}
              onChange={(e) => setKeyword(e.target.value)}
            />
            <button
              className={styles.toolbarIconBtn}
              disabled={refreshing}
              onClick={() => {
                onPublishedChanged();
                reloadMarket();
              }}
              type="button"
            >
              <RefreshCw
                size={14}
                className={refreshing ? styles.spinning : undefined}
              />
            </button>
          </div>
        </div>
      )}

      {showSceneTabs ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10, marginBottom: 8 }}>
          {boundProjects.length > 0 ? (
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 8,
                padding: "8px 12px",
                borderRadius: 10,
                border: "1px solid var(--fn-border-color, #e5e7eb)",
                background: "var(--fn-bg-subtle, rgba(22,119,255,0.04))",
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                <span
                  style={{
                    fontSize: 12,
                    fontWeight: 600,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    color: "#1677ff",
                  }}
                >
                  <FolderKanban size={14} />
                  {t("experts.aecProjectRecommendLabel", "按绑定项目智能装配：")}
                </span>
                <Select
                  size="small"
                  allowClear
                  style={{ minWidth: 200 }}
                  placeholder={t("experts.aecSelectBoundProject", "选择项目按施工阶段自动推荐专家")}
                  value={selectedProjectId || undefined}
                  onChange={(val) => handleSelectBoundProject(String(val || ""))}
                  options={boundProjects.map((p) => ({
                    value: p.project_id,
                    label: `${p.name}（推荐 ${p.recommended_experts.length} 位）`,
                  }))}
                />
                {activeBoundProject && (
                  <Button
                    size="small"
                    loading={savingLifecycle}
                    icon={<Sparkles size={12} />}
                    onClick={() =>
                      void handleSaveProjectStage(
                        activeStage || activeBoundProject.lifecycle_stage,
                        activePerspective || activeBoundProject.perspective,
                      )
                    }
                  >
                    {t("experts.aecSaveProjectStage", "保存当前阶段/视角到此项目")}
                  </Button>
                )}
              </div>
              {activeBoundProject && (
                <span style={{ fontSize: 12, color: "var(--fn-text-secondary)" }}>
                  {t("experts.aecProjectRecommendHint", "已按该项目阶段与角色视角自动筛选匹配专家")}
                </span>
              )}
            </div>
          ) : null}
          <PillScroller
            options={sceneOptions}
            active={activeScene}
            onSelect={setActiveScene}
            prevLabel={t("experts.marketScenePrev")}
            nextLabel={t("experts.marketSceneNext")}
          />
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 10,
            }}
          >
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
              <span
                style={{
                  fontSize: 12,
                  color: "var(--fn-text-secondary)",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                }}
              >
                <Building2 size={13} />
                {t("experts.aecFilterStage", "施工阶段：")}
              </span>
              <Select
                size="small"
                style={{ minWidth: 168 }}
                value={activeStage}
                onChange={(v) => setActiveStage(v)}
                options={[
                  {
                    value: STAGE_ALL,
                    label: t("experts.aecStageAll", "全部施工阶段"),
                  },
                  ...stagesMeta.map((st) => ({
                    value: st.id,
                    label: lang === "zh" ? st.zh : st.en,
                  })),
                ]}
              />
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
              <span
                style={{
                  fontSize: 12,
                  color: "var(--fn-text-secondary)",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                }}
              >
                <HardHat size={13} />
                {t("experts.aecFilterPerspective", "适用视角：")}
              </span>
              <Segmented
                size="small"
                value={activePerspective}
                onChange={(val) => setActivePerspective(String(val))}
                options={[
                  {
                    value: PERSPECTIVE_ALL,
                    label: t("experts.aecPerspectiveAll", "甲乙双视角全部"),
                  },
                  ...perspectivesMeta.map((p) => ({
                    value: p.id,
                    label: lang === "zh" ? p.zh : p.en,
                  })),
                ]}
              />
            </div>
          </div>
        </div>
      ) : null}

      {initialLoading ? (
        <div className={styles.marketStage}>
          <Spin />
        </div>
      ) : publishedOnly ? (
        publishedCards ?? (
          <div className={styles.emptyState}>
            <div className={styles.emptyHint}>
              {publishedLoading
                ? null
                : queryText
                ? t("experts.filterEmpty")
                : t("experts.published.emptyHint")}
            </div>
          </div>
        )
      ) : catalogFailed ? (
        <div className={styles.marketStage}>
          <Result
            className={styles.marketLoadResult}
            icon={<OctopEmptyMascot size={120} />}
            title={t("experts.marketLoadFailed")}
            subTitle={
              networkFailure
                ? t("apiErrors.NETWORK_ERROR")
                : t("experts.marketUnavailable")
            }
            extra={
              <Button
                type="primary"
                loading={refreshing}
                onClick={() => {
                  onPublishedChanged();
                  reloadMarket();
                }}
              >
                {t("common.retry")}
              </Button>
            }
          />
        </div>
      ) : marketAwaiting ? (
        <div className={styles.loadingSkeleton}>
          <CardSkeleton
            count={6}
            containerStyle={{
              gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))",
              rowGap: 16,
              columnGap: 12,
              padding: "20px 0 24px",
            }}
          />
        </div>
      ) : visibleItems.length === 0 ? (
        <div className={styles.emptyState}>
          <Layers size={48} style={{ color: "var(--fn-text-tertiary)" }} />
          <div className={styles.emptyTitle}>{t("experts.emptyMarket")}</div>
          <div className={styles.emptyHint}>{t("experts.emptyMarketHint")}</div>
        </div>
      ) : (
        <div className={styles.cardGrid}>
          {visibleItems.map((expert) => {
            const installed = installedExpertIds.has(expert.id);
            const label = labelOf(expert, lang);
            const desc = descOf(expert, lang);
            const accent = expert.color || "#1677ff";
            const featured = expert.featured === true;
            const aec = expert.aec_metadata;
            const perspList = aec?.perspectives ?? [];
            const ontoClasses = (aec?.ontology_classes ?? []).slice(0, 3);

            return (
              <div
                key={expert.id}
                className={styles.expertTemplateCard}
                onClick={() => void openDetail(expert)}
                style={
                  {
                    "--expert-accent": accent,
                  } as CSSProperties
                }
              >
                {featured ? (
                  <Tooltip title={t("experts.featuredHint", "工程现场破界标杆专家")}>
                    <span
                      className={styles.marketFeaturedMark}
                      aria-label={t("experts.sceneFeatured", "核心标杆")}
                    >
                      <Bookmark
                        size={16}
                        fill="currentColor"
                        strokeWidth={1.75}
                        aria-hidden
                      />
                    </span>
                  </Tooltip>
                ) : null}
                <div
                  className={cx(
                    styles.marketCardHeader,
                    featured && styles.marketCardHeaderFeatured,
                  )}
                >
                  <div
                    className={styles.agentCardIcon}
                    style={{
                      color: accent,
                      background: `${accent}18`,
                    }}
                  >
                    {expert.icon_url ? (
                      <FadeInImg
                        src={expert.icon_url}
                        alt=""
                        crossOrigin="anonymous"
                        className={styles.marketIconImg}
                      />
                    ) : (
                      iconForName(expert.icon_name || "zap", 20)
                    )}
                  </div>
                  <div className={styles.agentCardTitleBlock}>
                    <div className={styles.agentCardName}>{label}</div>
                    {aec?.certified_standard ? (
                      <div
                        style={{
                          fontSize: 11,
                          color: "var(--fn-text-tertiary)",
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 4,
                          marginTop: 2,
                        }}
                      >
                        <ShieldCheck size={12} style={{ color: accent }} />
                        <span>{aec.certified_standard}</span>
                      </div>
                    ) : null}
                  </div>
                </div>
                <div className={styles.agentCardDesc}>
                  {desc || t("experts.noMarketDescription")}
                </div>

                {(perspList.length > 0 || ontoClasses.length > 0 || recommendedSlugSet.has(expert.slug)) && (
                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 4,
                      marginTop: 6,
                      marginBottom: 4,
                    }}
                  >
                    {recommendedSlugSet.has(expert.slug) && (
                      <Tag
                        bordered={false}
                        color="gold"
                        style={{ margin: 0, fontSize: 11, lineHeight: "18px" }}
                      >
                        {lang === "zh" ? "当前项目推荐" : "Project Fit"}
                      </Tag>
                    )}
                    {perspList.includes("owner") && (
                      <Tag
                        bordered={false}
                        color="blue"
                        style={{ margin: 0, fontSize: 11, lineHeight: "18px" }}
                      >
                        {lang === "zh" ? "甲方监管视角" : "Owner"}
                      </Tag>
                    )}
                    {perspList.includes("contractor") && (
                      <Tag
                        bordered={false}
                        color="cyan"
                        style={{ margin: 0, fontSize: 11, lineHeight: "18px" }}
                      >
                        {lang === "zh" ? "总包现场视角" : "Contractor"}
                      </Tag>
                    )}
                    {ontoClasses.map((cls) => (
                      <Tag
                        key={cls}
                        bordered={false}
                        style={{ margin: 0, fontSize: 11, lineHeight: "18px" }}
                      >
                        {cls}
                      </Tag>
                    ))}
                  </div>
                )}

                <div className={styles.marketCardFooter}>
                  <div className={styles.marketCardFooterStart}>
                    <span className={styles.marketMeta}>
                      <Zap size={13} />
                      {t("experts.marketSkillCount", {
                        count:
                          expert.skill_count ??
                          expert.skill_slugs?.length ??
                          0,
                      })}
                    </span>
                    {installed && (
                      <div className={styles.expertInstalledLabel}>
                        <CheckCircle size={12} />
                        {t("experts.installedBadge")}
                      </div>
                    )}
                  </div>
                  <Button
                    size="small"
                    type="primary"
                    icon={<Download size={14} />}
                    onClick={(e) => {
                      e.stopPropagation();
                      openCreate(expert);
                    }}
                  >
                    {installed
                      ? t("experts.createAgainFromMarket")
                      : t("experts.createFromMarket")}
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Drawer
        open={!!selected}
        width={580}
        destroyOnHidden
        onClose={() => setSelected(null)}
        title={selected ? labelOf(selected, lang) : ""}
        footer={
          selected ? (
            <Button
              type="primary"
              size="large"
              block
              icon={<Download size={14} />}
              onClick={() => openCreate(selected)}
            >
              {installedExpertIds.has(selected.id)
                ? t("experts.createAgainFromMarket")
                : t("experts.createFromMarket")}
            </Button>
          ) : null
        }
      >
        {selected && (
          <div className={styles.marketDrawerBody}>
            <p className={styles.marketDrawerDesc}>
              {descOf(selected, lang) || t("experts.noMarketDescription")}
            </p>

            {selected.aec_metadata && (
              <div className={styles.marketWorkflowMeta} style={{ marginBottom: 12 }}>
                <div className={styles.marketWorkflowMetaTitle}>
                  {t("experts.aecOntologySection", "工程现场语义本体与适用阶段")}
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                  {selected.aec_metadata.certified_standard && (
                    <Tag color="processing" bordered={false}>
                      {selected.aec_metadata.certified_standard}
                    </Tag>
                  )}
                  {(selected.aec_metadata.stages ?? []).map((stId) => {
                    const st = stageMap[stId];
                    return (
                      <Tag key={stId} bordered={false}>
                        {st ? (lang === "zh" ? st.zh : st.en) : stId}
                      </Tag>
                    );
                  })}
                </div>
                {(selected.aec_metadata.ontology_classes?.length ?? 0) > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <div
                      style={{
                        fontSize: 12,
                        color: "var(--fn-text-secondary)",
                        marginBottom: 4,
                      }}
                    >
                      {t("experts.aecBoundEntities", "绑定工程实体模型（DiCon / ifcOWL）：")}
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                      {selected.aec_metadata.ontology_classes?.map((cls) => (
                        <Tag key={cls}>{cls}</Tag>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div>
              <div className={styles.marketSectionTitle}>
                {t("experts.marketQuickPrompts")}
              </div>
              {detailLoading ? (
                <Spin size="small" />
              ) : selected.quick_prompts &&
                selected.quick_prompts.length > 0 ? (
                <div className={styles.marketQuickPromptList}>
                  {selected.quick_prompts.map((card, idx) => (
                    <div
                      key={`${promptText(card, lang, "title")}-${idx}`}
                      className={styles.marketQuickPromptCard}
                    >
                      <div
                        className={styles.marketQuickPromptIcon}
                        style={{
                          background: pastelIconBackground(card.color, idx),
                        }}
                      >
                        {iconForName(card.icon_name || "zap", 16)}
                      </div>
                      <div>
                        <div className={styles.marketQuickPromptTitle}>
                          {promptText(card, lang, "title")}
                        </div>
                        <div className={styles.marketQuickPromptDesc}>
                          {promptText(card, lang, "description")}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className={styles.marketWorkflowPreview}>
                  {t("experts.marketQuickPromptsEmpty")}
                </div>
              )}
            </div>

            <div>
              <div className={styles.marketSectionTitle}>
                {t("experts.marketTaskExamples")}
              </div>
              {detailLoading ? (
                <Spin size="small" />
              ) : selectedTaskExamples.length > 0 ? (
                <div className={styles.marketTaskExampleList}>
                  {selectedTaskExamples.map((text, idx) => (
                    <div
                      key={`${text}-${idx}`}
                      className={styles.marketTaskExampleItem}
                      title={text}
                    >
                      {text}
                    </div>
                  ))}
                </div>
              ) : (
                <div className={styles.marketWorkflowEmpty}>
                  {t("experts.marketTaskExamplesEmpty")}
                </div>
              )}
            </div>

            <div>
              <div className={styles.marketSectionTitle}>
                {t("experts.marketWorkflowPrompt")}
              </div>
              {detailLoading ? (
                <div className={styles.marketWorkflowPreview}>
                  <Spin size="small" />
                </div>
              ) : workflowDoc.body ? (
                <div className={styles.marketWorkflowPanel}>
                  <div className={styles.marketWorkflowPreview}>
                    <Markdown
                      content={workflowDoc.body}
                      className={styles.marketWorkflowMarkdown}
                    />
                  </div>
                </div>
              ) : (
                <div className={styles.marketWorkflowPreview}>
                  <span className={styles.marketWorkflowEmpty}>
                    {t("experts.marketWorkflowEmpty")}
                  </span>
                </div>
              )}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
