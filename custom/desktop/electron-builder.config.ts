import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import upstreamConfig from "../../desktop/src/electron-builder.config";
import { writeMacPrivacyLocalizations } from "../../desktop/src/mac-privacy-plist";

const currentDir =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const customResourcesDir = path.resolve(currentDir, "resources");

function pickResource(filename: string, upstreamFallback: string): string {
  const candidate = path.resolve(customResourcesDir, filename);
  return fs.existsSync(candidate) ? candidate : upstreamFallback;
}

const productName = "ZERON 薪莫愁";
const productVersion =
  process.env.ZERON_VERSION ??
  process.env.OCTOP_VERSION ??
  upstreamConfig.extraMetadata.version;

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

export default {
  ...upstreamConfig,
  productName,
  appId: "com.zeron.xinmouchou",
  artifactName,
  extraResources: [
    { from: iconIco, to: "icon.ico" },
    { from: iconPng, to: "icon.png" },
    { from: "resources/portable", to: "portable" },
    { from: "build/linux-desktop-shortcut.sh", to: "linux-desktop-shortcut.sh" },
  ],
  mac: {
    ...upstreamConfig.mac,
    icon: iconIcns,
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
  linux: {
    ...upstreamConfig.linux,
    executableName: "zeron-xinmouchou",
    icon: iconPng,
    maintainer: "ZERON 薪莫愁",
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
