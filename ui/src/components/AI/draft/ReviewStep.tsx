import { useMemo, useState } from "react";
import { IconArrowLeft, IconCheck, IconCircleCheck, IconCircleX, IconCopy } from "@tabler/icons-react";
import {
  useAIDraft,
  useApplyAIDraft,
  useDeleteAIDraft,
  type AIDraft,
  type AIExtensionAdded,
} from "../../../api/aiApi";
import { apiErrorMessage } from "../../../api/mutations/errors";
import { usePermission } from "../../../hooks/usePermission";
import { formatRelative } from "../../../utils/timeLabels";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { usageLine } from "../aiText";
import { ArchitectStepLine, ModulesList } from "../Architect";
import { splitDiff } from "../diff";
import { IntentDraftSummary } from "../IntentDraftSummary";

export function ReviewStep({
  projectId,
  draftId,
  revising,
  reviseError,
  onRevise,
  onApplied,
  onDiscarded,
  onBack,
  onOpenDraft,
}: {
  projectId: string;
  draftId: string;
  revising: boolean;
  reviseError: string | null;
  onRevise: (note: string) => void;
  onApplied: (draft: AIDraft) => void;
  onDiscarded: () => void;
  onBack: () => void;
  /** Another draft: a built draft's blueprint. */
  onOpenDraft: (draftId: string) => void;
}) {
  const { data: draft, isLoading } = useAIDraft(projectId, draftId);
  const apply = useApplyAIDraft(projectId);
  const discard = useDeleteAIDraft(projectId);
  const canWrite = usePermission("pipeline.write");
  const [selected, setSelected] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  const [force, setForce] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);

  const diffs = useMemo(() => splitDiff(draft?.diff ?? ""), [draft?.diff]);

  const handleCopy = (path: string) => {
    const fileContent = draft?.file_contents.find((f) => f.path === path)?.content;
    const textToCopy = fileContent ?? shown?.lines.map((l) => l.text).join("\n") ?? "";
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(textToCopy);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  if (isLoading || !draft) return <div className="ai-step ai-dim">Loading the draft…</div>;

  // The first file until another is picked.
  const current = selected ?? draft.file_contents[0]?.path ?? null;
  const shown = diffs.find((d) => d.path === current);
  const stale = draft.stale_files.length > 0;
  const applied = Boolean(draft.applied_at);
  const blockedByProblems = !draft.ok && !force;
  const otherProblems = draft.problems.filter(
    (p) => (p.severity === "error" || p.severity === "warning") && !draft.blocking.some((b) => b.message === p.message),
  );
  const count = draft.files.length;
  // Built from a blueprint: changes are asked of the blueprint, then built again.
  const built = draft.kind === "architect";
  const extension = draft.kind === "extend" ? draft.added : null;
  const blueprintId = built ? (draft.target ?? null) : null;

  return (
    <div className="ai-step">
      {built && <ArchitectStepLine step={3} detail="Build — Ducta wrote the YAML; the model wrote the code" />}
      <p className="ai-request">
        <button type="button" className="ai-link" onClick={onBack} aria-label="All drafts">
          <IconArrowLeft size={13} aria-hidden="true" />
        </button>
        “{draft.request}”
      </p>

      {draft.kind === "intent_spec" && <IntentDraftSummary draft={draft} />}

      <div className={`ai-review${built ? " ai-review--built" : ""}`}>
        {built && <ModulesList attempts={draft.attempts} />}
        <nav className="ai-files" aria-label="Files in the draft">
          {extension && <ExtensionSummary added={extension} ok={draft.ok} />}
          {draft.file_contents.map((f) => {
            const fileDiff = diffs.find((d) => d.path === f.path);
            return (
              <button
                key={f.path}
                type="button"
                className={`ai-file${f.path === current ? " is-active" : ""}`}
                aria-current={f.path === current ? "true" : undefined}
                onClick={() => setSelected(f.path)}
              >
                <span className="ai-file__path" title={f.path}>
                  {f.path}
                </span>
                <span className="ai-file__badges">
                  {fileDiff && (fileDiff.additions > 0 || fileDiff.deletions > 0) && (
                    <span className="ai-file__stats">
                      {fileDiff.additions > 0 && <span className="ai-stat ai-stat--add">+{fileDiff.additions}</span>}
                      {fileDiff.deletions > 0 && <span className="ai-stat ai-stat--del">-{fileDiff.deletions}</span>}
                    </span>
                  )}
                  <span className={`ai-chip ai-chip--${f.change}`}>{f.change}</span>
                </span>
              </button>
            );
          })}
          <div className="ai-summary">
            {draft.ok ? (
              <p>
                <IconCircleCheck size={14} className="ai-ok" aria-hidden="true" /> Validates in every environment
              </p>
            ) : (
              <p>
                <IconCircleX size={14} className="ai-bad" aria-hidden="true" /> {draft.blocking.length} problem
                {draft.blocking.length === 1 ? "" : "s"} left
              </p>
            )}
            <p className="ai-dim">
              {draft.attempts.length} attempt{draft.attempts.length === 1 ? "" : "s"} · {draft.model}
            </p>
            {usageLine(draft.usage) && <p className="ai-dim">{usageLine(draft.usage)}</p>}
            {otherProblems.length > 0 && (
              <p className="ai-dim">
                {otherProblems.length} the project already had
              </p>
            )}
            {draft.evidence && <p className="ai-dim ai-evidence">{draft.evidence}</p>}
            {draft.revision_of && <p className="ai-dim">Revises an earlier draft</p>}
          </div>
        </nav>

        <div className="ai-diff" role="region" aria-label={`Changes to ${current ?? "the draft"}`}>
          {current && (
            <div className="ai-diff__header">
              <span className="ai-diff__file-title mono" title={current}>
                {current}
              </span>
              <div className="ai-diff__header-actions">
                {shown && (shown.additions > 0 || shown.deletions > 0) && (
                  <span className="ai-diff__header-stats">
                    {shown.additions > 0 && <span className="ai-stat ai-stat--add">+{shown.additions}</span>}
                    {shown.deletions > 0 && <span className="ai-stat ai-stat--del">-{shown.deletions}</span>}
                  </span>
                )}
                <button
                  type="button"
                  className="ai-diff__copy-btn"
                  onClick={() => current && handleCopy(current)}
                  title="Copy file content to clipboard"
                  aria-label="Copy file content"
                >
                  {copied ? <IconCheck size={13} aria-hidden="true" /> : <IconCopy size={13} aria-hidden="true" />}
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
              </div>
            </div>
          )}
          {applied ? (
            <>
              <p className="ai-dim ai-diff__applied">
                Applied {formatRelative(draft.applied_at)} — this is what was written.
              </p>
              <pre className="ai-diff__pre">
                {(draft.file_contents.find((f) => f.path === current)?.content ?? "").split("\n").map((l, i) => (
                  <div key={i} className="ai-line ai-line--ctx">
                    <span className="ai-line__num ai-line__num--old" aria-hidden="true" />
                    <span className="ai-line__num ai-line__num--new" aria-hidden="true">
                      {i + 1}
                    </span>
                    <span className="ai-line__text">{l}</span>
                  </div>
                ))}
              </pre>
            </>
          ) : shown ? (
            <pre className="ai-diff__pre">
              {shown.lines.map((l, i) => (
                <div key={i} className={`ai-line ai-line--${l.kind}`}>
                  <span className="ai-line__num ai-line__num--old" aria-hidden="true">
                    {l.oldLineNumber ?? ""}
                  </span>
                  <span className="ai-line__num ai-line__num--new" aria-hidden="true">
                    {l.newLineNumber ?? ""}
                  </span>
                  <span className="ai-line__text">{l.text}</span>
                </div>
              ))}
            </pre>
          ) : (
            <p className="ai-dim ai-diff__empty">No changes in this file.</p>
          )}
        </div>
      </div>

      {draft.blocking.length > 0 && (
        <ul className="ai-problems" aria-label="Problems left">
          {draft.blocking.map((p, i) => (
            <li key={i}>
              <IconCircleX size={13} className="ai-bad" aria-hidden="true" />
              <span>
                {p.file && <b>{p.file}{p.line ? `:${p.line}` : ""} </b>}
                {p.message}
              </span>
            </li>
          ))}
        </ul>
      )}

      {draft.notes && (
        <p className="ai-notes">
          The model says: <i>{draft.notes}</i>
        </p>
      )}
      {draft.kind === "fix" && draft.ok && (
        <p className="ai-dim ai-fine">Checked without running it — run the pipeline in dev to confirm.</p>
      )}
      {stale && (
        <p className="dash-form-error" role="alert">
          Changed since this draft was made: {draft.stale_files.join(", ")}. Ask for changes or start again.
        </p>
      )}

      {asking && !applied && (
        <form
          className="ai-ask"
          onSubmit={(e) => {
            e.preventDefault();
            if (note.trim()) onRevise(note.trim());
          }}
        >
          <label className="projects-modal__label" htmlFor="ai-change">
            What should change?
          </label>
          <textarea
            id="ai-change"
            className="projects-modal__input ai-textarea"
            rows={3}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Group by school and year, and call the output golden.education.school_year_grades"
            // eslint-disable-next-line jsx-a11y/no-autofocus -- opened on purpose
            autoFocus
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && note.trim() && !revising) onRevise(note.trim());
            }}
          />
          {reviseError && (
            <p className="dash-form-error" role="alert">
              {reviseError}
            </p>
          )}
          <div className="ai-actions">
            <Button type="button" variant="ghost" size="sm" onClick={() => setAsking(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="secondary" size="sm" loading={revising} disabled={!note.trim()}>
              Revise draft
            </Button>
          </div>
        </form>
      )}

      {applyError && (
        <p className="dash-form-error" role="alert">
          {applyError}
        </p>
      )}

      {!applied && (
        <div className="ai-actions ai-actions--split">
          <Button
            type="button"
            variant="ghost"
            className="ai-discard"
            loading={discard.isPending}
            onClick={() => setConfirmDiscard(true)}
          >
            Discard
          </Button>
          <span className="ai-dim ai-fine">
            {!draft.ok ? (
              <label className="ai-force">
                <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Apply anyway
              </label>
            ) : (
              `Writes ${count} file${count === 1 ? "" : "s"}. Nothing is committed or run.`
            )}
          </span>
          {built
            ? blueprintId && (
                <Button type="button" variant="secondary" onClick={() => onOpenDraft(blueprintId)}>
                  Back to the blueprint
                </Button>
              )
            : !asking && (
                <Button type="button" variant="secondary" onClick={() => setAsking(true)}>
                  Ask for changes…
                </Button>
              )}
          <Button
            type="button"
            variant="primary"
            disabled={stale || blockedByProblems || !canWrite}
            title={!canWrite ? "Requires the 'pipeline.write' permission" : undefined}
            loading={apply.isPending}
            onClick={() => {
              setApplyError(null);
              apply.mutate(
                { draftId: draft.id, force: !draft.ok },
                {
                  onSuccess: () => onApplied(draft),
                  onError: (err) => setApplyError(apiErrorMessage(err, "Couldn’t write the draft.")),
                },
              );
            }}
          >
            Apply {count} file{count === 1 ? "" : "s"}
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={confirmDiscard}
        title="Discard this draft?"
        description="It is deleted from the project's drafts. Nothing in the project changes."
        confirmLabel="Discard draft"
        tone="danger"
        pending={discard.isPending}
        onConfirm={() =>
          discard.mutate(draft.id, {
            onSuccess: () => {
              setConfirmDiscard(false);
              onDiscarded();
            },
            onSettled: () => setConfirmDiscard(false),
          })
        }
        onCancel={() => setConfirmDiscard(false)}
      />
    </div>
  );
}

// ── Drafts ───────────────────────────────────────────────────────────────────

function ExtensionSummary({ added, ok }: { added: AIExtensionAdded; ok: boolean }) {
  return (
    <div className="ai-added">
      <h3>What it adds</h3>
      <ul>
        {added.nodes.map((n) => (
          <li key={n.name}>
            <span className="ai-added__kind">New node</span> <code>{n.name}</code>
            <span className="ai-dim ai-fine">
              {n.inputs.length ? `reads ${n.inputs.join(", ")}` : "reads nothing"}
              {n.outputs.length ? ` → writes ${n.outputs.join(", ")}` : ""}
            </span>
          </li>
        ))}
        {added.datasets.map((d) => (
          <li key={d}>
            <span className="ai-added__kind">New dataset</span> <code>{d}</code>
          </li>
        ))}
        {added.functions.map((f) => (
          <li key={f}>
            <span className="ai-added__kind">New function</span> <code>{f}</code>
          </li>
        ))}
      </ul>
      {ok && (
        <>
          <h3>Checked by Ducta</h3>
          <ul className="ai-added__checks">
            <li>
              <IconCircleCheck size={14} className="ai-ok" aria-hidden="true" /> Existing nodes and functions unchanged
            </li>
            <li>
              <IconCircleCheck size={14} className="ai-ok" aria-hidden="true" /> No I/O, collect() or credentials in the
              new code
            </li>
          </ul>
        </>
      )}
    </div>
  );
}

