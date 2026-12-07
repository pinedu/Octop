import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import upstreamVitestConfig from "../../dashboard/vitest.config.ts";

const repoRoot = path.resolve(__dirname, "../..");
const dashboardDir = path.resolve(repoRoot, "dashboard");
const upstreamSrcDir = path.resolve(dashboardDir, "src");
const upstreamEntry = path.resolve(upstreamSrcDir, "main.tsx");
const customSrcDir = path.resolve(__dirname, "src");
const customOverridesDir = path.resolve(__dirname, "overrides");
const dashboardRequire = createRequire(upstreamEntry);

function toPosix(filePath: string): string {
  return filePath.replace(/\\/g, "/");
}

function isInsideDir(filePath: string, dirPath: string): boolean {
  const rel = path.relative(dirPath, filePath);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

export default {
  ...upstreamVitestConfig,
  root: __dirname,
  plugins: [
    {
      name: "custom-dashboard-test-resolve",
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
        importer?: string,
        options?: Record<string, unknown>,
      ) {
        if (source.startsWith("\0") || source.startsWith("virtual:")) {
          return null;
        }

        // Explicit bypass to real upstream module (prevents shadow recursion).
        if (source.startsWith("@upstream/")) {
          const target = toPosix(
            path.join(upstreamSrcDir, source.slice("@upstream/".length)),
          );
          return this.resolve(target, upstreamEntry, {
            ...options,
            skipSelf: true,
          });
        }

        // Bare package imports fall back to dashboard/node_modules (root is custom/dashboard).
        if (
          importer &&
          !source.startsWith(".") &&
          !source.startsWith("/") &&
          !source.startsWith("@/") &&
          !source.startsWith("@custom/") &&
          !source.startsWith("@upstream/")
        ) {
          const resolved = await this.resolve(source, upstreamEntry, {
            ...options,
            skipSelf: true,
          });
          if (resolved) return resolved;
          try {
            return dashboardRequire.resolve(source);
          } catch {
            return null;
          }
        }

        // Mirror vite.config.ts override shadowing so tests exercise the real overlay graph.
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
    },
    ...(upstreamVitestConfig.plugins ?? []),
  ],
  resolve: {
    ...upstreamVitestConfig.resolve,
    alias: [
      { find: "@custom", replacement: customSrcDir },
      { find: "@upstream", replacement: upstreamSrcDir },
      { find: "@", replacement: upstreamSrcDir },
    ],
  },
  test: {
    ...upstreamVitestConfig.test,
    setupFiles: [],
    include: [
      "src/**/*.test.ts",
      "src/**/*.test.tsx",
      "overrides/**/*.test.ts",
      "overrides/**/*.test.tsx",
    ],
  },
};
