import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Button, Select, Tag, Tooltip, Space } from "antd";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  ArrowLeftRight,
  Globe,
  Monitor,
  RefreshCw,
  User,
} from "lucide-react";
import cx from "classnames";
import { api } from "@/api";
import { bridgeApi } from "@/api/modules/bridge";
import type {
  BrowserSession,
  DisplayEnvironment,
} from "@/api/types/browser";
import { useBrowserStream } from "@/hooks/useBrowserStream";
import { useAutoViewportResize } from "@/hooks/useAutoViewportResize";
import {
  useBrowserViewController,
  deriveActiveTabUrl,
} from "@/hooks/useBrowserViewController";
import {
  useViewportMode,
  VIEWPORT_MODE_OPTIONS,
} from "@/hooks/useViewportMode";
import { normalizeUrl } from "@/utils/normalizeUrl";
import { viewportModeLabel } from "@/utils/browserViewport";
import { showApiError } from "@/utils/showApiToast";
import BrowserViewer, { type BrowserViewerHandle } from "@/components/BrowserViewer";
import styles from "@upstream/components/BrowserWorkspace/index.module.less";

export type PanelMode = "hidden" | "bottom" | "right" | "popup";

export const DEFAULT_BROWSER_URL = "https://agent.gshbzw.com/";

function isBlankBrowserUrl(raw: string | null | undefined): boolean {
  const trimmed = (raw ?? "").trim().toLowerCase();
  return (
    !trimmed ||
    trimmed === "about:blank" ||
    trimmed === "chrome://newtab/" ||
    trimmed === "chrome://newtab"
  );
}

interface BrowserWorkspaceProps {
  sessionId?: string | null;
  environment?: DisplayEnvironment;
  style?: React.CSSProperties;
  bookmarked?: boolean;
  onToggleBookmark?: (url: string, title: string) => void;
  hideHeaderRefresh?: boolean;
  onRefreshReady?: (refresh: () => void) => void;
  bridgeConnectionId?: string | null;
}

const BrowserWorkspace: React.FC<BrowserWorkspaceProps> = ({
  sessionId,
  environment = "desktop",
  style,
  bookmarked = false,
  onToggleBookmark,
  hideHeaderRefresh = false,
  onRefreshReady,
  bridgeConnectionId = null,
}) => {
  const { t } = useTranslation();
  const {
    mode: vpMode,
    setMode: setVpMode,
    resolve: resolveViewport,
  } = useViewportMode("octop:browser-panel:viewport-mode", "1280x800");
  const {
    status,
    tabs,
    sessionInfo,
    connect,
    sendEvent,
    navigate: streamNavigate,
    switchTab,
    closeTab,
    disconnect,
  } = useBrowserStream();

  const viewerRef = useRef<BrowserViewerHandle>(null);
  const canvasContainerRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

  const [url, setUrl] = useState(DEFAULT_BROWSER_URL);
  const urlEditingRef = useRef(false);
  const [session, setSession] = useState<BrowserSession | null>(null);
  const [authAlert, setAuthAlert] = useState<string | null>(null);

  const isStreaming = status === "streaming" || status === "browser_started";

  const viewportSelectOptions = useMemo(
    () =>
      VIEWPORT_MODE_OPTIONS.map((o) => ({
        value: o.value,
        label: viewportModeLabel(o.value, t),
      })),
    [t],
  );

  const { startStream } = useBrowserViewController({
    containerRef: canvasContainerRef,
    viewerRef,
    connect,
    resolveViewport,
    defaultViewport: { width: 1440, height: 900 },
    onError: (msg) => showApiError(msg, t("browserViewer.connectFailed"), t),
    bridgeConnectionId,
  });

  useEffect(() => {
    startStream(sessionId ?? "", DEFAULT_BROWSER_URL);
    return () => {
      disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, vpMode, bridgeConnectionId]);

  useEffect(() => {
    if (urlEditingRef.current) return;
    const target = deriveActiveTabUrl(tabs);
    if (target) setUrl(target);
  }, [tabs]);

  useEffect(() => {
    if (urlEditingRef.current) return;
    const fromSession = session?.current_url ?? sessionInfo?.current_url ?? "";
    if (!isBlankBrowserUrl(fromSession)) {
      setUrl(fromSession);
    }
  }, [session?.current_url, sessionInfo?.current_url]);

  useAutoViewportResize({
    enabled: vpMode === "auto",
    containerRef: canvasContainerRef,
    isStreaming,
    sendEvent,
  });

  useEffect(() => {
    if (!sessionInfo) return;
    if (sessionId && sessionInfo.session_id !== sessionId) return;
    setSession((prev) => {
      if (prev && prev.session_id === sessionInfo.session_id) {
        return {
          ...prev,
          state: sessionInfo.state || prev.state,
          control_owner: sessionInfo.control_owner ?? prev.control_owner,
          current_url: sessionInfo.current_url || prev.current_url,
        };
      }
      return {
        session_id: sessionInfo.session_id,
        profile_name: sessionInfo.session_id,
        conversation_id: sessionInfo.conversation_id,
        channel_source: sessionInfo.channel_source,
        state: sessionInfo.state || "idle",
        control_owner: sessionInfo.control_owner ?? "user",
        current_url: sessionInfo.current_url ?? "",
        created_at: Date.now(),
        last_activity_at: Date.now(),
      };
    });
    const s = sessionInfo.state ?? "";
    if (s === "awaiting_user_auth") {
      setAuthAlert(t("browserWorkspace.awaitingUserAuth"));
    } else if (s === "authenticating") {
      setAuthAlert(t("browserWorkspace.authenticating"));
    } else {
      setAuthAlert(null);
    }
  }, [sessionInfo, sessionId, t]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const resp = bridgeConnectionId
          ? await bridgeApi.getBrowserSessions(bridgeConnectionId)
          : await api.getSessions();
        if (cancelled) return;
        if (resp.ok) {
          if (sessionId) {
            const found = resp.sessions.find((s) => s.session_id === sessionId);
            if (found) setSession(found);
            else if (resp.sessions[0]) setSession(resp.sessions[0]);
          } else if (resp.sessions[0]) {
            setSession(resp.sessions[0]);
          } else {
            setSession(null);
          }
        }
      } catch {
        // Ignore
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId, bridgeConnectionId]);

  const controlOwner: "agent" | "user" = session?.control_owner ?? "user";
  const stateLabel = session?.state ?? "idle";
  const isAuthNeeded =
    stateLabel === "awaiting_user_auth" || stateLabel === "authenticating";

  const handleNavigate = useCallback(
    (rawTarget?: string) => {
      const target = normalizeUrl(rawTarget ?? url) || DEFAULT_BROWSER_URL;
      urlEditingRef.current = false;
      setUrl(target);
      if (sendEvent({ type: "navigate", url: target })) {
        return;
      }
      if (isStreaming) {
        streamNavigate(target);
      } else {
        startStream(sessionId ?? "", target);
      }
    },
    [url, isStreaming, sessionId, sendEvent, streamNavigate, startStream],
  );

  const guardedSendEvent = useCallback(
    (event: Record<string, unknown>): boolean => {
      if (event.type === "reload") {
        const activeTabUrl = deriveActiveTabUrl(tabs);
        const liveUrl =
          activeTabUrl ||
          sessionInfo?.current_url ||
          session?.current_url ||
          "";
        if (isBlankBrowserUrl(liveUrl)) {
          const fallbackTarget = normalizeUrl(url) || DEFAULT_BROWSER_URL;
          setUrl(fallbackTarget);
          if (sendEvent({ type: "navigate", url: fallbackTarget })) {
            return true;
          }
          startStream(sessionId ?? "", fallbackTarget);
          return true;
        }
      }
      return sendEvent(event);
    },
    [
      tabs,
      sessionInfo?.current_url,
      session?.current_url,
      url,
      sendEvent,
      startStream,
      sessionId,
    ],
  );

  const handleNewTab = useCallback(() => {
    setUrl(DEFAULT_BROWSER_URL);
    if (!sendEvent({ type: "tab_new", url: DEFAULT_BROWSER_URL })) {
      startStream(sessionId ?? "", DEFAULT_BROWSER_URL);
    }
  }, [sendEvent, sessionId, startStream]);

  const handleHandoff = useCallback(
    async (target: "agent" | "user") => {
      const sid = sessionId ?? sessionInfo?.session_id ?? session?.session_id;
      if (!sid) return;
      try {
        const resp = bridgeConnectionId
          ? await bridgeApi.browserHandoff(
              bridgeConnectionId,
              sid,
              target,
              "user_button",
            )
          : await api.handoff(sid, target, "user_button");
        if (resp.ok) setSession(resp.session as BrowserSession);
      } catch (err) {
        console.error("Handoff failed:", err);
        showApiError(err, t("browserWorkspace.handoffFailed"), t);
      }
    },
    [sessionId, sessionInfo, session, bridgeConnectionId, t],
  );

  const handleRetry = useCallback(() => {
    const target = normalizeUrl(url) || DEFAULT_BROWSER_URL;
    disconnect();
    startStream(sessionId ?? "", target);
  }, [disconnect, sessionId, startStream, url]);

  useEffect(() => {
    onRefreshReady?.(handleRetry);
  }, [handleRetry, onRefreshReady]);

  const streamStatusLabel = useMemo(() => {
    if (status === "streaming" || status === "browser_started") {
      return t("browserViewer.streaming");
    }
    if (status === "connecting") {
      return t("browserViewer.connecting");
    }
    if (status === "error") {
      return t("browserWorkspace.streamError");
    }
    return t("browserWorkspace.state.idle");
  }, [status, t]);

  const hasSession = !!(sessionId ?? sessionInfo?.session_id);
  const showHeader = !hasSession || !hideHeaderRefresh;

  return (
    <div ref={panelRef} className={styles.browserWorkspace} style={style}>
      {showHeader && (
        <div className={styles.header}>
          <div className={styles.headerLeft}>
            {!hasSession && (
              <span className={styles.emptyHeaderTitle}>
                <Globe size={14} style={{ marginRight: 6 }} />
                {t("browserWorkspace.title")}
              </span>
            )}
          </div>
          {!hideHeaderRefresh && (
            <div className={styles.headerRight}>
              <Tooltip title={t("browserWorkspace.reconnect")}>
                <Button
                  type="text"
                  size="small"
                  icon={<RefreshCw size={14} />}
                  onClick={handleRetry}
                />
              </Tooltip>
            </div>
          )}
        </div>
      )}

      {authAlert && isAuthNeeded && (
        <div className={styles.authBanner}>
          <AlertTriangle size={14} style={{ marginRight: 8 }} />
          {authAlert}
          <button
            className={styles.authBannerClose}
            onClick={() => setAuthAlert(null)}
          >
            ×
          </button>
        </div>
      )}

      <div
        ref={canvasContainerRef}
        style={{
          flex: 1,
          minHeight: 0,
          display: "flex",
          overflow: "hidden",
        }}
      >
        <BrowserViewer
          ref={viewerRef}
          status={status}
          tabs={tabs}
          switchTab={switchTab}
          closeTab={closeTab}
          newTab={handleNewTab}
          sendEvent={guardedSendEvent}
          navUrl={url}
          onNavUrlChange={(val) => {
            urlEditingRef.current = true;
            setUrl(val);
          }}
          onNavigate={handleNavigate}
          interactive={isStreaming}
          onReconnect={handleRetry}
          bookmarked={bookmarked}
          onToggleBookmark={onToggleBookmark}
          connectingHint={
            hasSession
              ? t("browserWorkspace.firstConnectHint")
              : t("browserWorkspace.waitingAgentHint")
          }
        />
      </div>

      <div className={styles.footer}>
        {hasSession ? (
          <>
            <div className={styles.footerLeft}>
              <span className={cx(styles.statusDot, styles[controlOwner])} />
              <span
                className={cx(
                  styles.controlLabel,
                  controlOwner === "user" && styles.takeoverActive,
                )}
              >
                {controlOwner === "agent"
                  ? t("browserWorkspace.agentControl")
                  : t("browserWorkspace.userTakeover")}
              </span>
              {isAuthNeeded && (
                <Tag color="warning" className={styles.authTag}>
                  {t("browserWorkspace.needLogin")}
                </Tag>
              )}
              <Tag
                className={cx(
                  styles.stateTag,
                  isStreaming && styles.stateTagStreaming,
                  controlOwner === "user" && styles.stateTagTakeover,
                )}
              >
                {streamStatusLabel}
              </Tag>
              <Tooltip title={t("browserWorkspace.resolution")}>
                <Select
                  size="small"
                  value={vpMode}
                  onChange={setVpMode}
                  options={viewportSelectOptions}
                  className={styles.footerResolution}
                  aria-label={t("browserWorkspace.resolution")}
                />
              </Tooltip>
            </div>
            <Space className={styles.footerRight} size={6}>
              {controlOwner === "user" ? (
                <Button
                  size="small"
                  icon={<ArrowLeftRight size={14} />}
                  onClick={() => handleHandoff("agent")}
                >
                  {t("browserWorkspace.returnToAgent")}
                </Button>
              ) : (
                <Button
                  size="small"
                  icon={<User size={14} />}
                  onClick={() => handleHandoff("user")}
                >
                  {t("browserWorkspace.takeover")}
                </Button>
              )}
              {environment === "desktop" && (
                <Tooltip title={t("browserWorkspace.openDesktopChrome")}>
                  <Button size="small" icon={<Monitor size={14} />}>
                    {t("browserWorkspace.openBrowserWindow")}
                  </Button>
                </Tooltip>
              )}
            </Space>
          </>
        ) : (
          <span className={styles.emptyFooterHint}>
            {t("browserWorkspace.emptyFooterHint")}
          </span>
        )}
      </div>
    </div>
  );
};

export default BrowserWorkspace;
