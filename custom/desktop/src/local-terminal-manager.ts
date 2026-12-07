import { spawn, type ChildProcess } from "node:child_process";
import crypto from "node:crypto";
import { killProcessTree } from "./local-workspace-executor";

const IS_WIN = process.platform === "win32";
const MAX_ACTIVE_SESSIONS = 8;

export interface LocalTerminalEventCallbacks {
  onData: (payload: { sessionId: string; chunk: string; stream: "stdout" | "stderr" }) => void;
  onExit: (payload: { sessionId: string; code: number | null }) => void;
}

interface ManagedTerminalSession {
  sessionId: string;
  projectId: string;
  cwd: string;
  shellLabel: string;
  child: ChildProcess;
}

/**
 * Interactive local shell session manager anchored strictly to an authorized
 * project folder (`cwd = rootRealpath`). Zero native C++ addons required so
 * Windows/macOS/Linux Electron packaging stays rock-solid.
 */
export class LocalTerminalManager {
  private readonly sessions = new Map<string, ManagedTerminalSession>();
  private readonly callbacks: LocalTerminalEventCallbacks;

  constructor(callbacks: LocalTerminalEventCallbacks) {
    this.callbacks = callbacks;
  }

  createSession(projectId: string, rootRealpath: string): {
    sessionId: string;
    cwd: string;
    shellLabel: string;
  } {
    if (this.sessions.size >= MAX_ACTIVE_SESSIONS) {
      const oldest = this.sessions.keys().next().value;
      if (oldest) this.killSession(oldest);
    }

    const sessionId = `lterm_${crypto.randomUUID().slice(0, 12)}`;
    const shellLabel = IS_WIN ? "PowerShell" : process.env.SHELL?.split("/").pop() || "sh";

    const child = IS_WIN
      ? spawn(
          "powershell.exe",
          [
            "-NoLogo",
            "-NoProfile",
            "-NoExit",
            "-Command",
            "[Console]::InputEncoding=[Text.UTF8Encoding]::new($false); [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $OutputEncoding=[Text.UTF8Encoding]::new($false)",
          ],
          {
            cwd: rootRealpath,
            windowsHide: true,
            stdio: ["pipe", "pipe", "pipe"],
            env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
          },
        )
      : spawn(process.env.SHELL || "/bin/sh", ["-i"], {
          cwd: rootRealpath,
          detached: true,
          stdio: ["pipe", "pipe", "pipe"],
          env: { ...process.env, TERM: "dumb", PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
        });

    const record: ManagedTerminalSession = {
      sessionId,
      projectId,
      cwd: rootRealpath,
      shellLabel,
      child,
    };
    this.sessions.set(sessionId, record);

    child.stdout?.on("data", (buf: Buffer | string) => {
      const chunk = typeof buf === "string" ? buf : buf.toString("utf8");
      if (chunk) {
        this.callbacks.onData({ sessionId, chunk, stream: "stdout" });
      }
    });

    child.stderr?.on("data", (buf: Buffer | string) => {
      const chunk = typeof buf === "string" ? buf : buf.toString("utf8");
      if (chunk) {
        this.callbacks.onData({ sessionId, chunk, stream: "stderr" });
      }
    });

    child.on("close", (code) => {
      this.sessions.delete(sessionId);
      this.callbacks.onExit({ sessionId, code: code ?? null });
    });

    child.on("error", (err) => {
      this.callbacks.onData({
        sessionId,
        chunk: `\n[terminal error: ${err.message}]\n`,
        stream: "stderr",
      });
    });

    return { sessionId, cwd: rootRealpath, shellLabel };
  }

  write(sessionId: string, input: string): boolean {
    const session = this.sessions.get(sessionId);
    if (!session || !session.child.stdin || session.child.killed) {
      return false;
    }
    session.child.stdin.write(input, "utf8");
    return true;
  }

  killSession(sessionId: string): boolean {
    const session = this.sessions.get(sessionId);
    if (!session) return false;
    this.sessions.delete(sessionId);
    if (session.child.pid) {
      killProcessTree(session.child.pid);
    } else {
      session.child.kill();
    }
    return true;
  }

  killAll(): void {
    for (const id of [...this.sessions.keys()]) {
      this.killSession(id);
    }
  }
}
