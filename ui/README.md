# ducta-server web app

> **The web front-end of ducta-server** — a React + TypeScript single-page app for building, running, certifying and analysing Ducta projects. It talks to the server (`ducta_server.server`, [docs/server.rst](../docs/server.rst)) over REST + WebSocket and is served by that same server, on the same origin.

## At a glance

| | |
|---|---|
| **Purpose** | Visual workspace: build pipelines, edit config/code, run and observe executions |
| **Layer** | Interface (web front-end) |
| **Stack** | React 19 · TypeScript 5 · Vite 7 · React Router 7 · TanStack Query · Zustand · Zod |
| **Depends on** | [`ducta_server.server`](../docs/server.rst) over REST + WebSocket |
| **Used by** | End users (browser); built to `../src/ducta_server/server/ui_dist/` and served by the API (shipped in the `ducta-server` wheel) |
| **Key entry points** | `main.tsx` / `App.tsx`, `npm run dev`, `npm run build`, `ducta-server ui` |

## Where it fits

```mermaid
flowchart TD
    ui["ui · web app (this folder)"] -->|REST /api/* · WebSocket /api/ws/*| server["ducta_server.server · FastAPI"]
    server --> domain["ducta_server: ai · agents · intent · connect · understand · analyst · trust"]
    domain --> engine["ducta_server.engine · the adapter"]
    engine --> ducta["import ducta · the engine"]
    server -. serves the build .-> ui
    style ui fill:#4f46e5,stroke:#312e81,color:#fff
```

---

## 1. Overview

### For Non-Technical Users
The web app is the **app you actually click around in**. It lets you open a project, see your pipelines as a diagram, edit configuration and node code, launch runs and watch their logs stream in live, review data-quality results, and manage models — all in the browser, without touching a terminal.

It is laid out like a code editor: an explorer on the left, the canvas or an editor in the middle, an inspector on the right, a bottom panel for logs and problems, and a status bar with the branch, uncommitted changes and what the page reports. The header holds the workspace, the environment everything runs and resolves against, and your account. Saving writes the files but does **not** commit them — you review and commit from the Changes panel when you are ready.

### For Technical Users
The web app is the presentation layer, implementing:
*   **Two work modes** (`hooks/useWorkMode.ts`, a preference in `uiStore`): **Builder**, the guided journey (`pages/BuilderPage`: sources → result wanted → design → run → certify) with no code, Git or YAML on screen; and **Engineering**, with the canvas, the editors, Git and the debugger. Someone without `pipeline.write` always gets Builder. It is a view, not a permission: the server checks every request.
*   **Words in catalogues**: the text of the newer areas (Builder, CONNECT, UNDERSTAND, the analyst, analysis) is kept in `i18n/*.en.ts`, one catalogue per area, ready for translation.
*   **App shell & routing**: React Router v7 (`createBrowserRouter`) with lazy-loaded pages, protected routes, workspace gating, breadcrumbs, and a top-level error boundary (`App.tsx`).
*   **Server state**: TanStack **React Query** for fetching/caching, with typed hooks over an Axios client (`api/`).
*   **Resilient API client**: shared Axios interceptors inject the auth token and per-request `source`, refresh JWTs with a queued single-flight guard, retry transient errors (429/timeout) with exponential backoff, and log out on unrecoverable 401s (`api/client.ts`).
*   **Client state**: **Zustand** stores for client-only state — auth, workspace selection, the canvas builder (with undo/redo), logs and UI preferences (`store/`). Server data (projects, pipelines, nodes) lives only in the React Query cache; see `hooks/useProjects.ts` and `api/queryKeys.ts`.
*   **Shell**: explorer (`components/Explorer`), command menu on ⌘K/Ctrl+K (`components/Shell/CommandMenu.tsx`), ⌘B toggles the explorer and ⌘J the bottom panel, a single environment switcher for the whole app (`EnvSwitcher.tsx`) and a status bar.
*   **Canvas & inspector**: React Flow (`@xyflow/react`) canvas with filters and grouping (`components/Pipeline`); the inspector (`components/Pipeline/Focus`) shows the selected node or dataset — its effective config per environment, data preview, quality, runs, tests (incl. snapshot tests) and connection.
*   **Editing**: Monaco for node code and config, with `monaco-yaml` + the project's JSON Schema for YAML, Ducta-aware completions and YAML navigation (`components/Editor`). Python gets **Ruff** in a Web Worker (`@astral-sh/ruff-wasm-web`, `workers/ruff.worker.ts`) and, when the server has one, a **language server** over `/api/ws/projects/{id}/lsp` (`components/Editor/lsp`). Forms validate with **Zod**; `yaml`/`js-yaml` handle config round-tripping.
*   **Problems, changes, comments, debugging**: a Problems panel with file:line and, where the server knows one, a fix (`components/Problems`); the Changes panel to review diffs and commit (`components/Git`); comment threads on nodes and files (`components/Comments`); a debugger with breakpoints over DAP on `/api/ws/projects/{id}/debug` (`components/Debug`).
*   **Live execution**: WebSocket log streaming, virtualized log lists (`react-virtuoso`), and Web Workers for off-main-thread work (`workers/`).
*   **API types**: written by hand next to each call in `api/` (`queries/`, `mutations/`, `*Api.ts`). `npm run spec:generate` dumps the server's `openapi.json` (via `scripts/dump_openapi.py`) to compare against; nothing is generated from it.
*   **Quality tooling**: Storybook, Vitest + Testing Library, ESLint, and `ts-prune`.

### Tech stack
React 19 · TypeScript 5 · Vite 7 · React Router 7 · TanStack Query 5 · Zustand 5 · Zod 4 · Axios · React Flow · Monaco (+ monaco-yaml) · Ruff WASM · Vitest · Storybook.

---

## 2. Configuration

The app is configured at build/dev time via Vite env variables and the API-served bundle.

*   **`VITE_API_URL`** (default `/api`): base URL of the ducta-server API. In production the UI is served from the same origin as the API, so the relative default works; point it elsewhere for a split deployment.
*   **Auth token**: stored client-side and attached as `Authorization: Bearer <token>`; refreshed automatically on 401.
*   **`source`**: the active project source (local path or Git URL) is read from storage and injected as a request param on every call, so the same UI drives many projects.
*   **Vite configs**: `vite.config.ts` (dev/app build), `vite.config.bundle.ts` (single-file bundle for embedding), `vitest.config.ts` (tests).

Build output goes to `../src/ducta_server/server/ui_dist/`, which the API serves as a static SPA (with a path-contained fallback to `index.html`).

---

## 3. Development

```bash
cd ui
npm install

# Dev server (proxies /api to the backend)
npm run dev

# Type-check + production build -> ../src/ducta_server/server/ui_dist/
npm run build
npm run preview            # serve the built bundle locally

# Point the UI at a remote API
VITE_API_URL="https://ducta.example.com/api" npm run build
```

### Quality & tests
```bash
npm run test               # Vitest (watch)
npm run test:run           # Vitest (CI, single run)
npm run storybook          # component explorer on :6006
npm run ui:quality         # project quality gate
npm run lint               # ESLint
npm run spec:generate      # write the API's openapi.json (reference only)
```

Served together with the backend: `ducta-server server start --port 8000` (or `ducta-server ui`) serves the built UI alongside the API on one origin. `npm run build` must run first: the `ducta-server` wheel packages what it wrote.

### Wording
Most UI text lives in the components, so these rules keep it consistent:
- One word per thing: **run** (never "execution" on screen), **node**, **dataset**, **bottom panel**, and the panels by name: **Changes**, **Problems**, **Runs**.
- Sentence case for titles, buttons and labels ("Run pipeline", "New schedule"). Product and agent names keep their capitals: Ducta, Sentinel, Architect.
- No em dash (—) as a pause. Use a colon for a label and its detail, parentheses for an aside, a period for a second sentence, and `·` between compact facts. A lone `—` in an empty table cell is fine.
- "Could not", not "Couldn't". US spelling (analyze, initialize).
- An empty or error state says what happened and what to do next ("No run matches these filters. Clear the filters above to see every run."), not "Try again" alone.
- Name the mechanism instead of praising it: "Ducta only reads: it never changes your data".

---

## 4. Code Quickstart

### Fetch server state with a typed query hook
```tsx
import { useQuery } from "@tanstack/react-query";
import client from "../api/client";

function usePipelines(env: string) {
  return useQuery({
    queryKey: ["configs", env],
    queryFn: async () => (await client.get(`/configs/${env}`)).data,
  });
}
```

### Read server data, then change it with a mutation
Server data (projects, pipelines, nodes…) lives only in the React Query cache —
never copy it into a Zustand store. Derive views with `useMemo`, write through a
mutation, and let the mutation's invalidation refetch. Build keys with `qk`
(`api/queryKeys.ts`), never inline.
```tsx
import { useProjectList } from "../hooks/useProjects";
import { useDeleteServerProject } from "../api/queries";

function ProjectNames() {
  const { projects } = useProjectList();
  const deleteProject = useDeleteServerProject(); // invalidates qk.projects.all()
  return projects.map((p) => (
    <button key={p.id} onClick={() => deleteProject.mutate({ projectId: p.id })}>{p.name}</button>
  ));
}
```

Zustand is for client-only state: UI preferences (`uiStore`), the canvas edit
history (`builderStore`), live logs (`logsStore`), editor problems (`problemsStore`),
the auth session.

### Call the long-timeout execution client
```tsx
import { executionClient } from "../api/client";

async function runPipeline(projectId: string, name: string, env: string) {
  const { data } = await executionClient.post(
    `/projects/${projectId}/pipelines/${name}/execute`,
    { env },
  );
  return data.id;
}
```

### Stream execution logs over WebSocket
```ts
const ws = new WebSocket(`ws://localhost:8000/api/ws/logs/${executionId}`);
ws.onmessage = (event) => appendLog(JSON.parse(event.data));
```
