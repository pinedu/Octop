import {
  routeConfigs as upstreamRouteConfigs,
  pathToKey as upstreamPathToKey,
  FULLSCREEN_PATHS as UPSTREAM_FULLSCREEN_PATHS,
  resolveSelectedKey as upstreamResolveSelectedKey,
  type RouteConfig,
} from "@upstream/routes/index.tsx";
import {
  customRouteConfigs,
  customPathToKey,
  CUSTOM_FULLSCREEN_PATHS,
  resolveCustomSelectedKey,
} from "@custom/registry/customRoutes";

// Re-export untouched upstream route helpers and constants
export {
  SELF_HEADER_PATHS,
  MOBILE_FULLSCREEN_PATHS,
  isWorkbenchPath,
  isRemoteDesktopPath,
  isPersonalizationPath,
  type RouteConfig,
} from "@upstream/routes/index.tsx";

export const pathToKey: Record<string, string> = {
  ...upstreamPathToKey,
  ...customPathToKey,
};

export const FULLSCREEN_PATHS = new Set<string>([
  ...UPSTREAM_FULLSCREEN_PATHS,
  ...CUSTOM_FULLSCREEN_PATHS,
]);

export function resolveSelectedKey(pathname: string): string {
  return (
    resolveCustomSelectedKey(pathname) ?? upstreamResolveSelectedKey(pathname)
  );
}

// Insert custom routes BEFORE catch-all "*" and allow clean path replacement
const overriddenPaths = new Set(customRouteConfigs.map((r) => r.path));
const filteredUpstream = upstreamRouteConfigs.filter(
  (r) => !overriddenPaths.has(r.path),
);
const catchAllIndex = filteredUpstream.findIndex((r) => r.path === "*");

export const routeConfigs: RouteConfig[] =
  catchAllIndex >= 0
    ? [
        ...filteredUpstream.slice(0, catchAllIndex),
        ...customRouteConfigs,
        ...filteredUpstream.slice(catchAllIndex),
      ]
    : [...filteredUpstream, ...customRouteConfigs];
