import {
  pathPermissionKeys as upstreamPathPermissionKeys,
  routeNeedsPermission as upstreamRouteNeedsPermission,
  canAccessKeys,
  type PermissionHolder,
  type PermissionKeys,
} from "@upstream/utils/permissions.ts";

export {
  PERM,
  PERSONALIZATION_TAB_PERMISSIONS,
  CONNECTOR_TAB_PERMISSIONS,
  PLUGIN_TAB_PERMISSIONS,
  NAV_PERMISSIONS,
  USERS_TAB_PERMISSIONS,
  ADVANCED_TAB_PERMISSIONS,
  SECURITY_TAB_PERMISSIONS,
  userCan,
  userCanAny,
  canAccessKeys,
  navAllowed,
  userCanKey,
  type PermissionHolder,
  type PermissionKeys,
  type NavPermissionKey,
} from "@upstream/utils/permissions.ts";

export function pathPermissionKeys(pathname: string): PermissionKeys | null {
  if (
    pathname === "/admin/model-grants" ||
    pathname.startsWith("/admin/model-grants/")
  ) {
    return ["providers"];
  }
  if (
    pathname === "/zeron-overview" ||
    pathname.startsWith("/zeron-overview/")
  ) {
    return "admin";
  }
  return upstreamPathPermissionKeys(pathname);
}

export function routeNeedsPermission(routePath: string): boolean {
  const probe = routePath.replace(/\/\*$/, "").replace(/\/:[^/]+/g, "");
  if (pathPermissionKeys(probe) !== null) return true;
  return upstreamRouteNeedsPermission(routePath);
}

export function canAccessPath(
  user: PermissionHolder | null | undefined,
  pathname: string,
): boolean {
  const req = pathPermissionKeys(pathname);
  if (req === null) return true;
  return canAccessKeys(user, req);
}
