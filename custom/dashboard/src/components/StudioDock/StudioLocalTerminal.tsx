import { useCallback, useEffect, useRef, useState } from "react";
import { Plus, Square, Terminal as TerminalIcon, Trash2 } from "lucide-react";
import cx from "classnames";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import {
  getZeronDesktopBridge,
  type ProjectSummary,
} from "@custom/types/desktopWorkspace";
import styles from "./index.module.less";

interface StudioLocalTerminalProps {
  project: ProjectSummary;
}

interface TermTab {
  sessionId: string;
  cwd: string;
  shellLabel: string;
  output: string;
  exited: boolean;
}

const MAX_OUTPUT_CHARS = 80_000;

export default function StudioLocalTerminal({
  project,
}: StudioLocalTerminalProps) {
  const desktopBridge = getZeronDesktopBridge();
  const { getProjectOnlineState } = useProjectWorkspace();
  const onlineState = getProjectOnlineState(project);

  const [tabs, setTabs] = useState<TermTab[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [histIdx, setHistIdx] = useState(-1);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const outputRef = useRef<HTMLDivElement>(null);

  const spawnTab = useCallback(async () => {
    if (!desktopBridge) return;
    setErrorMsg(null);
    const res = await desktopBridge.terminal.create(project.project_id);
    if (!res.ok || !res.sessionId) {
      setErrorMsg(res.error || "无法启动本机终端");
      return;
    }
    const nextTab: TermTab = {
      sessionId: res.sessionId,
      cwd: res.cwd || onlineState.localPath || project.name,
      shellLabel: res.shellLabel || "Shell",
      output: "",
      exited: false,
    };
    setTabs((prev) => [...prev, nextTab]);
    setActiveId(res.sessionId);
  }, [desktopBridge, onlineState.localPath, project.name, project.project_id]);

  // Subscribe to streaming stdout/stderr & exit events from Electron main process
  useEffect(() => {
    if (!desktopBridge) return;
    const unsubData = desktopBridge.terminal.onData(({ sessionId, chunk }) => {
      setTabs((prev) =>
        prev.map((tab) => {
          if (tab.sessionId !== sessionId) return tab;
          let nextOut = tab.output + chunk;
          if (nextOut.length > MAX_OUTPUT_CHARS) {
            nextOut = nextOut.slice(-MAX_OUTPUT_CHARS);
          }
          return { ...tab, output: nextOut };
        }),
      );
    });
    const unsubExit = desktopBridge.terminal.onExit(({ sessionId, code }) => {
      setTabs((prev) =>
        prev.map((tab) =>
          tab.sessionId === sessionId
            ? {
                ...tab,
                exited: true,
                output: `${tab.output}\n[终端已退出，exit code ${code ?? 0}]\n`,
              }
            : tab,
        ),
      );
    });
    return () => {
      unsubData();
      unsubExit();
    };
  }, [desktopBridge]);

  // Auto-open first local terminal tab when entering Terminal studio for a bound project
  useEffect(() => {
    if (!desktopBridge || !onlineState.isLocalThisDevice || !project.allow_execute) {
      return;
    }
    if (tabs.length === 0) {
      void spawnTab();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [desktopBridge, onlineState.isLocalThisDevice, project.project_id]);

  const activeTab = tabs.find((t) => t.sessionId === activeId) ?? tabs[0] ?? null;

  useEffect(() => {
    if (outputRef.current) {
      outputRef.current.scrollTop = outputRef.current.scrollHeight;
    }
  }, [activeTab?.output]);

  const handleSubmitCommand = async () => {
    if (!desktopBridge || !activeTab || activeTab.exited) return;
    const cmd = command;
    setCommand("");
    setHistIdx(-1);
    if (cmd.trim()) {
      setHistory((prev) => [cmd, ...prev.slice(0, 49)]);
    }
    setTabs((prev) =>
      prev.map((t) =>
        t.sessionId === activeTab.sessionId
          ? { ...t, output: `${t.output}> ${cmd}\n` }
          : t,
      ),
    );
    await desktopBridge.terminal.write(activeTab.sessionId, `${cmd}\r\n`);
  };

  const handleClear = () => {
    if (!activeTab) return;
    setTabs((prev) =>
      prev.map((t) =>
        t.sessionId === activeTab.sessionId ? { ...t, output: "" } : t,
      ),
    );
  };

  const handleKillOne = async (sessionId: string) => {
    if (!desktopBridge) return;
    await desktopBridge.terminal.kill(sessionId);
    setTabs((prev) => {
      const remaining = prev.filter((t) => t.sessionId !== sessionId);
      if (activeId === sessionId) {
        setActiveId(remaining[0]?.sessionId ?? null);
      }
      return remaining;
    });
  };

  const handleKillAll = async () => {
    if (!desktopBridge) return;
    await desktopBridge.terminal.killAll();
    setTabs([]);
    setActiveId(null);
  };

  if (!desktopBridge) {
    return (
      <div className={styles.emptyPane}>
        <TerminalIcon size={28} strokeWidth={1.5} />
        <div>本机项目终端仅在 ZERON 薪莫愁桌面端可用</div>
        <div style={{ fontSize: 11.5 }}>
          打开桌面端连接当前项目，即可直接在本地项目目录中交互执行命令。
        </div>
      </div>
    );
  }

  if (!project.allow_execute) {
    return (
      <div className={styles.emptyPane}>
        <TerminalIcon size={28} strokeWidth={1.5} />
        <div>当前项目已在「项目设置」中关闭本地命令行权限</div>
      </div>
    );
  }

  if (!onlineState.isLocalThisDevice) {
    return (
      <div className={styles.emptyPane}>
        <TerminalIcon size={28} strokeWidth={1.5} />
        <div>当前设备尚未绑定项目「{project.name}」的本地目录</div>
      </div>
    );
  }

  return (
    <div className={styles.termRoot}>
      <div className={styles.subToolbar} style={{ background: "#0e131b", borderBottomColor: "rgba(148,163,184,0.16)" }}>
        <div className={styles.subToolGroup}>
          <button
            type="button"
            className={styles.subToolBtn}
            onClick={() => void spawnTab()}
          >
            <Plus size={12} />
            <span>新建终端</span>
          </button>
          <button
            type="button"
            className={styles.subToolBtn}
            disabled={!activeTab}
            onClick={handleClear}
          >
            <Trash2 size={12} />
            <span>清空</span>
          </button>
          <button
            type="button"
            className={styles.subToolBtn}
            disabled={tabs.length === 0}
            onClick={() => void handleKillAll()}
          >
            <Square size={11} />
            <span>停止全部</span>
          </button>
        </div>
        {tabs.length > 1 ? (
          <div className={styles.subToolGroup}>
            {tabs.map((tab, idx) => (
              <button
                key={tab.sessionId}
                type="button"
                className={cx(
                  styles.subToolBtn,
                  activeTab?.sessionId === tab.sessionId && styles.subToolBtnActive,
                )}
                onClick={() => setActiveId(tab.sessionId)}
              >
                #{idx + 1}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div className={styles.termSessionBar}>
        <div className={styles.termSessionTitle}>
          <TerminalIcon size={13} style={{ color: "#60a5fa", flexShrink: 0 }} />
          <span>{activeTab?.shellLabel ?? "PowerShell"}</span>
          <span>·</span>
          <span className={styles.termCwd} title={activeTab?.cwd || onlineState.localPath}>
            {activeTab?.cwd || onlineState.localPath}
          </span>
          <span className={styles.localPill}>● 本地工作区</span>
        </div>
        <div className={styles.subToolGroup}>
          <button
            type="button"
            className={styles.iconBtn}
            title="新建终端"
            onClick={() => void spawnTab()}
          >
            <Plus size={14} />
          </button>
          {activeTab ? (
            <button
              type="button"
              className={styles.iconBtn}
              title="关闭当前终端"
              onClick={() => void handleKillOne(activeTab.sessionId)}
            >
              <Square size={12} />
            </button>
          ) : null}
        </div>
      </div>

      {errorMsg ? (
        <div style={{ padding: "8px 12px", color: "#f87171", fontSize: 12 }}>
          {errorMsg}
        </div>
      ) : null}

      <div ref={outputRef} className={styles.termOutput}>
        {activeTab ? (
          activeTab.output || `已就绪（工作目录：${activeTab.cwd}），请在下方输入命令回车执行。\n`
        ) : (
          "点击上方「新建终端」启动本机项目交互终端。"
        )}
      </div>

      <div className={styles.termInputRow}>
        <span className={styles.termPromptPrefix}>
          {activeTab ? `PS ${project.name}>` : ">"}
        </span>
        <input
          type="text"
          className={styles.termInput}
          value={command}
          disabled={!activeTab || activeTab.exited}
          placeholder="输入命令并按回车执行（如 ls / python --version / pytest）…"
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void handleSubmitCommand();
            } else if (e.key === "ArrowUp" && history.length > 0) {
              e.preventDefault();
              const next = Math.min(histIdx + 1, history.length - 1);
              setHistIdx(next);
              setCommand(history[next]);
            } else if (e.key === "ArrowDown") {
              e.preventDefault();
              const next = histIdx - 1;
              if (next < 0) {
                setHistIdx(-1);
                setCommand("");
              } else {
                setHistIdx(next);
                setCommand(history[next]);
              }
            }
          }}
        />
      </div>
    </div>
  );
}
