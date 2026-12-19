import { Link, useMatches } from "react-router-dom";
import type { UIMatch } from "react-router-dom";
import { IconChevronDown } from "@tabler/icons-react";
import { useCommandMenu } from "../Shell/commandStore";
import type { CommandKind } from "../Shell/commandIndex";
import { useProjectList } from "../../hooks/useProjects";
import "./Breadcrumbs.css";
import { routes } from "../../utils/routes";

interface BreadcrumbHandle {
  breadcrumb?: (match: UIMatch) => string;
  /**
   * The page has no title of its own (the pipeline canvas, the code editor, a
   * run): the trail names it. Every other page names itself in its h1, so the
   * trail stops at its parent.
   */
  hideTrail?: boolean;
}

interface Crumb {
  pathname: string;
  label: string;
  /** What its switcher lists: the crumb's siblings. */
  switchKinds?: CommandKind[];
  current?: boolean;
}

/**
 * Where you are, inside the header after the workspace: project › page.
 * Reads the `handle.breadcrumb` every route in App.tsx declares. A page with
 * its own h1 is not repeated here; a page without one (pipeline, code, run)
 * is named as the last crumb, with a switcher to its siblings.
 */
export function Breadcrumbs() {
  const matches = useMatches();
  const { projects } = useProjectList();
  const showMenu = useCommandMenu((st) => st.show);

  // Every wrapper route is handle-less, so at most one match carries a breadcrumb — the leaf.
  const current = matches.find(
    (m): m is UIMatch & { handle: BreadcrumbHandle } =>
      Boolean((m.handle as BreadcrumbHandle | undefined)?.breadcrumb),
  );
  if (!current || current.pathname === "/projects") return null;

  const params = current.params as Record<string, string | undefined>;
  const resolveProject = (id: string) => projects.find((p) => p.id === id)?.name ?? id;

  const crumbs: Crumb[] = [];

  // Every page under /p/:projectId sits below its project.
  const isWorkspacePage = current.pathname.startsWith("/workspace/");
  if (params.projectId && !isWorkspacePage) {
    crumbs.push({ pathname: routes.project(params.projectId), label: resolveProject(params.projectId), switchKinds: ["project"] });
  }

  // A certificate sits under the list of them, which has no project of its own.
  if (current.pathname.startsWith("/workspace/certificates/")) {
    crumbs.push({ pathname: "/workspace/certificates", label: "Certificates" });
  }

  // Pages without an h1 are named here; the rest name themselves.
  if (current.handle.hideTrail || current.pathname.startsWith("/workspace/certificates/")) {
    // Only a label that *is* the project id reads as its name: replacing the id inside a
    // label rewrote `orders.hybrid_enrichment` of project `hybrid` into a pipeline that
    // does not exist.
    const raw = current.handle.breadcrumb!(current);
    const label = raw === params.projectId ? resolveProject(raw) : raw;
    crumbs.push({
      pathname: current.pathname,
      label,
      current: true,
      switchKinds: params.dataset ? ["dataset"] : params.pipelineId ? ["pipeline"] : undefined,
    });
  }
  if (crumbs.length === 0) return null;

  return (
    <nav className="ducta-breadcrumbs" aria-label="Breadcrumb">
      {crumbs.map((crumb) => {
        return (
          <span className="ducta-breadcrumbs__item" key={crumb.pathname}>
            <span className="ducta-breadcrumbs__sep" aria-hidden="true">/</span>
            {crumb.current ? (
              <span className="ducta-breadcrumbs__current" aria-current="page">
                {crumb.label}
              </span>
            ) : (
              <Link to={crumb.pathname} className="ducta-breadcrumbs__link">
                {crumb.label}
              </Link>
            )}
            {crumb.switchKinds && (
              <button
                type="button"
                className="ducta-breadcrumbs__switch"
                aria-label={`Switch ${crumb.switchKinds[0]}`}
                title={`Switch ${crumb.switchKinds[0]}`}
                onClick={() => showMenu("", crumb.switchKinds)}
              >
                <IconChevronDown size={12} stroke={1.8} aria-hidden="true" />
              </button>
            )}
          </span>
        );
      })}
    </nav>
  );
}
