import { spawn } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import path from "node:path";
import { resolveSafePath } from "./authorized-workspaces";

const IS_WIN = process.platform === "win32";
const DEFAULT_READ_LINES = 2000;
const EXECUTE_OUTPUT_CAP = 20_000;
const DEFAULT_EXECUTE_TIMEOUT_SEC = 60;
const MAX_EXECUTE_TIMEOUT_SEC = 300;
const MAX_MATERIALIZE_BYTES = 8 * 1024 * 1024;
const MAX_FS_READ_BYTES = 2 * 1024 * 1024;
const MAX_FS_IMAGE_BYTES = 6 * 1024 * 1024;
const MAX_GREP_FILE_BYTES = 4 * 1024 * 1024;
const MAX_GREP_MATCHES = 200;
const MAX_GLOB_MATCHES = 500;
const MAX_FS_LIST_ENTRIES = 500;

const SKIP_DIRS = new Set([
  ".git",
  "node_modules",
  "__pycache__",
  ".venv",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
]);

const MIME_BY_EXT: Record<string, string> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".svg": "image/svg+xml",
  ".bmp": "image/bmp",
  ".ico": "image/x-icon",
  ".md": "text/markdown",
  ".markdown": "text/markdown",
  ".txt": "text/plain",
  ".json": "application/json",
  ".csv": "text/csv",
  ".ts": "text/typescript",
  ".tsx": "text/typescript",
  ".js": "text/javascript",
  ".jsx": "text/javascript",
  ".py": "text/x-python",
  ".html": "text/html",
  ".css": "text/css",
  ".less": "text/css",
  ".yaml": "text/yaml",
  ".yml": "text/yaml",
  ".xml": "application/xml",
  ".sql": "text/x-sql",
  ".sh": "text/x-shellscript",
  ".ps1": "text/plain",
  ".pdf": "application/pdf",
  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

export interface LocalDirEntry {
  name: string;
  path: string;
  isDir: boolean;
  size: number;
  mtimeMs: number;
}

export interface LocalFileReadResult {
  ok: true;
  kind: "text" | "image" | "binary";
  path: string;
  size: number;
  mimeType: string;
  content?: string;
  dataUrl?: string;
  truncated?: boolean;
}

export type WorkspaceOpResult = Record<string, unknown> & { ok: boolean; error?: string };

function guessMimeType(filePath: string): string {
  const ext = path.extname(filePath).toLowerCase();
  return MIME_BY_EXT[ext] ?? "application/octet-stream";
}

function isBinaryBuffer(buf: Buffer): boolean {
  const len = Math.min(buf.length, 4096);
  for (let i = 0; i < len; i += 1) {
    if (buf[i] === 0) return true;
  }
  return false;
}

function globToRegExp(pattern: string): RegExp {
  const normalized = pattern.trim().replace(/\\/g, "/").replace(/^\.\//, "").replace(/^\/+/, "");
  let re = "^";
  let i = 0;
  while (i < normalized.length) {
    const ch = normalized[i];
    if (ch === "*") {
      if (normalized[i + 1] === "*") {
        if (normalized[i + 2] === "/") {
          re += "(?:.*/)?";
          i += 3;
        } else {
          re += ".*";
          i += 2;
        }
      } else {
        re += "[^/]*";
        i += 1;
      }
    } else if (ch === "?") {
      re += "[^/]";
      i += 1;
    } else if (ch === "{") {
      const close = normalized.indexOf("}", i);
      if (close > i) {
        const parts = normalized
          .slice(i + 1, close)
          .split(",")
          .map((p) => p.replace(/[.+^$|()[\]\\]/g, "\\$&"));
        re += `(?:${parts.join("|")})`;
        i = close + 1;
      } else {
        re += "\\{";
        i += 1;
      }
    } else if (/[.+^$|()[\]\\]/.test(ch)) {
      re += `\\${ch}`;
      i += 1;
    } else {
      re += ch;
      i += 1;
    }
  }
  re += "$";
  return new RegExp(re, IS_WIN ? "i" : "");
}

function walkFiles(
  rootRealpath: string,
  startDir: string,
  onFile: (absPath: string, relPosix: string) => boolean | void,
): void {
  const queue: string[] = [startDir];
  while (queue.length > 0) {
    const current = queue.shift()!;
    let entries;
    try {
      entries = readdirSync(current, { withFileTypes: true });
    } catch {
      continue;
    }
    entries.sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      if (entry.isSymbolicLink()) continue;
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue;
        queue.push(full);
      } else if (entry.isFile()) {
        const rel = path.relative(rootRealpath, full).replace(/\\/g, "/");
        if (onFile(full, rel) === false) {
          return;
        }
      }
    }
  }
}

export function killProcessTree(pid: number): void {
  if (!pid || pid <= 0) return;
  if (IS_WIN) {
    try {
      spawn("taskkill", ["/pid", String(pid), "/T", "/F"], {
        stdio: "ignore",
        windowsHide: true,
      });
    } catch {
      // Best-effort process tree teardown.
    }
    return;
  }
  try {
    process.kill(-pid, "SIGKILL");
  } catch {
    try {
      process.kill(pid, "SIGKILL");
    } catch {
      // Process already exited.
    }
  }
}

function executeShellInRoot(
  rootRealpath: string,
  command: string,
  timeoutSec: number,
): Promise<string> {
  return new Promise((resolve) => {
    const boundedSec = Math.max(
      1,
      Math.min(MAX_EXECUTE_TIMEOUT_SEC, Math.floor(timeoutSec || DEFAULT_EXECUTE_TIMEOUT_SEC)),
    );
    const child = IS_WIN
      ? spawn(
          "powershell.exe",
          [
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            `[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $OutputEncoding=[Text.UTF8Encoding]::new($false); ${command}`,
          ],
          {
            cwd: rootRealpath,
            windowsHide: true,
            env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
          },
        )
      : spawn("/bin/sh", ["-lc", command], {
          cwd: rootRealpath,
          detached: true,
          env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
        });

    let combined = "";
    let timedOut = false;

    const append = (chunk: Buffer | string) => {
      combined += typeof chunk === "string" ? chunk : chunk.toString("utf8");
      if (combined.length > EXECUTE_OUTPUT_CAP * 2) {
        combined = combined.slice(-EXECUTE_OUTPUT_CAP);
      }
    };

    child.stdout?.on("data", append);
    child.stderr?.on("data", append);

    const timer = setTimeout(() => {
      timedOut = true;
      if (child.pid) killProcessTree(child.pid);
    }, boundedSec * 1000);

    child.on("error", (err) => {
      clearTimeout(timer);
      resolve(`Error: failed to launch command: ${err.message}`);
    });

    child.on("close", (code) => {
      clearTimeout(timer);
      let out = combined.trimEnd();
      if (out.length > EXECUTE_OUTPUT_CAP) {
        out = out.slice(-EXECUTE_OUTPUT_CAP);
      }
      if (timedOut) {
        const prefix = out ? `${out}\n` : "";
        resolve(`${prefix}[command timed out after ${boundedSec}s]`);
        return;
      }
      if (code === null || code === undefined) {
        resolve(out || "(no output)");
        return;
      }
      resolve(out ? `${out}\n[exit code ${code}]` : `[exit code ${code}]`);
    });
  });
}

/**
 * Execute one sandboxed workspace operation against an already-authorized
 * `rootRealpath`.
 */
export async function executeWorkspaceOp(
  rootRealpath: string,
  op: string,
  args: Record<string, unknown>,
  options: { allowExecute?: boolean } = {},
): Promise<WorkspaceOpResult> {
  try {
    switch (op) {
      case "ls": {
        const target = resolveSafePath(rootRealpath, String(args.path ?? "."));
        const st = statSync(target.absPath);
        if (!st.isDirectory()) {
          return { ok: true, text: target.relPosix || "." };
        }
        const entries = readdirSync(target.absPath, { withFileTypes: true })
          .filter((e) => !(e.isDirectory() && SKIP_DIRS.has(e.name)))
          .sort((a, b) => a.name.localeCompare(b.name))
          .slice(0, MAX_FS_LIST_ENTRIES)
          .map((e) => {
            const rel = target.relPosix ? `${target.relPosix}/${e.name}` : e.name;
            return e.isDirectory() ? `${rel}/` : rel;
          });
        return { ok: true, text: entries.length > 0 ? entries.join("\n") : "(empty)" };
      }

      case "read_file": {
        const rawPath = String(args.file_path ?? args.path ?? "").trim();
        if (!rawPath) return { ok: true, text: "Error: file_path is required" };
        const target = resolveSafePath(rootRealpath, rawPath);
        if (!statSync(target.absPath).isFile()) {
          return { ok: true, text: `Error: not a file: ${rawPath}` };
        }
        const buf = readFileSync(target.absPath);
        if (isBinaryBuffer(buf)) {
          return {
            ok: true,
            text: `Error: binary file (${buf.length} bytes, ${guessMimeType(target.absPath)}) cannot be read as text`,
          };
        }
        const lines = buf.toString("utf8").split(/\r?\n/);
        const offset =
          typeof args.offset === "number" && Number.isInteger(args.offset) && args.offset > 0
            ? args.offset
            : 0;
        const limit =
          typeof args.limit === "number" && Number.isInteger(args.limit) && args.limit > 0
            ? args.limit
            : DEFAULT_READ_LINES;
        return { ok: true, text: lines.slice(offset, offset + limit).join("\n") };
      }

      case "write_file": {
        const rawPath = String(args.file_path ?? args.path ?? "").trim();
        if (!rawPath) return { ok: true, text: "Error: file_path is required" };
        const target = resolveSafePath(rootRealpath, rawPath, { allowMissingLeaf: true });
        if (existsSync(target.absPath)) {
          return { ok: true, text: `Error: file already exists: ${target.relPosix}` };
        }
        mkdirSync(path.dirname(target.absPath), { recursive: true });
        writeFileSync(target.absPath, String(args.content ?? ""), "utf8");
        return { ok: true, text: `Wrote ${target.relPosix}` };
      }

      case "edit_file": {
        const rawPath = String(args.file_path ?? args.path ?? "").trim();
        const oldStr = args.old_string;
        const newStr = args.new_string;
        if (!rawPath || typeof oldStr !== "string" || typeof newStr !== "string") {
          return { ok: true, text: "Error: file_path, old_string, and new_string are required" };
        }
        if (oldStr === newStr) {
          return { ok: true, text: "Error: old_string and new_string must differ" };
        }
        const target = resolveSafePath(rootRealpath, rawPath);
        const text = readFileSync(target.absPath, "utf8");
        const count = oldStr ? text.split(oldStr).length - 1 : 0;
        if (count === 0) {
          return { ok: true, text: "Error: old_string was not found" };
        }
        const replaceAll = args.replace_all === true;
        if (!replaceAll && count !== 1) {
          return {
            ok: true,
            text: `Error: old_string matched ${count} times; pass replace_all to change all`,
          };
        }
        const updated = replaceAll
          ? text.split(oldStr).join(newStr)
          : text.replace(oldStr, newStr);
        writeFileSync(target.absPath, updated, "utf8");
        return { ok: true, text: `Edited ${target.relPosix}` };
      }

      case "glob": {
        const pattern = String(args.pattern ?? "").trim();
        if (!pattern) return { ok: true, text: "Error: pattern is required" };
        const start = resolveSafePath(rootRealpath, String(args.path ?? "."));
        const matcher = globToRegExp(pattern);
        const matches: string[] = [];
        walkFiles(rootRealpath, start.absPath, (_abs, relPosix) => {
          const targetRel =
            start.relPosix && relPosix.startsWith(`${start.relPosix}/`)
              ? relPosix.slice(start.relPosix.length + 1)
              : relPosix;
          if (matcher.test(relPosix) || matcher.test(targetRel)) {
            matches.push(relPosix);
          }
          return matches.length < MAX_GLOB_MATCHES;
        });
        return { ok: true, text: matches.length > 0 ? matches.join("\n") : "(empty)" };
      }

      case "grep": {
        const pattern = String(args.pattern ?? "").trim();
        if (!pattern) return { ok: true, text: "Error: pattern is required" };
        const start = resolveSafePath(rootRealpath, String(args.path ?? "."));
        const globFilter =
          typeof args.glob === "string" && args.glob.trim()
            ? globToRegExp(args.glob.trim())
            : null;
        let regex: RegExp;
        try {
          regex = new RegExp(pattern);
        } catch {
          regex = new RegExp(pattern.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
        }
        const hits: string[] = [];
        const searchFile = (absFile: string, relPosix: string): boolean => {
          if (globFilter && !globFilter.test(relPosix) && !globFilter.test(path.basename(relPosix))) {
            return true;
          }
          try {
            const st = statSync(absFile);
            if (!st.isFile() || st.size > MAX_GREP_FILE_BYTES) return true;
            const buf = readFileSync(absFile);
            if (isBinaryBuffer(buf)) return true;
            const lines = buf.toString("utf8").split(/\r?\n/);
            for (let idx = 0; idx < lines.length; idx += 1) {
              if (regex.test(lines[idx])) {
                hits.push(`${relPosix}:${idx + 1}:${lines[idx]}`);
                if (hits.length >= MAX_GREP_MATCHES) return false;
              }
            }
          } catch {
            // Skip unreadable file.
          }
          return true;
        };

        if (statSync(start.absPath).isFile()) {
          searchFile(start.absPath, start.relPosix);
        } else {
          walkFiles(rootRealpath, start.absPath, searchFile);
        }
        return { ok: true, text: hits.length > 0 ? hits.join("\n") : "(no matches)" };
      }

      case "delete": {
        const rawPath = String(args.file_path ?? args.path ?? "").trim();
        if (!rawPath) return { ok: true, text: "Error: file_path is required" };
        const target = resolveSafePath(rootRealpath, rawPath);
        if (!target.relPosix) {
          return { ok: true, text: "Error: cannot delete project root directory" };
        }
        if (!statSync(target.absPath).isFile()) {
          return { ok: true, text: `Error: not a file: ${target.relPosix}` };
        }
        unlinkSync(target.absPath);
        return { ok: true, text: `Deleted ${target.relPosix}` };
      }

      case "materialize": {
        const rawPath = String(args.file_path ?? args.path ?? "").trim();
        if (!rawPath) return { ok: false, error: "file_path is required" };
        const target = resolveSafePath(rootRealpath, rawPath);
        const st = statSync(target.absPath);
        if (!st.isFile()) return { ok: false, error: `not a file: ${rawPath}` };
        if (st.size > MAX_MATERIALIZE_BYTES) {
          return { ok: false, error: "file is too large to send (limit 8MB)" };
        }
        const data = readFileSync(target.absPath);
        return {
          ok: true,
          b64: data.toString("base64"),
          name: path.basename(target.absPath),
        };
      }

      case "execute": {
        if (options.allowExecute === false) {
          return { ok: true, text: "Error: this workspace has no shell; do not call execute" };
        }
        const command = String(args.command ?? "").trim();
        if (!command) return { ok: true, text: "Error: command is required" };
        const timeout =
          typeof args.timeout === "number" && Number.isFinite(args.timeout) && args.timeout > 0
            ? args.timeout
            : DEFAULT_EXECUTE_TIMEOUT_SEC;
        const output = await executeShellInRoot(rootRealpath, command, timeout);
        return { ok: true, text: output };
      }

      case "fs_list": {
        const target = resolveSafePath(rootRealpath, String(args.path ?? ""));
        if (!statSync(target.absPath).isDirectory()) {
          return { ok: false, error: `not a directory: ${String(args.path ?? "")}` };
        }
        const entries: LocalDirEntry[] = [];
        for (const item of readdirSync(target.absPath, { withFileTypes: true })) {
          if (item.isSymbolicLink()) continue;
          if (item.isDirectory() && SKIP_DIRS.has(item.name)) continue;
          const full = path.join(target.absPath, item.name);
          try {
            const st = statSync(full);
            const relPosix = path.relative(rootRealpath, full).replace(/\\/g, "/");
            entries.push({
              name: item.name,
              path: relPosix,
              isDir: st.isDirectory(),
              size: st.isDirectory() ? 0 : st.size,
              mtimeMs: Math.floor(st.mtimeMs),
            });
          } catch {
            continue;
          }
          if (entries.length >= MAX_FS_LIST_ENTRIES) break;
        }
        entries.sort((a, b) => {
          if (a.isDir !== b.isDir) return a.isDir ? -1 : 1;
          return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
        });
        return {
          ok: true,
          rootPath: rootRealpath,
          path: target.relPosix,
          entries,
        };
      }

      case "fs_read": {
        const rawPath = String(args.path ?? args.file_path ?? "").trim();
        if (!rawPath) return { ok: false, error: "path is required" };
        const target = resolveSafePath(rootRealpath, rawPath);
        const st = statSync(target.absPath);
        if (!st.isFile()) return { ok: false, error: `not a file: ${rawPath}` };
        const mimeType = guessMimeType(target.absPath);
        if (mimeType.startsWith("image/")) {
          if (st.size > MAX_FS_IMAGE_BYTES) {
            return {
              ok: true,
              kind: "binary",
              path: target.relPosix,
              size: st.size,
              mimeType,
              truncated: true,
            } satisfies LocalFileReadResult;
          }
          const data = readFileSync(target.absPath);
          return {
            ok: true,
            kind: "image",
            path: target.relPosix,
            size: st.size,
            mimeType,
            dataUrl: `data:${mimeType};base64,${data.toString("base64")}`,
          } satisfies LocalFileReadResult;
        }
        const fullBuf = readFileSync(target.absPath);
        const truncated = fullBuf.length > MAX_FS_READ_BYTES;
        const slice = truncated ? fullBuf.subarray(0, MAX_FS_READ_BYTES) : fullBuf;
        if (isBinaryBuffer(slice)) {
          return {
            ok: true,
            kind: "binary",
            path: target.relPosix,
            size: st.size,
            mimeType,
          } satisfies LocalFileReadResult;
        }
        return {
          ok: true,
          kind: "text",
          path: target.relPosix,
          size: st.size,
          mimeType,
          content: slice.toString("utf8"),
          truncated,
        } satisfies LocalFileReadResult;
      }

      case "fs_write": {
        const rawPath = String(args.path ?? args.file_path ?? "").trim();
        if (!rawPath) return { ok: false, error: "path is required" };
        const target = resolveSafePath(rootRealpath, rawPath, { allowMissingLeaf: true });
        mkdirSync(path.dirname(target.absPath), { recursive: true });
        writeFileSync(target.absPath, String(args.content ?? ""), "utf8");
        const st = statSync(target.absPath);
        return {
          ok: true,
          path: target.relPosix,
          size: st.size,
          mtimeMs: Math.floor(st.mtimeMs),
        };
      }

      case "fs_stat": {
        const rawList = Array.isArray(args.paths) ? args.paths : [];
        const stats: Record<
          string,
          { exists: boolean; isDir: boolean; size: number; mtimeMs: number }
        > = {};
        for (const item of rawList) {
          if (typeof item !== "string" || !item.trim()) continue;
          try {
            const target = resolveSafePath(rootRealpath, item);
            const st = statSync(target.absPath);
            stats[item] = {
              exists: true,
              isDir: st.isDirectory(),
              size: st.isDirectory() ? 0 : st.size,
              mtimeMs: Math.floor(st.mtimeMs),
            };
          } catch {
            stats[item] = { exists: false, isDir: false, size: 0, mtimeMs: 0 };
          }
        }
        return { ok: true, stats };
      }

      default:
        return { ok: false, error: `unsupported workspace op: ${op}` };
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return { ok: false, error: msg };
  }
}
