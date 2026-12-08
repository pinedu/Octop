import { lazy } from "react";
import type { RouteConfig } from "@upstream/routes/index.tsx";

const ZeronOverviewPage = lazy(() => import("@custom/pages/ZeronOverview"));
const ModelGrantsPage = lazy(() => import("@custom/pages/ModelGrants"));
const CapabilitiesHubPage = lazy(() => import("@custom/pages/CapabilitiesHub"));

export const customRouteConfigs: RouteConfig[] = [
  { path: "/capabilities", element: <CapabilitiesHubPage /> },
  { path: "/experts", element: <CapabilitiesHubPage defaultTab="experts" /> },
  { path: "/skills", element: <CapabilitiesHubPage defaultTab="skills" /> },
  {
    path: "/connectors",
    element: <CapabilitiesHubPage defaultTab="connectors" />,
  },
  {
    path: "/onto-studio",
    element: <CapabilitiesHubPage defaultTab="ontology" />,
  },
  { path: "/zeron-overview", element: <ZeronOverviewPage /> },
  { path: "/admin/model-grants", element: <ModelGrantsPage /> },
];

export const customPathToKey: Record<string, string> = {
  "/capabilities": "ext-capabilities",
  "/experts": "ext-capabilities",
  "/skills": "ext-capabilities",
  "/connectors": "ext-capabilities",
  "/onto-studio": "ext-capabilities",
  "/zeron-overview": "ext-zeron-overview",
  "/admin/model-grants": "ext-model-grants",
};

export const CUSTOM_FULLSCREEN_PATHS = new Set<string>([]);

export function resolveCustomSelectedKey(pathname: string): string | null {
  if (customPathToKey[pathname]) {
    return customPathToKey[pathname];
  }
  if (
    pathname.startsWith("/capabilities/") ||
    pathname.startsWith("/experts/") ||
    pathname.startsWith("/skills/") ||
    pathname.startsWith("/connectors/") ||
    pathname.startsWith("/onto-studio/")
  ) {
    return "ext-capabilities";
  }
  if (pathname.startsWith("/zeron-overview/")) {
    return "ext-zeron-overview";
  }
  if (pathname.startsWith("/admin/model-grants/")) {
    return "ext-model-grants";
  }
  return null;
}

export const customRoutePrefetchers: Record<string, () => Promise<unknown>> = {
  "/capabilities": () => import("@custom/pages/CapabilitiesHub"),
  "/experts": () => import("@custom/pages/CapabilitiesHub"),
  "/skills": () => import("@custom/pages/CapabilitiesHub"),
  "/connectors": () => import("@custom/pages/CapabilitiesHub"),
  "/onto-studio": () => import("@custom/pages/OntoStudio"),
  "/zeron-overview": () => import("@custom/pages/ZeronOverview"),
  "/admin/model-grants": () => import("@custom/pages/ModelGrants"),
};
