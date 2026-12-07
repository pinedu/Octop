import type { DeviceIdentity } from "./device-identity";
import type { AuthorizedProjectGrant, AuthorizedWorkspaceStore } from "./authorized-workspaces";
import { executeWorkspaceOp } from "./local-workspace-executor";

export interface TunnelStatusSnapshot {
  connected: boolean;
  connecting: boolean;
  deviceId: string;
  hostname: string;
  platform: string;
  activeProjectIds: string[];
  error: string | null;
}

interface WorkspaceCallFrame {
  type: "workspace.call";
  id: string;
  project_id: string;
  op: string;
  args?: Record<string, unknown>;
}

const BACKOFF_MS = [1000, 2000, 5000, 15000];
const HEARTBEAT_MS = 25_000;

function toWsUrl(serverOrigin: string, accessToken: string): string {
  const parsed = new URL(serverOrigin);
  const wsProto = parsed.protocol === "https:" ? "wss:" : "ws:";
  return `${wsProto}//${parsed.host}/api/ext/desktop-workspace/ws?token=${encodeURIComponent(
    accessToken,
  )}`;
}

/**
 * Persistent main-process WebSocket tunnel connecting the Electron shell to the
 * central ZERON 薪莫愁 server (`/api/ext/desktop-workspace/ws`).
 */
export class WorkspaceTunnelClient {
  private readonly identity: DeviceIdentity;
  private readonly store: AuthorizedWorkspaceStore;
  private readonly onStatus: (snapshot: TunnelStatusSnapshot) => void;

  private serverOrigin = "";
  private accessToken = "";
  private ws: WebSocket | null = null;
  private connected = false;
  private connecting = false;
  private lastError: string | null = null;
  private reconnectAttempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private stopped = false;

  constructor(
    identity: DeviceIdentity,
    store: AuthorizedWorkspaceStore,
    onStatus: (snapshot: TunnelStatusSnapshot) => void,
  ) {
    this.identity = identity;
    this.store = store;
    this.onStatus = onStatus;
  }

  getStatus(): TunnelStatusSnapshot {
    return {
      connected: this.connected,
      connecting: this.connecting,
      deviceId: this.identity.deviceId,
      hostname: this.identity.hostname,
      platform: this.identity.platform,
      activeProjectIds: this.store.listActiveGrants().map((g) => g.projectId),
      error: this.lastError,
    };
  }

  private emitStatus(): void {
    this.onStatus(this.getStatus());
  }

  setSession(serverOrigin: string, accessToken: string | null): void {
    const cleanOrigin = serverOrigin.trim();
    const cleanToken = (accessToken ?? "").trim();
    if (!cleanOrigin || !cleanToken) {
      this.serverOrigin = cleanOrigin;
      this.accessToken = "";
      this.disconnectInternal(null);
      return;
    }

    const changed = cleanOrigin !== this.serverOrigin || cleanToken !== this.accessToken;
    this.serverOrigin = cleanOrigin;
    this.accessToken = cleanToken;
    this.stopped = false;

    if (changed || (!this.connected && !this.connecting)) {
      this.reconnectAttempt = 0;
      this.connectNow();
    }
  }

  pushGrants(): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      this.emitStatus();
      return;
    }
    this.sendJson({
      type: "grants.sync",
      projects: this.serializeGrants(this.store.listActiveGrants()),
    });
    this.emitStatus();
  }

  shutdown(): void {
    this.stopped = true;
    this.disconnectInternal(null);
  }

  private serializeGrants(grants: AuthorizedProjectGrant[]) {
    return grants.map((g) => ({
      project_id: g.projectId,
      local_path: g.localPath,
      allow_execute: g.allowExecute,
    }));
  }

  private clearTimers(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  private disconnectInternal(error: string | null): void {
    this.clearTimers();
    const prev = this.ws;
    this.ws = null;
    this.connected = false;
    this.connecting = false;
    this.lastError = error;
    if (prev) {
      try {
        prev.onopen = null;
        prev.onmessage = null;
        prev.onerror = null;
        prev.onclose = null;
        prev.close();
      } catch {
        // Ignore close race.
      }
    }
    this.emitStatus();
  }

  private sendJson(payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  private connectNow(): void {
    this.clearTimers();
    if (this.stopped || !this.serverOrigin || !this.accessToken) return;

    if (this.ws) {
      const old = this.ws;
      this.ws = null;
      try {
        old.onopen = null;
        old.onmessage = null;
        old.onerror = null;
        old.onclose = null;
        old.close();
      } catch {
        // Ignore.
      }
    }

    this.connecting = true;
    this.connected = false;
    this.lastError = null;
    this.emitStatus();

    let socket: WebSocket;
    try {
      socket = new WebSocket(toWsUrl(this.serverOrigin, this.accessToken));
    } catch (err) {
      this.connecting = false;
      this.lastError = err instanceof Error ? err.message : String(err);
      this.emitStatus();
      this.scheduleReconnect();
      return;
    }
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) return;
      this.sendJson({
        type: "hello",
        device_id: this.identity.deviceId,
        hostname: this.identity.hostname,
        platform: this.identity.platform,
        projects: this.serializeGrants(this.store.listActiveGrants()),
      });
      this.heartbeatTimer = setInterval(() => {
        if (this.ws === socket && socket.readyState === WebSocket.OPEN) {
          this.sendJson({ type: "ping" });
        }
      }, HEARTBEAT_MS);
    };

    socket.onmessage = (event) => {
      if (this.ws !== socket) return;
      let parsed: Record<string, unknown>;
      try {
        const text =
          typeof event.data === "string"
            ? event.data
            : Buffer.from(event.data as ArrayBuffer).toString("utf8");
        parsed = JSON.parse(text) as Record<string, unknown>;
      } catch {
        return;
      }
      const kind = String(parsed.type ?? "");
      if (kind === "hello.ack") {
        this.connecting = false;
        this.connected = true;
        this.lastError = null;
        this.reconnectAttempt = 0;
        this.emitStatus();
        return;
      }
      if (kind === "grants.ack") {
        this.emitStatus();
        return;
      }
      if (kind === "workspace.call") {
        void this.handleWorkspaceCall(parsed as unknown as WorkspaceCallFrame);
      }
    };

    socket.onerror = () => {
      if (this.ws !== socket) return;
      this.lastError = "工作区隧道连接异常";
      this.emitStatus();
    };

    socket.onclose = (event) => {
      if (this.ws !== socket) return;
      this.clearTimers();
      this.ws = null;
      this.connected = false;
      this.connecting = false;
      if (event.code === 4401) {
        this.lastError = "登录态已过期，等待刷新令牌";
        this.emitStatus();
        return;
      }
      this.emitStatus();
      if (!this.stopped && this.accessToken) {
        this.scheduleReconnect();
      }
    };
  }

  private scheduleReconnect(): void {
    if (this.stopped || !this.accessToken) return;
    const delay = BACKOFF_MS[Math.min(this.reconnectAttempt, BACKOFF_MS.length - 1)];
    this.reconnectAttempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.connectNow();
    }, delay);
  }

  private async handleWorkspaceCall(frame: WorkspaceCallFrame): Promise<void> {
    const reqId = String(frame.id ?? "");
    const projectId = String(frame.project_id ?? "");
    const op = String(frame.op ?? "");
    const args = frame.args && typeof frame.args === "object" ? frame.args : {};
    if (!reqId) return;

    const grant = this.store.getGrant(projectId);
    if (!grant) {
      this.sendJson({
        type: "workspace.result",
        id: reqId,
        ok: false,
        error: "project folder is not authorized on this desktop client",
      });
      return;
    }

    const result = await executeWorkspaceOp(grant.localPath, op, args, {
      allowExecute: grant.allowExecute,
    });
    this.sendJson({
      type: "workspace.result",
      id: reqId,
      ...result,
    });
  }
}
