import { execFileSync } from "node:child_process";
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
const upstreamRendererDir = path.resolve(desktopSrcDir, "renderer");
const upstreamRendererAssetsDir = path.resolve(
  desktopSrcDir,
  "renderer/src/assets",
);
const upstreamMainIndex = path.resolve(desktopSrcDir, "main/index.ts");
const upstreamMainWindow = path.resolve(
  desktopSrcDir,
  "main/windows/main-window.ts",
);
const upstreamEarlyWindow = path.resolve(
  desktopSrcDir,
  "main/windows/early-window.ts",
);
const upstreamAppMenu = path.resolve(
  desktopSrcDir,
  "main/windows/app-menu.ts",
);
const upstreamTray = path.resolve(desktopSrcDir, "main/windows/tray.ts");
const upstreamUpdateCoordinator = path.resolve(
  desktopSrcDir,
  "main/update/update-coordinator.ts",
);

const customRendererAssetsDir = path.resolve(currentDir, "renderer-assets");
const customUpdateCoordinator = path.resolve(
  currentDir,
  "overrides/update-coordinator.ts",
);
const customLocalUpdaterBridge = path.resolve(
  currentDir,
  "overrides/local-updater-bridge.ts",
);
const customLocalPreloadEntry = path.resolve(
  currentDir,
  "overrides/local-preload-entry.ts",
);

const BRAND_TITLE = "ZERON 薪莫愁";
const BRAND_APP_ID = "com.zeron.xinmouchou";
const IS_WIN = process.platform === "win32";
const IS_REMOTE_CLIENT =
  (process.env.ZERON_DESKTOP_MODE ?? "remote").trim().toLowerCase() !== "local";
const DEFAULT_SERVER_URL = (process.env.ZERON_DEFAULT_SERVER_URL ?? "").trim();

function toPosix(filePath: string): string {
  return filePath.replace(/\\/g, "/");
}

function normalizeForCompare(filePath: string): string {
  const resolved = path.resolve(filePath);
  return IS_WIN ? resolved.toLowerCase() : resolved;
}

function samePath(a: string, b: string): boolean {
  return normalizeForCompare(a) === normalizeForCompare(b);
}

function isInsideDir(filePath: string, dirPath: string): boolean {
  const rel = path.relative(
    normalizeForCompare(dirPath),
    normalizeForCompare(filePath),
  );
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

function gitStamp(args: string[], envName: string): string {
  const fromEnv = process.env[envName]?.trim();
  if (fromEnv) return fromEnv;
  try {
    return execFileSync("git", args, {
      cwd: repoRoot,
      encoding: "utf8",
      timeout: 5000,
      windowsHide: true,
    }).trim();
  } catch {
    return "";
  }
}

function replaceRequired(
  code: string,
  target: string,
  replacement: string,
  label: string,
): string {
  if (!code.includes(target)) {
    throw new Error(
      `[zeron-desktop-overlay] Expected literal not found in ${label}: ${JSON.stringify(target)}`,
    );
  }
  return code.split(target).join(replacement);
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
        samePath(cleanId, upstreamUpdateCoordinator) &&
        fs.existsSync(customUpdateCoordinator)
      ) {
        return toPosix(customUpdateCoordinator);
      }
      return null;
    },

    transform(code: string, id: string) {
      const cleanId = path.resolve(id.split("?")[0]);

      if (samePath(cleanId, upstreamMainIndex)) {
        let out = code;
        const bridgeImportPath = JSON.stringify(toPosix(customLocalUpdaterBridge));
        out =
          `import { attachLocalDesktopUpdater as __zeronAttachLocalUpdater } from ${bridgeImportPath};\n` +
          `let __zeronLocalUpdater: ReturnType<typeof __zeronAttachLocalUpdater> | null = null;\n` +
          out;
        out = replaceRequired(
          out,
          '"关于 Octop" : "About Octop"',
          `"关于 ${BRAND_TITLE}" : "About ${BRAND_TITLE}"`,
          "main/index.ts (about title)",
        );
        out = replaceRequired(
          out,
          'message: "Octop"',
          `message: "${BRAND_TITLE}"`,
          "main/index.ts (about message)",
        );
        out = replaceRequired(
          out,
          'created.setToolTip("Octop")',
          `created.setToolTip("${BRAND_TITLE}")`,
          "main/index.ts (tray tooltip)",
        );
        out = replaceRequired(
          out,
          "  ipcMain.handle(IPC_CHANNELS.checkForUpdates, async (): Promise<UpdateCheckResult> => {",
          "  ipcMain.handle(IPC_CHANNELS.checkForUpdates, async (): Promise<UpdateCheckResult> => {\n" +
            "    if (__zeronLocalUpdater) {\n" +
            "      return __zeronLocalUpdater.checkForUpstreamPanel(!settingsStore.load().stableOnly);\n" +
            "    }",
          "main/index.ts (checkForUpdates bridge)",
        );
        out = replaceRequired(
          out,
          "  ipcMain.handle(IPC_CHANNELS.installUpdate, async (event) => {",
          "  ipcMain.handle(IPC_CHANNELS.installUpdate, async (event) => {\n" +
            "    if (__zeronLocalUpdater) {\n" +
            "      await __zeronLocalUpdater.installFromUpstreamPanel();\n" +
            "      return;\n" +
            "    }",
          "main/index.ts (installUpdate bridge)",
        );
        out = replaceRequired(
          out,
          "  registerIpcHandlers();",
          "  registerIpcHandlers();\n" +
            "  __zeronLocalUpdater = __zeronAttachLocalUpdater({\n" +
            "    getAppVersion: () => appVersion,\n" +
            "    stopBackendForUpdate: async () => {\n" +
            "      apiAdmissionClosed = true;\n" +
            "      await wsRelay?.stop();\n" +
            "      if (!supervisor) return { ok: true };\n" +
            "      const exit = await supervisor.stop();\n" +
            "      if (!exit.clean) {\n" +
            '        return { ok: false, error: `Python 后端未能在宽限期内干净退出（退出码 ${exit.exitCode ?? "无"}），已取消安装。` };\n' +
            "      }\n" +
            "      return { ok: true };\n" +
            "    },\n" +
            "    restartBackendAfterFailure: async () => {\n" +
            "      await restartBackend(BrowserWindow.getAllWindows()[0] ?? null);\n" +
            "    },\n" +
            "    quitApp: () => {\n" +
            "      app.quit();\n" +
            "    },\n" +
            "    log: {\n" +
            "      info: (msg: string) => desktopLog().info(msg),\n" +
            "      warn: (msg: string) => desktopLog().warn(msg),\n" +
            "      error: (msg: string) => desktopLog().error(msg),\n" +
            "    },\n" +
            "  });",
          "main/index.ts (attach local updater)",
        );
        out = replaceRequired(
          out,
          "  destroySystemTray();",
          "  __zeronLocalUpdater?.stop();\n  destroySystemTray();",
          "main/index.ts (stop updater on quit)",
        );
        return out;
      }

      if (samePath(cleanId, upstreamMainWindow)) {
        return replaceRequired(
          code,
          'title: "Octop"',
          `title: "${BRAND_TITLE}"`,
          "main/windows/main-window.ts",
        );
      }

      if (samePath(cleanId, upstreamEarlyWindow)) {
        return replaceRequired(
          code,
          'title: "Octop"',
          `title: "${BRAND_TITLE}"`,
          "main/windows/early-window.ts",
        );
      }

      if (samePath(cleanId, upstreamAppMenu)) {
        let out = code;
        out = replaceRequired(
          out,
          '"关于 Octop"',
          `"关于 ${BRAND_TITLE}"`,
          "main/windows/app-menu.ts (zh)",
        );
        out = replaceRequired(
          out,
          '"About Octop"',
          `"About ${BRAND_TITLE}"`,
          "main/windows/app-menu.ts (en)",
        );
        return out;
      }

      if (samePath(cleanId, upstreamTray)) {
        return replaceRequired(
          code,
          '"com.tencent.octop"',
          `"${BRAND_APP_ID}"`,
          "main/windows/tray.ts (AUMI)",
        );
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
        cleanId.endsWith("/renderer/src/splash.module.less") ||
        cleanId.endsWith("/renderer/src/error.module.less")
      ) {
        return code
          .replace(/rgba\(232,\s*93,\s*117,/g, "rgba(22, 119, 255,")
          .replace(/rgba\(240,\s*139,\s*154,/g, "rgba(105, 177, 255,")
          .replace(/rgba\(217,\s*75,\s*100,/g, "rgba(22, 119, 255,")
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

type BuildSection = {
  outDir?: string;
  rollupOptions?: { input?: Record<string, string>; [key: string]: unknown };
  [key: string]: unknown;
};

type ElectronViteShape = {
  main?: {
    define?: Record<string, unknown>;
    plugins?: unknown[];
    build?: BuildSection;
    [key: string]: unknown;
  };
  preload?: {
    plugins?: unknown[];
    build?: BuildSection;
    [key: string]: unknown;
  };
  renderer?: {
    root?: string;
    plugins?: unknown[];
    build?: BuildSection;
    server?: {
      fs?: { allow?: string[]; [key: string]: unknown };
      [key: string]: unknown;
    };
    [key: string]: unknown;
  };
};

function mergeConfig(base: ElectronViteShape): ElectronViteShape {
  if (IS_REMOTE_CLIENT) {
    return {
      ...base,
      main: {
        ...base.main,
        define: {
          ...base.main?.define,
          "process.env.ZERON_DEFAULT_SERVER_URL": JSON.stringify(
            DEFAULT_SERVER_URL,
          ),
          "process.env.OCTOP_GIT_COMMIT": JSON.stringify(
            gitStamp(["rev-parse", "HEAD"], "GITHUB_SHA"),
          ),
          "process.env.OCTOP_GIT_DATE": JSON.stringify(
            gitStamp(["log", "-1", "--format=%cI"], "OCTOP_GIT_DATE"),
          ),
        },
        build: {
          ...base.main?.build,
          outDir: path.resolve(desktopSrcDir, "out/main"),
          rollupOptions: {
            ...base.main?.build?.rollupOptions,
            input: {
              index: path.resolve(currentDir, "overrides/remote-client-main.ts"),
            },
          },
        },
      },
      preload: {
        ...base.preload,
        build: {
          ...base.preload?.build,
          outDir: path.resolve(desktopSrcDir, "out/preload"),
          rollupOptions: {
            ...base.preload?.build?.rollupOptions,
            input: {
              connect: path.resolve(
                currentDir,
                "overrides/remote-connect-preload.ts",
              ),
            },
          },
        },
      },
      renderer: {
        ...base.renderer,
        root: path.resolve(currentDir, "renderer"),
        build: {
          ...base.renderer?.build,
          outDir: path.resolve(desktopSrcDir, "out/renderer"),
          rollupOptions: {
            ...base.renderer?.build?.rollupOptions,
            input: {
              "server-connect": path.resolve(
                currentDir,
                "renderer/server-connect.html",
              ),
            },
          },
        },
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

  return {
    ...base,
    main: {
      ...base.main,
      define: {
        ...base.main?.define,
        "process.env.ZERON_DEFAULT_SERVER_URL": JSON.stringify(
          DEFAULT_SERVER_URL,
        ),
        "process.env.OCTOP_GIT_COMMIT": JSON.stringify(
          gitStamp(["rev-parse", "HEAD"], "GITHUB_SHA"),
        ),
        "process.env.OCTOP_GIT_DATE": JSON.stringify(
          gitStamp(["log", "-1", "--format=%cI"], "OCTOP_GIT_DATE"),
        ),
      },
      plugins: [
        zeronDesktopMainOverlayPlugin(),
        ...(base.main?.plugins ?? []),
      ],
      build: {
        ...base.main?.build,
        outDir: path.resolve(desktopSrcDir, "out/main"),
        rollupOptions: {
          ...base.main?.build?.rollupOptions,
          input: {
            index: path.resolve(desktopSrcDir, "main/index.ts"),
          },
        },
      },
    },
    preload: {
      ...base.preload,
      build: {
        ...base.preload?.build,
        outDir: path.resolve(desktopSrcDir, "out/preload"),
        rollupOptions: {
          ...base.preload?.build?.rollupOptions,
          input: {
            index: customLocalPreloadEntry,
            early: path.resolve(desktopSrcDir, "preload/early.ts"),
          },
        },
      },
    },
    renderer: {
      ...base.renderer,
      root: upstreamRendererDir,
      plugins: [
        zeronDesktopRendererOverlayPlugin(),
        ...(base.renderer?.plugins ?? []),
      ],
      build: {
        ...base.renderer?.build,
        outDir: path.resolve(desktopSrcDir, "out/renderer"),
        rollupOptions: {
          ...base.renderer?.build?.rollupOptions,
          input: {
            splash: path.resolve(upstreamRendererDir, "splash.html"),
            error: path.resolve(upstreamRendererDir, "error.html"),
          },
        },
      },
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
