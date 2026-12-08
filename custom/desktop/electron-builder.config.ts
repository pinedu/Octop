import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import upstreamConfig from "../../desktop/src/electron-builder.config";
import { writeMacPrivacyLocalizations } from "../../desktop/src/mac-privacy-plist";

const currentDir =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const repoRoot = path.resolve(currentDir, "../..");
const customResourcesDir = path.resolve(currentDir, "resources");

function pickResource(filename: string, upstreamFallback: string): string {
  const candidate = path.resolve(customResourcesDir, filename);
  return fs.existsSync(candidate) ? candidate : upstreamFallback;
}

function readPyprojectVersion(): string | null {
  try {
    const raw = fs.readFileSync(path.resolve(repoRoot, "pyproject.toml"), "utf8");
    const match = raw.match(/^\s*version\s*=\s*"([^"]+)"/m);
    return match ? match[1].trim() : null;
  } catch {
    return null;
  }
}

function toElectronSemver(pep440Version: string): string {
  const converted = pep440Version.replace(
    /^(\d+\.\d+\.\d+)(a|b|rc)(\d+)$/,
    (_match, base: string, stage: string, number: string) =>
      `${base}-${{ a: "alpha", b: "beta", rc: "rc" }[stage as "a" | "b" | "rc"]}.${number}`,
  );
  if (!/^\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?$/.test(converted)) {
    throw new Error(`Unsupported ZERON release version: ${pep440Version}`);
  }
  return converted;
}

const productName = "ZERON 薪莫愁";
const productVersion =
  process.env.ZERON_VERSION?.trim() ||
  process.env.OCTOP_VERSION?.trim() ||
  readPyprojectVersion() ||
  upstreamConfig.extraMetadata.version;

const electronVersion = toElectronSemver(productVersion);

const artifactName = process.env.OCTOP_PLATFORM
  ? `ZERON-XinMoChou-desktop-${process.env.OCTOP_PLATFORM}-${productVersion}.\${ext}`
  : `ZERON-XinMoChou-desktop-\${os}-\${arch}-\${version}.\${ext}`;

const iconIco = pickResource("icon.ico", "resources/icon.ico");
const iconPng = pickResource("icon.png", "resources/icon.png");
const iconIcns = pickResource("icon.icns", iconPng);
const dmgBackground = pickResource(
  "dmg-background.png",
  "resources/dmg-background.png",
);

const portableResourcesDir = process.env.ZERON_PORTABLE_STAGE_DIR?.trim()
  ? path.resolve(process.env.ZERON_PORTABLE_STAGE_DIR.trim())
  : fs.existsSync(
        path.resolve(currentDir, ".cache/portable/portable-version.json"),
      )
    ? path.resolve(currentDir, ".cache/portable")
    : "resources/portable";

const outputDir = process.env.ZERON_DESKTOP_OUT_DIR?.trim()
  ? path.resolve(process.env.ZERON_DESKTOP_OUT_DIR.trim())
  : path.resolve(currentDir, "release");

const isRemoteClient =
  (process.env.ZERON_DESKTOP_MODE ?? "remote").trim().toLowerCase() !== "local";
const unifiedNsisInclude = path.resolve(currentDir, "installer.nsh");
const installerCacheDir = path.resolve(currentDir, ".cache/installer");
const setupUiExePath = path.resolve(installerCacheDir, "ZeronSetupUI.exe");
const setupUiCsPath = path.resolve(currentDir, "installer/ZeronSetupUI.cs");
const setupUiBuildScript = path.resolve(
  currentDir,
  "installer/build-setup-ui.ps1",
);

function ensureWindowsModernInstallerAssets(): void {
  if (process.platform !== "win32" || !fs.existsSync(setupUiBuildScript)) {
    return;
  }
  let needsCompile = !fs.existsSync(setupUiExePath);
  if (!needsCompile && fs.existsSync(setupUiCsPath)) {
    const exeMtime = fs.statSync(setupUiExePath).mtimeMs;
    const csMtime = fs.statSync(setupUiCsPath).mtimeMs;
    const psMtime = fs.statSync(setupUiBuildScript).mtimeMs;
    needsCompile = csMtime > exeMtime || psMtime > exeMtime;
  }
  if (needsCompile) {
    execFileSync(
      "powershell.exe",
      [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        setupUiBuildScript,
        "-OutDir",
        installerCacheDir,
      ],
      { stdio: "inherit" },
    );
  }
}

ensureWindowsModernInstallerAssets();

const installerSidebarBmp = path.resolve(
  installerCacheDir,
  "installerSidebar.bmp",
);
const installerHeaderBmp = path.resolve(
  installerCacheDir,
  "installerHeader.bmp",
);

const rebrandedMacExtendInfo = Object.fromEntries(
  Object.entries(upstreamConfig.mac.extendInfo ?? {}).map(([k, v]) => [
    k,
    typeof v === "string" ? v.replace(/\bOctop\b/g, productName) : v,
  ]),
);

export default {
  ...upstreamConfig,
  extraMetadata: {
    ...upstreamConfig.extraMetadata,
    name: "zeron-xinmouchou",
    version: electronVersion,
    productName,
    description: `${productName} — 企业智能协同桌面端`,
    author: { name: productName },
    homepage: "",
  },
  copyright: `Copyright © ${productName}`,
  productName,
  appId: "com.zeron.xinmouchou",
  artifactName,
  directories: {
    ...upstreamConfig.directories,
    output: outputDir,
  },
  extraResources: isRemoteClient
    ? [
        { from: iconIco, to: "icon.ico" },
        { from: iconPng, to: "icon.png" },
        { from: "build/linux-desktop-shortcut.sh", to: "linux-desktop-shortcut.sh" },
      ]
    : [
        { from: iconIco, to: "icon.ico" },
        { from: iconPng, to: "icon.png" },
        { from: portableResourcesDir, to: "portable" },
        { from: "build/linux-desktop-shortcut.sh", to: "linux-desktop-shortcut.sh" },
      ],
  mac: {
    ...upstreamConfig.mac,
    icon: iconIcns,
    extendInfo: rebrandedMacExtendInfo,
  },
  afterPack(context: { electronPlatformName: string; appOutDir: string }): void {
    if (context.electronPlatformName !== "darwin") return;
    writeMacPrivacyLocalizations(
      path.join(
        context.appOutDir,
        `${productName}.app`,
        "Contents",
        "Resources",
      ),
    );
  },
  dmg: {
    ...upstreamConfig.dmg,
    background: dmgBackground,
  },
  win: {
    ...upstreamConfig.win,
    icon: iconIco,
  },
  nsis: {
    ...upstreamConfig.nsis,
    include: unifiedNsisInclude,
    shortcutName: productName,
    uninstallDisplayName: productName,
    installerIcon: iconIco,
    uninstallerIcon: iconIco,
    installerHeaderIcon: iconIco,
    ...(fs.existsSync(installerSidebarBmp)
      ? {
          installerSidebar: installerSidebarBmp,
          uninstallerSidebar: installerSidebarBmp,
        }
      : {}),
    ...(fs.existsSync(installerHeaderBmp)
      ? { installerHeader: installerHeaderBmp }
      : {}),
  },
  linux: {
    ...upstreamConfig.linux,
    executableName: "zeron-xinmouchou",
    icon: iconPng,
    maintainer: productName,
  },
  deb: {
    ...upstreamConfig.deb,
    packageName: "zeron-xinmouchou",
  },
  rpm: {
    ...upstreamConfig.rpm,
    packageName: "zeron-xinmouchou",
  },
} as const;
