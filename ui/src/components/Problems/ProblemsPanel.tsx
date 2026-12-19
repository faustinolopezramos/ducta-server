import { useState, type ReactNode } from "react";
import { IconAlertTriangle, IconCircleCheck, IconCircleX, IconInfoCircle, IconWand } from "@tabler/icons-react";
import type { Problem } from "../../api/queries/problems";
import "./Problems.css";

const ICON = { error: IconCircleX, warning: IconAlertTriangle, info: IconInfoCircle } as const;

/**
 * One problem: what is wrong, where (file:line, node), and — when the server
 * knows one — a fix you can apply. Clicking it goes to where it is.
 */
export function ProblemItem({
  problem,
  onOpen,
  onFix,
}: {
  problem: Problem;
  onOpen?: (p: Problem) => void;
  onFix?: (p: Problem) => void;
}) {
  const Icon = ICON[problem.severity] ?? IconInfoCircle;
  const where = [problem.file && `${problem.file}${problem.line ? `:${problem.line}` : ""}`, problem.node]
    .filter(Boolean)
    .join(" · ");
  return (
    <li className={`problem problem--${problem.severity}`}>
      <button type="button" className="problem__main" onClick={() => onOpen?.(problem)} disabled={!onOpen}>
        <Icon size={14} className="problem__icon" aria-label={problem.severity} />
        <span className="problem__message">{problem.message}</span>
        {where && <span className="problem__where">{where}</span>}
        <span className="problem__source">{problem.source}</span>
      </button>
      {problem.fix && onFix && (
        <button type="button" className="problem__fix" onClick={() => onFix(problem)} title={problem.fix.label}>
          <IconWand size={13} aria-hidden="true" /> {problem.fix.label}
        </button>
      )}
    </li>
  );
}

/**
 * One entry per problem: the same message about the same place, found by two
 * checks (preflight and code), is one problem that names both checks.
 */
export function mergeProblems(problems: Problem[]): Problem[] {
  const byKey = new Map<string, Problem>();
  for (const p of problems) {
    const key = [p.severity, p.message, p.node ?? "", p.pipeline ?? "", p.dataset ?? ""].join("\u0000");
    const seen = byKey.get(key);
    if (!seen) {
      byKey.set(key, p);
      continue;
    }
    const sources = new Set([...seen.source.split(" · "), p.source]);
    byKey.set(key, {
      ...seen,
      source: [...sources].join(" · "),
      file: seen.file ?? p.file,
      line: seen.line ?? p.line,
      fix: seen.fix ?? p.fix,
    });
  }
  return [...byKey.values()];
}

/**
 * The problems, errors first. Given `isHere`, the ones about this pipeline
 * come first and the rest of the project's are folded under their own heading.
 * Empty is good news, said plainly.
 */
export function ProblemsPanel({
  problems,
  isChecking,
  onOpen,
  onFix,
  action,
  isHere,
}: {
  problems: Problem[];
  /** Whether a problem is about what is on screen; the others are folded. */
  isHere?: (p: Problem) => boolean;
  isChecking?: boolean;
  onOpen?: (p: Problem) => void;
  onFix?: (p: Problem) => void;
  /** Shown above the list when there is something wrong (e.g. "Fix with AI"). */
  action?: ReactNode;
}) {
  if (problems.length === 0) {
    return (
      <div className="problems problems--empty" role="status">
        <IconCircleCheck size={16} aria-hidden="true" />
        {isChecking ? "Checking…" : "No problems. The project validates in every environment."}
      </div>
    );
  }
  const merged = mergeProblems(problems);
  const here = isHere ? merged.filter(isHere) : merged;
  const elsewhere = isHere ? merged.filter((p) => !isHere(p)) : [];
  const items = (ps: Problem[]) =>
    ps.map((p, i) => <ProblemItem key={`${p.file}:${p.line}:${p.message}:${i}`} problem={p} onOpen={onOpen} onFix={onFix} />);
  const list = (
    <>
      {here.length > 0 ? (
        <ul className="problems" aria-label="Problems">{items(here)}</ul>
      ) : (
        isHere && (
          <div className="problems problems--empty" role="status">
            <IconCircleCheck size={16} aria-hidden="true" />
            No problems in this pipeline.
          </div>
        )
      )}
      {elsewhere.length > 0 && <Elsewhere problems={elsewhere}>{items(elsewhere)}</Elsewhere>}
    </>
  );
  if (!action) return <div className="problems-wrap">{list}</div>;
  return (
    <div className="problems-wrap">
      <div className="problems__action">{action}</div>
      {list}
    </div>
  );
}

/** The rest of the project's problems, folded until asked for. */
function Elsewhere({ problems, children }: { problems: Problem[]; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const errors = problems.filter((p) => p.severity === "error").length;
  return (
    <section className="problems__elsewhere">
      <button type="button" className="problems__toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {open ? "▾" : "▸"} Elsewhere in the project · {problems.length}
        {errors > 0 && ` (${errors} error${errors === 1 ? "" : "s"})`}
      </button>
      {open && (
        <ul className="problems" aria-label="Problems elsewhere in the project">
          {children}
        </ul>
      )}
    </section>
  );
}
