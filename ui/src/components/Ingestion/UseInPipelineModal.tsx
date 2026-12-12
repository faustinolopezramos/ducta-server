import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Modal } from "../ui/Modal";
import { Button } from "../ui/Button";
import { colors } from "../../theme/tokens";
import { toastStore } from "../../hooks/useModalStack";
import { useServerProjects, useServerProjectPipelines } from "../../api/queries";
import { useUpdateNode, useUpdatePipeline, apiErrorMessage } from "../../api/mutations";
import { IconPlus } from "@tabler/icons-react";
import { routes } from "../../utils/routes";
import "./UseInPipelineModal.styles.css";

const NODE_NAME_RE = /^[A-Za-z_][A-Za-z0-9_-]*$/;

/**
 * Create a declarative `type: ingestion` node from a saved connection and
 * attach it to a pipeline — no Python required. This is the UI counterpart of
 * the core's declarative ingestion nodes (source + table/query).
 */
export function UseInPipelineModal({
  connectionName,
  onClose,
}: {
  connectionName: string;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const [projectId, setProjectId] = useState("");
  const [pipelineName, setPipelineName] = useState("");
  const [nodeName, setNodeName] = useState(`ingest_${connectionName}`.replace(/[^A-Za-z0-9_-]/g, "_"));
  const [mode, setMode] = useState<"table" | "query">("table");
  const [table, setTable] = useState("");
  const [where, setWhere] = useState("");
  const [query, setQuery] = useState("");
  const [saving, setSaving] = useState(false);

  const { data: projectsData, isLoading: projectsLoading } = useServerProjects();
  const { data: pipelinesData, isLoading: pipelinesLoading } = useServerProjectPipelines(projectId);
  const { mutateAsync: updateNode } = useUpdateNode();
  const { mutateAsync: updatePipeline } = useUpdatePipeline();

  const projects = projectsData?.projects ?? [];
  const pipelineNames = useMemo(
    () => Object.keys(pipelinesData?.pipelines ?? {}).sort(),
    [pipelinesData]
  );
  const pipelineSpec = pipelinesData?.pipelines?.[pipelineName];

  const nameError =
    nodeName && !NODE_NAME_RE.test(nodeName)
      ? "Must start with a letter or _, using only letters, numbers, - or _."
      : undefined;
  const sourceReady = mode === "table" ? Boolean(table.trim()) : Boolean(query.trim());
  const canCreate = Boolean(projectId && pipelineName && nodeName && !nameError && sourceReady && !saving);

  const handleCreate = async () => {
    setSaving(true);
    try {
      const spec: Record<string, unknown> = {
        type: "ingestion",
        source: connectionName,
        description: `Ingest from '${connectionName}' (${mode})`,
      };
      if (mode === "table") {
        spec.table = table.trim();
        if (where.trim()) spec.where = where.trim();
      } else {
        spec.query = query.trim();
      }

      await updateNode({ name: nodeName, spec, pipeline: pipelineName });
      const currentNodes: string[] = Array.isArray(pipelineSpec?.nodes) ? pipelineSpec.nodes : [];
      if (!currentNodes.includes(nodeName)) {
        await updatePipeline({
          projectId,
          name: pipelineName,
          spec: { ...(pipelineSpec ?? {}), nodes: [...currentNodes, nodeName] },
        });
      }
      toastStore
        .getState()
        .show(`Ingestion node "${nodeName}" added to pipeline "${pipelineName}"`, "success");
      onClose();
      navigate(routes.pipeline(projectId, pipelineName));
    } catch (e) {
      toastStore.getState().show(apiErrorMessage(e, "Failed to create ingestion node"), "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title={`Use '${connectionName}' in a pipeline`} onClose={onClose} width={560}>
      <div className="use-in-pipeline-modal__s1">
        <p className="use-in-pipeline-modal__s2">
          Creates a declarative <code>type: ingestion</code> node. Ducta handles the JDBC
          connection and the Spark read, so no Python is needed. Wire its <code>output</code> dataset
          later from the node's I/O tab if you want the result persisted.
        </p>

        <div className="use-in-pipeline-modal__s3">
          <div>
            <span className="use-in-pipeline-modal__s9">Project</span>
            <select
              className="use-in-pipeline-modal__s10"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPipelineName("");
              }}
              disabled={projectsLoading}
            >
              <option value="">{projectsLoading ? "Loading…" : "Select project…"}</option>
              {projects.map((p: { id: string; name?: string }) => (
                <option key={p.id} value={p.id}>
                  {p.name ?? p.id}
                </option>
              ))}
            </select>
          </div>
          <div>
            <span className="use-in-pipeline-modal__s9">Pipeline</span>
            <select
              className="use-in-pipeline-modal__s10"
              value={pipelineName}
              onChange={(e) => setPipelineName(e.target.value)}
              disabled={!projectId || pipelinesLoading}
            >
              <option value="">
                {!projectId ? "Pick a project first" : pipelinesLoading ? "Loading…" : "Select pipeline…"}
              </option>
              {pipelineNames.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <span className="use-in-pipeline-modal__s9">Node name</span>
          <input className="use-in-pipeline-modal__s10" value={nodeName} onChange={(e) => setNodeName(e.target.value)} />
          {nameError && (
            <span className="use-in-pipeline-modal__s4">{nameError}</span>
          )}
        </div>

        <div>
          <span className="use-in-pipeline-modal__s9">Read from</span>
          <div className="use-in-pipeline-modal__s5">
            {(["table", "query"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className="use-in-pipeline-modal__s8" style={{ border: `1px solid ${mode === m ? colors.accent : colors.border}`, background: mode === m ? `${colors.accent}12` : "transparent", color: mode === m ? colors.accent : colors.textMuted, fontWeight: mode === m ? 600 : 400 }}
              >
                {m === "table" ? "Table" : "SQL query"}
              </button>
            ))}
          </div>

          {mode === "table" ? (
            <div className="use-in-pipeline-modal__s6">
              <input
                className="use-in-pipeline-modal__s10"
                value={table}
                onChange={(e) => setTable(e.target.value)}
                placeholder="schema.table_name"
              />
              <input
                className="use-in-pipeline-modal__s10"
                value={where}
                onChange={(e) => setWhere(e.target.value)}
                placeholder="WHERE filter (optional), e.g. country = 'US'"
              />
            </div>
          ) : (
            <textarea
              className="use-in-pipeline-modal__s11"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="SELECT id, amount FROM sales WHERE created_at >= '2026-01-01'"
            />
          )}
        </div>

        <div className="use-in-pipeline-modal__s7">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={handleCreate}
            disabled={!canCreate}
            leftIcon={<IconPlus size={15} />}
          >
            {saving ? "Creating…" : "Create node"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
