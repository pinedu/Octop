import { getApiUrl } from "@/api/config";
import { installLocalStorageSyncHook } from "@custom/uiPreferencesSync";

export interface ZeronBranding {
  product_name: string;
  short_name: string;
  primary_color: string;
  self_update_managed: boolean;
  fork_version: string;
}

export const DEFAULT_ZERON_BRANDING: ZeronBranding = {
  product_name: "ZERON 薪莫愁",
  short_name: "ZERON",
  primary_color: "#1677ff",
  self_update_managed: true,
  fork_version: "0.1.0",
};

let brandingPromise: Promise<ZeronBranding> | null = null;

/**
 * Fetch public branding metadata from the ZERON backend extension (`/api/ext/branding`).
 * Safe to call both before setup and after authentication; gracefully falls back to
 * static defaults if the backend extension is unreachable or still starting up.
 */
export function getZeronBranding(forceRefresh = false): Promise<ZeronBranding> {
  if (!brandingPromise || forceRefresh) {
    brandingPromise = (async () => {
      try {
        const res = await fetch(getApiUrl("/ext/branding"), {
          headers: { Accept: "application/json" },
        });
        if (!res.ok) return DEFAULT_ZERON_BRANDING;
        const data = (await res.json()) as Partial<ZeronBranding>;
        return {
          product_name: data.product_name || DEFAULT_ZERON_BRANDING.product_name,
          short_name: data.short_name || DEFAULT_ZERON_BRANDING.short_name,
          primary_color:
            data.primary_color || DEFAULT_ZERON_BRANDING.primary_color,
          self_update_managed:
            typeof data.self_update_managed === "boolean"
              ? data.self_update_managed
              : DEFAULT_ZERON_BRANDING.self_update_managed,
          fork_version: data.fork_version || DEFAULT_ZERON_BRANDING.fork_version,
        };
      } catch {
        return DEFAULT_ZERON_BRANDING;
      }
    })();
  }
  return brandingPromise;
}

if (typeof document !== "undefined") {
  installLocalStorageSyncHook();
  document.documentElement.setAttribute("data-platform", "zeron-xmc");
  void getZeronBranding().then((branding) => {
    if (
      branding.product_name &&
      (document.title === "Octop" || document.title === "ZERON 薪莫愁")
    ) {
      document.title = branding.product_name;
    }
  });
}
