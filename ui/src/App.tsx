import { useDocumentTitle } from "./hooks/useDocumentTitle";
import { useEffect, useState, useMemo, lazy, Suspense } from "react";
import {
  createBrowserRouter,
  RouterProvider,
  Outlet,
  Navigate,
  useParams,
  useLocation,
} from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
const ReactQueryDevtools = lazy(() => import("@tanstack/react-query-devtools").then(m => ({ default: m.ReactQueryDevtools })));
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ToastContainer } from "./components/Toast";
import { PerfMonitor } from "./components/ui/PerfMonitor";
import { useToastStack } from "./hooks/useModalStack";
import { useWorkspaceSelection } from "./hooks/useWorkspaceSelection";
import { initializeErrorHandling } from "./utils/errorHandler";
import { LoginPage } from "./pages/LoginPage";
import { ProtectedRoute } from "./components/Auth/ProtectedRoute";
import { RequireWorkspace } from "./components/Auth/RequireWorkspace";
import { ProjectsList } from "./components/ProjectsList";
import { ProjectPage } from "./pages/ProjectPage";
import { QualityTabs, RunsTabs } from "./components/App/SectionTabs";
import { PipelinePage } from "./pages/PipelinePage";
import { useExecutionNotifications } from "./hooks/useExecutionNotifications";
import { useProjectList } from "./hooks/useProjects";

// ── Extracted sub-components ──────────────────────────────────────────────────
import { UnauthorizedRedirect } from "./components/App/UnauthorizedRedirect";
import { PageLoader, RootRedirect, ShellLoader } from "./components/App/PageRedirects";
import { ConnectWorkspaceForm } from "./components/Workspace/ConnectWorkspaceForm";

// ── Lazy-loaded pages ────────────────────────────────────────────────────────
const ExecutionHistoryPage = lazy(() => import("./pages/ExecutionHistoryPage").then(m => ({ default: m.ExecutionHistoryPage })));
const GitPage              = lazy(() => import("./pages/GitPage")             .then(m => ({ default: m.GitPage })));
const MLOpsPage            = lazy(() => import("./pages/MLOpsPage")          .then(m => ({ default: m.MLOpsPage })));
const QualityPage          = lazy(() => import("./pages/QualityPage"));
const IngestionPage        = lazy(() => import("./pages/IngestionPage"));
const SchedulesPage        = lazy(() => import("./pages/SchedulesPage"));
const CertificatesPage       = lazy(() => import("./pages/CertificatesPage")                          .then(m => ({ default: m.CertificatesPage })));
const CertificateDetailPage  = lazy(() => import("./pages/CertificatesPage/CertificateDetailPage")    .then(m => ({ default: m.CertificateDetailPage })));
const VerifyCertificatePage  = lazy(() => import("./pages/VerifyCertificatePage")                     .then(m => ({ default: m.VerifyCertificatePage })));
const SentinelPage           = lazy(() => import("./pages/SentinelPage")                              .then(m => ({ default: m.SentinelPage })));
const IntentsPage            = lazy(() => import("./pages/IntentsPage")                               .then(m => ({ default: m.IntentsPage })));
const DataPage               = lazy(() => import("./pages/DataPage")                                  .then(m => ({ default: m.DataPage })));
const UnderstandRedirect     = lazy(() => import("./pages/DataPage")                                  .then(m => ({ default: m.UnderstandRedirect })));
const AIPage                 = lazy(() => import("./pages/AIPage")                                    .then(m => ({ default: m.AIPage })));
const NewAIProject           = lazy(() => import("./pages/AIPage/NewAIProject")                       .then(m => ({ default: m.NewAIProject })));

const BuilderPage            = lazy(() => import("./pages/BuilderPage")                                .then(m => ({ default: m.BuilderPage })));
const AnalysisPage           = lazy(() => import("./pages/AnalysisPage")                               .then(m => ({ default: m.AnalysisPage })));
const DatasetPage            = lazy(() => import("./pages/DatasetPage")                                .then(m => ({ default: m.DatasetPage })));
const CodePage               = lazy(() => import("./pages/CodePage")                                   .then(m => ({ default: m.CodePage })));
const StreamPage             = lazy(() => import("./pages/StreamPage")                                 .then(m => ({ default: m.StreamPage })));
const RunPage                = lazy(() => import("./pages/RunPage")                                    .then(m => ({ default: m.RunPage })));
const ServerSettingsPage     = lazy(() => import("./pages/ServerSettingsPage")                         .then(m => ({ default: m.ServerSettingsPage })));
const ProjectSettingsPage    = lazy(() => import("./pages/ProjectSettingsPage")                        .then(m => ({ default: m.ProjectSettingsPage })));

import { useUIStore } from "./store/uiStore";
import { routes } from "./utils/routes";
import { ProjectScope, ToLastProject, WithProjectParam } from "./components/App/ProjectScope";
import "./App.styles.css";

// ── Route helpers ─────────────────────────────────────────────────────────────

function WorkspaceShellWrapper() {
  const { selectedSource } = useWorkspaceSelection();
  if (!selectedSource) return null;
  return <Outlet />;
}

// Reads the projects itself so the router stays static: subscribing in App and
// closing `projects` into the route element would recreate the router (and
// re-render the whole tree) on every project change.
function ProjectsListRoute() {
  const { projects, isLoading, error, refetch } = useProjectList();
  // The dashboard names the workspace it is showing; it was never passed, so
  // the header always fell back to a generic line.
  const { selectedSource } = useWorkspaceSelection();
  return (
    <ProjectsList
      workspacePath={selectedSource ?? undefined}
      projects={projects}
      loading={isLoading}
      error={error}
      onRetry={refetch}
    />
  );
}

// Runs and Schedules are one rail section: one header, two tabs.
function ProjectRunsRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return (
    <ExecutionHistoryPage
      projectId={projectId}
      header={{
        title: "Runs",
        tabs: <RunsTabs projectId={projectId} current="history" />,
      }}
    />
  );
}

function ProjectSchedulesRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return (
    <SchedulesPage
      projectId={projectId}
      header={{
        title: "Runs",
        tabs: <RunsTabs projectId={projectId} current="schedules" />,
      }}
    />
  );
}

function ProjectReliabilityRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return (
    <SentinelPage
      projectId={projectId}
      header={{
        title: "Runs",
        tabs: <RunsTabs projectId={projectId} current="reliability" />,
      }}
    />
  );
}

function ProjectCertificatesRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return (
    <CertificatesPage
      projectId={projectId}
      header={{ title: "Runs", tabs: <RunsTabs projectId={projectId} current="certificates" /> }}
    />
  );
}

function ProjectQualityRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return (
    <WithProjectParam>
      <QualityPage header={{ title: "Quality", tabs: <QualityTabs projectId={projectId} current="overview" /> }} />
    </WithProjectParam>
  );
}

function ProjectIntentsRoute() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  return <IntentsPage header={{ title: "Quality", tabs: <QualityTabs projectId={projectId} current="intents" /> }} />;
}

/** An old address inside a project, sent to where that page lives now (query kept). */
function MovedTo({ to }: { to: (projectId: string) => string }) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const { search } = useLocation();
  const target = to(projectId);
  const joiner = target.includes("?") ? "&" : "?";
  return <Navigate to={search ? `${target}${joiner}${search.slice(1)}` : target} replace />;
}

// ── Main content shell ────────────────────────────────────────────────────────

export function AppContent() {
  const { isLoading: workspaceLoading } = useWorkspaceSelection();
  const theme = useUIStore(s => s.theme);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const { toasts, dismiss } = useToastStack();

  useExecutionNotifications();
  useDocumentTitle();

  useEffect(() => { initializeErrorHandling(); }, []);


  if (workspaceLoading) return <ShellLoader />;

  return (
    <>
      <div className="ducta-app-root">
        <UnauthorizedRedirect />
        <Suspense fallback={<PageLoader />}>
          <Outlet />
        </Suspense>
      </div>
      <ToastContainer toasts={toasts} onDismiss={dismiss} />
    </>
  );
}

// ── Error fallback for React Router ──────────────────────────────────────────
function ErrorFallback() {
  return (
    <div className="app__s1">
      <div className="app__s2">
        <h1 className="app__s3">Unexpected application error</h1>
        <p className="app__s4">Check the browser console for detailed error information.</p>
        <button onClick={() => globalThis.location.reload()} className="app__s5">Reload</button>
      </div>
    </div>
  );
}

// ── App (QueryClient + Router) ────────────────────────────────────────────────

export default function App() {
  const [queryClient] = useState(() =>
    new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 2 * 60 * 1000 } } })
  );

  const router = useMemo(() => createBrowserRouter([
    {
      path: "/",
      element: <AppContent />,
      errorElement: <ErrorFallback />,
      children: [
        { index: true, element: <RootRedirect /> },
        { path: "login", element: <LoginPage />, handle: { breadcrumb: () => "Sign in" } },
        {
          element: <ProtectedRoute><Outlet /></ProtectedRoute>,
          children: [
            { path: "setup", element: <ConnectWorkspaceForm />, handle: { breadcrumb: () => "Setup" } },
            // No workspace/project required — someone verifying a certificate
            // handed to them directly may not have one selected yet.
            { path: "verify-certificate", element: <VerifyCertificatePage />, handle: { breadcrumb: () => "Verify a Certificate" } },
            {
              element: <RequireWorkspace />,
              children: [
                {
                  path: "projects",
                  handle: { breadcrumb: () => "Projects" },
                  element: <ProjectsListRoute />,
                },
                { path: "ai/new", handle: { breadcrumb: () => "New project with AI" }, element: <NewAIProject /> },
                {
                  path: "p/:projectId",
                  element: <ProjectScope />,
                  children: [
                    // One address per view: the project's home is its pipelines.
                    { index: true, element: <Navigate to="pipelines" replace /> },
                    { path: "build", handle: { breadcrumb: () => "Build" }, element: <BuilderPage /> },
                    { path: "build/:goalId", handle: { breadcrumb: () => "Build" }, element: <BuilderPage /> },
                    { path: "analysis", handle: { breadcrumb: () => "Analysis" }, element: <AnalysisPage /> },
                    { path: "analysis/:tab", handle: { breadcrumb: () => "Analysis" }, element: <AnalysisPage /> },
                    { path: "pipelines", handle: { breadcrumb: () => "Pipelines" }, element: <ProjectPage /> },
                    { path: "pipelines/:pipelineId", handle: { breadcrumb: (d: any) => d?.params?.pipelineId ?? "Pipeline", hideTrail: true }, element: <PipelinePage /> },
                    { path: "datasets/:dataset", handle: { breadcrumb: (d: any) => `Dataset: ${d?.params?.dataset}` }, element: <DatasetPage /> },
                    { path: "code/*", handle: { breadcrumb: () => "Code", hideTrail: true }, element: <CodePage /> },
                    { path: "runs", handle: { breadcrumb: () => "Runs" }, element: <ProjectRunsRoute /> },
                    { path: "streams/:runId", handle: { breadcrumb: (d: any) => `Stream ${d?.params?.runId?.slice(0, 8)}`, hideTrail: true }, element: <StreamPage /> },
                    { path: "runs/:runId", handle: { breadcrumb: (d: any) => `Run ${d?.params?.runId?.slice(0, 8)}`, hideTrail: true }, element: <RunPage /> },
                    { path: "data", element: <MovedTo to={(id) => routes.data(id)} /> },
                    { path: "data/:tab", handle: { breadcrumb: () => "Data" }, element: <DataPage /> },
                    { path: "ai", element: <MovedTo to={(id) => routes.ai(id)} /> },
                    // Ask moved to Analysis; the AI model's settings to the server's.
                    { path: "ai/ask", element: <MovedTo to={(id) => routes.analysis(id, "ask")} /> },
                    { path: "ai/settings", element: <Navigate to={routes.serverSettings("ai")} replace /> },
                    { path: "ai/:tab", handle: { breadcrumb: () => "AI" }, element: <AIPage /> },
                    { path: "ask", element: <MovedTo to={(id) => routes.analysis(id, "ask")} /> },
                    { path: "runs/certificates", handle: { breadcrumb: () => "Runs" }, element: <ProjectCertificatesRoute /> },
                    { path: "quality", handle: { breadcrumb: () => "Quality" }, element: <ProjectQualityRoute /> },
                    { path: "quality/intents", handle: { breadcrumb: () => "Quality" }, element: <ProjectIntentsRoute /> },
                    // Addresses from before DATA, Runs › Certificates and Quality › Intents.
                    { path: "sources", element: <MovedTo to={(id) => routes.data(id, "sources")} /> },
                    { path: "understand", element: <UnderstandRedirect /> },
                    { path: "connections", element: <MovedTo to={(id) => routes.data(id, "connections")} /> },
                    { path: "intents", element: <MovedTo to={(id) => routes.intents(id)} /> },
                    { path: "certificates", element: <MovedTo to={(id) => routes.certificates(id)} /> },
                    { path: "models", handle: { breadcrumb: () => "Models" }, element: <WithProjectParam><MLOpsPage /></WithProjectParam> },
                    { path: "schedules", handle: { breadcrumb: () => "Runs" }, element: <ProjectSchedulesRoute /> },
                    { path: "reliability", handle: { breadcrumb: () => "Runs" }, element: <ProjectReliabilityRoute /> },
                    { path: "settings", handle: { breadcrumb: () => "Settings" }, element: <ProjectSettingsPage /> },
                    { path: "settings/ai", element: <Navigate to={routes.serverSettings("ai")} replace /> },
                    { path: "settings/about", element: <Navigate to={routes.serverSettings("about")} replace /> },
                    { path: "settings/:tab", handle: { breadcrumb: () => "Settings" }, element: <ProjectSettingsPage /> },
                  ],
                },
                {
                  path: "workspace",
                  element: <WorkspaceShellWrapper />,
                  children: [
                    { path: "executions", element: <ExecutionHistoryPage />, handle: { breadcrumb: () => "All runs" } },
                    { path: "certificates", element: <CertificatesPage />, handle: { breadcrumb: () => "Certificates" } },
                    { path: "certificates/:projectId/:runId", element: <CertificateDetailPage />, handle: { breadcrumb: (d: any) => `Certificate ${d?.params?.runId?.slice(0, 8)}` } },
                    // Workspace-wide copies of project sections: old links land in the last project's.
                    { path: "quality", element: <ToLastProject to={(id) => routes.section(id, "quality")} fallback={<QualityPage />} />, handle: { breadcrumb: () => "Quality" } },
                    { path: "ingestion", element: <ToLastProject to={(id) => routes.data(id, "connections")} fallback={<IngestionPage />} />, handle: { breadcrumb: () => "Ingestion connections" } },
                    { path: "git", element: <GitPage />, handle: { breadcrumb: () => "Git" } },
                    { path: "settings", element: <Navigate to={routes.serverSettings()} replace /> },
                    { path: "settings/:tab", element: <ServerSettingsPage />, handle: { breadcrumb: () => "Server settings" } },
                    { path: "mlops", element: <ToLastProject to={(id) => routes.section(id, "models")} fallback={<MLOpsPage />} />, handle: { breadcrumb: () => "Models" } },
                    { path: "schedules", element: <ToLastProject to={(id) => routes.section(id, "schedules")} fallback={<SchedulesPage />} />, handle: { breadcrumb: () => "Schedules" } },
                    { path: "reliability", element: <ToLastProject to={(id) => routes.section(id, "reliability")} fallback={<SentinelPage />} />, handle: { breadcrumb: () => "Reliability" } },
                  ],
                },
                { path: "*", element: <Navigate to="/" replace /> },
              ],
            },
          ],
        },
      ],
    },
  ]), []);

  return (
    <QueryClientProvider client={queryClient}>
      <ErrorBoundary>
        <RouterProvider router={router} />
      </ErrorBoundary>
      {import.meta.env.DEV && <ReactQueryDevtools initialIsOpen={false} />}
      <PerfMonitor />
    </QueryClientProvider>
  );
}
