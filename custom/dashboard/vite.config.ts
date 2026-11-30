import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { ConfigEnv, Plugin, UserConfig } from "../../dashboard/node_modules/vite";
import upstreamConfigFactory from "../../dashboard/vite.config.ts";

const currentDir =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const repoRoot = path.resolve(currentDir, "../..");
const dashboardDir = path.resolve(repoRoot, "dashboard");
const upstreamSrcDir = path.resolve(dashboardDir, "src");
const upstreamEntry = path.resolve(upstreamSrcDir, "main.tsx");
const upstreamPublicDir = path.resolve(dashboardDir, "public");

const customDashboardDir = currentDir;
const customSrcDir = path.resolve(customDashboardDir, "src");
const customOverridesDir = path.resolve(customDashboardDir, "overrides");
const customPublicDir = path.resolve(customDashboardDir, "public");
const mergedPublicDir = path.resolve(
  dashboardDir,
  "node_modules/.cache/octop-custom-public",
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
 * Materialize a gitignored merged public directory (`dashboard/public` overlaid
 * with `custom/dashboard/public`) BEFORE Vite/VitePWA initializes so Workbox
 * precache hashes match our custom logos, manifest.json, and offline.html.
 */
function buildMergedPublicDir(): string {
  fs.rmSync(mergedPublicDir, { recursive: true, force: true });
  fs.mkdirSync(path.dirname(mergedPublicDir), { recursive: true });
  fs.cpSync(upstreamPublicDir, mergedPublicDir, { recursive: true });
  if (fs.existsSync(customPublicDir)) {
    fs.cpSync(customPublicDir, mergedPublicDir, {
      recursive: true,
      force: true,
    });
  }
  return mergedPublicDir;
}

function octopCustomOverlayPlugin(): Plugin {
  return {
    name: "octop-custom-overlay",
    enforce: "pre",

    // Sync live edits in custom/dashboard/public/* into mergedPublicDir so Vite's
    // own MIME-aware & BASE_URL-aware publicDir middleware serves .svg/.json/.html cleanly.
    configureServer(server) {
      server.watcher.add(customPublicDir);
      const syncFile = (filePath: string, removed = false) => {
        if (!isInsideDir(filePath, customPublicDir)) return;
        const rel = path.relative(customPublicDir, filePath);
        const dest = path.resolve(mergedPublicDir, rel);
        if (removed) {
          fs.rmSync(dest, { force: true });
          const upstreamFallback = path.resolve(upstreamPublicDir, rel);
          if (
            fs.existsSync(upstreamFallback) &&
            fs.statSync(upstreamFallback).isFile()
          ) {
            fs.mkdirSync(path.dirname(dest), { recursive: true });
            fs.copyFileSync(upstreamFallback, dest);
          }
        } else if (
          fs.existsSync(filePath) &&
          fs.statSync(filePath).isFile()
        ) {
          fs.mkdirSync(path.dirname(dest), { recursive: true });
          fs.copyFileSync(filePath, dest);
        }
        server.ws.send({ type: "full-reload" });
      };
      server.watcher.on("add", (p) => syncFile(p, false));
      server.watcher.on("change", (p) => syncFile(p, false));
      server.watcher.on("unlink", (p) => syncFile(p, true));
    },

    // Non-invasively rebrand dashboard/index.html title, PWA meta & boot splash accent
    transformIndexHtml(html) {
      return html
        .replace(/<title>Octop<\/title>/g, `<title>${BRAND_TITLE}</title>`)
        .replace(/content="Octop"/g, `content="${BRAND_TITLE}"`)
        .replace(/alt="Octop"/g, `alt="${BRAND_TITLE}"`)
        // Replace Rose boot-splash accent (#e85d75 / #f08b9a) with ZERON Sapphire Blue
        .replace(/rgba\(232,\s*93,\s*117,/g, "rgba(22, 119, 255,")
        .replace(/rgba\(240,\s*139,\s*154,/g, "rgba(105, 177, 255,")
        .replace(/#e85d75/gi, "#1677ff")
        .replace(/#f08b9a/gi, "#69b1ff");
    },

    async resolveId(source, importer, options) {
      // 0) Short-circuit Vite virtual/internal modules (virtual:pwa-register, /@vite/client, /@react-refresh)
      if (
        source.startsWith("\0") ||
        source.startsWith("virtual:") ||
        source.startsWith("/@")
      ) {
        return null;
      }

      // 1) Explicit bypass to real upstream module (prevents shadow recursion)
      if (source.startsWith("@upstream/")) {
        const target = toPosix(
          path.join(upstreamSrcDir, source.slice("@upstream/".length)),
        );
        return this.resolve(target, upstreamEntry, {
          ...options,
          skipSelf: true,
        });
      }

      // 2) Bare package imports from custom/dashboard/*:
      //    check custom/dashboard/node_modules first, then fall back to dashboard/node_modules
      if (
        importer &&
        isInsideDir(path.resolve(importer.split("?")[0]), customDashboardDir) &&
        !source.startsWith(".") &&
        !source.startsWith("/") &&
        !source.startsWith("@/") &&
        !source.startsWith("@custom/") &&
        !source.startsWith("@upstream/")
      ) {
        const fromCustom = await this.resolve(source, importer, {
          ...options,
          skipSelf: true,
        });
        if (fromCustom) return fromCustom;
        return this.resolve(source, upstreamEntry, {
          ...options,
          skipSelf: true,
        });
      }

      // 3) Component/module shadowing: resolve canonically, then check custom/dashboard/overrides/<rel>
      const resolved = await this.resolve(source, importer, {
        ...options,
        skipSelf: true,
      });
      if (!resolved || resolved.external) return null;

      const [rawId, query = ""] = resolved.id.split("?");
      const cleanId = path.resolve(rawId);
      if (!isInsideDir(cleanId, upstreamSrcDir)) return null;

      const rel = path.relative(upstreamSrcDir, cleanId);
      const shadowed = path.join(customOverridesDir, rel);
      if (fs.existsSync(shadowed) && fs.statSync(shadowed).isFile()) {
        if (
          importer &&
          path.resolve(importer.split("?")[0]) === path.resolve(shadowed)
        ) {
          return null;
        }
        const posixShadowed = toPosix(shadowed);
        return query ? `${posixShadowed}?${query}` : posixShadowed;
      }
      return null;
    },
  };
}

export default async function customViteConfig(
  env: ConfigEnv,
): Promise<UserConfig> {
  const base =
    typeof upstreamConfigFactory === "function"
      ? await upstreamConfigFactory(env)
      : upstreamConfigFactory;

  const existingAlias = base.resolve?.alias;
  const aliasEntries = Array.isArray(existingAlias)
    ? existingAlias
    : Object.entries(existingAlias ?? {}).map(([find, replacement]) => ({
        find,
        replacement,
      }));

  return {
    ...base,
    publicDir: buildMergedPublicDir(),
    plugins: [octopCustomOverlayPlugin(), ...(base.plugins ?? [])],
    resolve: {
      ...base.resolve,
      alias: [
        { find: "@custom", replacement: customSrcDir },
        ...aliasEntries,
      ],
      dedupe: [
        ...(base.resolve?.dedupe ?? []),
        "react-router-dom",
        "antd",
        "i18next",
        "react-i18next",
      ],
    },
    server: {
      ...base.server,
      fs: {
        ...base.server?.fs,
        allow: [repoRoot],
      },
    },
  };
}
