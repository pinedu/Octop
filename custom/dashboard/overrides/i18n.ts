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

type AddResourceBundleFn = typeof upstreamI18n.addResourceBundle;

// In i18next, `addResourceBundle` and `getResourceBundle` are undefined until
// `i18n.init()` creates the internal ResourceStore. Install the interceptor
// lazily once initialized (never `.bind()` at module top level!).
let rawAddResourceBundle: AddResourceBundleFn | null = null;
let applyingCustom = false;

function applyCustomOverlay(locale: UiLocale): void {
  installAddResourceBundlePatch();
  if (!rawAddResourceBundle) return;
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

function installAddResourceBundlePatch(): void {
  if (rawAddResourceBundle) return;
  if (typeof upstreamI18n.addResourceBundle !== "function") return;

  const bound = upstreamI18n.addResourceBundle.bind(upstreamI18n);
  rawAddResourceBundle = bound;

  upstreamI18n.addResourceBundle = function patchedAddResourceBundle(
    lng: string,
    ns: string,
    resources: unknown,
    deep?: boolean,
    overwrite?: boolean,
  ) {
    if (!applyingCustom && ns === "translation") {
      const sanitized = sanitizeResourceTree(resources);
      const result = bound(lng, ns, sanitized, deep, overwrite);
      applyCustomOverlay(resolveUiLocale(lng));
      return result;
    }
    return bound(lng, ns, resources, deep, overwrite);
  };
}

// Patch immediately if already initialized (e.g. HMR), otherwise as soon as
// i18next initializes its store (before fallback prefetch / label hydration).
installAddResourceBundlePatch();
upstreamI18n.on("initialized", installAddResourceBundlePatch);

export async function ensureLocaleBundle(locale: UiLocale): Promise<void> {
  await upstreamEnsureLocaleBundle(locale);
  installAddResourceBundlePatch();
  if (!rawAddResourceBundle) return;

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
  installAddResourceBundlePatch();
  if (!rawAddResourceBundle) return;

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
