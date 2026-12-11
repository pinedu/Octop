import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Tooltip } from "antd";
import { ChevronsLeft, Plus, X } from "lucide-react";
import cx from "classnames";
import UpstreamSidebar from "@upstream/layouts/Sidebar.tsx";
import AvatarDropdown from "@/components/AvatarDropdown";
import OnboardingGuide from "@/components/OnboardingGuide";
import { useLayoutMode } from "@/context/LayoutModeContext";
import { useAgent } from "@/context/AgentContext";
import { useDesktopChromeStyle } from "@/hooks/useDesktopChrome";
import { useCurrentUser, useSetCurrentUser } from "@/hooks/useCurrentUser";
import { useServerCapabilities } from "@/hooks/useServerCapabilities";
import { preferencesApi } from "@/api/modules/preferences";
import { prefetchRoute } from "@/routes/prefetch";
import { EXPAND_CHAT_RAIL_EVENT } from "@/pages/Chat/chatRailEvents";
import {
  CHAT_HISTORY_RAIL_ID,
  OPEN_NAV_RECORDS_EVENT,
  isChatPath,
} from "@/layouts/chatHistoryRail";
import MinimalRecordsHost from "@/layouts/MinimalRecordsHost";
import {
  buildNavSections,
  navSectionLabel,
  type NavItem,
} from "@/layouts/sidebarNav";
import {
  sectionsFromLayout,
  type SidebarNavLayout,
} from "@/layouts/sidebarNavLayout";
import SidebarNavCustomizer from "@/layouts/SidebarNavCustomizer";
import { publicUrl } from "@/utils/publicUrl";
import { DESKTOP_DRAG_REGION_CLASS } from "@/utils/desktopChrome";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import ZeronDesktopMenu from "@custom/components/ZeronDesktopMenu";
import chromeStyles from "@custom/components/View1SidebarChrome.module.less";

interface SidebarProps {
  selectedKey: string;
  collapsed: boolean;
  onToggle: () => void;
  onNavFold?: () => void;
  isMobile?: boolean;
}

/**
 * View-1 Unified Single Sidebar (minimal mode default) matching the approved
 * ZERON 薪莫愁 Desktop design:
 *  - Brand header + prominent "+ 新建对话" sapphire button
 *  - Clean 3-row primary modules: 自动化 / 能力中心 [专家·连接器] / 知识库
 *  - Dedicated Projects (local folders) + Chats tree underneath (zero expert-tab clutter)
 *  - Compact user footer with live desktop local-workspace connection indicator
 *
 * When a user explicitly switches to `classic` dual-rail mode, delegates cleanly
 * back to upstream Sidebar.
 */
export default function Sidebar(props: SidebarProps) {
  const { layoutMode, minimalPane, setMinimalPane } = useLayoutMode();
  if (layoutMode !== "minimal") {
    return <UpstreamSidebar {...props} />;
  }
  return (
    <View1UnifiedSidebar
      {...props}
      minimalPane={minimalPane}
      setMinimalPane={setMinimalPane}
    />
  );
}

function View1UnifiedSidebar({
  selectedKey,
  collapsed,
  onToggle,
  onNavFold,
  isMobile,
  minimalPane,
  setMinimalPane,
}: SidebarProps & {
  minimalPane: "settings" | "records";
  setMinimalPane: (pane: "settings" | "records") => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const user = useCurrentUser();
  const setUser = useSetCurrentUser();
  const { activeAgentId, agents, setActiveAgent } = useAgent();
  const { mobileEnabled } = useServerCapabilities();
  const desktopChrome = useDesktopChromeStyle();
  const {
    isDesktopApp,
    isLocalSidecar,
    tunnelStatus,
    setDraftProjectId,
  } = useProjectWorkspace();

  const onChatPath = isChatPath(location.pathname);
  const isRailCollapsed = collapsed && !isMobile;

  const catalog = useMemo(
    () => buildNavSections(user, { mobileEnabled }),
    [user, mobileEnabled],
  );
  const [savedLayout, setSavedLayout] = useState<SidebarNavLayout | null>(null);
  const [customizerOpen, setCustomizerOpen] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const onboardingChecked = useRef(false);

  const navSections = useMemo(
    () => sectionsFromLayout(catalog, savedLayout),
    [catalog, savedLayout],
  );

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    void preferencesApi
      .get()
      .then((prefs) => {
        if (cancelled) return;
        setSavedLayout(prefs.sidebar_nav ?? null);
        if (!onboardingChecked.current) {
          onboardingChecked.current = true;
          if (!prefs.onboarding_completed) setOnboardingOpen(true);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [user]);

  useEffect(() => {
    const handler = () => {
      setMinimalPane("records");
      if (collapsed) onToggle();
    };
    window.addEventListener(OPEN_NAV_RECORDS_EVENT, handler);
    window.addEventListener(EXPAND_CHAT_RAIL_EVENT, handler);
    return () => {
      window.removeEventListener(OPEN_NAV_RECORDS_EVENT, handler);
      window.removeEventListener(EXPAND_CHAT_RAIL_EVENT, handler);
    };
  }, [collapsed, onToggle, setMinimalPane]);

  const primaryItems = useMemo(
    () =>
      (navSections.find((s) => !s.id)?.items ?? []).filter(
        (item) => item.key !== "chat",
      ),
    [navSections],
  );
  const groupedSections = useMemo(
    () => navSections.filter((s) => Boolean(s.id) && s.items.length > 0),
    [navSections],
  );
  const hasGroupedAdmin = groupedSections.length > 0;

  useEffect(() => {
    if (!hasGroupedAdmin && minimalPane === "settings") {
      setMinimalPane("records");
    }
  }, [hasGroupedAdmin, minimalPane, setMinimalPane]);

  // Ensure bare `/chat` (home screen) always opens unbound on `智能助手` and
  // redirect any stale standalone team-member URL back to its owning team.
  useEffect(() => {
    if (agents.length === 0) return;
    const defaultAssistant = agents.find(
      (a) => a.state === "running" && a.agent_id.endsWith("-assistant"),
    );
    const path = location.pathname.replace(/\/+$/, "") || "/";
    if ((path === "" || path === "/" || path === "/chat") && defaultAssistant) {
      if (activeAgentId !== defaultAssistant.agent_id) {
        setActiveAgent(defaultAssistant.agent_id);
      }
      return;
    }
    const memberMatch =
      /^\/chat\/(xmc-u(\d+)-(?:tong-bida|cheng-mingbiao|shi-daka|qian-faquan))(?:\/|$)/.exec(
        location.pathname,
      );
    if (memberMatch) {
      const teamId = `xmc-u${memberMatch[2]}-xinmouchou-team`;
      setActiveAgent(teamId);
      navigate(`/chat/${teamId}`, { replace: true });
    }
  }, [activeAgentId, agents, location.pathname, navigate, setActiveAgent]);

  const handleNewChat = useCallback(() => {
    setDraftProjectId(null);
    setMinimalPane("records");
    const defaultAssistant = agents.find(
      (a) => a.state === "running" && a.agent_id.endsWith("-assistant"),
    );
    const targetAgent =
      defaultAssistant?.agent_id ??
      activeAgentId ??
      agents.find((a) => a.state === "running" && a.kind !== "team")?.agent_id ??
      agents.find((a) => a.state === "running")?.agent_id ??
      agents[0]?.agent_id;
    if (targetAgent) {
      setActiveAgent(targetAgent);
      navigate(`/chat/${targetAgent}`, { state: { newChat: true } });
    } else {
      navigate("/chat", { state: { newChat: true } });
    }
    if (isMobile) onToggle();
  }, [
    activeAgentId,
    agents,
    isMobile,
    navigate,
    onToggle,
    setActiveAgent,
    setDraftProjectId,
    setMinimalPane,
  ]);

  const handleNavigate = useCallback(
    (path: string) => {
      navigate(path);
      if (isMobile) onToggle();
    },
    [isMobile, navigate, onToggle],
  );

  const desktopOnline = Boolean(
    isLocalSidecar || (isDesktopApp && tunnelStatus?.connected),
  );
  const desktopStatusLabel = isLocalSidecar
    ? "本地运行时已就绪"
    : isDesktopApp
    ? tunnelStatus?.connected
      ? "本机已连接"
      : tunnelStatus?.connecting
      ? "正在连接本机…"
      : "本机未连接"
    : "浏览器模式";

  const renderNavRow = (item: NavItem) => {
    const active = selectedKey === item.key;
    return (
      <button
        key={item.key}
        type="button"
        className={cx(chromeStyles.navBtn, active && chromeStyles.navBtnActive)}
        onMouseEnter={() => prefetchRoute(item.path)}
        onClick={() => handleNavigate(item.path)}
      >
        <span className={chromeStyles.navBtnIcon}>{item.icon}</span>
        <span className={chromeStyles.navBtnLabel}>{t(item.labelKey)}</span>
        {item.badge ? (
          <span className={chromeStyles.navPillBadge}>{item.badge}</span>
        ) : null}
      </button>
    );
  };

  const brandHeader = (
    <div
      className={cx(
        chromeStyles.brandRow,
        !isMobile && DESKTOP_DRAG_REGION_CLASS,
        isRailCollapsed && chromeStyles.brandRowCollapsed,
      )}
    >
      <div
        className={chromeStyles.brandIdentity}
        onClick={handleNewChat}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter") handleNewChat();
        }}
      >
        <img
          src={publicUrl("logo_mark.svg")}
          alt="ZERON 薪莫愁"
          className={chromeStyles.brandIcon}
        />
        {!isRailCollapsed ? (
          <span className={chromeStyles.brandName}>ZERON 薪莫愁</span>
        ) : null}
      </div>
      {!isRailCollapsed ? (
        <button
          type="button"
          className={chromeStyles.foldBtn}
          onClick={onNavFold ?? onToggle}
          aria-label={t("nav.collapseSidebar", "收起侧栏")}
          title={t("nav.collapseSidebar", "收起侧栏")}
        >
          {isMobile ? (
            <X size={16} strokeWidth={1.8} />
          ) : (
            <ChevronsLeft size={16} strokeWidth={1.8} />
          )}
        </button>
      ) : null}
    </div>
  );

  const footer = (
    <div className={chromeStyles.footerWrap}>
      <AvatarDropdown
        user={user}
        onUserChange={setUser}
        placement="sidebar"
        compact={isRailCollapsed}
        onBeforeOpenSettings={isMobile && !collapsed ? onToggle : undefined}
        onCustomizeNav={() => setCustomizerOpen(true)}
        onOpenOnboarding={() => setOnboardingOpen(true)}
      />
      {!isRailCollapsed ? (
        <div className={chromeStyles.desktopStatusRow}>
          <span className={chromeStyles.desktopStatusLeft}>
            <span
              className={cx(
                chromeStyles.statusDot,
                desktopOnline
                  ? chromeStyles.statusDotGreen
                  : tunnelStatus?.connecting
                  ? chromeStyles.statusDotAmber
                  : chromeStyles.statusDotMuted,
              )}
            />
            <span>{desktopStatusLabel}</span>
          </span>
          <ZeronDesktopMenu />
        </div>
      ) : null}
    </div>
  );

  const body = isRailCollapsed ? (
    <div className={chromeStyles.collapsedIcons}>
      <Tooltip title="新建对话" placement="right">
        <button
          type="button"
          className={cx(
            chromeStyles.collapsedIconBtn,
            chromeStyles.collapsedIconBtnPrimary,
          )}
          onClick={handleNewChat}
          aria-label="新建对话"
        >
          <Plus size={18} strokeWidth={2.2} />
        </button>
      </Tooltip>
      {primaryItems.map((item) => (
        <Tooltip key={item.key} title={t(item.labelKey)} placement="right">
          <button
            type="button"
            className={cx(
              chromeStyles.collapsedIconBtn,
              selectedKey === item.key && chromeStyles.collapsedIconBtnActive,
            )}
            onClick={() => handleNavigate(item.path)}
            aria-label={t(item.labelKey)}
          >
            {item.icon}
          </button>
        </Tooltip>
      ))}
    </div>
  ) : (
    <>
      <div className={chromeStyles.primaryBlock}>
        <button
          type="button"
          className={chromeStyles.newChatBtn}
          onClick={handleNewChat}
        >
          <Plus size={16} strokeWidth={2.3} />
          <span>{t("chat.newChat", "新建对话")}</span>
        </button>
        {primaryItems.map(renderNavRow)}
      </div>

      <div className={chromeStyles.divider} />

      {hasGroupedAdmin ? (
        <div className={chromeStyles.adminToggleWrap}>
          <div className={chromeStyles.adminSegment}>
            <button
              type="button"
              className={cx(
                chromeStyles.adminSegBtn,
                minimalPane === "records" && chromeStyles.adminSegBtnActive,
              )}
              onClick={() => setMinimalPane("records")}
            >
              项目与对话
            </button>
            <button
              type="button"
              className={cx(
                chromeStyles.adminSegBtn,
                minimalPane === "settings" && chromeStyles.adminSegBtnActive,
              )}
              onClick={() => setMinimalPane("settings")}
            >
              管理设置
            </button>
          </div>
        </div>
      ) : null}

      {hasGroupedAdmin && minimalPane === "settings" ? (
        <div className={chromeStyles.settingsPane}>
          {groupedSections.map((section) => (
            <div key={section.id ?? "group"}>
              <div className={chromeStyles.groupHeader}>
                {navSectionLabel(section, t)}
              </div>
              {section.items.map(renderNavRow)}
            </div>
          ))}
        </div>
      ) : null}

      <div
        id={CHAT_HISTORY_RAIL_ID}
        className={chromeStyles.recordsPane}
        hidden={minimalPane !== "records"}
      >
        {!onChatPath ? <MinimalRecordsHost /> : null}
      </div>
    </>
  );

  const overlays = (
    <>
      <SidebarNavCustomizer
        open={customizerOpen}
        catalog={catalog}
        layout={savedLayout}
        onClose={() => setCustomizerOpen(false)}
        onSaved={setSavedLayout}
      />
      <OnboardingGuide
        open={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
      />
    </>
  );

  if (isMobile) {
    return (
      <div
        style={{
          position: "fixed",
          top: 0,
          bottom: 0,
          left: 0,
          width: 264,
          background: "var(--fn-sidebar-bg)",
          borderRight: "1px solid var(--fn-border-primary)",
          zIndex: 100,
          display: "flex",
          flexDirection: "column",
          transform: collapsed ? "translateX(-100%)" : "translateX(0)",
          transition: "transform 0.24s cubic-bezier(0.4, 0, 0.2, 1)",
          boxShadow: collapsed ? "none" : "4px 0 20px rgba(0,0,0,0.22)",
        }}
      >
        {brandHeader}
        {body}
        {footer}
        {overlays}
      </div>
    );
  }

  return (
    <div
      className={cx(
        chromeStyles.view1Rail,
        isRailCollapsed && chromeStyles.view1RailCollapsed,
      )}
    >
      {desktopChrome === "mac" ? <div style={{ height: 28, flexShrink: 0 }} /> : null}
      {brandHeader}
      {body}
      {footer}
      {overlays}
    </div>
  );
}
