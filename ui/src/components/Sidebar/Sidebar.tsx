import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  IconRoute,
  IconTool,
  IconLayoutDashboard,
  IconTopologyStar3,
  IconChartBar,
  IconDatabase,
  IconPlayerPlay,
  IconChecklist,
  IconFlask,
  IconSparkles,
  IconCode,
  IconGitBranch,
  IconSettings,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconBox,
} from "@tabler/icons-react";
import { DuctaMark } from "./DuctaMark";
import { useUIStore } from "../../store/uiStore";
import { projectIdFromPath, rememberedProject, routes } from "../../utils/routes";
import { useServerProjectPipelines, useServerProjects } from "../../api/queries";
import { useWorkMode } from "../../hooks/useWorkMode";

export interface RailItem {
  label: string;
  icon: typeof IconBox;
  path: string;
  /** Active for exactly this path. */
  exact?: boolean;
  /** Other paths (and what is under them) this item stands for. */
  also?: string[];
  /** Which band of the rail it sits in. */
  group: "home" | "main" | "tools" | "settings";
  /** Needs a project; shown but disabled when there is none. */
  disabled?: boolean;
}

/**
 * What the rail offers, in three bands:
 *  - the project's six sections — Pipelines, Data, Runs, Quality, Models, AI —
 *    one per question a person comes with;
 *  - tools — Code and Git;
 *  - Settings, at the bottom.
 * Projects (the workspace dashboard) leads. The command menu builds its
 * "Go to…" commands from this same list, so the two never disagree.
 */
export function railItems(
  projectId: string | null,
  opts: { hasModels?: boolean; mode?: "builder" | "engineering" } = {},
): RailItem[] {
  const p = projectId ?? "";
  const none = !projectId;
  const enc = encodeURIComponent(p);
  const items: RailItem[] = [
    { label: "Projects", icon: IconLayoutDashboard, path: "/projects", exact: true, group: "home" },
    {
      // The guided journey: sources → result wanted → design → run → certify.
      label: "Build",
      icon: IconRoute,
      path: none ? "/projects" : routes.build(p),
      group: "main",
      disabled: none,
    },
    {
      label: "Pipelines",
      icon: IconTopologyStar3,
      path: none ? "/projects" : routes.pipelines(p),
      also: none ? [] : [routes.project(p), `/p/${enc}/datasets`],
      group: "main",
      disabled: none,
    },
    {
      label: "Data",
      icon: IconDatabase,
      path: none ? "/projects" : routes.data(p),
      also: none ? [] : [`/p/${enc}/data`, `/p/${enc}/sources`, `/p/${enc}/understand`],
      group: "main",
      disabled: none,
    },
    {
      // Horizon 2: analysis reads certified data products only.
      label: "Analysis",
      icon: IconChartBar,
      path: none ? "/projects" : routes.analysis(p),
      group: "main",
      disabled: none,
    },
    {
      label: "Runs",
      icon: IconPlayerPlay,
      path: none ? "/workspace/executions" : routes.runs(p),
      also: [
        ...(none ? [] : [routes.section(p, "schedules"), routes.section(p, "reliability"), `/p/${enc}/certificates`]),
        "/workspace/executions",
        "/workspace/schedules",
        "/workspace/certificates",
        "/verify-certificate",
      ],
      group: "main",
    },
    {
      label: "Quality",
      icon: IconChecklist,
      path: none ? "/workspace/quality" : routes.section(p, "quality"),
      also: ["/workspace/quality", ...(none ? [] : [`/p/${enc}/intents`])],
      group: "main",
    },
    ...(opts.hasModels
      ? [{
          label: "Models",
          icon: IconFlask,
          path: none ? "/workspace/mlops" : routes.section(p, "models"),
          also: ["/workspace/mlops"],
          group: "main" as const,
        }]
      : []),
    {
      // Everything the model does: build from a goal, data or an intent; drafts; Ask; its settings.
      label: "AI",
      icon: IconSparkles,
      path: none ? routes.newAIProject() : routes.ai(p),
      also: ["/ai", ...(none ? [] : [`/p/${enc}/ai`])],
      group: "main",
    },
    { label: "Code", icon: IconCode, path: none ? "/projects" : routes.code(p), group: "tools", disabled: none },
    { label: "Git", icon: IconGitBranch, path: "/workspace/git", group: "tools" },
    {
      label: "Settings",
      icon: IconSettings,
      path: none ? "/projects" : routes.section(p, "settings"),
      group: "settings",
      disabled: none,
    },
  ];
  // Builder mode shows no code tools; Engineering mode keeps them.
  return opts.mode === "builder" ? items.filter((i) => i.group !== "tools") : items;
}

/** Whether *pathname* is *item*'s page or under it. */
export function isRailItemActive(item: RailItem, pathname: string): boolean {
  if (item.disabled) return false;
  const own = item.exact ? pathname === item.path : pathname === item.path || pathname.startsWith(`${item.path}/`);
  return own || (item.also ?? []).some((p) => {
    // A project root like /p/batch matches exactly, so its sections stay distinct.
    if (/^\/p\/[^/]+$/.test(p)) return pathname === p;
    return pathname === p || pathname.startsWith(`${p}/`);
  });
}

/**
 * The rail — primary navigation. Expanded it shows icon and name; collapsed,
 * icons with the name on hover. Inside a project it leads with that project's
 * sections, so moving between them never loses which project you are in.
 */
export function Sidebar() {
  const location = useLocation();
  const lastProjectId = useUIStore((s) => s.lastProjectId);
  const setLastProjectId = useUIStore((s) => s.setLastProjectId);
  const collapsed = useUIStore((s) => s.sidebarCollapsed);
  const toggle = useUIStore((s) => s.toggleSidebar);
  const { data: serverProjects } = useServerProjects();
  // With one project there is nothing to choose. With more, the rail never points
  // at the first one on its own: the sections wait for a project to be opened.
  const onlyProjectId = serverProjects?.projects?.length === 1 ? serverProjects.projects[0].id : null;
  // The remembered project only if this server has it (see rememberedProject).
  const remembered = rememberedProject(lastProjectId, serverProjects);
  useEffect(() => {
    if (lastProjectId && remembered === null) setLastProjectId(null);
  }, [lastProjectId, remembered, setLastProjectId]);
  const openProjectId = projectIdFromPath(location.pathname);
  const projectId = openProjectId ?? remembered ?? onlyProjectId;
  const projectName = serverProjects?.projects?.find((p) => p.id === projectId)?.name ?? projectId;
  const { data: pipelines } = useServerProjectPipelines(projectId ?? "");
  const specs = Object.values((pipelines?.pipelines ?? {}) as Record<string, { type?: string } | undefined>);
  const onModels = Boolean(projectId) && location.pathname.startsWith(routes.section(projectId ?? "", "models"));
  const setWorkMode = useUIStore((s) => s.setWorkMode);
  const { mode, canEngineer } = useWorkMode();
  const items = railItems(projectId, { hasModels: onModels || specs.some((p) => p?.type === "ml"), mode });

  const render = (item: RailItem) => {
    const isActive = isRailItemActive(item, location.pathname);
    const body = (
      <>
        <item.icon size={18} stroke={1.6} aria-hidden="true" />
        <span className="rail-item__label">{item.label}</span>
        {collapsed && <span className="rail-flyout" aria-hidden="true">{item.label}</span>}
      </>
    );
    if (item.disabled) {
      return (
        <span key={item.label} className="rail-item is-disabled" aria-disabled="true" title={`${item.label}: open a project first`}>
          {body}
        </span>
      );
    }
    return (
      <Link
        key={item.label}
        to={item.path}
        className={`rail-item${isActive ? " active" : ""}`}
        data-group={item.group}
        aria-label={item.label}
        aria-current={isActive ? "page" : undefined}
      >
        {body}
      </Link>
    );
  };
  const band = (group: RailItem["group"]) => items.filter((i) => i.group === group).map(render);

  return (
    <aside className="ducta-rail" data-collapsed={collapsed || undefined} aria-label="Primary navigation">
      <Link to="/projects" className="ducta-rail-logo" title="Ducta" aria-label="Ducta home">
        <DuctaMark size={24} />
        <span className="ducta-rail-logo__word">Ducta</span>
      </Link>

      <nav className="ducta-rail-nav">
        {band("home")}
        <span className="rail-divider" aria-hidden="true" />
        {/* Outside a project, the sections still lead to the last one opened: say which. */}
        {projectId && !openProjectId && !collapsed && (
          <span className="rail-project" title={`These sections open the project ${projectName}`}>{projectName}</span>
        )}
        {band("main")}
        {items.some((i) => i.group === "tools") && <span className="rail-divider" aria-hidden="true" />}
        {band("tools")}
        <span className="rail-spacer" aria-hidden="true" />
        {band("settings")}
      </nav>

      <div className="ducta-rail-footer">
        {canEngineer && (
          <button
            type="button"
            className="rail-item rail-mode"
            onClick={() => setWorkMode(mode === "builder" ? "engineering" : "builder")}
            role="switch"
            aria-checked={mode === "engineering"}
            aria-label="Engineering mode"
            title={mode === "builder" ? "Turn on to see code, Git and YAML" : "Turn off for the guided view, with no code"}
          >
            <IconTool size={18} stroke={1.6} aria-hidden="true" />
            <span className="rail-item__label">Engineering</span>
            <span className={`rail-mode__switch${mode === "engineering" ? " is-on" : ""}`} aria-hidden="true" />
          </button>
        )}
        <div className="rail-toggle-row">
        <button
          type="button"
          className="rail-item rail-toggle"
          onClick={toggle}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand navigation" : "Collapse navigation"}
        >
          {collapsed ? <IconLayoutSidebarLeftExpand size={18} stroke={1.6} aria-hidden="true" /> : <IconLayoutSidebarLeftCollapse size={18} stroke={1.6} aria-hidden="true" />}
        </button>
        {/* Beside the toggle, not in it: the button is named by what it does. */}
        <span className="rail-item__label rail-version" title={`Ducta v${__APP_VERSION__}`}>v{__APP_VERSION__}</span>
        </div>
      </div>
    </aside>
  );
}

/** The sections the command menu offers as "Go to …", from the rail itself. */
export function navSections(projectId: string): { label: string; path: string }[] {
  const items = railItems(projectId, { hasModels: true }).filter((i) => !i.disabled);
  return [
    ...items.map((i) => ({ label: i.label, path: i.path })),
    { label: "Data › Sources", path: routes.data(projectId, "sources") },
    { label: "Data › Metrics", path: routes.data(projectId, "metrics") },
    { label: "Data › Connections", path: routes.data(projectId, "connections") },
    { label: "Runs › Schedules", path: routes.section(projectId, "schedules") },
    { label: "Runs › Reliability", path: routes.section(projectId, "reliability") },
    { label: "Runs › Certificates", path: routes.certificates(projectId) },
    { label: "Quality › Results wanted", path: routes.intents(projectId) },
    { label: "AI › Drafts", path: routes.ai(projectId, "drafts") },
    { label: "Analysis › Ask", path: routes.analysis(projectId, "ask") },
    { label: "Server settings › AI model", path: routes.serverSettings("ai") },
    { label: "New project with AI", path: routes.newAIProject() },
  ];
}
