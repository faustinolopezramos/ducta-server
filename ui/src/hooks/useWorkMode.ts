import { useUIStore, type WorkMode } from "../store/uiStore";
import { usePermissions } from "./usePermission";

/**
 * The view this person works in: "engineering" shows code, Git and
 * YAML; "builder" does not. Someone who cannot write pipelines always gets the
 * builder view. A preference, not a permission: the pages still open by address.
 */
export function useWorkMode(): { mode: WorkMode; canEngineer: boolean } {
  const workMode = useUIStore((s) => s.workMode);
  const { can, isLoading } = usePermissions();
  const canEngineer = can("pipeline.write");
  // While the permissions load, keep the chosen mode: falling back to builder
  // for that moment made Code and Git blink out of the menu.
  return { mode: canEngineer || isLoading ? workMode : "builder", canEngineer };
}
