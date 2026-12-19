import { useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { apiErrorMessage, useCreatePipeline } from "../../api/mutations";
import { usePipelineOps } from "../../api/mutations/pipelineOps";
import { useServerProjectPipelines } from "../../api/queries/projectPipelines";
import { useProjectDatasets } from "../../api/queries/datasets";
import { useCreateFunction } from "../Pipeline/functionStub";
import { aliasFor, nodeNameError, outputNameError, plainServerError, proposalFor, runError } from "../../pages/PipelinePage/canvasEdits";
import { useWorkMode } from "../../hooks/useWorkMode";
import { toastStore } from "../../hooks/useModalStack";
import { routes } from "../../utils/routes";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Modal } from "../ui/Modal";
import { SegmentedControl } from "../ui/SegmentedControl";
import "./sources.css";

const PIPELINE_NAME_RE = /^[a-zA-Z][a-zA-Z0-9_.-]*$/;

/** The node names of every pipeline: names, objects with a name, or a mapping by name. */
export function nodeNamesOf(pipelines: Record<string, { nodes?: unknown }> | undefined): string[] {
  const out: string[] = [];
  for (const spec of Object.values(pipelines ?? {})) {
    const nodes = spec?.nodes;
    if (Array.isArray(nodes)) {
      for (const n of nodes) {
        if (typeof n === "string") out.push(n);
        else if (n && typeof n === "object" && "name" in n) out.push(String((n as { name: unknown }).name));
      }
    } else if (nodes && typeof nodes === "object") {
      out.push(...Object.keys(nodes));
    }
  }
  return out;
}

/**
 * From data to a pipeline in one step: a node that reads the dataset and
 * writes a cleaned copy, in a new pipeline or an existing one. The function
 * it runs is created too, returning its input unchanged, so the node runs
 * right away and the person writes the step from there.
 */
export { proposalFor };

export function UseInPipelineDialog({
  projectId,
  datasets,
  pipelineName,
  onClose,
}: {
  projectId: string;
  /** What it can read; the first is chosen. */
  datasets: string[];
  /** The name of the new pipeline, when it was already chosen (New pipeline). */
  pipelineName?: string;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const { mode } = useWorkMode();
  const engineering = mode === "engineering";
  const pipelinesQ = useServerProjectPipelines(projectId);
  const catalog = useProjectDatasets(projectId);
  const createPipeline = useCreatePipeline();
  const ops = usePipelineOps();
  const createFn = useCreateFunction(projectId);

  const [dataset, setDataset] = useState(datasets[0] ?? "");
  const first = proposalFor(dataset);
  const pipelines = useMemo<Record<string, { nodes?: unknown }>>(() => pipelinesQ.data?.pipelines ?? {}, [pipelinesQ.data]);
  const pipelineNames = Object.keys(pipelines);
  const [target, setTarget] = useState<"new" | "existing">("new");
  const [newName, setNewName] = useState(pipelineName ?? first.pipeline);
  const [existing, setExisting] = useState("");
  const [node, setNode] = useState(first.node);
  const [output, setOutput] = useState(first.output);
  const [run, setRun] = useState(first.run);
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Until the person edits a field, the proposal follows the dataset chosen.
  const chooseDataset = (value: string) => {
    setDataset(value);
    if (touched) return;
    const p = proposalFor(value);
    if (!pipelineName) setNewName(p.pipeline);
    setNode(p.node);
    setOutput(p.output);
    setRun(p.run);
  };
  const edit = (set: (v: string) => void) => (e: { target: { value: string } }) => {
    setTouched(true);
    set(e.target.value);
  };

  const taken = useMemo(() => new Set(nodeNamesOf(pipelines)), [pipelines]);
  const known = useMemo(() => (catalog.data?.datasets ?? []).map((d) => d.name), [catalog.data]);
  const pipeline = target === "new" ? newName.trim() : existing;
  const pipelineError =
    target === "existing"
      ? existing
        ? null
        : "Choose a pipeline."
      : !pipeline
        ? "A pipeline needs a name."
        : !PIPELINE_NAME_RE.test(pipeline)
          ? "Start with a letter, then use only letters, digits, _, - or ."
          : pipelineNames.includes(pipeline)
            ? `“${pipeline}” already exists: choose it under Existing pipeline.`
            : null;
  const nodeError = nodeNameError(node.trim(), taken);
  const outError = output.trim() ? outputNameError(output.trim(), known) : "A node needs a dataset to write.";
  const fnError = engineering ? runError(run.trim()) || (run.trim() ? null : "A node runs a function.") : null;
  const invalid = Boolean(!dataset || pipelineError || nodeError || outError || fnError);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (invalid || busy) return;
    setBusy(true);
    setError(null);
    const fn = engineering ? run.trim() : proposalFor(dataset).run;
    const alias = aliasFor(dataset);
    try {
      if (target === "new") {
        // Imported data is a whole copy, not a date window: the pipeline runs without dates.
        await createPipeline.mutateAsync({ projectId, name: pipeline, spec: { nodes: [], type: "batch", requires_dates: false } });
      }
      await ops.mutateAsync({
        projectId,
        pipeline,
        ops: [{ op: "add_node", node: node.trim(), run: fn, inputs: { [alias]: dataset }, outputs: [output.trim()] }],
        newDatasets: known.includes(output.trim()) ? {} : { [output.trim()]: {} },
      });
    } catch (err) {
      setBusy(false);
      setError(plainServerError(apiErrorMessage(err, "Could not add the node.")));
      return;
    }
    // The node exists; a function that could not be written is fixed from its code panel.
    await createFn.mutateAsync({ run: fn, params: [alias] }).catch((err: unknown) =>
      toastStore.getState().show(`Node added; its function was not created: ${apiErrorMessage(err)}`, "error"),
    );
    onClose();
    navigate(routes.node(projectId, pipeline, node.trim()));
  };

  return (
    <Modal title="Use in a pipeline" onClose={onClose} width={520}>
      <form className="src-use" onSubmit={submit} noValidate>
        <p className="src-muted">
          Adds a node that reads this data and writes a cleaned copy. Its function returns the rows unchanged until you write the step.
        </p>
        {datasets.length > 1 ? (
          <Field label="Data to read">
            <select className="projects-modal__select" value={dataset} onChange={(e) => chooseDataset(e.target.value)}>
              {datasets.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </Field>
        ) : (
          <p className="src-use__reads">Reads <code>{dataset}</code></p>
        )}

        <div className="src-use__target">
          <span className="tui-field__label" id="use-pipeline-target">Pipeline</span>
          <SegmentedControl<"new" | "existing">
            aria-label="Pipeline"
            value={target}
            onChange={setTarget}
            options={[
              { value: "new", label: "New pipeline" },
              { value: "existing", label: "Existing pipeline", count: pipelineNames.length },
            ]}
          />
        </div>
        {target === "new" ? (
          <Field label="Pipeline name" error={pipelineError} help="Dots mark layers, like silver.orders. A batch over all the data, with no date range.">
            <input className="projects-modal__input" value={newName} onChange={edit(setNewName)} autoComplete="off" />
          </Field>
        ) : (
          <Field label="Add it to" error={pipelineError}>
            <select className="projects-modal__select" value={existing} onChange={(e) => setExisting(e.target.value)}>
              <option value="">Choose a pipeline…</option>
              {pipelineNames.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </Field>
        )}

        <Field label="Node name" error={nodeError}>
          <input className="projects-modal__input" value={node} onChange={edit(setNode)} autoComplete="off" />
        </Field>
        <Field label="Writes" error={outError} help={known.includes(output.trim()) ? "A dataset of the catalog." : "New dataset, added to the catalog."}>
          <input className="projects-modal__input" value={output} onChange={edit(setOutput)} autoComplete="off" />
        </Field>
        {engineering && (
          <Field label="Runs" error={fnError} help="Created in its module if it does not exist yet.">
            <input className="projects-modal__input" value={run} onChange={edit(setRun)} autoComplete="off" spellCheck={false} />
          </Field>
        )}

        {error && <p className="dash-form-error" role="alert">{error}</p>}
        <div className="projects-modal__actions">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={invalid}>
            {target === "new" ? "Create pipeline and node" : "Add node"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
