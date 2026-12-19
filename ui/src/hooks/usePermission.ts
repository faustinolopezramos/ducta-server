import { useLocation } from "react-router-dom";
import { type CurrentUser, useCurrentUser } from "../api/queries/auth";
import { projectIdFromPath } from "../utils/routes";

/** Whether `permissions` grant `permission` (`"*"` grants everything). */
export function hasPermission(permissions: readonly string[] | undefined, permission: string): boolean {
  if (!permissions) return false;
  return permissions.includes("*") || permissions.includes(permission);
}

/**
 * The permissions of *user* in *projectId*: the global ones, plus what a role held in
 * that project adds (the server counts it the same way for requests about the project).
 */
export function permissionsIn(user: CurrentUser | undefined, projectId: string | null): string[] | undefined {
  if (!user) return undefined;
  const extra = (projectId && user.project_permissions_by_id?.[projectId]) || [];
  return [...user.permissions, ...extra];
}

/**
 * What the signed-in user may do, in the project the page is about. `can(p)` is `false` until the user has loaded, so
 * a write action is never offered to someone who turns out not to have it; the
 * server still refuses with 403 regardless (this only keeps the UI honest).
 */
export function usePermissions() {
  const { data, isLoading } = useCurrentUser();
  const projectId = projectIdFromPath(useLocation().pathname);
  const permissions = permissionsIn(data, projectId);
  return {
    isLoading,
    can: (permission: string) => hasPermission(permissions, permission),
  };
}

/** Shorthand for one permission. */
export function usePermission(permission: string): boolean {
  return usePermissions().can(permission);
}

/** Tooltip text for an action the user may not take. */
export const requiresPermission = (permission: string) =>
  `Requires the '${permission}' permission`;
