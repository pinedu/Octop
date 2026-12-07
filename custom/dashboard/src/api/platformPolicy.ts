import { getApiUrl } from "@/api/config";

export interface ZeronPlatformPolicy {
  brand_name: string;
  disable_setup_wizard: boolean;
  strict_model_access: boolean;
  minimal_user_permissions: boolean;
  bootstrap_pending: boolean;
}

export const DEFAULT_PLATFORM_POLICY: ZeronPlatformPolicy = {
  brand_name: "ZERON 薪莫愁",
  disable_setup_wizard: true,
  strict_model_access: true,
  minimal_user_permissions: true,
  bootstrap_pending: false,
};

let cachedPolicy: ZeronPlatformPolicy | null = null;
let inflight: Promise<ZeronPlatformPolicy> | null = null;

export async function fetchPlatformPolicy(
  force = false,
): Promise<ZeronPlatformPolicy> {
  if (!force && cachedPolicy) {
    return cachedPolicy;
  }
  if (!force && inflight) {
    return inflight;
  }
  inflight = fetch(getApiUrl("/ext/platform/policy"), {
    credentials: "same-origin",
  })
    .then(async (res) => {
      if (!res.ok) {
        return DEFAULT_PLATFORM_POLICY;
      }
      const data = (await res.json()) as Partial<ZeronPlatformPolicy>;
      const resolved: ZeronPlatformPolicy = {
        brand_name: data.brand_name || DEFAULT_PLATFORM_POLICY.brand_name,
        disable_setup_wizard:
          typeof data.disable_setup_wizard === "boolean"
            ? data.disable_setup_wizard
            : DEFAULT_PLATFORM_POLICY.disable_setup_wizard,
        strict_model_access:
          typeof data.strict_model_access === "boolean"
            ? data.strict_model_access
            : DEFAULT_PLATFORM_POLICY.strict_model_access,
        minimal_user_permissions:
          typeof data.minimal_user_permissions === "boolean"
            ? data.minimal_user_permissions
            : DEFAULT_PLATFORM_POLICY.minimal_user_permissions,
        bootstrap_pending: Boolean(data.bootstrap_pending),
      };
      cachedPolicy = resolved;
      return resolved;
    })
    .catch(() => DEFAULT_PLATFORM_POLICY)
    .finally(() => {
      inflight = null;
    });
  return inflight;
}
