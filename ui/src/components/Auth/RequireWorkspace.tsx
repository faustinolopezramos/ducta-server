import { Navigate, useLocation, Outlet } from "react-router-dom";
import { useWorkspaceSelection } from "../../hooks/useWorkspaceSelection";
import { MainLayout } from "../ui/MainLayout";
import "./RequireWorkspace.styles.css";

// ─────────────────────────────────────────────
// REQUIRE WORKSPACE — redirects to /setup
// if the user has not connected a local or git
// workspace yet. Preserves the intended path.
// ─────────────────────────────────────────────

export function RequireWorkspace() {
  const { selectedSource, isLoading } = useWorkspaceSelection();
  const location = useLocation();

  if (isLoading) {
    return null;
  }

  if (!selectedSource) {
    return <Navigate to="/setup" state={{ from: location }} replace />;
  }

  return (
    <MainLayout>
      <div className="page-transition require-workspace__s1" >
        <Outlet />
      </div>
    </MainLayout>
  );
}
