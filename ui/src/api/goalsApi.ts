/**
 * Goals: a person's request carried through the journey by DUCTA's agents
 * (`ducta_server.server.routes.goals`, ADR 0006/0007). The Director works in the
 * background; a goal's timeline is polled while the agents run.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { executionClient } from "./client";

export type GoalState =
  | "new" | "explored" | "intent_drafted" | "intent_accepted" | "designed" | "configured"
  | "reviewed" | "approved" | "ran" | "run_failed" | "diagnosed" | "validated"
  | "validation_failed" | "done" | "stopped";

export interface Goal {
  id: string;
  project_id: string;
  request: string;
  env: string;
  state: GoalState;
  note: string;
  person: { id?: string; username?: string };
  budget: Record<string, number>;
  usage: { tasks: number; model_calls: number; tokens: number; seconds: number };
  created_at: string;
  updated_at: string;
}

export interface GoalTask {
  id: string;
  move: string;
  specialist: string;
  attempt: number;
  outcome: string;
  code_audit: { ok?: boolean; problems?: string[] };
  director_review: { ok?: boolean; reasons?: string[]; by?: string };
  feedback: string[];
  model?: string | null;
  model_calls: number;
  tokens: number;
  error: string;
  started_at: string;
  duration_ms: number;
}

export interface GoalArtifact {
  id: string;
  kind: string;
  body: Record<string, any>;
  sha: string;
  task_id?: string | null;
  created_at: string;
}

export interface GoalDecision {
  id: string;
  gate: string;
  decision: "approved" | "rejected";
  person: { username?: string };
  note: string;
  created_at: string;
}

export interface GoalStatus {
  goal: Goal;
  waiting_for: { gate: string; question: string; permission: string } | null;
  next_moves: string[];
  tasks: GoalTask[];
  artifacts: GoalArtifact[];
  decisions: GoalDecision[];
  running: boolean;
}

export interface StagePreview {
  input: { name: string; columns: string[]; rows: Record<string, unknown>[]; total: number };
  steps: { sentence: string; columns?: string[]; rows?: Record<string, unknown>[]; total?: number; error?: string }[];
}

/** The result wanted, computed on the project's rows before it is approved. */
export interface GoalTry {
  ok: boolean;
  /** Why it could not be computed. */
  reason?: string;
  columns?: string[];
  rows?: Record<string, unknown>[];
  total?: number;
  sources?: { dataset: string; rows: number; total: number }[];
  /** A source was larger than what is read: the figures are partial. */
  sampled?: boolean;
  steps?: string[];
  assumptions?: string[];
  concerns?: string[];
}

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/goals`;
const keys = {
  list: (p: string) => ["goals", p] as const,
  one: (p: string, g: string) => ["goals", p, g] as const,
};

export const useGoals = (projectId: string) =>
  useQuery<Goal[]>({
    queryKey: keys.list(projectId),
    queryFn: async () => (await executionClient.get(base(projectId))).data,
    enabled: !!projectId,
  });

export const useGoal = (projectId: string, goalId: string | null) =>
  useQuery<GoalStatus>({
    queryKey: keys.one(projectId, goalId ?? ""),
    queryFn: async () => (await executionClient.get(`${base(projectId)}/${encodeURIComponent(goalId ?? "")}`)).data,
    enabled: !!projectId && !!goalId,
    // While the agents work, the timeline moves: poll.
    refetchInterval: (query) => (query.state.data?.running ? 1500 : false),
  });

export const useStartGoal = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { request: string; env?: string }) =>
      (await executionClient.post<Goal>(base(projectId), { request: vars.request, env: vars.env ?? "dev" })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.list(projectId) }),
  });
};

export const useAdvanceGoal = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (goalId: string) =>
      (await executionClient.post(`${base(projectId)}/${encodeURIComponent(goalId)}/advance`)).data,
    onSettled: (_d, _e, goalId) => qc.invalidateQueries({ queryKey: keys.one(projectId, goalId) }),
  });
};

export const useDecideGate = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { goalId: string; gate: string; decision: "approved" | "rejected"; note?: string }) =>
      (await executionClient.post(
        `${base(projectId)}/${encodeURIComponent(vars.goalId)}/gates/${encodeURIComponent(vars.gate)}`,
        { decision: vars.decision, note: vars.note ?? "" },
      )).data,
    onSettled: (_d, _e, vars) => qc.invalidateQueries({ queryKey: keys.one(projectId, vars.goalId) }),
  });
};

export const useTryGoal = (projectId: string) =>
  useMutation({
    mutationFn: async (goalId: string) =>
      (await executionClient.post<GoalTry>(`${base(projectId)}/${encodeURIComponent(goalId)}/try`, {})).data,
  });

export const useStopGoal = (projectId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (goalId: string) =>
      (await executionClient.post(`${base(projectId)}/${encodeURIComponent(goalId)}/stop`)).data,
    onSettled: (_d, _e, goalId) => qc.invalidateQueries({ queryKey: keys.one(projectId, goalId) }),
  });
};

export const useStagePreview = (projectId: string, inputs: Record<string, string> | null, steps: unknown[], env = "dev") =>
  useQuery<StagePreview>({
    queryKey: ["stage-preview", projectId, inputs, steps, env],
    queryFn: async () =>
      (await executionClient.post(`/projects/${encodeURIComponent(projectId)}/stages/preview`, { inputs, steps, env })).data,
    enabled: !!projectId && !!inputs && Object.keys(inputs).length > 0,
    retry: false,
  });
