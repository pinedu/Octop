import upstreamI18n, {
  initI18n as upstreamInitI18n,
  ensureLocaleBundle as upstreamEnsureLocaleBundle,
  refreshServerLabels,
  type UiLocale,
} from "@upstream/i18n.ts";
import { sanitizeResourceTree } from "@custom/i18n/brandSanitizer";
import zhOverride from "@custom/i18n/zh.override.json";
import enOverride from "@custom/i18n/en.override.json";

export { refreshServerLabels, type UiLocale };

const CUSTOM_BUNDLES: Record<UiLocale, Record<string, unknown>> = {
  zh: zhOverride as Record<string, unknown>,
  en: enOverride as Record<string, unknown>,
};

function resolveUiLocale(lng?: string): UiLocale {
  return lng?.startsWith("zh") ? "zh" : "en";
}

// Intercept ALL future addResourceBundle calls (including upstream's module-local
// prefetchFallback & hydrateServerLabels closures) so upstream bundles are sanitized
// and custom ZERON overrides are NEVER wiped by lazy fallback loading.
const rawAddResourceBundle = upstreamI18n.addResourceBundle.bind(upstreamI18n);
let applyingCustom = false;

function applyCustomOverlay(locale: UiLocale): void {
  applyingCustom = true;
  try {
    rawAddResourceBundle(
      locale,
      "translation",
      CUSTOM_BUNDLES[locale],
      true,
      true,
    );
  } finally {
    applyingCustom = false;
  }
}

upstreamI18n.addResourceBundle = function patchedAddResourceBundle(
  lng: string,
  ns: string,
  resources: unknown,
  deep?: boolean,
  overwrite?: boolean,
) {
  if (!applyingCustom && ns === "translation") {
    const sanitized = sanitizeResourceTree(resources);
    const result = rawAddResourceBundle(lng, ns, sanitized, deep, overwrite);
    applyCustomOverlay(resolveUiLocale(lng));
    return result;
  }
  return rawAddResourceBundle(lng, ns, resources, deep, overwrite);
};

export async function ensureLocaleBundle(locale: UiLocale): Promise<void> {
  await upstreamEnsureLocaleBundle(locale);
  const existing = upstreamI18n.getResourceBundle(locale, "translation") as
    | Record<string, unknown>
    | undefined;
  if (existing) {
    applyingCustom = true;
    try {
      rawAddResourceBundle(
        locale,
        "translation",
        sanitizeResourceTree(existing),
        true,
        true,
      );
      rawAddResourceBundle(
        locale,
        "translation",
        CUSTOM_BUNDLES[locale],
        true,
        true,
      );
    } finally {
      applyingCustom = false;
    }
  } else {
    applyCustomOverlay(locale);
  }
}

export async function initI18n(): Promise<void> {
  await upstreamInitI18n();
  // i18n.init({ resources }) loads the primary locale without calling addResourceBundle,
  // so sanitize the initial bundle in place and merge our explicit overrides on top.
  const locale = resolveUiLocale(upstreamI18n.language);
  const initialBundle = upstreamI18n.getResourceBundle(locale, "translation") as
    | Record<string, unknown>
    | undefined;
  applyingCustom = true;
  try {
    if (initialBundle) {
      rawAddResourceBundle(
        locale,
        "translation",
        sanitizeResourceTree(initialBundle),
        true,
        true,
      );
    }
    rawAddResourceBundle(
      locale,
      "translation",
      CUSTOM_BUNDLES[locale],
      true,
      true,
    );
  } finally {
    applyingCustom = false;
  }
}

export default upstreamI18n;
