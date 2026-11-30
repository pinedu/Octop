import { lazy } from "react";
import type { RouteConfig } from "@upstream/routes/index.tsx";

const ZeronOverviewPage = lazy(() => import("@custom/pages/ZeronOverview"));

export const customRouteConfigs: RouteConfig[] = [
  { path: "/zeron-overview", element: <ZeronOverviewPage /> },
];

export const customPathToKey: Record<string, string> = {
  "/zeron-overview": "ext-zeron-overview",
};

export const CUSTOM_FULLSCREEN_PATHS = new Set<string>([]);

export function resolveCustomSelectedKey(pathname: string): string | null {
  if (customPathToKey[pathname]) {
    return customPathToKey[pathname];
  }
  if (pathname.startsWith("/zeron-overview/")) {
    return "ext-zeron-overview";
  }
  return null;
}

export const customRoutePrefetchers: Record<string, () => Promise<unknown>> = {
  "/zeron-overview": () => import("@custom/pages/ZeronOverview"),
};
