import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { IconBrain } from "@tabler/icons-react";
import { EmptyState } from "../../components/ui/EmptyState";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { routes } from "../../utils/routes";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { Tabs, TabPanel, type TabItem } from "../../components/ui/Tabs";
import { EnvHint } from "../../components/Shell/EnvHint";
import { useSourceStore } from "../../store/workspace";
import { useMlPipelineOptions } from "./shared";
import { useExecutionList } from "../../api/queries";
import { ExperimentsTab } from "./ExperimentsTab";
import { ModelRegistryTab } from "./ModelRegistryTab";

type Tab = "experiments" | "models";

const TABS: ReadonlyArray<TabItem<Tab>> = [
  {
    id: "experiments",
    label: "Experiments",
    hint: "Tracked runs, their parameters and metrics",
  },
  {
    id: "models",
    label: "Model registry",
    hint: "Registered models and their versions",
  },
];

export function MLOpsPage() {
  const [activeTab, setActiveTab] = useState<Tab>("experiments");
  const [searchParams, setSearchParams] = useSearchParams();
  const { projectId: routeProject } = useParams<{ projectId?: string }>();
  const activeEnv = useSourceStore((st) => st.activeEnv) || "base";

  const { data: allPipelineOptions, isLoading: pipelinesLoading } = useMlPipelineOptions();
  // Under a project, only its ML pipelines; until another is picked the one
  // that ran last is shown, so the page never opens on an empty "pick one"
  // state — nor on an alphabetical first pick that has never run.
  const pipelineOptions = useMemo(
    () => (allPipelineOptions ?? []).filter((p) => !routeProject || p.projectId === routeProject),
    [allPipelineOptions, routeProject],
  );
  const { data: recentRuns } = useExecutionList({ project_id: routeProject, limit: 100 });
  const lastRanPipeline = useMemo(() => {
    const names = new Set(pipelineOptions.map((p) => p.pipelineName));
    return ((recentRuns?.executions ?? []) as { pipeline_name?: string }[]).find(
      (r) => r.pipeline_name && names.has(r.pipeline_name),
    )?.pipeline_name;
  }, [recentRuns, pipelineOptions]);
  const env = searchParams.get("env") ?? activeEnv;
  const pipeline = searchParams.get("pipeline") ?? lastRanPipeline ?? pipelineOptions[0]?.pipelineName ?? "";
  const project =
    searchParams.get("project") ??
    pipelineOptions.find((p) => p.pipelineName === pipeline)?.projectId ??
    routeProject ??
    "";

  const handlePipelineChange = (value: string) => {
    const next = new URLSearchParams(searchParams);
    const opt = pipelineOptions.find((p) => p.pipelineName === value);
    if (value && opt) {
      next.set("pipeline", value);
      next.set("project", opt.projectId);
    } else {
      next.delete("pipeline");
      next.delete("project");
    }
    setSearchParams(next, { replace: true });
  };

  const navigate = useNavigate();
  if (!pipelinesLoading && pipelineOptions.length === 0) {
    return (
      <PageContainer>
        <PageHeader title="Models" description="Experiments and the model registry of this project's ML pipelines." />
        <EmptyState
          icon={IconBrain}
          title="No ML pipelines yet"
          description="An ML pipeline trains a model against a baseline and evaluates it. Its experiments and registered models appear here."
          action={
            routeProject ? (
              <PermittedButton
                permission="pipeline.write"
                variant="primary"
                onClick={() => navigate(routes.build(routeProject, undefined, { start: "ml" }))}
              >
                Train an ML model
              </PermittedButton>
            ) : undefined
          }
        />
      </PageContainer>
    );
  }

  return (
    <PageContainer>
      <PageHeader
        title="Models"
        actions={
          <Select
            size="md"
            fullWidth={false}
            value={pipeline}
            onChange={(e) => handlePipelineChange(e.target.value)}
            aria-label="ML pipeline"
            containerClassName="mlops-pipeline-select"
          >
            <option value="">{pipelinesLoading ? "Loading pipelines…" : "Select a pipeline…"}</option>
            {pipelineOptions.map((p) => (
              <option key={`${p.projectId}/${p.pipelineName}`} value={p.pipelineName}>
                {routeProject ? p.pipelineName : `${p.projectName} / ${p.pipelineName}`}
              </option>
            ))}
          </Select>
        }
        tabs={<Tabs items={TABS} value={activeTab} onChange={setActiveTab} label="Models view" />}
      />

      {project && <EnvHint projectId={project} />}
      <TabPanel id={activeTab}>
        {activeTab === "experiments" && (
          <ExperimentsTab env={env || undefined} pipeline={pipeline || undefined} project={project || undefined} />
        )}
        {activeTab === "models" && (
          <ModelRegistryTab env={env || undefined} pipeline={pipeline || undefined} project={project || undefined} />
        )}
      </TabPanel>
    </PageContainer>
  );
}
