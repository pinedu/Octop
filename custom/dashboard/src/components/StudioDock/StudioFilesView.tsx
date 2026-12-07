import { useCallback, useEffect, useMemo, useState } from "react";
import { Spin } from "antd";
import { message } from "@/utils/antdMessage";
import {
  ChevronDown,
  ChevronRight,
  Columns2,
  ExternalLink,
  FileCode2,
  Folder,
  FolderOpen,
  Pencil,
  RefreshCw,
  Save,
  X,
} from "lucide-react";
import cx from "classnames";
import { fileTreeIcon } from "@/utils/fileTreeIcon";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import type {
  LocalDirEntry,
  LocalFileReadResult,
  ProjectSummary,
} from "@custom/types/desktopWorkspace";
import styles from "./index.module.less";

interface StudioFilesViewProps {
  project: ProjectSummary;
  selectedFilePath: string | null;
  onSelectFilePath: (path: string | null) => void;
}

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export default function StudioFilesView({
  project,
  selectedFilePath,
  onSelectFilePath,
}: StudioFilesViewProps) {
  const {
    isDesktopApp,
    getProjectOnlineState,
    listProjectDir,
    readProjectFile,
    writeProjectFile,
    openInFileManager,
    openWithDefaultApp,
  } = useProjectWorkspace();

  const onlineState = getProjectOnlineState(project);
  const [splitMode, setSplitMode] = useState(true);
  const [filterText, setFilterText] = useState("");
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set([""]));
  const [entriesByDir, setEntriesByDir] = useState<Record<string, LocalDirEntry[]>>({});
  const [loadingDirs, setLoadingDirs] = useState<Set<string>>(() => new Set());
  const [treeError, setTreeError] = useState<string | null>(null);

  const [fileState, setFileState] = useState<LocalFileReadResult | null>(null);
  const [fileLoading, setFileLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draftContent, setDraftContent] = useState("");
  const [saving, setSaving] = useState(false);

  const loadDir = useCallback(
    async (relPath: string) => {
      if (!onlineState.online) return;
      setLoadingDirs((prev) => new Set(prev).add(relPath));
      setTreeError(null);
      try {
        const res = await listProjectDir(project.project_id, relPath);
        setEntriesByDir((prev) => ({ ...prev, [relPath]: res.entries }));
      } catch (err) {
        setTreeError(err instanceof Error ? err.message : "读取目录失败");
      } finally {
        setLoadingDirs((prev) => {
          const next = new Set(prev);
          next.delete(relPath);
          return next;
        });
      }
    },
    [listProjectDir, onlineState.online, project.project_id],
  );

  useEffect(() => {
    setEntriesByDir({});
    setExpandedDirs(new Set([""]));
    setFileState(null);
    setEditing(false);
    if (onlineState.online) {
      void loadDir("");
    }
  }, [loadDir, onlineState.online, project.project_id]);

  const loadFile = useCallback(
    async (relPath: string) => {
      if (!onlineState.online || !relPath) return;
      setFileLoading(true);
      setEditing(false);
      try {
        const res = await readProjectFile(project.project_id, relPath);
        setFileState(res);
        setDraftContent(res.content ?? "");
      } catch (err) {
        setFileState({
          ok: false,
          error: err instanceof Error ? err.message : "读取文件失败",
        });
      } finally {
        setFileLoading(false);
      }
    },
    [onlineState.online, project.project_id, readProjectFile],
  );

  useEffect(() => {
    if (selectedFilePath) {
      void loadFile(selectedFilePath);
    } else {
      setFileState(null);
    }
  }, [loadFile, selectedFilePath]);

  const toggleDir = useCallback(
    (relPath: string) => {
      setExpandedDirs((prev) => {
        const next = new Set(prev);
        if (next.has(relPath)) {
          next.delete(relPath);
        } else {
          next.add(relPath);
          if (!(relPath in entriesByDir)) {
            void loadDir(relPath);
          }
        }
        return next;
      });
    },
    [entriesByDir, loadDir],
  );

  const handleSave = useCallback(async () => {
    if (!selectedFilePath) return;
    setSaving(true);
    try {
      await writeProjectFile(project.project_id, selectedFilePath, draftContent);
      setFileState((prev) =>
        prev ? { ...prev, content: draftContent } : prev,
      );
      setEditing(false);
      message.success("已保存到本地文件");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  }, [draftContent, project.project_id, selectedFilePath, writeProjectFile]);

  const normalizedFilter = filterText.trim().toLowerCase();

  const renderTreeLevel = (dirPath: string, depth: number) => {
    const list = (entriesByDir[dirPath] ?? []).filter((e) => {
      const lower = e.name.toLowerCase();
      return (
        !lower.startsWith(".octop") &&
        lower !== ".zeron" &&
        lower !== "_builtin_skills"
      );
    });
    const filtered = normalizedFilter
      ? list.filter((e) => e.name.toLowerCase().includes(normalizedFilter))
      : list;

    return filtered.map((entry) => {
      if (entry.isDir) {
        const open = expandedDirs.has(entry.path);
        const busy = loadingDirs.has(entry.path);
        return (
          <div key={entry.path}>
            <button
              type="button"
              className={styles.treeRow}
              style={{ paddingLeft: 6 + depth * 14 }}
              onClick={() => toggleDir(entry.path)}
              title={entry.path}
            >
              {open ? (
                <ChevronDown size={13} strokeWidth={2} />
              ) : (
                <ChevronRight size={13} strokeWidth={2} />
              )}
              {open ? (
                <FolderOpen size={14} style={{ color: "#f59e0b", flexShrink: 0 }} />
              ) : (
                <Folder size={14} style={{ color: "#f59e0b", flexShrink: 0 }} />
              )}
              <span className={styles.treeRowName}>{entry.name}</span>
              {busy ? <Spin size="small" /> : null}
            </button>
            {open ? renderTreeLevel(entry.path, depth + 1) : null}
          </div>
        );
      }

      const active = selectedFilePath === entry.path;
      return (
        <button
          key={entry.path}
          type="button"
          className={cx(styles.treeRow, active && styles.treeRowActive)}
          style={{ paddingLeft: 20 + depth * 14 }}
          onClick={() => onSelectFilePath(entry.path)}
          title={`${entry.path} (${formatBytes(entry.size)})`}
        >
          <span style={{ display: "inline-flex", flexShrink: 0 }}>
            {fileTreeIcon(entry.path, 14)}
          </span>
          <span className={styles.treeRowName}>{entry.name}</span>
        </button>
      );
    });
  };

  const rootEntries = useMemo(() => entriesByDir[""] ?? [], [entriesByDir]);

  if (!onlineState.online) {
    return (
      <div className={styles.emptyPane}>
        <Folder size={28} strokeWidth={1.5} />
        <div>项目「{project.name}」的本机文件夹当前未连接</div>
        <div style={{ fontSize: 11.5 }}>
          请打开 ZERON 薪莫愁桌面客户端并保持在线，即可实时浏览和编辑本地文件。
        </div>
      </div>
    );
  }

  const showTree = splitMode || !selectedFilePath;
  const showPreview = splitMode || Boolean(selectedFilePath);

  return (
    <>
      <div className={styles.subToolbar}>
        <div className={styles.subToolGroup} style={{ flex: 1, minWidth: 0 }}>
          <span
            style={{
              fontSize: 11.5,
              color: "var(--fn-text-tertiary)",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
            title={onlineState.localPath}
          >
            {onlineState.localPath || project.name}
          </span>
        </div>
        <div className={styles.subToolGroup}>
          <button
            type="button"
            className={styles.subToolBtn}
            onClick={() => {
              void loadDir("");
              if (selectedFilePath) void loadFile(selectedFilePath);
            }}
          >
            <RefreshCw size={12} />
            <span>刷新</span>
          </button>
          <button
            type="button"
            className={cx(styles.subToolBtn, splitMode && styles.subToolBtnActive)}
            onClick={() => setSplitMode((v) => !v)}
            title="切换分屏 / 单栏预览"
          >
            <Columns2 size={12} />
            <span>分屏</span>
          </button>
          {isDesktopApp ? (
            <button
              type="button"
              className={styles.subToolBtn}
              onClick={() =>
                void openInFileManager(project.project_id, selectedFilePath ?? "")
              }
            >
              <FolderOpen size={12} />
              <span>资源管理器</span>
            </button>
          ) : null}
          {isDesktopApp && selectedFilePath ? (
            <button
              type="button"
              className={styles.subToolBtn}
              onClick={() =>
                void openWithDefaultApp(project.project_id, selectedFilePath)
              }
            >
              <ExternalLink size={12} />
              <span>默认打开</span>
            </button>
          ) : null}
        </div>
      </div>

      <div className={styles.splitWrap}>
        {showTree ? (
          <div className={cx(styles.treeCol, !showPreview && styles.treeColFull)}>
            <div className={styles.treeSearchBox}>
              <input
                type="search"
                className={styles.treeSearchInput}
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="筛选文件名…"
              />
            </div>
            <div className={styles.treeScroll}>
              {treeError ? (
                <div className={styles.emptyPane}>{treeError}</div>
              ) : loadingDirs.has("") && rootEntries.length === 0 ? (
                <div className={styles.emptyPane}>
                  <Spin size="small" />
                </div>
              ) : rootEntries.length === 0 ? (
                <div className={styles.emptyPane}>空文件夹</div>
              ) : (
                renderTreeLevel("", 0)
              )}
            </div>
          </div>
        ) : null}

        {showPreview ? (
          <div className={styles.previewCol}>
            {selectedFilePath ? (
              <>
                <div className={styles.previewHeader}>
                  <span className={styles.previewPath} title={selectedFilePath}>
                    {selectedFilePath}
                  </span>
                  <div className={styles.subToolGroup}>
                    {fileState?.kind === "text" && !editing ? (
                      <button
                        type="button"
                        className={styles.subToolBtn}
                        onClick={() => setEditing(true)}
                      >
                        <Pencil size={12} />
                        <span>编辑</span>
                      </button>
                    ) : null}
                    {editing ? (
                      <>
                        <button
                          type="button"
                          className={cx(styles.subToolBtn, styles.subToolBtnActive)}
                          disabled={saving}
                          onClick={() => void handleSave()}
                        >
                          <Save size={12} />
                          <span>{saving ? "保存中…" : "保存"}</span>
                        </button>
                        <button
                          type="button"
                          className={styles.subToolBtn}
                          onClick={() => {
                            setDraftContent(fileState?.content ?? "");
                            setEditing(false);
                          }}
                        >
                          <X size={12} />
                        </button>
                      </>
                    ) : null}
                    {!splitMode ? (
                      <button
                        type="button"
                        className={styles.subToolBtn}
                        onClick={() => onSelectFilePath(null)}
                      >
                        返回目录
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className={styles.previewBody}>
                  {fileLoading ? (
                    <div className={styles.emptyPane}>
                      <Spin size="small" />
                    </div>
                  ) : !fileState?.ok ? (
                    <div className={styles.emptyPane}>
                      {fileState?.error || "无法预览该文件"}
                    </div>
                  ) : fileState.kind === "image" && fileState.dataUrl ? (
                    <img
                      src={fileState.dataUrl}
                      alt={selectedFilePath}
                      style={{
                        maxWidth: "100%",
                        maxHeight: "100%",
                        borderRadius: 8,
                        display: "block",
                        margin: "0 auto",
                      }}
                    />
                  ) : fileState.kind === "text" ? (
                    editing ? (
                      <textarea
                        className={styles.codeEditor}
                        value={draftContent}
                        onChange={(e) => setDraftContent(e.target.value)}
                      />
                    ) : (
                      <pre className={styles.codePre}>{fileState.content ?? ""}</pre>
                    )
                  ) : (
                    <div className={styles.emptyPane}>
                      <FileCode2 size={28} strokeWidth={1.5} />
                      <div>
                        二进制文件（{fileState.mimeType || "binary"} ·{" "}
                        {formatBytes(fileState.size ?? 0)}）
                      </div>
                      {isDesktopApp ? (
                        <button
                          type="button"
                          className={cx(styles.subToolBtn, styles.subToolBtnActive)}
                          onClick={() =>
                            void openWithDefaultApp(
                              project.project_id,
                              selectedFilePath,
                            )
                          }
                        >
                          <ExternalLink size={12} />
                          <span>使用本机默认应用打开</span>
                        </button>
                      ) : null}
                    </div>
                  )}
                </div>
              </>
            ) : (
              <div className={styles.emptyPane}>
                <FileCode2 size={26} strokeWidth={1.5} />
                <div>在左侧点击任意文件即可实时预览或编辑</div>
              </div>
            )}
          </div>
        ) : null}
      </div>
    </>
  );
}
