/**
 * Every in-app URL, built in one place.
 *
 * A project owns its pipelines, datasets, code, runs and settings, so they all
 * live under `/p/:projectId`. Building the strings here — instead of writing
 * `/project/${id}/pipeline/${name}` at each call site — is what let the scheme
 * change without hunting for template literals, and keeps encoding consistent.
 */

const enc = encodeURIComponent;

export type ProjectSection =
  | "pipelines"
  | "runs"
  | "quality"
  | "models"
  | "schedules"
  | "reliability"
  | "connections"
  | "code"
  | "intents"
  | "sources"
  | "understand"
  | "ask"
  | "data"
  | "ai"
  | "settings";

/** The tabs of AI: improving what exists, the model's drafts, questions, and its settings. */
export type AITab = "improve" | "drafts";
/** Analysis: data products and dashboards (certified runs), and Ask (approved metrics). */
export type AnalysisTab = "products" | "ask";
/** The server's own settings, for every project: the AI model and this installation. */
export type ServerSettingsTab = "ai" | "about";

/** What Build starts from, besides a result in the person's words. */
export type BuildStart = "goal" | "ml" | "source" | "intent";

/** The tabs of DATA: everything about the project's datasets, in one place. */
export type DataTab = "catalog" | "sources" | "profile" | "relationships" | "metrics" | "connections";

function withQuery(path: string, query?: Record<string, string | null | undefined>): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value != null && value !== "") params.set(key, value);
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export const routes = {
  projects: () => "/projects",
  /** The project's overview — its home. */
  project: (projectId: string) => `/p/${enc(projectId)}`,
  /** Its pipelines, as a map or a list. */
  pipelines: (projectId: string) => `/p/${enc(projectId)}/pipelines`,
  pipeline: (
    projectId: string,
    pipelineId: string,
    query?: {
      focus?: string | null;
      lens?: string | null;
      panel?: string | null;
      run?: string | null;
      /** "1": open the pipeline's review (a pipeline just built with AI). */
      review?: string | null;
    },
  ) => withQuery(`/p/${enc(projectId)}/pipelines/${enc(pipelineId)}`, query),
  /** A node is addressed through its pipeline: the canvas, focused on it. */
  node: (projectId: string, pipelineId: string, nodeId: string, panel?: string) =>
    routes.pipeline(projectId, pipelineId, { focus: `node:${nodeId}`, panel }),
  dataset: (projectId: string, dataset: string) => `/p/${enc(projectId)}/datasets/${enc(dataset)}`,
  /** A project file; `line` scrolls the editor to it. */
  code: (projectId: string, path?: string, line?: number) =>
    withQuery(
      `/p/${enc(projectId)}/code${path ? `/${path.split("/").map(enc).join("/")}` : ""}`,
      { line: line ? String(line) : null },
    ),
  runs: (projectId: string, query?: { pipeline?: string | null }) =>
    withQuery(`/p/${enc(projectId)}/runs`, query),
  run: (projectId: string, runId: string, query?: { node?: string | null }) =>
    withQuery(`/p/${enc(projectId)}/runs/${enc(runId)}`, query),
  /** A stream's live monitor: its figures, nodes and the data it is landing. `node` selects one. */
  stream: (projectId: string, runId: string, query?: { node?: string | null }) =>
    withQuery(`/p/${enc(projectId)}/streams/${enc(runId)}`, query),
  /**
   * Where a run opens: its page, or — for a run started with `ducta start`, which
   * the server knows only from its certificate, or one a server run made on its way to
   * another pipeline — that certificate.
   */
  runOrCertificate: (
    projectId: string,
    run: { id: string; origin?: string | null; certificate_run_id?: string | null; parent_execution_id?: string | null },
  ) =>
    run.origin === "cli" || run.origin === "chain"
      ? routes.certificate(projectId, run.certificate_run_id ?? run.id)
      : routes.run(projectId, run.id),
  /** The project's Run Certificates: a tab of Runs. */
  certificates: (projectId: string) => `/p/${enc(projectId)}/runs/certificates`,
  /** DATA: the catalog, sources, profiles, relationships, metrics and connections. */
  data: (projectId: string, tab: DataTab = "catalog", query?: Record<string, string | null | undefined>) =>
    withQuery(`/p/${enc(projectId)}/data/${tab}`, query),
  /** AI: improve what exists, the model's drafts, Ask and the provider's settings. */
  ai: (projectId: string, tab: AITab = "improve", query?: Record<string, string | null | undefined>) =>
    withQuery(`/p/${enc(projectId)}/ai/${tab}`, query),
  /** Horizon 2: analysis on certified data products. */
  analysis: (projectId: string, tab: AnalysisTab = "products") =>
    tab === "products" ? `/p/${enc(projectId)}/analysis` : `/p/${enc(projectId)}/analysis/${tab}`,
  /**
   * BUILD: the one place to make something new. `goalId` opens one goal's timeline;
   * `want` fills the request and `start` opens another way to start (with its `goal`),
   * for whoever arrives from another screen.
   */
  build: (
    projectId: string,
    goalId?: string,
    query?: { want?: string | null; start?: BuildStart | null; goal?: string | null },
  ) =>
    withQuery(`/p/${enc(projectId)}/build${goalId ? `/${enc(goalId)}` : ""}`, query),
  /** A new project, started by the model from a goal, a model to train, data or an intent. */
  newAIProject: () => "/ai/new",
  serverSettings: (tab: ServerSettingsTab = "ai") => `/workspace/settings/${tab}`,
  /** Intents: a tab of Quality; `intent` selects one. */
  intents: (projectId: string, intent?: string) =>
    withQuery(`/p/${enc(projectId)}/quality/intents`, { intent: intent ?? null }),
  /** A run's certificate; `projectId` "." when the run belongs to no known project. */
  certificate: (projectId: string, certificateRunId: string) =>
    `/workspace/certificates/${enc(projectId)}/${enc(certificateRunId)}`,
  /** Ducta Sentinel's page; `incident` opens one. */
  reliability: (projectId: string, incident?: string) =>
    withQuery(`/p/${enc(projectId)}/reliability`, { incident: incident ?? null }),
  section: (projectId: string, section: ProjectSection, sub?: string) =>
    `/p/${enc(projectId)}/${section}${sub ? `/${sub}` : ""}`,
} as const;

/** The project a path is about, if it is a project-scoped path. */
export function projectIdFromPath(pathname: string): string | null {
  const m = /^\/p\/([^/]+)/.exec(pathname);
  return m ? decodeURIComponent(m[1]) : null;
}

/**
 * The remembered project (the last one opened, kept in the browser) if this
 * server still has it. The memory outlives the server: `ducta-server ui` started in
 * another workspace kept offering the old project and the rail asked for its
 * pipelines (404 "Project 'streaming' not found").
 *
 * `undefined` while the list is loading, so nothing is fetched for a project
 * that may not exist; `null` when it is gone. A partial list (more projects
 * than one page) cannot rule it out, so the id is kept.
 */
export function rememberedProject(
  lastProjectId: string | null,
  list: { projects?: { id: string }[]; total?: number } | undefined,
): string | null | undefined {
  if (!lastProjectId) return null;
  if (!list) return undefined;
  const projects = list.projects ?? [];
  if (projects.some((p) => p.id === lastProjectId)) return lastProjectId;
  return (list.total ?? projects.length) > projects.length ? lastProjectId : null;
}
