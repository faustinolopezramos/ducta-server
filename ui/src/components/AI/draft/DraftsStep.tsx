import { IconSparkles } from "@tabler/icons-react";
import { useAIDrafts, type AIDraftSummary } from "../../../api/aiApi";
import { formatRelative } from "../../../utils/timeLabels";
import { Button } from "../../ui/Button";
import { Skeleton } from "../../ui/Skeleton";

export function DraftsStep({
  projectId,
  onOpen,
  onBack,
}: {
  projectId: string;
  onOpen: (id: string) => void;
  onBack: () => void;
}) {
  const { data: drafts, isLoading } = useAIDrafts(projectId);
  return (
    <div className="ai-step">
      {isLoading ? (
        <div className="a-i-draft-dialog__s1">
          <Skeleton width="100%" height="48px" />
          <Skeleton width="100%" height="48px" />
        </div>
      ) : !drafts || drafts.length === 0 ? (
        <p className="ai-dim">No drafts yet.</p>
      ) : (
        <ul className="ai-drafts" aria-label="Drafts, newest first">
          {drafts.map((d) => (
            <li key={d.id}>
              <button type="button" className="ai-draft" onClick={() => onOpen(d.id)}>
                <span className="ai-draft__request">{d.request}</span>
                <span className="ai-draft__meta ai-dim">
                  {draftLabel(d)} · {d.model} ·{" "}
                  {formatRelative(d.created_at) ?? d.created_at}
                </span>
                <DraftState draft={d} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="ai-actions">
        <Button type="button" variant="secondary" leftIcon={<IconSparkles size={14} />} onClick={onBack}>
          New draft
        </Button>
      </div>
    </div>
  );
}

export function draftLabel(d: AIDraftSummary): string {
  if (d.kind === "fix") return `Fix · ${d.pipeline}`;
  if (d.kind === "extend") return `Add nodes · ${d.pipeline}`;
  if (d.kind === "quality") return `Checks · ${d.pipeline}.${d.target}`;
  if (d.kind === "docs") return "Descriptions";
  if (d.kind === "blueprint") return "Blueprint";
  if (d.kind === "intent_spec") return `New intent · ${d.target ?? ""}`;
  if (d.kind === "intent") return `Compiled · ${d.target ?? d.pipeline ?? ""}`;
  if (d.kind === "architect") {
    const n = d.files.filter((f) => f.startsWith("pipelines/") && /\.ya?ml$/.test(f)).length;
    return `Architect · ${n} pipeline${n === 1 ? "" : "s"}`;
  }
  return "New pipeline";
}

/** What an extension adds, and what Ducta checked of it (P3). */
function DraftState({ draft }: { draft: AIDraftSummary }) {
  if (draft.applied_at) return <span className="ai-chip ai-chip--applied">applied</span>;
  // A blueprint is built, never applied: say whether it can be.
  if (draft.kind === "blueprint") {
    return draft.ok ? (
      <span className="ai-chip ai-chip--added">ready to build</span>
    ) : (
      <span className="ai-chip ai-chip--invalid">needs changes</span>
    );
  }
  return draft.ok ? (
    <span className="ai-chip ai-chip--added">valid</span>
  ) : (
    <span className="ai-chip ai-chip--invalid">invalid</span>
  );
}
