import crypto from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import { dirname, join } from "node:path";

export interface DeviceIdentity {
  deviceId: string;
  hostname: string;
  platform: string;
}

interface StoredIdentity {
  deviceId?: string;
}

/**
 * Load or create a stable per-installation desktop device id persisted under
 * Electron's `userData` directory.
 */
export function loadOrCreateDeviceIdentity(userDataDir: string): DeviceIdentity {
  const filePath = join(userDataDir, "device-identity.json");
  let deviceId = "";

  if (existsSync(filePath)) {
    try {
      const parsed = JSON.parse(readFileSync(filePath, "utf8")) as StoredIdentity;
      if (typeof parsed.deviceId === "string" && parsed.deviceId.trim().length >= 8) {
        deviceId = parsed.deviceId.trim();
      }
    } catch {
      // Regenerate below if corrupted.
    }
  }

  if (!deviceId) {
    deviceId = `desk_${crypto.randomUUID()}`;
    mkdirSync(dirname(filePath), { recursive: true });
    writeFileSync(filePath, JSON.stringify({ deviceId }, null, 2), "utf8");
  }

  return {
    deviceId,
    hostname: os.hostname() || "desktop",
    platform: process.platform,
  };
}
