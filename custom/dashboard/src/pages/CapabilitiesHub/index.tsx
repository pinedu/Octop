import { lazy, Suspense, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, Segmented, Select, Spin } from "antd";
import { Cpu, GraduationCap, Link2, Puzzle, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useAgent } from "@/context/AgentContext";
import { navAllowed, userCan } from "@/utils/permissions";
import { ownedExperts } from "@/utils/sharedExpert";
import { isTeamAgent } from "@/utils/teamAgent";
import { isBuiltinTeamMemberId } from "@custom/utils/teamMemberGuard";
import SkillsTabs from "@/pages/Agent/Skills/components/SkillsTabs";
import AgentPluginsPanel from "@/pages/Agent/Personalization/components/AgentPluginsPanel";
import styles from "./index.module.less";

const ExpertsPage = lazy(() => import("@upstream/pages/Experts/index.tsx"));
const ConnectorsPage = lazy(
  () => import("@upstream/pages/Agent/Connectors/index.tsx"),
);
const OntoStudioPage = lazy(() => import("@custom/pages/OntoStudio"));

export type HubTab = "experts" | "skills" | "connectors" | "ontology";
type SkillSubMode = "skills" | "plugins";

function CapabilitiesSkillsPane() {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const { agents, activeAgentId, loading } = useAgent();
  const canSkills = userCan(user, "skills") || userCan(user, "skill_builtin");
  const canPlugins = userCan(user, "agent_plugins");

  const nonTeamOwnedExperts = useMemo(
    () =>
      ownedExperts(agents).filter(
        (agent) =>
          !isTeamAgent(agent) &&
          agent.kind !== "managed" &&
          !isBuiltinTeamMemberId(agent.agent_id, agent.template_name),
      ),
    [agents],
  );

  const defaultExpertId = useMemo(() => {
    if (
      activeAgentId &&
      nonTeamOwnedExperts.some((a) => a.agent_id === activeAgentId)
    ) {
      return activeAgentId;
    }
    const general = nonTeamOwnedExperts.find((a) =>
      a.agent_id.endsWith("-assistant"),
    );
    return general?.agent_id ?? nonTeamOwnedExperts[0]?.agent_id ?? null;
  }, [activeAgentId, nonTeamOwnedExperts]);

  const [selectedExpertId, setSelectedExpertId] = useState<string | null>(null);
  const [subMode, setSubMode] = useState<SkillSubMode>(
    canSkills ? "skills" : "plugins",
  );

  const resolvedExpertId =
    selectedExpertId &&
    nonTeamOwnedExperts.some((a) => a.agent_id === selectedExpertId)
      ? selectedExpertId
      : defaultExpertId;

  const effectiveSubMode: SkillSubMode =
    subMode === "plugins" && canPlugins
      ? "plugins"
      : canSkills
      ? "skills"
      : "plugins";

  if (loading && nonTeamOwnedExperts.length === 0) {
    return (
      <div
        style={{
          flex: 1,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <Spin />
      </div>
    );
  }

  if (!resolvedExpertId) {
    return (
      <div className={styles.skillsShell}>
        <Empty
          style={{ marginTop: 48 }}
          description={t(
            "capabilitiesHub.noExpertForSkills",
            "暂无可配置技能的智能体，请先在「专家」页签创建或启用专家",
          )}
        />
      </div>
    );
  }

  return (
    <div className={styles.skillsShell}>
      <div className={styles.skillsToolbar}>
        <div className={styles.skillsToolbarLeft}>
          <span className={styles.skillsToolbarLabel}>
            {t("capabilitiesHub.skillTargetExpert", "当前管理对象：")}
          </span>
          <Select
            style={{ minWidth: 230 }}
            value={resolvedExpertId}
            onChange={(val) => setSelectedExpertId(val)}
            options={nonTeamOwnedExperts.map((agent) => ({
              value: agent.agent_id,
              label: agent.name,
            }))}
          />
          <span className={styles.skillsToolbarHint}>
            {t(
              "capabilitiesHub.skillsHint",
              "已预置劳资日报、周报、月报、工资超欠付判定及人脸圈注等核心业务技能，支持按智能体独立启停与编辑",
            )}
          </span>
        </div>

        {canSkills && canPlugins ? (
          <Segmented
            value={effectiveSubMode}
            onChange={(val) =>
              setSubMode(val === "plugins" ? "plugins" : "skills")
            }
            options={[
              {
                value: "skills",
                label: (
                  <span
                    style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
                  >
                    <Sparkles size={13} />
                    <span>{t("capabilitiesHub.subTabSkills", "技能列表")}</span>
                  </span>
                ),
              },
              {
                value: "plugins",
                label: (
                  <span
                    style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
                  >
                    <Puzzle size={13} />
                    <span>{t("capabilitiesHub.subTabPlugins", "技能插件包")}</span>
                  </span>
                ),
              },
            ]}
          />
        ) : null}
      </div>

      <div className={styles.skillsBody}>
        {effectiveSubMode === "plugins" ? (
          <AgentPluginsPanel key={resolvedExpertId} agentId={resolvedExpertId} />
        ) : (
          <SkillsTabs key={resolvedExpertId} agentId={resolvedExpertId} />
        )}
      </div>
    </div>
  );
}

/**
 * Unified Capabilities Hub merging Experts, Skills & Plugins, and Connectors
 * under one clean top-level desktop navigation entry.
 */
export default function CapabilitiesHubPage({
  defaultTab = "experts",
}: {
  defaultTab?: HubTab;
}) {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const [searchParams, setSearchParams] = useSearchParams();

  const canExperts = navAllowed(user, "experts");
  const canSkills =
    userCan(user, "skills") ||
    userCan(user, "skill_builtin") ||
    userCan(user, "agent_plugins");
  const canConnectors = navAllowed(user, "connectors");

  const options = useMemo(() => {
    const list: Array<{ label: React.ReactNode; value: HubTab }> = [];
    if (canExperts) {
      list.push({
        value: "experts",
        label: (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <GraduationCap size={14} strokeWidth={1.9} />
            <span>{t("capabilitiesHub.tabExperts", "专家")}</span>
          </span>
        ),
      });
    }
    if (canSkills) {
      list.push({
        value: "skills",
        label: (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Sparkles size={14} strokeWidth={1.9} />
            <span>{t("capabilitiesHub.tabSkills", "技能管理")}</span>
          </span>
        ),
      });
    }
    if (canConnectors) {
      list.push({
        value: "connectors",
        label: (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Link2 size={14} strokeWidth={1.9} />
            <span>{t("capabilitiesHub.tabConnectors", "连接器")}</span>
          </span>
        ),
      });
    }
    list.push({
      value: "ontology",
      label: (
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <Cpu size={14} strokeWidth={1.9} />
          <span>{t("capabilitiesHub.tabOntology", "语义本体台")}</span>
        </span>
      ),
    });
    return list;
  }, [canConnectors, canExperts, canSkills, t]);

  const rawTab = searchParams.get("tab");
  const requested: HubTab =
    rawTab === "connectors" ||
    rawTab === "skills" ||
    rawTab === "experts" ||
    rawTab === "ontology"
      ? rawTab
      : defaultTab;

  const activeTab: HubTab =
    requested === "ontology"
      ? "ontology"
      : requested === "skills" && canSkills
      ? "skills"
      : requested === "connectors" && canConnectors
      ? "connectors"
      : canExperts
      ? "experts"
      : canSkills
      ? "skills"
      : canConnectors
      ? "connectors"
      : "ontology";

  const handleTabChange = (next: string | number) => {
    const tab: HubTab =
      next === "ontology"
        ? "ontology"
        : next === "connectors"
        ? "connectors"
        : next === "skills"
        ? "skills"
        : "experts";
    setSearchParams({ tab }, { replace: true });
  };

  return (
    <div className={styles.hubRoot}>
      <div className={styles.hubTopBar}>
        <div className={styles.hubHeading}>
          <span className={styles.hubTitle}>
            {t("nav.capabilitiesHub", "能力中心")}
          </span>
          <span className={styles.hubSubtitle}>
            {t(
              "capabilitiesHub.subtitle",
              "统一管理数字专家、业务技能（日报/周报/月报等）与外部数据连接器",
            )}
          </span>
        </div>
        {options.length > 1 ? (
          <Segmented
            value={activeTab}
            options={options}
            onChange={handleTabChange}
          />
        ) : null}
      </div>
      <div className={styles.hubBody}>
        <Suspense
          fallback={
            <div
              style={{
                flex: 1,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Spin />
            </div>
          }
        >
          <div className={styles.hubPane}>
            {activeTab === "ontology" ? (
              <OntoStudioPage />
            ) : activeTab === "connectors" ? (
              <ConnectorsPage />
            ) : activeTab === "skills" ? (
              <CapabilitiesSkillsPane />
            ) : (
              <ExpertsPage />
            )}
          </div>
        </Suspense>
      </div>
    </div>
  );
}
