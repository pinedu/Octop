import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  buildWindowsTitleBarOverlay,
  defaultWindowBackground,
  formatAboutDetail,
  loadSavedWindowTheme,
  OBSIDIAN_SURFACE_BACKGROUND,
  parseDesktopChromeTheme,
  parseDesktopWindowCommand,
  resolveWindowTheme,
  saveWindowTheme,
  TITLE_BAR_HEIGHT,
  TITLE_BAR_OVERLAY_COLOR,
} from "../src/window-chrome";

test("parseDesktopChromeTheme validates mode, scheme, and hex backgroundColor", () => {
  assert.deepEqual(
    parseDesktopChromeTheme({
      mode: "dark",
      scheme: "dark",
      backgroundColor: "#0B0F17",
    }),
    { mode: "dark", scheme: "dark", backgroundColor: "#0b0f17" },
  );

  // Ignores malformed backgroundColor while preserving valid mode/scheme
  assert.deepEqual(
    parseDesktopChromeTheme({
      mode: "light",
      scheme: "system",
      backgroundColor: "not-a-color",
    }),
    { mode: "light", scheme: "system" },
  );

  assert.equal(parseDesktopChromeTheme(null), null);
  assert.equal(parseDesktopChromeTheme({ mode: "sepia" }), null);
  assert.equal(parseDesktopChromeTheme({ mode: "dark", scheme: "auto" }), null);
});

test("parseDesktopWindowCommand allows only C-end commands and rejects technical ones", () => {
  assert.equal(parseDesktopWindowCommand("reload"), "reload");
  assert.equal(parseDesktopWindowCommand("switch-server"), "switch-server");
  assert.equal(parseDesktopWindowCommand("check-updates"), "check-updates");
  assert.equal(parseDesktopWindowCommand("install-update"), "install-update");
  assert.equal(parseDesktopWindowCommand("about"), "about");
  assert.equal(parseDesktopWindowCommand("quit"), "quit");

  assert.equal(parseDesktopWindowCommand("toggleDevTools"), null);
  assert.equal(parseDesktopWindowCommand("forceReload"), null);
  assert.equal(parseDesktopWindowCommand("editMenu"), null);
  assert.equal(parseDesktopWindowCommand(123), null);
});

test("buildWindowsTitleBarOverlay keeps transparent background and adapts symbol color", () => {
  const light = buildWindowsTitleBarOverlay("light", true);
  assert.equal(light.color, TITLE_BAR_OVERLAY_COLOR);
  assert.equal(light.height, TITLE_BAR_HEIGHT);
  assert.notEqual(light.symbolColor, buildWindowsTitleBarOverlay("dark", true).symbolColor);

  const hidden = buildWindowsTitleBarOverlay("dark", false);
  assert.equal(hidden.height, 0);
  assert.equal(hidden.symbolColor, TITLE_BAR_OVERLAY_COLOR);
});

test("window theme persists to disk and resolves system preference cleanly", () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "zeron-win-theme-"));
  try {
    assert.deepEqual(loadSavedWindowTheme(dir), { scheme: "system" });

    saveWindowTheme(dir, { scheme: "dark", backgroundColor: "#0b0f17" });
    const loaded = loadSavedWindowTheme(dir);
    assert.deepEqual(loaded, { scheme: "dark", backgroundColor: "#0b0f17" });

    assert.deepEqual(resolveWindowTheme(loaded, false), {
      mode: "dark",
      scheme: "dark",
      backgroundColor: "#0b0f17",
    });

    // Follow-system uses current OS dark flag and mode-appropriate background
    saveWindowTheme(dir, { scheme: "system", backgroundColor: "#0b0f17" });
    const sysLoaded = loadSavedWindowTheme(dir);
    assert.deepEqual(resolveWindowTheme(sysLoaded, false), {
      mode: "light",
      scheme: "system",
      backgroundColor: defaultWindowBackground("light"),
    });
    assert.deepEqual(resolveWindowTheme(sysLoaded, true), {
      mode: "dark",
      scheme: "system",
      backgroundColor: defaultWindowBackground("dark"),
    });

    // Corrupted JSON falls back gracefully to system
    writeFileSync(path.join(dir, "window-theme.json"), "{bad-json", "utf8");
    assert.deepEqual(loadSavedWindowTheme(dir), { scheme: "system" });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("formatAboutDetail stays concise and free of internal ops jargon", () => {
  const connected = formatAboutDetail({
    version: "1.0.3",
    serverUrl: "https://ai.example.com",
  });
  assert.match(connected, /版本 v1\.0\.3/);
  assert.match(connected, /当前平台：https:\/\/ai\.example\.com/);
  assert.doesNotMatch(connected, /隧道|本机设备|云边协同/);

  const disconnected = formatAboutDetail({ version: "1.0.3", serverUrl: null });
  assert.equal(disconnected, "版本 v1.0.3");
});

test("server-connect.html uses headless frameless chrome without a 32px titlebar", () => {
  assert.equal(OBSIDIAN_SURFACE_BACKGROUND, "#03060e");
  const htmlPath = path.resolve(
    path.dirname(fileURLToPath(import.meta.url)),
    "../renderer/server-connect.html",
  );
  const html = readFileSync(htmlPath, "utf8");
  assert.match(html, /class="drag-band"/);
  assert.doesNotMatch(html, /<header[^>]*class="titlebar"/);
});
