import { useCallback, useEffect, useMemo, useState } from "react";
import { Spin } from "antd";
import {
  ExternalLink,
  Eye,
  FileCheck2,
  FolderOpen,
  RefreshCw,
} from "lucide-react";
import cx from "classnames";
import ChatDockFileList from "@/pages/Chat/components/ChatDockFileList";
import { dockFileBasename } from "@/pages/Chat/utils/dockFilePath";
import { fileTreeIcon } from "@/utils/fileTreeIcon";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import type {
  LocalPathStat,
  ProjectSummary,
} from "@custom/types/desktopWorkspace";
import styles from "./index.module.less";

export type DeliverableInput = string | { path: string; agentId?: string };

interface StudioDeliverablesViewProps {
  project: ProjectSummary | null;
  executionMode: "local" | "cloud";
  agentId: string;
  filePaths: DeliverableInput[];
  agentNameById?: Record<string, string>;
  onPreviewLocalFile: (relPath: string) => void;
  onOpenUpstreamFile: (path: string, agentId?: string | null) => void;
}

function formatBytes(size?: number): string {
  if (typeof size !== "number" || !Number.isFinite(size)) return "";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export function normalizeDeliverablePaths(
  filePaths: DeliverableInput[],
): Array<{ path: string; agentId?: string }> {
  const seen = new Set<string>();
  const out: Array<{ path: string; agentId?: string }> = [];
  for (const item of filePaths) {
    const rawPath = typeof item === "string" ? item : item.path;
    const clean = (rawPath || "").replace(/^\/+/, "").trim();
    if (!clean || seen.has(clean)) continue;
    seen.add(clean);
    out.push({
      path: clean,
      agentId: typeof item === "string" ? undefined : item.agentId,
    });
  }
  return out;
}

export default function StudioDeliverablesView({
  project,
  executionMode,
  agentId,
  filePaths,
  agentNameById,
  onPreviewLocalFile,
  onOpenUpstreamFile,
}: StudioDeliverablesViewProps) {
  const {
    isDesktopApp,
    getProjectOnlineState,
    statProjectPaths,
    openInFileManager,
    openWithDefaultApp,
  } = useProjectWorkspace();

  const items = useMemo(() => normalizeDeliverablePaths(filePaths), [filePaths]);
  const onlineState = getProjectOnlineState(project);
  const useLocal = Boolean(
    project && project.bindings.length > 0 && executionMode === "local",
  );

  const [statsByPath, setStatsByPath] = useState<Record<string, LocalPathStat>>(
    {},
  );
  const [loading, setLoading] = useState(false);

  const refreshStats = useCallback(async () => {
    if (!project || !useLocal || !onlineState.online || items.length === 0) {
      setStatsByPath({});
      return;
    }
    setLoading(true);
    try {
      const res = await statProjectPaths(
        project.project_id,
        items.map((i) => i.path),
      );
      setStatsByPath(res ?? {});
    } catch {
      // Non-fatal; render list without live stat metadata.
    } finally {
      setLoading(false);
    }
  }, [items, onlineState.online, project, statProjectPaths, useLocal]);

  useEffect(() => {
    void refreshStats();
  }, [refreshStats]);

  // Cloud conversations delegate directly to upstream ChatDockFileList
  if (!useLocal || !project) {
    return (
      <ChatDockFileList
        agentId={agentId}
        filePaths={filePaths}
        agentNameById={agentNameById}
        onOpenFile={onOpenUpstreamFile}
      />
    );
  }

  return (
    <>
      <div className={styles.subToolbar}>
        <div className={styles.subToolGroup}>
          <FileCheck2 size={13} style={{ color: "#22c55e" }} />
          <span style={{ fontSize: 12, color: "var(--fn-text-secondary)" }}>
            本轮对话产物（{items.length}）
          </span>
        </div>
        <div className={styles.subToolGroup}>
          <button
            type="button"
            className={styles.subToolBtn}
            disabled={loading || !onlineState.online}
            onClick={() => void refreshStats()}
          >
            <RefreshCw size={12} />
            <span>刷新状态</span>
          </button>
          {isDesktopApp && onlineState.online ? (
            <button
              type="button"
              className={styles.subToolBtn}
              onClick={() => void openInFileManager(project.project_id, "")}
            >
              <FolderOpen size={12} />
              <span>打开项目目录</span>
            </button>
          ) : null}
        </div>
      </div>

      {items.length === 0 ? (
        <div className={styles.emptyPane}>
          <FileCheck2 size={28} strokeWidth={1.5} />
          <div>当前对话尚未产生文件产物</div>
          <div style={{ fontSize: 11.5 }}>
            智能体在本机项目目录中创建或编辑文件后，将自动汇总展示在这里。
          </div>
        </div>
      ) : (
        <div className={styles.deliverablesScroll}>
          {loading && Object.keys(statsByPath).length === 0 ? (
            <div className={styles.emptyPane}>
              <Spin size="small" />
            </div>
          ) : (
            items.map((item) => {
              const stat = statsByPath[item.path];
              const exists = stat ? stat.exists : undefined;
              const sizeStr = stat?.exists ? formatBytes(stat.size) : "";
              return (
                <div key={item.path} className={styles.deliverableCard}>
                  <div className={styles.deliverableTop}>
                    <span style={{ display: "inline-flex", flexShrink: 0 }}>
                      {fileTreeIcon(item.path, 16)}
                    </span>
                    <span className={styles.deliverableName} title={item.path}>
                      {dockFileBasename(item.path)}
                    </span>
                    {exists === true ? (
                      <span className={styles.localPill}>
                        {sizeStr || "已生成"}
                      </span>
                    ) : exists === false ? (
                      <span
                        style={{
                          fontSize: 11,
                          color: "#f59e0b",
                          whiteSpace: "nowrap",
                        }}
                      >
                        文件已移走
                      </span>
                    ) : null}
                  </div>

                  <div className={styles.deliverablePath} title={item.path}>
                    {item.path}
                  </div>

                  <div className={styles.deliverableActions}>
                    <button
                      type="button"
                      className={cx(styles.subToolBtn, styles.subToolBtnActive)}
                      disabled={!onlineState.online || exists === false}
                      onClick={() => onPreviewLocalFile(item.path)}
                    >
                      <Eye size={12} />
                      <span>预览 / 编辑</span>
                    </button>
                    {isDesktopApp ? (
                      <>
                        <button
                          type="button"
                          className={styles.subToolBtn}
                          disabled={!onlineState.online}
                          onClick={() =>
                            void openInFileManager(project.project_id, item.path)
                          }
                        >
                          <FolderOpen size={12} />
                          <span>定位文件</span>
                        </button>
                        <button
                          type="button"
                          className={styles.subToolBtn}
                          disabled={!onlineState.online || exists === false}
                          onClick={() =>
                            void openWithDefaultApp(project.project_id, item.path)
                          }
                        >
                          <ExternalLink size={12} />
                          <span>默认打开</span>
                        </button>
                      </>
                    ) : null}
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </>
  );
}
