import { existsSync, mkdirSync, readFileSync, realpathSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";

const IS_WIN = process.platform === "win32";

export interface AuthorizedProjectGrant {
  projectId: string;
  localPath: string;
  allowExecute: boolean;
}

interface PersistedAuthorizations {
  roots?: string[];
}

function normalizeForCompare(p: string): string {
  const resolved = path.resolve(p);
  return IS_WIN ? resolved.toLowerCase() : resolved;
}

export function isPathInsideRoot(candidatePath: string, rootRealpath: string): boolean {
  const rel = path.relative(
    normalizeForCompare(rootRealpath),
    normalizeForCompare(candidatePath),
  );
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

/**
 * Strictly resolve a workspace-relative (or in-root absolute) path inside
 * `rootRealpath`, defending against `..`, symlink escapes, NUL bytes, UNC paths,
 * and Windows drive-relative paths (`C:foo`).
 */
export function resolveSafePath(
  rootRealpath: string,
  inputPath: string | undefined | null,
  options: { allowMissingLeaf?: boolean } = {},
): { absPath: string; relPosix: string } {
  const canonicalRoot = realpathSync(rootRealpath);
  const raw = typeof inputPath === "string" ? inputPath.trim() : "";

  if (raw.includes("\0")) {
    throw new Error("invalid path: contains NUL byte");
  }
  if (raw.startsWith("\\\\") || raw.startsWith("//")) {
    throw new Error("invalid path: network/UNC paths are not allowed");
  }

  let candidate: string;
  if (!raw || raw === "." || raw === "./" || raw === "/") {
    candidate = canonicalRoot;
  } else {
    // Reject Windows drive-relative paths like "C:foo" (drive letter + colon without slash).
    if (/^[A-Za-z]:(?![\\/])/.test(raw)) {
      throw new Error("invalid path: drive-relative path is not allowed");
    }

    const posixified = raw.replace(/\\/g, "/");
    const rootPosix = canonicalRoot.replace(/\\/g, "/").replace(/\/+$/, "");

    if (
      (IS_WIN && posixified.toLowerCase() === rootPosix.toLowerCase()) ||
      (!IS_WIN && posixified === rootPosix)
    ) {
      candidate = canonicalRoot;
    } else if (
      (IS_WIN && posixified.toLowerCase().startsWith(`${rootPosix.toLowerCase()}/`)) ||
      (!IS_WIN && posixified.startsWith(`${rootPosix}/`))
    ) {
      const sub = posixified.slice(rootPosix.length + 1);
      candidate = path.resolve(canonicalRoot, sub);
    } else if (/^[A-Za-z]:[\\/]/.test(raw)) {
      // Explicit absolute Windows path outside root -> reject immediately.
      throw new Error("path escapes authorized project root");
    } else if (posixified.startsWith("/")) {
      // Virtual root prefix "/" used by deepagents/BackendWorkspace -> treat as root-relative.
      const stripped = posixified.replace(/^\/+/, "");
      candidate = stripped ? path.resolve(canonicalRoot, stripped) : canonicalRoot;
    } else {
      candidate = path.resolve(canonicalRoot, raw);
    }
  }

  if (!isPathInsideRoot(candidate, canonicalRoot)) {
    throw new Error("path escapes authorized project root");
  }

  if (existsSync(candidate)) {
    const resolvedReal = realpathSync(candidate);
    if (!isPathInsideRoot(resolvedReal, canonicalRoot)) {
      throw new Error("symlink target escapes authorized project root");
    }
    const rel = path.relative(canonicalRoot, resolvedReal).replace(/\\/g, "/");
    return { absPath: resolvedReal, relPosix: rel };
  }

  if (!options.allowMissingLeaf) {
    throw new Error(`path not found: ${raw || "."}`);
  }

  // Walk upward to the nearest existing ancestor and verify its realpath stays inside root.
  let probe = path.dirname(candidate);
  const trailingParts: string[] = [path.basename(candidate)];
  while (!existsSync(probe)) {
    const parent = path.dirname(probe);
    if (parent === probe) {
      throw new Error("path escapes authorized project root");
    }
    trailingParts.unshift(path.basename(probe));
    probe = parent;
  }
  const ancestorReal = realpathSync(probe);
  if (!isPathInsideRoot(ancestorReal, canonicalRoot)) {
    throw new Error("ancestor symlink escapes authorized project root");
  }
  const finalPath = path.join(ancestorReal, ...trailingParts);
  if (!isPathInsideRoot(finalPath, canonicalRoot)) {
    throw new Error("path escapes authorized project root");
  }
  const rel = path.relative(canonicalRoot, finalPath).replace(/\\/g, "/");
  return { absPath: finalPath, relPosix: rel };
}

/**
 * Persists directories explicitly chosen by the user via Electron's native OS
 * folder dialog. Renderer/server cannot register arbitrary paths that were not
 * picked via the native dialog.
 */
export class AuthorizedWorkspaceStore {
  private readonly storeFile: string;
  private readonly authorizedRoots = new Set<string>();
  private readonly projectGrants = new Map<string, AuthorizedProjectGrant>();

  constructor(userDataDir: string) {
    this.storeFile = path.join(userDataDir, "authorized-workspaces.json");
    this.load();
  }

  private load(): void {
    if (!existsSync(this.storeFile)) return;
    try {
      const parsed = JSON.parse(
        readFileSync(this.storeFile, "utf8"),
      ) as PersistedAuthorizations;
      for (const raw of parsed.roots ?? []) {
        if (typeof raw !== "string" || !raw.trim()) continue;
        try {
          if (existsSync(raw) && statSync(raw).isDirectory()) {
            this.authorizedRoots.add(realpathSync(raw));
          }
        } catch {
          // Drop stale/unreadable directories silently.
        }
      }
    } catch {
      // Ignore corrupt file; user can re-pick.
    }
  }

  private persist(): void {
    mkdirSync(path.dirname(this.storeFile), { recursive: true });
    writeFileSync(
      this.storeFile,
      JSON.stringify({ roots: [...this.authorizedRoots] }, null, 2),
      "utf8",
    );
  }

  /** Record a directory returned directly by `dialog.showOpenDialog`. */
  authorizeDirectory(dirPath: string): string {
    const real = realpathSync(dirPath);
    if (!statSync(real).isDirectory()) {
      throw new Error("selected path is not a directory");
    }
    this.authorizedRoots.add(real);
    this.persist();
    return real;
  }

  /** Check whether `dirPath` sits inside (or equals) an explicitly authorized root. */
  isAuthorizedDirectory(dirPath: string): string | null {
    const trimmed = dirPath.trim();
    if (!trimmed || !existsSync(trimmed)) return null;
    try {
      const real = realpathSync(trimmed);
      if (!statSync(real).isDirectory()) return null;
      for (const root of this.authorizedRoots) {
        if (isPathInsideRoot(real, root)) {
          return real;
        }
      }
    } catch {
      return null;
    }
    return null;
  }

  /**
   * Synchronize server-reported project bindings, activating ONLY projects whose
   * local paths are explicitly authorized in `authorized-workspaces.json`.
   */
  syncProjectBindings(
    bindings: Array<{ projectId: string; localPath: string; allowExecute?: boolean }>,
  ): AuthorizedProjectGrant[] {
    this.projectGrants.clear();
    const active: AuthorizedProjectGrant[] = [];
    for (const item of bindings) {
      const pid = (item.projectId ?? "").trim();
      const rawPath = (item.localPath ?? "").trim();
      if (!pid || !rawPath) continue;
      const verifiedPath = this.isAuthorizedDirectory(rawPath);
      if (!verifiedPath) continue;
      const grant: AuthorizedProjectGrant = {
        projectId: pid,
        localPath: verifiedPath,
        allowExecute: item.allowExecute !== false,
      };
      this.projectGrants.set(pid, grant);
      active.push(grant);
    }
    return active;
  }

  getGrant(projectId: string): AuthorizedProjectGrant | null {
    return this.projectGrants.get(projectId.trim()) ?? null;
  }

  listActiveGrants(): AuthorizedProjectGrant[] {
    return [...this.projectGrants.values()];
  }
}
