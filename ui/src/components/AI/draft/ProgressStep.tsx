import { useEffect } from "react";
import { useAIJob, useCancelAIJob } from "../../../api/aiApi";
import { Button } from "../../ui/Button";
import { useElapsed } from "../aiText";
import { ArchitectStepLine, ModulesList } from "../Architect";

export function ProgressStep({
  projectId,
  jobId,
  onBackground,
  onReview,
  onQuestions,
  onRetry,
}: {
  projectId: string;
  jobId: string;
  onBackground: () => void;
  onReview: (draftId: string) => void;
  /** Ducta Architect asked before designing: the dialog asks the person. */
  onQuestions: (questions: string[]) => void;
  onRetry: () => void;
}) {
  const { data: job } = useAIJob(projectId, jobId);
  const cancel = useCancelAIJob(projectId);
  const asked = job?.status === "done" && (job.questions?.length ?? 0) > 0 ? job.questions! : null;
  useEffect(() => {
    if (asked) onQuestions(asked);
  }, [asked, onQuestions]);
  const done = job?.status === "done" && job.draft_id;
  const building = job?.kind === "architect_build";
  const planning = job?.kind === "architect_plan";
  const ended = job?.status === "failed" || job?.status === "cancelled";
  const attempts = job?.attempts ?? [];
  const pending = job?.status === "running";
  const max = job?.max_attempts ?? 3;
  const elapsed = useElapsed(job?.started_at, pending);

  return (
    <div className="ai-step">
      {planning && <ArchitectStepLine step={1} detail="Design" />}
      {building && (
        <>
          <ArchitectStepLine step={3} detail="Build — Ducta wrote the YAML; the model writes the code" />
          <ModulesList attempts={attempts} running={pending} />
        </>
      )}
      <ol className="ai-attempts" aria-live="polite" hidden={building}>
        {attempts.map((a) => {
          const problems = a.errors + a.rejected.length;
          return (
            <li key={a.number}>
              <span className={`ai-step-num ${problems ? "ai-step-num--warn" : "ai-step-num--ok"}`}>{a.number}</span>
              <div>
                {problems ? (
                  <>
                    <b>
                      {problems} problem{problems === 1 ? "" : "s"}
                    </b>{" "}
                    — {a.number < max ? "sent back to the model" : "no attempts left"}
                    {(a.messages?.[0] ?? a.rejected[0]) && (
                      <span className="ai-dim ai-attempt__detail">{a.messages?.[0] ?? a.rejected[0]}</span>
                    )}
                  </>
                ) : (
                  <b>Valid in every environment</b>
                )}
              </div>
            </li>
          );
        })}
        {pending && (
          <li className="ai-attempt--running">
            <span className="ai-step-num ai-step-num--running" aria-hidden="true">
              {attempts.length + 1}
            </span>
            <div>
              {planning
                ? attempts.length === 0
                  ? "Designing the blueprint"
                  : "Fixing what Ducta found in the blueprint"
                : attempts.length === 0
                  ? "Writing the draft"
                  : "Fixing what the validator found"}
              <span className="ai-dim">
                {" "}
                · {job?.model ?? "the model"}
                {elapsed ? ` · ${elapsed}` : ""}
                {job?.is_local ? " (local models can take a few minutes)" : ""}
              </span>
            </div>
          </li>
        )}
      </ol>

      {job?.status === "failed" && (
        <p className="dash-form-error" role="alert">
          {job.error ?? "The model did not answer."}
        </p>
      )}
      {job?.status === "cancelled" && <p className="ai-context">Stopped. No draft was saved.</p>}
      {done && job.ok === false && (
        <p className="ai-context">The draft still has problems. Review it to see them, or ask for changes.</p>
      )}

      <div className="ai-actions">
        {ended ? (
          <Button type="button" variant="secondary" onClick={onRetry}>
            Back
          </Button>
        ) : (
          <>
            {pending && (
              <Button
                type="button"
                variant="ghost"
                loading={cancel.isPending}
                onClick={() => cancel.mutate(jobId)}
              >
                Stop
              </Button>
            )}
            <Button type="button" variant="ghost" onClick={onBackground} disabled={Boolean(done)}>
              Run in background
            </Button>
          </>
        )}
        <Button type="button" variant="primary" disabled={!done} onClick={() => done && onReview(job.draft_id!)}>
          {planning ? "Review the blueprint" : "Review draft"}
        </Button>
      </div>
    </div>
  );
}

// ── 3. Review ────────────────────────────────────────────────────────────────

