/** The registry's dialogs: promoting a version, collecting old ones, deleting one. */
import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Modal } from "../../components/ui/Modal";
import { Select } from "../../components/ui/Select";
import { ActionButton } from "../../components/ui/ActionButton";
import { requiresPermission, usePermission } from "../../hooks/usePermission";
import { usePromoteModel, usePromotionCheck, useRunMlopsGc, useDeleteModelVersion, type GcResult, type ModelInfo, type ModelServedBy } from "../../api/mlopsApi";
import { IconTrash } from "@tabler/icons-react";
import { formatDate } from "../../utils/formatDate";

/** "score › score" for the nodes that serve whatever is in Production. */
function productionServers(servedBy: ModelServedBy[]): string[] {
  return servedBy
    .filter((s) => s.version == null && (s.stage ?? "").toLowerCase() === "production")
    .map((s) => `${s.pipeline ? `${s.pipeline} › ` : ""}${s.node}`);
}

export function PromoteModal({
  model,
  version,
  versionStage,
  env,
  pipeline,
  project,
  onClose,
}: {
  model: ModelInfo;
  version: number;
  /** The stage the version is in now. */
  versionStage?: string;
  env?: string;
  pipeline?: string;
  project?: string;
  onClose: () => void;
}) {
  const modelName = model.name;
  // A Staging version is usually promoted to Production; anything else to Staging.
  const [stage, setStage] = useState<"staging" | "production" | "archived">(
    (versionStage ?? "Staging") === "Staging" ? "production" : "staging"
  );
  const [force, setForce] = useState(false);
  const [reason, setReason] = useState("");
  const promote = usePromoteModel();
  const toProduction = stage === "production";
  const { data: check, isLoading: checking } = usePromotionCheck(
    modelName,
    toProduction ? version : 0,
    env,
    pipeline,
    project
  );
  const needsReason = force && reason.trim() === "";

  function handlePromote() {
    promote.mutate(
      {
        name: modelName,
        version,
        stage,
        force: toProduction && force,
        reason: reason.trim() || undefined,
        env,
        pipelineName: pipeline,
        project,
      },
      { onSuccess: onClose }
    );
  }

  const policy = check?.policy;
  const servers = productionServers(check?.served_by ?? model.served_by ?? []);
  const current = check?.production_version ?? model.production_version ?? null;

  return (
    <Modal title={`Promote ${modelName} v${version}`} onClose={onClose} width={460}>
      <label htmlFor="promote-stage-select" className="model-registry-tab__s1">
        Target stage
      </label>
      <div className="model-registry-tab__s2">
        <Select
          id="promote-stage-select"
          size="sm"
          value={stage}
          onChange={(e) => setStage(e.target.value as typeof stage)}
        >
          <option value="staging">Staging</option>
          <option value="production">Production</option>
          <option value="archived">Archived</option>
        </Select>
      </div>

      {toProduction && (
        <div className="mlops-promote-check" aria-label="Promotion policy">
          {checking ? (
            <span>Checking the promotion policy…</span>
          ) : !policy ? (
            <span>No promotion policy in this project: any version can be promoted.</span>
          ) : policy.error ? (
            <span className="mlops-promote-check--bad">
              The promotion policy cannot be used: {policy.error}
            </span>
          ) : (
            <>
              <span>
                Policy: <strong>{policy.metric}</strong>{" "}
                {policy.compare_to === "baseline" ? "must beat the trivial baseline" : `must beat the version in Production`}
                {policy.min_delta ? ` by ${policy.min_delta}` : ""}
                {policy.higher_is_better === false ? " (lower is better)" : ""}
              </span>
              {check?.passes ? (
                <span className="mlops-promote-check--ok">✓ v{version} passes</span>
              ) : (
                <span className="mlops-promote-check--bad">✗ {check?.reason ?? "it would be refused"}</span>
              )}
            </>
          )}
          <span className="model-registry-tab__s3">
            {servers.length > 0
              ? `${servers.join(", ")} will score with v${version} from ${servers.length === 1 ? "its" : "their"} next run`
              : "No node of this project serves this model's Production version"}
            {current != null && current !== version ? `; v${current} → Archived.` : "."}
          </span>
        </div>
      )}

      {toProduction && (
        <label
          className="model-registry-tab__s4"
          >
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          Force (bypass the promotion policy)
        </label>
      )}
      <label htmlFor="promote-reason" className="model-registry-tab__s1">
        Reason {force ? "(required: it goes in the audit log)" : "(optional, kept in the audit log)"}
      </label>
      <input
        id="promote-reason"
        className="input-field model-registry-tab__s5"

        value={reason}
        onChange={(e) => setReason(e.target.value)}
        aria-required={force}
      />

      <div className="model-registry-tab__s6">
        <Button variant="ghost" size="sm" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant="primary"
          size="sm"
          onClick={handlePromote}
          disabled={promote.isPending || needsReason}
          title={needsReason ? "A forced promotion needs a reason" : undefined}
        >
          {promote.isPending ? "Promoting…" : "Promote"}
        </Button>
      </div>
    </Modal>
  );
}

export function GcModal({
  env,
  pipeline,
  project,
  onClose,
}: {
  env?: string;
  pipeline?: string;
  project?: string;
  onClose: () => void;
}) {
  const [dryRun, setDryRun] = useState(true);
  const gc = useRunMlopsGc();
  const [result, setResult] = useState<GcResult | null>(null);

  function handleGc() {
    gc.mutate(
      { dry_run: dryRun, env, pipelineName: pipeline, project },
      {
        onSuccess: (data) => {
          setResult(data);
          if (!dryRun) onClose();
        },
      }
    );
  }

  return (
    <Modal title="Model garbage collection" onClose={onClose} width={420}>
      <p className="model-registry-tab__s7">
        Remove old model versions that are no longer needed.
      </p>

      <label
        className="model-registry-tab__s8"
        >
        <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
        Only preview: list what would go, delete nothing
      </label>

      {result && (
        <div
          className="model-registry-tab__s25"
          >
          <div>Models processed: {result.models_processed}</div>
          <div>{result.dry_run ?? dryRun ? "Versions that would be removed" : "Versions removed"}: {result.versions_removed}</div>
          <div>
            Space freed: {result.bytes_freed > 0 ? `${(result.bytes_freed / 1024).toFixed(1)} KB` : "0"}
          </div>
          {(result.versions ?? []).length > 0 && (
            <ul aria-label="Versions removed" className="model-registry-tab__s9">
              {(result.versions ?? []).map((v) => (
                <li key={`${v.name}/${v.version}`}>
                  {v.name} v{v.version}
                  {v.created_at ? ` · ${formatDate(v.created_at, { includeYear: true })}` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <p className="model-registry-tab__s10">
        A run that used a removed version can no longer be reproduced.
      </p>

      <div className="model-registry-tab__s6">
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
        <Button variant="primary" size="sm" onClick={handleGc} disabled={gc.isPending}>
          {gc.isPending ? "Working…" : dryRun ? "Preview" : "Delete old versions"}
        </Button>
      </div>
    </Modal>
  );
}

export function DeleteVersionButton({
  modelName,
  version,
  stage,
  env,
  pipeline,
  project,
}: {
  modelName: string;
  version: number;
  stage: string;
  env?: string;
  pipeline?: string;
  project?: string;
}) {
  const del = useDeleteModelVersion();
  const canDelete = usePermission("model.delete");
  // The registry refuses to delete the version in Production: the confirm used to
  // ask for the version to be typed out, and then the request always failed.
  const inProduction = stage === "Production";
  const confirmSpec = {
    title: `Delete ${modelName} v${version}?`,
    description: "This cannot be undone, and a run that used it can no longer be reproduced.",
    tone: "danger" as const,
    confirmLabel: "Delete version",
  };

  return (
    <ActionButton
      variant="ghost"
      size="sm"
      leftIcon={<IconTrash size={13} />}
      disabled={!canDelete || inProduction}
      title={
        !canDelete
          ? requiresPermission("model.delete")
          : inProduction
            ? "In Production: archive it (promote another version) before deleting"
            : undefined
      }
      confirm={confirmSpec}
      onAction={() =>
        del.mutateAsync({ name: modelName, version, env, pipelineName: pipeline, project })
      }
      successMessage={`Deleted v${version}`}
      errorMessage="Could not delete this version"
    >
      Delete
    </ActionButton>
  );
}
