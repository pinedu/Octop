/**
 * ZERON 薪莫愁 — Shared Desktop Auto-Updater Engine (Remote & Local editions)
 *
 * Pure Node/TypeScript (zero direct Electron runtime imports) so the entire
 * state machine, SHA-256 verification, version ordering, same-origin guard,
 * and install hand-off are directly unit-tested under `node --test`.
 *
 * Update flow (VS Code-style background download → restart to install):
 *   1. Silent check after startup delay & periodically (every 4 hours), plus
 *      on-demand manual check from the app menu / system tray.
 *   2. Queries the central ZERON server proxy (`/api/ext/desktop/releases/latest`),
 *      which holds the private GitHub token server-side and caches verified installers.
 *   3. When a newer version is found, streams the installer to a staging folder,
 *      verifies SHA-256 byte-for-byte, and transitions to `ready`.
 *   4. When the user clicks "重启并更新", re-verifies SHA-256 (TOCTOU defense),
 *      runs clean teardown (`beforeInstall`), spawns the NSIS installer with
 *      `["/S", "--updated", "--force-run"]`, and exits the shell so NSIS silently
 *      overwrites `$INSTDIR` and relaunches the new version.
 */

import { createHash } from "node:crypto";
import { createReadStream, createWriteStream, existsSync, readFileSync } from "node:fs";
import { mkdir, readdir, rename, rm } from "node:fs/promises";
import { join } from "node:path";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";

export type DesktopEdition = "remote" | "local";

export type DesktopUpdatePhase =
  | "idle"
  | "checking"
  | "downloading"
  | "verifying"
  | "ready"
  | "installing"
  | "up-to-date"
  | "error";

export interface DesktopUpdateState {
  phase: DesktopUpdatePhase;
  currentVersion: string;
  latestVersion: string | null;
  releaseTag: string | null;
  releaseNotes: string | null;
  /** Download percentage 0..100 while downloading, null otherwise. */
  progress: number | null;
  downloadedBytes: number;
  totalBytes: number;
  error: string | null;
  checkedAt: number | null;
  /** True when triggered explicitly by the user clicking "检查更新". */
  manual: boolean;
}

export interface RemoteReleaseAsset {
  tag: string;
  version: string;
  prerelease: boolean;
  published_at: string;
  notes: string;
  edition: DesktopEdition;
  platform: string;
  arch: string;
  asset_name: string;
  size: number;
  sha256: string;
  download_path: string;
}

export interface LatestReleaseResponse {
  configured: boolean;
  edition: string;
  platform: string;
  arch: string;
  latest: RemoteReleaseAsset | null;
  channels?: {
    stable?: RemoteReleaseAsset | null;
    beta?: RemoteReleaseAsset | null;
  };
  error?: string | null;
}

export type FetchLike = (
  url: string,
  init?: { cache?: "no-store"; headers?: Record<string, string>; signal?: AbortSignal },
) => Promise<Response>;

export interface ReadyInstallerInfo {
  tag: string;
  version: string;
  sha256: string;
  assetName: string;
  filePath: string;
  notes: string;
}

export interface BeforeInstallResult {
  ok: boolean;
  error?: string;
}

export interface DesktopAutoUpdaterOptions {
  edition: DesktopEdition;
  currentVersion: string;
  platform?: NodeJS.Platform;
  arch?: string;
  stagingDir: string;
  serverOrigin?: string | null;
  fetchImpl: FetchLike;
  launchInstaller: (installerPath: string, args: readonly string[]) => Promise<void>;
  beforeInstall?: () => Promise<BeforeInstallResult>;
  onInstallFailure?: () => Promise<void>;
  quitApp: () => void;
  onStateChange?: (state: DesktopUpdateState) => void;
  logger?: {
    info?: (msg: string) => void;
    warn?: (msg: string) => void;
    error?: (msg: string) => void;
  };
  now?: () => number;
}

export const WINDOWS_SILENT_UPDATE_ARGS = ["/S", "--updated", "--force-run"] as const;

const VERSION_RE =
  /^(\d+)\.(\d+)\.(\d+)(?:(?:-?(alpha|beta|rc|a|b))\.?(\d+))?$/i;

const STAGE_RANK: Record<string, number> = {
  a: 0,
  alpha: 0,
  b: 1,
  beta: 1,
  rc: 2,
};

const SHA256_HEX_RE = /^[0-9a-f]{64}$/i;
const SAFE_SEGMENT_RE = /^[A-Za-z0-9._-]+$/;
const ALLOWED_EXTS = new Set(["exe", "msi", "dmg", "deb", "rpm", "appimage"]);

export interface ParsedDesktopVersion {
  major: number;
  minor: number;
  patch: number;
  /** 0=alpha, 1=beta, 2=rc, 3=final */
  stageRank: number;
  stageNum: number;
}

export function parseDesktopVersion(raw: string): ParsedDesktopVersion | null {
  let cleaned = (raw ?? "").trim();
  if (cleaned.startsWith("fork-v")) {
    cleaned = cleaned.slice("fork-v".length);
  } else if (cleaned.startsWith("v") || cleaned.startsWith("V")) {
    cleaned = cleaned.slice(1);
  }
  const match = cleaned.match(VERSION_RE);
  if (!match) return null;
  const major = Number(match[1]);
  const minor = Number(match[2]);
  const patch = Number(match[3]);
  const stage = match[4]?.toLowerCase();
  if (!stage) {
    return { major, minor, patch, stageRank: 3, stageNum: 0 };
  }
  const stageRank = STAGE_RANK[stage];
  const stageNum = Number(match[5]);
  if (stageRank === undefined || Number.isNaN(stageNum)) return null;
  return { major, minor, patch, stageRank, stageNum };
}

export function compareDesktopVersions(a: string, b: string): number {
  const pa = parseDesktopVersion(a);
  const pb = parseDesktopVersion(b);
  if (!pa || !pb) return 0;
  if (pa.major !== pb.major) return pa.major > pb.major ? 1 : -1;
  if (pa.minor !== pb.minor) return pa.minor > pb.minor ? 1 : -1;
  if (pa.patch !== pb.patch) return pa.patch > pb.patch ? 1 : -1;
  if (pa.stageRank !== pb.stageRank) return pa.stageRank > pb.stageRank ? 1 : -1;
  if (pa.stageNum !== pb.stageNum) return pa.stageNum > pb.stageNum ? 1 : -1;
  return 0;
}

export function isNewerDesktopVersion(candidate: string, current: string): boolean {
  const pa = parseDesktopVersion(candidate);
  const pb = parseDesktopVersion(current);
  if (!pa || !pb) return false;
  return compareDesktopVersions(candidate, current) > 0;
}

export function normalizeDesktopPlatform(platform: string): string {
  const norm = platform.trim().toLowerCase();
  if (norm === "win32" || norm === "win" || norm === "windows") return "windows";
  if (norm === "darwin" || norm === "mac" || norm === "macos") return "darwin";
  return norm;
}

export function normalizeDesktopArch(arch: string): string {
  const norm = arch.trim().toLowerCase();
  if (norm === "x64" || norm === "x86_64" || norm === "amd64") return "amd64";
  if (norm === "arm64" || norm === "aarch64") return "arm64";
  return norm;
}

export function normalizeServerOrigin(raw: string | null | undefined): string | null {
  const trimmed = (raw ?? "").trim();
  if (!trimmed) return null;
  const candidate = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

export function resolveLocalUpdateServerOrigin(opts: {
  envUrl?: string;
  userDataDir?: string;
  defaultServerUrl?: string;
}): string | null {
  const fromEnv = normalizeServerOrigin(opts.envUrl);
  if (fromEnv) return fromEnv;

  if (opts.userDataDir) {
    const cfgFile = join(opts.userDataDir, "update-config.json");
    if (existsSync(cfgFile)) {
      try {
        const parsed = JSON.parse(readFileSync(cfgFile, "utf8")) as {
          serverUrl?: string;
          updateServerUrl?: string;
        };
        const fromDisk = normalizeServerOrigin(
          parsed.updateServerUrl ?? parsed.serverUrl,
        );
        if (fromDisk) return fromDisk;
      } catch {
        // Ignore malformed local override file.
      }
    }
  }

  return normalizeServerOrigin(opts.defaultServerUrl);
}

export function isSafePathSegment(value: string): boolean {
  if (!value || value === "." || value === ".." || value.includes("..")) {
    return false;
  }
  return SAFE_SEGMENT_RE.test(value);
}

export function hasSupportedInstallerExtension(filename: string): boolean {
  const match = filename.trim().toLowerCase().match(/\.([a-z0-9]+)$/);
  return Boolean(match && ALLOWED_EXTS.has(match[1]));
}

/**
 * Resolve the server-provided `download_path` strictly against `serverOrigin`.
 * Rejects any cross-origin redirect, non-http(s) protocol, or unexpected path.
 */
export function resolveSameOriginDownloadUrl(
  serverOrigin: string,
  downloadPath: string,
): string | null {
  const normalizedOrigin = normalizeServerOrigin(serverOrigin);
  if (!normalizedOrigin) return null;
  const rawPath = (downloadPath ?? "").trim();
  if (!rawPath || !rawPath.startsWith("/")) return null;
  try {
    const resolved = new URL(rawPath, normalizedOrigin);
    if (resolved.origin !== normalizedOrigin) return null;
    if (!resolved.pathname.startsWith("/api/ext/desktop/releases/download/")) {
      return null;
    }
    return resolved.toString();
  } catch {
    return null;
  }
}

export async function sha256File(filePath: string): Promise<string> {
  const hash = createHash("sha256");
  await new Promise<void>((resolve, reject) => {
    const stream = createReadStream(filePath);
    stream.on("data", (chunk) => hash.update(chunk));
    stream.on("error", reject);
    stream.on("end", () => resolve());
  });
  return hash.digest("hex").toLowerCase();
}

function errorMessageOf(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export class DesktopAutoUpdater {
  private readonly edition: DesktopEdition;
  private readonly currentVersion: string;
  private readonly platform: string;
  private readonly rawPlatform: NodeJS.Platform;
  private readonly arch: string;
  private readonly stagingDir: string;
  private readonly fetchImpl: FetchLike;
  private readonly launchInstaller: DesktopAutoUpdaterOptions["launchInstaller"];
  private readonly beforeInstall?: DesktopAutoUpdaterOptions["beforeInstall"];
  private readonly onInstallFailure?: DesktopAutoUpdaterOptions["onInstallFailure"];
  private readonly quitApp: () => void;
  private readonly onStateChange?: (state: DesktopUpdateState) => void;
  private readonly logger: NonNullable<DesktopAutoUpdaterOptions["logger"]>;
  private readonly now: () => number;

  private serverOrigin: string | null;
  private state: DesktopUpdateState;
  private readyInstaller: ReadyInstallerInfo | null = null;
  private activeCheckPromise: Promise<DesktopUpdateState> | null = null;
  private startupTimer: ReturnType<typeof setTimeout> | null = null;
  private periodicTimer: ReturnType<typeof setInterval> | null = null;

  constructor(opts: DesktopAutoUpdaterOptions) {
    this.edition = opts.edition;
    this.currentVersion = opts.currentVersion;
    this.rawPlatform = opts.platform ?? process.platform;
    this.platform = normalizeDesktopPlatform(this.rawPlatform);
    this.arch = normalizeDesktopArch(opts.arch ?? process.arch);
    this.stagingDir = opts.stagingDir;
    this.serverOrigin = normalizeServerOrigin(opts.serverOrigin);
    this.fetchImpl = opts.fetchImpl;
    this.launchInstaller = opts.launchInstaller;
    this.beforeInstall = opts.beforeInstall;
    this.onInstallFailure = opts.onInstallFailure;
    this.quitApp = opts.quitApp;
    this.onStateChange = opts.onStateChange;
    this.logger = opts.logger ?? {};
    this.now = opts.now ?? (() => Date.now());

    this.state = {
      phase: "idle",
      currentVersion: this.currentVersion,
      latestVersion: null,
      releaseTag: null,
      releaseNotes: null,
      progress: null,
      downloadedBytes: 0,
      totalBytes: 0,
      error: null,
      checkedAt: null,
      manual: false,
    };
  }

  getState(): DesktopUpdateState {
    return { ...this.state };
  }

  getReadyInstaller(): ReadyInstallerInfo | null {
    return this.readyInstaller ? { ...this.readyInstaller } : null;
  }

  getServerOrigin(): string | null {
    return this.serverOrigin;
  }

  setServerOrigin(origin: string | null | undefined): void {
    const normalized = normalizeServerOrigin(origin);
    if (normalized === this.serverOrigin) return;
    this.serverOrigin = normalized;
    if (
      this.state.phase !== "downloading" &&
      this.state.phase !== "verifying" &&
      this.state.phase !== "installing"
    ) {
      this.readyInstaller = null;
      this.setState({
        phase: "idle",
        latestVersion: null,
        releaseTag: null,
        releaseNotes: null,
        progress: null,
        downloadedBytes: 0,
        totalBytes: 0,
        error: null,
        manual: false,
      });
    }
  }

  startScheduler(opts?: {
    startupDelayMs?: number;
    intervalMs?: number;
  }): void {
    this.stopScheduler();
    const startupDelayMs = opts?.startupDelayMs ?? 15_000;
    const intervalMs = opts?.intervalMs ?? 4 * 60 * 60 * 1000;

    this.startupTimer = setTimeout(() => {
      this.startupTimer = null;
      void this.checkForUpdates({ manual: false });
    }, startupDelayMs);
    this.startupTimer.unref?.();

    this.periodicTimer = setInterval(() => {
      void this.checkForUpdates({ manual: false });
    }, intervalMs);
    this.periodicTimer.unref?.();
  }

  stopScheduler(): void {
    if (this.startupTimer) {
      clearTimeout(this.startupTimer);
      this.startupTimer = null;
    }
    if (this.periodicTimer) {
      clearInterval(this.periodicTimer);
      this.periodicTimer = null;
    }
  }

  async checkForUpdates(opts?: {
    manual?: boolean;
    includePrerelease?: boolean;
  }): Promise<DesktopUpdateState> {
    const manual = Boolean(opts?.manual);
    const includePrerelease = Boolean(opts?.includePrerelease);

    if (this.activeCheckPromise) {
      if (manual && !this.state.manual) {
        this.setState({ manual: true });
      }
      return this.activeCheckPromise;
    }

    if (this.state.phase === "installing") {
      return this.getState();
    }

    if (this.state.phase === "ready" && this.readyInstaller && !manual) {
      return this.getState();
    }

    const promise = this.runCheckAndDownload(manual, includePrerelease).finally(() => {
      this.activeCheckPromise = null;
    });
    this.activeCheckPromise = promise;
    return promise;
  }

  async installAndRestart(): Promise<{ ok: boolean; error?: string }> {
    if (this.state.phase === "installing") {
      return { ok: true };
    }
    const target = this.readyInstaller;
    if (!target) {
      return { ok: false, error: "当前没有已下载就绪的安装包。" };
    }

    // TOCTOU defense: re-verify file existence and SHA-256 right before launch.
    if (!existsSync(target.filePath)) {
      this.readyInstaller = null;
      this.setState({
        phase: "error",
        error: "已下载的安装包文件不存在，请重新检查更新。",
        manual: true,
      });
      return { ok: false, error: "已下载的安装包文件不存在，请重新检查更新。" };
    }

    let actualDigest: string;
    try {
      actualDigest = await sha256File(target.filePath);
    } catch (err) {
      const msg = `无法读取安装包进行校验：${errorMessageOf(err)}`;
      this.readyInstaller = null;
      this.setState({ phase: "error", error: msg, manual: true });
      return { ok: false, error: msg };
    }

    if (actualDigest !== target.sha256) {
      await rm(target.filePath, { force: true }).catch(() => undefined);
      this.readyInstaller = null;
      const msg = "安装包完整性校验失败（SHA-256 不匹配），已取消安装。";
      this.setState({ phase: "error", error: msg, manual: true });
      return { ok: false, error: msg };
    }

    this.setState({ phase: "installing", error: null, manual: true });

    if (this.beforeInstall) {
      try {
        const teardown = await this.beforeInstall();
        if (!teardown.ok) {
          const msg = teardown.error ?? "应用退出准备失败，已取消安装。";
          this.setState({ phase: "error", error: msg, manual: true });
          return { ok: false, error: msg };
        }
      } catch (err) {
        const msg = `应用退出准备失败：${errorMessageOf(err)}`;
        this.setState({ phase: "error", error: msg, manual: true });
        return { ok: false, error: msg };
      }
    }

    const args =
      this.rawPlatform === "win32" && target.assetName.toLowerCase().endsWith(".exe")
        ? WINDOWS_SILENT_UPDATE_ARGS
        : [];

    try {
      await this.launchInstaller(target.filePath, args);
    } catch (err) {
      const msg = `启动更新安装程序失败：${errorMessageOf(err)}`;
      this.logger.error?.(`[updater] ${msg}`);
      await this.onInstallFailure?.().catch(() => undefined);
      this.setState({ phase: "error", error: msg, manual: true });
      return { ok: false, error: msg };
    }

    this.quitApp();
    return { ok: true };
  }

  private async runCheckAndDownload(
    manual: boolean,
    includePrerelease: boolean,
  ): Promise<DesktopUpdateState> {
    const origin = this.serverOrigin;
    if (!origin) {
      if (manual) {
        this.setState({
          phase: "error",
          error: "尚未配置更新服务器地址，请先连接企业中心服务端。",
          checkedAt: this.now(),
          manual: true,
        });
      }
      return this.getState();
    }

    // Keep previous ready installer reference if a manual re-check discovers no newer version.
    const previousReady = this.readyInstaller;

    this.setState({
      phase: "checking",
      error: null,
      progress: null,
      manual,
    });

    const query = new URLSearchParams({
      edition: this.edition,
      platform: this.platform,
      arch: this.arch,
    });
    if (includePrerelease) query.set("include_prerelease", "1");
    if (manual) query.set("refresh", "1");

    const latestUrl = `${origin}/api/ext/desktop/releases/latest?${query.toString()}`;
    let payload: LatestReleaseResponse;
    try {
      const res = await this.fetchImpl(latestUrl, {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        throw new Error(`更新服务器返回 HTTP ${res.status}`);
      }
      payload = (await res.json()) as LatestReleaseResponse;
    } catch (err) {
      const detail = errorMessageOf(err);
      this.logger.warn?.(`[updater] check failed: ${detail}`);
      if (previousReady) {
        this.setState({
          phase: "ready",
          latestVersion: previousReady.version,
          releaseTag: previousReady.tag,
          releaseNotes: previousReady.notes,
          error: null,
          checkedAt: this.now(),
          manual,
        });
        return this.getState();
      }
      if (manual) {
        this.setState({
          phase: "error",
          error: `检查更新失败：${detail}`,
          checkedAt: this.now(),
          manual: true,
        });
      } else {
        this.setState({ phase: "idle", error: null, checkedAt: this.now(), manual: false });
      }
      return this.getState();
    }

    if (!payload || payload.configured === false || payload.error) {
      const msg = payload?.error ?? "服务端尚未开启桌面端自动更新服务。";
      this.logger.info?.(`[updater] server update feed unavailable: ${msg}`);
      if (manual) {
        this.setState({
          phase: "error",
          error: msg,
          checkedAt: this.now(),
          manual: true,
        });
      } else {
        this.setState({ phase: "idle", error: null, checkedAt: this.now(), manual: false });
      }
      return this.getState();
    }

    const latest = payload.latest;
    if (!latest || !isNewerDesktopVersion(latest.version, this.currentVersion)) {
      this.readyInstaller = null;
      this.setState({
        phase: "up-to-date",
        latestVersion: latest?.version ?? this.currentVersion,
        releaseTag: latest?.tag ?? null,
        releaseNotes: latest?.notes ?? null,
        progress: null,
        downloadedBytes: 0,
        totalBytes: 0,
        error: null,
        checkedAt: this.now(),
        manual,
      });
      return this.getState();
    }

    // Validate release metadata before touching disk or network.
    const expectedSha = (latest.sha256 ?? "").trim().toLowerCase();
    if (!SHA256_HEX_RE.test(expectedSha)) {
      return this.failUpdate(manual, "更新清单缺少合法的 SHA-256 校验值，已拒绝下载。");
    }
    if (
      !isSafePathSegment(latest.tag) ||
      !isSafePathSegment(latest.asset_name) ||
      !hasSupportedInstallerExtension(latest.asset_name)
    ) {
      return this.failUpdate(manual, `不支持或非法的安装包文件名：${latest.asset_name}`);
    }

    const downloadUrl = resolveSameOriginDownloadUrl(origin, latest.download_path);
    if (!downloadUrl) {
      return this.failUpdate(manual, "更新包下载地址不在当前受信任服务器同源范围内。");
    }

    const tagDir = join(this.stagingDir, latest.tag);
    const destPath = join(tagDir, latest.asset_name);

    // Reuse an already-downloaded verified installer on disk (e.g., across restarts).
    if (existsSync(destPath)) {
      try {
        const existingDigest = await sha256File(destPath);
        if (existingDigest === expectedSha) {
          this.readyInstaller = {
            tag: latest.tag,
            version: latest.version,
            sha256: expectedSha,
            assetName: latest.asset_name,
            filePath: destPath,
            notes: latest.notes ?? "",
          };
          this.setState({
            phase: "ready",
            latestVersion: latest.version,
            releaseTag: latest.tag,
            releaseNotes: latest.notes ?? null,
            progress: 100,
            downloadedBytes: latest.size || 0,
            totalBytes: latest.size || 0,
            error: null,
            checkedAt: this.now(),
            manual,
          });
          return this.getState();
        }
      } catch {
        // Fall through and re-download.
      }
      await rm(destPath, { force: true }).catch(() => undefined);
    }

    await mkdir(tagDir, { recursive: true });
    const partPath = `${destPath}.part`;
    await rm(partPath, { force: true }).catch(() => undefined);

    this.setState({
      phase: "downloading",
      latestVersion: latest.version,
      releaseTag: latest.tag,
      releaseNotes: latest.notes ?? null,
      progress: 0,
      downloadedBytes: 0,
      totalBytes: latest.size || 0,
      error: null,
      checkedAt: this.now(),
      manual,
    });

    try {
      const res = await this.fetchImpl(downloadUrl, { cache: "no-store" });
      if (!res.ok) {
        throw new Error(`下载安装包失败（HTTP ${res.status}）`);
      }
      if (!res.body) {
        throw new Error("下载安装包失败：服务器返回空响应体");
      }

      const headerTotal = Number(res.headers.get("content-length") ?? 0) || 0;
      const total = headerTotal > 0 ? headerTotal : latest.size || 0;
      let received = 0;
      let lastEmitAt = 0;
      let lastPercent = -1;
      const hash = createHash("sha256");

      const metering = new Transform({
        transform: (chunk: Buffer, _encoding, callback) => {
          received += chunk.length;
          hash.update(chunk);
          const percent = total > 0 ? Math.min(99, Math.floor((received / total) * 100)) : null;
          const nowTs = this.now();
          if (
            nowTs - lastEmitAt >= 200 ||
            (percent !== null && percent !== lastPercent && percent % 2 === 0)
          ) {
            lastEmitAt = nowTs;
            if (percent !== null) lastPercent = percent;
            this.setState({
              phase: "downloading",
              progress: percent,
              downloadedBytes: received,
              totalBytes: total,
            });
          }
          callback(null, chunk);
        },
      });

      await pipeline(
        Readable.fromWeb(
          res.body as unknown as import("node:stream/web").ReadableStream<Uint8Array>,
        ),
        metering,
        createWriteStream(partPath),
      );

      this.setState({
        phase: "verifying",
        progress: 100,
        downloadedBytes: received,
        totalBytes: total || received,
      });

      const actualDigest = hash.digest("hex").toLowerCase();
      if (actualDigest !== expectedSha) {
        await rm(partPath, { force: true }).catch(() => undefined);
        return this.failUpdate(
          manual,
          "安装包 SHA-256 校验失败，文件可能已损坏或被篡改，已自动删除。",
        );
      }

      await rename(partPath, destPath);
      await this.pruneStaleStagingDirs(latest.tag);

      this.readyInstaller = {
        tag: latest.tag,
        version: latest.version,
        sha256: expectedSha,
        assetName: latest.asset_name,
        filePath: destPath,
        notes: latest.notes ?? "",
      };

      this.logger.info?.(`[updater] update v${latest.version} verified and ready at ${destPath}`);
      this.setState({
        phase: "ready",
        latestVersion: latest.version,
        releaseTag: latest.tag,
        releaseNotes: latest.notes ?? null,
        progress: 100,
        downloadedBytes: received,
        totalBytes: total || received,
        error: null,
        checkedAt: this.now(),
        manual,
      });
      return this.getState();
    } catch (err) {
      await rm(partPath, { force: true }).catch(() => undefined);
      return this.failUpdate(manual, `下载更新失败：${errorMessageOf(err)}`);
    }
  }

  private async pruneStaleStagingDirs(keepTag: string): Promise<void> {
    try {
      const entries = await readdir(this.stagingDir, { withFileTypes: true });
      for (const entry of entries) {
        if (entry.name === keepTag) continue;
        await rm(join(this.stagingDir, entry.name), { recursive: true, force: true }).catch(
          () => undefined,
        );
      }
    } catch {
      // Non-critical cleanup.
    }
  }

  private failUpdate(manual: boolean, message: string): DesktopUpdateState {
    this.logger.warn?.(`[updater] ${message}`);
    if (manual) {
      this.setState({
        phase: "error",
        progress: null,
        error: message,
        checkedAt: this.now(),
        manual: true,
      });
    } else {
      this.setState({
        phase: "idle",
        progress: null,
        error: null,
        checkedAt: this.now(),
        manual: false,
      });
    }
    return this.getState();
  }

  private setState(patch: Partial<DesktopUpdateState>): void {
    this.state = { ...this.state, ...patch };
    this.onStateChange?.(this.getState());
  }
}
