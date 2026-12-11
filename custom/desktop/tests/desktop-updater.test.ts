import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  compareDesktopVersions,
  DesktopAutoUpdater,
  isNewerDesktopVersion,
  resolveLocalUpdateServerOrigin,
  resolveSameOriginDownloadUrl,
  WINDOWS_SILENT_UPDATE_ARGS,
  type DesktopUpdateState,
  type LatestReleaseResponse,
} from "../src/desktop-updater";

function sha256Hex(buf: Buffer | string): string {
  return createHash("sha256").update(buf).digest("hex");
}

function makeResponse(body: Uint8Array | string, status = 200, headers?: Record<string, string>): Response {
  const bytes = typeof body === "string" ? Buffer.from(body, "utf8") : body;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(bytes);
      controller.close();
    },
  });
  return new Response(stream, {
    status,
    headers: {
      "content-length": String(bytes.byteLength),
      ...(headers ?? {}),
    },
  });
}

test("version comparator orders fork-v / semver / pep440 prereleases accurately", () => {
  assert.equal(compareDesktopVersions("0.1.1", "0.1.0"), 1);
  assert.equal(compareDesktopVersions("fork-v0.1.1", "v0.1.1"), 0);
  assert.equal(compareDesktopVersions("0.2.0-alpha.1", "0.2.0-beta.1"), -1);
  assert.equal(compareDesktopVersions("0.2.0b1", "0.2.0rc1"), -1);
  assert.equal(compareDesktopVersions("0.2.0rc1", "0.2.0"), -1);
  assert.equal(isNewerDesktopVersion("0.1.1", "0.1.0"), true);
  assert.equal(isNewerDesktopVersion("0.1.0", "0.1.0"), false);
  assert.equal(isNewerDesktopVersion("0.0.9", "0.1.0"), false);
  assert.equal(isNewerDesktopVersion("invalid", "0.1.0"), false);
});

test("resolveSameOriginDownloadUrl enforces same-origin and expected proxy path", () => {
  assert.equal(
    resolveSameOriginDownloadUrl(
      "http://10.0.1.9:8098",
      "/api/ext/desktop/releases/download/fork-v0.2.0/ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe",
    ),
    "http://10.0.1.9:8098/api/ext/desktop/releases/download/fork-v0.2.0/ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe",
  );
  assert.equal(
    resolveSameOriginDownloadUrl(
      "https://ai.example.com",
      "https://evil.example.com/api/ext/desktop/releases/download/fork-v0.2.0/x.exe",
    ),
    null,
  );
  assert.equal(
    resolveSameOriginDownloadUrl(
      "https://ai.example.com",
      "//evil.example.com/api/ext/desktop/releases/download/fork-v0.2.0/x.exe",
    ),
    null,
  );
  assert.equal(
    resolveSameOriginDownloadUrl("https://ai.example.com", "/api/other/file.exe"),
    null,
  );
});

test("resolveLocalUpdateServerOrigin follows precedence: env > update-config.json > default", () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "zeron-upd-cfg-"));
  try {
    assert.equal(
      resolveLocalUpdateServerOrigin({
        userDataDir: dir,
        defaultServerUrl: "http://10.0.1.9:8098/login",
      }),
      "http://10.0.1.9:8098",
    );

    writeFileSync(
      path.join(dir, "update-config.json"),
      JSON.stringify({ serverUrl: "https://disk.example.com" }),
      "utf8",
    );
    assert.equal(
      resolveLocalUpdateServerOrigin({
        userDataDir: dir,
        defaultServerUrl: "http://10.0.1.9:8098",
      }),
      "https://disk.example.com",
    );

    assert.equal(
      resolveLocalUpdateServerOrigin({
        envUrl: "https://env.example.com:8443",
        userDataDir: dir,
        defaultServerUrl: "http://10.0.1.9:8098",
      }),
      "https://env.example.com:8443",
    );
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("DesktopAutoUpdater downloads in background, verifies SHA-256, and silently installs with /S --updated --force-run", async () => {
  const stagingDir = mkdtempSync(path.join(os.tmpdir(), "zeron-upd-stage-"));
  try {
    const installerPayload = Buffer.from("FAKE-NSIS-EXE-BINARY-CONTENT-V0.2.0");
    const expectedSha = sha256Hex(installerPayload);
    const assetName = "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe";
    const downloadPath = `/api/ext/desktop/releases/download/fork-v0.2.0/${assetName}`;

    let downloadFetches = 0;
    const states: DesktopUpdateState[] = [];
    const launched: Array<{ path: string; args: readonly string[] }> = [];
    let teardownCalled = false;
    let quitCalled = false;

    const updater = new DesktopAutoUpdater({
      edition: "remote",
      currentVersion: "0.1.0",
      platform: "win32",
      arch: "x64",
      stagingDir,
      serverOrigin: "http://10.0.1.9:8098",
      fetchImpl: async (url) => {
        if (url.includes("/releases/latest")) {
          const body: LatestReleaseResponse = {
            configured: true,
            edition: "remote",
            platform: "windows",
            arch: "amd64",
            latest: {
              tag: "fork-v0.2.0",
              version: "0.2.0",
              prerelease: false,
              published_at: "2026-12-10T10:00:00Z",
              notes: "Bug fixes",
              edition: "remote",
              platform: "windows",
              arch: "amd64",
              asset_name: assetName,
              size: installerPayload.byteLength,
              sha256: expectedSha,
              download_path: downloadPath,
            },
          };
          return makeResponse(JSON.stringify(body), 200, { "content-type": "application/json" });
        }
        if (url === `http://10.0.1.9:8098${downloadPath}`) {
          downloadFetches += 1;
          return makeResponse(installerPayload, 200);
        }
        return makeResponse("not found", 404);
      },
      beforeInstall: async () => {
        teardownCalled = true;
        return { ok: true };
      },
      launchInstaller: async (installerPath, args) => {
        launched.push({ path: installerPath, args });
      },
      quitApp: () => {
        quitCalled = true;
      },
      onStateChange: (s) => states.push(s),
    });

    const afterCheck = await updater.checkForUpdates({ manual: false });
    assert.equal(afterCheck.phase, "ready");
    assert.equal(afterCheck.latestVersion, "0.2.0");
    assert.equal(afterCheck.releaseTag, "fork-v0.2.0");
    assert.equal(downloadFetches, 1);

    const ready = updater.getReadyInstaller();
    assert.ok(ready);
    assert.equal(existsSync(ready.filePath), true);
    assert.deepEqual(readFileSync(ready.filePath), installerPayload);

    // Re-checking manually reuses the verified cached file on disk without re-downloading.
    const rechecked = await updater.checkForUpdates({ manual: true });
    assert.equal(rechecked.phase, "ready");
    assert.equal(downloadFetches, 1);

    // Trigger "重启并更新"
    const installRes = await updater.installAndRestart();
    assert.equal(installRes.ok, true);
    assert.equal(teardownCalled, true);
    assert.equal(quitCalled, true);
    assert.equal(launched.length, 1);
    assert.equal(launched[0].path, ready.filePath);
    assert.deepEqual(launched[0].args, WINDOWS_SILENT_UPDATE_ARGS);
    assert.ok(states.some((s) => s.phase === "downloading"));
    assert.ok(states.some((s) => s.phase === "verifying"));
    assert.ok(states.some((s) => s.phase === "ready"));
    assert.ok(states.some((s) => s.phase === "installing"));
  } finally {
    rmSync(stagingDir, { recursive: true, force: true });
  }
});

test("DesktopAutoUpdater refuses corrupted download and aborts on TOCTOU tampering before install", async () => {
  const stagingDir = mkdtempSync(path.join(os.tmpdir(), "zeron-upd-bad-"));
  try {
    const goodBytes = Buffer.from("GOOD-INSTALLER");
    const badBytes = Buffer.from("TAMPERED-INSTALLER");
    const assetName = "ZERON-XinMoChou-desktop-standalone-windows-amd64-0.2.0.exe";
    const downloadPath = `/api/ext/desktop/releases/download/fork-v0.2.0/${assetName}`;
    let serveCorrupted = true;
    let launchedCount = 0;

    const updater = new DesktopAutoUpdater({
      edition: "local",
      currentVersion: "0.1.0",
      platform: "win32",
      arch: "x64",
      stagingDir,
      serverOrigin: "https://ai.example.com",
      fetchImpl: async (url) => {
        if (url.includes("/releases/latest")) {
          const body: LatestReleaseResponse = {
            configured: true,
            edition: "local",
            platform: "windows",
            arch: "amd64",
            latest: {
              tag: "fork-v0.2.0",
              version: "0.2.0",
              prerelease: false,
              published_at: "2026-12-10T10:00:00Z",
              notes: "",
              edition: "local",
              platform: "windows",
              arch: "amd64",
              asset_name: assetName,
              size: goodBytes.byteLength,
              sha256: sha256Hex(goodBytes),
              download_path: downloadPath,
            },
          };
          return makeResponse(JSON.stringify(body), 200);
        }
        return makeResponse(serveCorrupted ? badBytes : goodBytes, 200);
      },
      launchInstaller: async () => {
        launchedCount += 1;
      },
      quitApp: () => {},
    });

    // 1. Corrupted download fails verification and cleans up partial file.
    const failed = await updater.checkForUpdates({ manual: true });
    assert.equal(failed.phase, "error");
    assert.match(failed.error ?? "", /SHA-256/);
    assert.equal(updater.getReadyInstaller(), null);
    assert.equal(existsSync(path.join(stagingDir, "fork-v0.2.0", assetName)), false);

    // 2. Valid download succeeds, then file is tampered with before install -> TOCTOU catches it.
    serveCorrupted = false;
    const readyState = await updater.checkForUpdates({ manual: true });
    assert.equal(readyState.phase, "ready");
    const ready = updater.getReadyInstaller()!;
    writeFileSync(ready.filePath, "POST-DOWNLOAD-TAMPER");

    const installRes = await updater.installAndRestart();
    assert.equal(installRes.ok, false);
    assert.match(installRes.error ?? "", /SHA-256/);
    assert.equal(launchedCount, 0);
  } finally {
    rmSync(stagingDir, { recursive: true, force: true });
  }
});

test("DesktopAutoUpdater stays quiet on silent errors and reports up-to-date when current", async () => {
  const stagingDir = mkdtempSync(path.join(os.tmpdir(), "zeron-upd-quiet-"));
  try {
    let failMode: "unconfigured" | "up-to-date" = "unconfigured";

    const updater = new DesktopAutoUpdater({
      edition: "remote",
      currentVersion: "0.2.0",
      platform: "win32",
      arch: "x64",
      stagingDir,
      serverOrigin: "https://ai.example.com",
      fetchImpl: async () => {
        if (failMode === "unconfigured") {
          return makeResponse(
            JSON.stringify({
              configured: false,
              edition: "remote",
              platform: "windows",
              arch: "amd64",
              latest: null,
              error: "服务端尚未配置私有仓库访问令牌",
            }),
            200,
          );
        }
        return makeResponse(
          JSON.stringify({
            configured: true,
            edition: "remote",
            platform: "windows",
            arch: "amd64",
            latest: {
              tag: "fork-v0.2.0",
              version: "0.2.0",
              prerelease: false,
              published_at: "",
              notes: "",
              edition: "remote",
              platform: "windows",
              arch: "amd64",
              asset_name: "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe",
              size: 10,
              sha256: "a".repeat(64),
              download_path: "/api/ext/desktop/releases/download/fork-v0.2.0/ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe",
            },
          }),
          200,
        );
      },
      launchInstaller: async () => {},
      quitApp: () => {},
    });

    // Silent background check does not surface error banner when server token is unconfigured.
    const silentRes = await updater.checkForUpdates({ manual: false });
    assert.equal(silentRes.phase, "idle");
    assert.equal(silentRes.error, null);

    // Manual check shows the clear diagnostic message.
    const manualRes = await updater.checkForUpdates({ manual: true });
    assert.equal(manualRes.phase, "error");
    assert.match(manualRes.error ?? "", /访问令牌/);

    // Up-to-date check reports up-to-date cleanly.
    failMode = "up-to-date";
    const upToDate = await updater.checkForUpdates({ manual: true });
    assert.equal(upToDate.phase, "up-to-date");
    assert.equal(upToDate.latestVersion, "0.2.0");
  } finally {
    rmSync(stagingDir, { recursive: true, force: true });
  }
});

test("local-mode Vite overlay anchors match upstream desktop/src/main/index.ts verbatim", () => {
  const repoRoot = path.resolve(
    path.dirname(fileURLToPath(import.meta.url)),
    "../../..",
  );
  const upstreamMain = readFileSync(
    path.join(repoRoot, "desktop/src/main/index.ts"),
    "utf8",
  );
  for (const anchor of [
    '"关于 Octop" : "About Octop"',
    'message: "Octop"',
    'created.setToolTip("Octop")',
    "  ipcMain.handle(IPC_CHANNELS.checkForUpdates, async (): Promise<UpdateCheckResult> => {",
    "  ipcMain.handle(IPC_CHANNELS.installUpdate, async (event) => {",
    "  registerIpcHandlers();",
    "  destroySystemTray();",
  ]) {
    assert.ok(
      upstreamMain.includes(anchor),
      `Missing expected upstream anchor in desktop/src/main/index.ts: ${anchor}`,
    );
  }

  const nsis = readFileSync(
    path.join(repoRoot, "custom/desktop/installer.nsh"),
    "utf8",
  );
  assert.match(nsis, /\$\{If\}\s+\$\{isUpdated\}/);
  assert.match(nsis, /\$\{ElseIf\}\s+\$\{isUpdated\}/);
});
