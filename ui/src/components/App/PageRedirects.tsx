import { Navigate } from "react-router-dom";
import { getToken } from "../../store/auth";
import { useWorkspaceSelection } from "../../hooks/useWorkspaceSelection";

/**
 * While a page's code loads: the shape of a page (title, a line, a block)
 * instead of a word in the middle of nothing, so the layout does not jump.
 */
export function PageLoader() {
  return (
    <div className="page-loader" role="status" aria-label="Loading">
      <span className="skeleton-line page-loader__title" />
      <span className="skeleton-line page-loader__line" />
      <span className="skeleton-line page-loader__block" />
    </div>
  );
}

/** Before the workspace is known: the shell's outline — rail, header, page. */
export function ShellLoader() {
  return (
    <div className="shell-loader" role="status" aria-label="Loading Ducta">
      <div className="shell-loader__rail" />
      <div className="shell-loader__main">
        <div className="shell-loader__header" />
        <PageLoader />
      </div>
    </div>
  );
}

/** Redirects unauthenticated users to /login, or routes to the correct starting page. */
export function RootRedirect() {
  const token = getToken();
  const { selectedSource } = useWorkspaceSelection();

  if (!token) return <Navigate to="/login" replace />;
  if (!selectedSource) return <Navigate to="/setup" replace />;
  return <Navigate to="/projects" replace />;
}
