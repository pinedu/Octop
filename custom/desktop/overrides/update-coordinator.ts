/**
 * ZERON 薪莫愁 — Desktop Update Coordinator Override
 *
 * Shadows `desktop/src/main/update/update-coordinator.ts` via
 * `custom/desktop/electron.vite.config.ts` so the packaged Electron shell can
 * NEVER silently download upstream TencentCloud/Octop releases from
 * `download.octop.cloud` and overwrite our customized product.
 *
 * Controlled self-updates remain opt-in: set `ZERON_DESKTOP_ALLOWED_DOWNLOAD_HOST`
 * to an internal HTTPS release host if/when enterprise desktop auto-updates are
 * provisioned. Upstream `octop.cloud` / `download.octop.cloud` hosts are ALWAYS
 * rejected unconditionally.
 */

import {
  compareVersions,
  isNewer,
  parseVersion,
} from "../../../desktop/src/main/supervisor/version";

export interface DownloadAsset {
  name: string;
  ext: string;
  url: string;
}

export interface ChannelRelease {
  tag: string;
  releasesUrl: string;
  assets: Partial<
    Record<"mac_arm" | "mac_intel" | "win_x64" | "win_arm", DownloadAsset>
  >;
}

export interface DownloadManifest {
  client: { stable?: ChannelRelease; beta?: ChannelRelease };
}

export type PlatformKey = "mac_arm" | "mac_intel" | "win_x64" | "win_arm";

export interface SelectedRelease {
  tag: string;
  asset: DownloadAsset;
  releasesUrl: string;
}

const BLOCKED_UPSTREAM_HOSTS = new Set(["octop.cloud", "download.octop.cloud"]);

function configuredAllowedHost(): string | null {
  const raw = process.env.ZERON_DESKTOP_ALLOWED_DOWNLOAD_HOST?.trim().toLowerCase();
  if (!raw || BLOCKED_UPSTREAM_HOSTS.has(raw)) {
    return null;
  }
  return raw;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function manifestFromDownloadsResponse(body: unknown): DownloadManifest {
  if (!isRecord(body) || body.success !== true) {
    throw new Error("downloads endpoint reported failure");
  }
  const data = body.data;
  if (!isRecord(data) || !isRecord(data.client)) {
    throw new Error("downloads response is missing data.client");
  }
  return { client: data.client as DownloadManifest["client"] };
}

export function platformAssetKey(
  platform: NodeJS.Platform,
  arch: string,
): PlatformKey | null {
  if (platform === "darwin") return arch === "arm64" ? "mac_arm" : "mac_intel";
  if (platform === "win32") return arch === "arm64" ? "win_arm" : "win_x64";
  return null;
}

/**
 * Only accept HTTPS assets from an explicitly configured internal ZERON host.
 * By default (and ALWAYS for upstream `octop.cloud` / `download.octop.cloud`),
 * returns `false` so upstream binaries can never overwrite ZERON 薪莫愁.
 */
export function isValidAssetUrl(url: string): boolean {
  const allowedHost = configuredAllowedHost();
  if (!allowedHost) return false;
  try {
    const parsed = new URL(url);
    const hostname = parsed.hostname.toLowerCase();
    if (BLOCKED_UPSTREAM_HOSTS.has(hostname)) return false;
    return parsed.protocol === "https:" && hostname === allowedHost;
  } catch {
    return false;
  }
}

export function channelHeadTag(
  manifest: DownloadManifest,
  stableOnly: boolean,
): string | null {
  const client = manifest.client;
  if (!client) throw new Error("downloads response is missing data.client");
  const channelMissing = stableOnly
    ? !client.stable
    : !client.stable && !client.beta;
  if (channelMissing) {
    throw new Error("downloads response is missing the selected channel");
  }
  const tags: string[] = [];
  if (client.stable?.tag) tags.push(client.stable.tag);
  if (!stableOnly && client.beta?.tag) tags.push(client.beta.tag);
  const ranked = tags.filter((tag) => parseVersion(tag) !== null);
  ranked.sort((a, b) => compareVersions(b, a));
  return ranked[0] ?? null;
}

/**
 * Guarded release selection: returns `null` when desktop self-update is managed
 * externally (the default for ZERON 薪莫愁) or when no asset matches the
 * explicitly configured internal download host.
 */
export function selectRelease(
  manifest: DownloadManifest,
  currentVersion: string,
  platform: PlatformKey | null,
  stableOnly: boolean,
): SelectedRelease | null {
  if (platform === null || !configuredAllowedHost()) {
    return null;
  }
  const client = manifest.client;
  if (!client) throw new Error("downloads response is missing data.client");
  const channelMissing = stableOnly
    ? !client.stable
    : !client.stable && !client.beta;
  if (channelMissing) {
    throw new Error("downloads response is missing the selected channel");
  }

  const candidates: ChannelRelease[] = [];
  if (client.stable) candidates.push(client.stable);
  if (!stableOnly && client.beta) candidates.push(client.beta);

  const eligible = candidates.filter((release) => {
    const asset = release.assets[platform];
    if (!asset || !isValidAssetUrl(asset.url)) return false;
    const tag = release.tag;
    if (!parseVersion(tag)) return false;
    if (!isNewer(tag, currentVersion)) return false;
    return true;
  });

  eligible.sort((a, b) => {
    const aTag = a.tag.startsWith("v") ? a.tag.slice(1) : a.tag;
    const bTag = b.tag.startsWith("v") ? b.tag.slice(1) : b.tag;
    return parseVersion(bTag)! > parseVersion(aTag)! ? 1 : -1;
  });

  const best = eligible[0];
  if (!best) return null;
  const asset = best.assets[platform]!;
  return { tag: best.tag, asset, releasesUrl: best.releasesUrl };
}
