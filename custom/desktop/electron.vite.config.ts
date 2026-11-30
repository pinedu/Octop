import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import upstreamElectronViteConfig from "../../desktop/src/electron.vite.config";

const currentDir =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const repoRoot = path.resolve(currentDir, "../..");
const desktopSrcDir = path.resolve(repoRoot, "desktop/src");
const upstreamRendererAssetsDir = path.resolve(
  desktopSrcDir,
  "renderer/src/assets",
);
const upstreamUpdateCoordinator = path.resolve(
  desktopSrcDir,
  "main/update/update-coordinator.ts",
);
const customRendererAssetsDir = path.resolve(currentDir, "renderer-assets");
const customUpdateCoordinator = path.resolve(
  currentDir,
  "overrides/update-coordinator.ts",
);

const BRAND_TITLE = "ZERON 薪莫愁";

function toPosix(filePath: string): string {
  return filePath.replace(/\\/g, "/");
}

function isInsideDir(filePath: string, dirPath: string): boolean {
  const rel = path.relative(dirPath, filePath);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

/**
 * Verify that `<script id="octop-shell-theme">...</script>` in `splash.html` /
 * `error.html` still matches the pinned CSP `'sha256-...'` hash byte-for-byte
 * (LF line endings preserved!) so Chromium never blocks the boot theme script.
 */
function assertShellThemeCspIntegrity(html: string, filename: string): void {
  const cspMatch = html.match(
    /script-src[^"<>]*'sha256-([A-Za-z0-9+/=]+)'/,
  );
  const scriptMatch = html.match(
    /<script id="octop-shell-theme">([\s\S]*?)<\/script>/,
  );
  if (!cspMatch || !scriptMatch) return;

  const expectedHash = cspMatch[1];
  const actualHash = crypto
    .createHash("sha256")
    .update(scriptMatch[1], "utf8")
    .digest("base64");

  if (actualHash !== expectedHash) {
    throw new Error(
      `[zeron-desktop-overlay] CSP SHA-256 mismatch for #octop-shell-theme in ${filename}: ` +
        `expected '${expectedHash}', got '${actualHash}'. Ensure LF (\\n) line endings and ` +
        `leave the #octop-shell-theme script body untouched.`,
    );
  }
}

/**
 * Transform HTML strictly OUTSIDE `<script id="octop-shell-theme">...</script>`
 * while enforcing LF (`\n`) line endings so CSP SHA-256 stays 100% valid.
 */
function rebrandShellHtmlPreservingCsp(html: string, filename: string): string {
  const normalizedLf = html.replace(/\r\n/g, "\n");
  const scriptRegex = /(<script id="octop-shell-theme">[\s\S]*?<\/script>)/;
  const parts = normalizedLf.split(scriptRegex);

  for (let i = 0; i < parts.length; i += 2) {
    parts[i] = parts[i]
      .replace(/<title>Octop<\/title>/g, `<title>${BRAND_TITLE}</title>`)
      .replace(
        /<title>Octop 无法启动<\/title>/g,
        `<title>${BRAND_TITLE} 无法启动</title>`,
      )
      .replace(/rgba\(232,\s*93,\s*117,/g, "rgba(22, 119, 255,")
      .replace(/rgba\(240,\s*139,\s*154,/g, "rgba(105, 177, 255,")
      .replace(/#e85d75/gi, "#1677ff")
      .replace(/#f08b9a/gi, "#69b1ff");
  }

  const transformed = parts.join("");
  assertShellThemeCspIntegrity(transformed, filename);
  return transformed;
}

function zeronDesktopMainOverlayPlugin() {
  return {
    name: "zeron-desktop-main-overlay",
    enforce: "pre" as const,

    async resolveId(
      this: {
        resolve: (
          source: string,
          importer?: string,
          options?: Record<string, unknown>,
        ) => Promise<{ id: string; external?: boolean } | null>;
      },
      source: string,
      importer: string | undefined,
      options: Record<string, unknown>,
    ) {
      if (source.startsWith("\0") || source.startsWith("virtual:")) {
        return null;
      }
      const resolved = await this.resolve(source, importer, {
        ...options,
        skipSelf: true,
      });
      if (!resolved || resolved.external) return null;

      const cleanId = path.resolve(resolved.id.split("?")[0]);
      if (
        cleanId === upstreamUpdateCoordinator &&
        fs.existsSync(customUpdateCoordinator)
      ) {
        return toPosix(customUpdateCoordinator);
      }
      return null;
    },
  };
}

function zeronDesktopRendererOverlayPlugin() {
  return {
    name: "zeron-desktop-renderer-overlay",
    enforce: "pre" as const,

    async resolveId(
      this: {
        resolve: (
          source: string,
          importer?: string,
          options?: Record<string, unknown>,
        ) => Promise<{ id: string; external?: boolean } | null>;
      },
      source: string,
      importer: string | undefined,
      options: Record<string, unknown>,
    ) {
      if (
        source.startsWith("\0") ||
        source.startsWith("virtual:") ||
        source.startsWith("/@")
      ) {
        return null;
      }
      const resolved = await this.resolve(source, importer, {
        ...options,
        skipSelf: true,
      });
      if (!resolved || resolved.external) return null;

      const [rawId, query = ""] = resolved.id.split("?");
      const cleanId = path.resolve(rawId);
      if (!isInsideDir(cleanId, upstreamRendererAssetsDir)) return null;

      const rel = path.relative(upstreamRendererAssetsDir, cleanId);
      const customAsset = path.join(customRendererAssetsDir, rel);
      if (fs.existsSync(customAsset) && fs.statSync(customAsset).isFile()) {
        const posixPath = toPosix(customAsset);
        return query ? `${posixPath}?${query}` : posixPath;
      }
      return null;
    },

    transform(code: string, id: string) {
      const cleanId = toPosix(id.split("?")[0]);

      if (
        cleanId.endsWith("/renderer/src/base.less") ||
        cleanId.endsWith("/renderer/src/splash.module.less")
      ) {
        return code
          .replace(/rgba\(232,\s*93,\s*117,/g, "rgba(22, 119, 255,")
          .replace(/rgba\(240,\s*139,\s*154,/g, "rgba(105, 177, 255,")
          .replace(/#e85d75/gi, "#1677ff")
          .replace(/#d14a62/gi, "#0958d9")
          .replace(/#fdf1f3/gi, "#e6f4ff")
          .replace(/#f3cdd4/gi, "#91caff")
          .replace(/#f08b9a/gi, "#69b1ff");
      }

      if (cleanId.endsWith("/renderer/src/splash.tsx")) {
        return code.replace(/alt="Octop"/g, `alt="${BRAND_TITLE}"`);
      }

      if (cleanId.endsWith("/renderer/src/error.tsx")) {
        return code
          .replace(/"Octop 无法启动"/g, `"${BRAND_TITLE} 无法启动"`)
          .replace(/Octop 桌面端 v/g, `${BRAND_TITLE} 桌面端 v`)
          .replace(/`Octop Desktop v/g, `\`${BRAND_TITLE} Desktop v`);
      }

      return null;
    },

    transformIndexHtml: {
      order: "pre" as const,
      handler(html: string, ctx: { filename?: string }) {
        return rebrandShellHtmlPreservingCsp(
          html,
          ctx?.filename ?? "shell.html",
        );
      },
    },
  };
}

type ElectronViteShape = {
  main?: { plugins?: unknown[]; [key: string]: unknown };
  preload?: Record<string, unknown>;
  renderer?: {
    plugins?: unknown[];
    server?: { fs?: { allow?: string[]; [key: string]: unknown }; [key: string]: unknown };
    [key: string]: unknown;
  };
};

function mergeConfig(base: ElectronViteShape): ElectronViteShape {
  return {
    ...base,
    main: {
      ...base.main,
      plugins: [
        zeronDesktopMainOverlayPlugin(),
        ...(base.main?.plugins ?? []),
      ],
    },
    renderer: {
      ...base.renderer,
      plugins: [
        zeronDesktopRendererOverlayPlugin(),
        ...(base.renderer?.plugins ?? []),
      ],
      server: {
        ...base.renderer?.server,
        fs: {
          ...base.renderer?.server?.fs,
          allow: [
            ...(base.renderer?.server?.fs?.allow ?? []),
            repoRoot,
          ],
        },
      },
    },
  };
}

const resolvedBase =
  typeof upstreamElectronViteConfig === "function"
    ? async (...args: unknown[]) =>
        mergeConfig(
          await (
            upstreamElectronViteConfig as (
              ...fnArgs: unknown[]
            ) => Promise<ElectronViteShape> | ElectronViteShape
          )(...args),
        )
    : mergeConfig(upstreamElectronViteConfig as ElectronViteShape);

export default resolvedBase;
