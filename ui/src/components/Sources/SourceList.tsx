import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { IconTrash } from "@tabler/icons-react";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { PermittedButton } from "../ui/PermittedButton";
import { SegmentedControl } from "../ui/SegmentedControl";
import { apiErrorMessage } from "../../api/mutations/errors";
import { expiry, readersOf, useDeleteSource, type Source } from "../../api/sourcesApi";
import { sourcesText as t } from "../../i18n/sources.en";
import { StatusChip } from "./StatusChip";

type Filter = "all" | "unused" | "temporary" | "failed";

function kindLine(source: Source): string {
  if (source.kind === "file") return `${String(source.config.format ?? "file").toUpperCase()} · ${String(source.config.filename ?? "")}`;
  const tables = source.details?.tables?.length;
  return `${t.kind[source.kind]}${tables ? ` · ${tables} table${tables === 1 ? "" : "s"}` : ""}`;
}

function ago(iso: string): string {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (!Number.isFinite(minutes) || minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

const unused = (s: Source) => (s.used_by ?? []).length === 0;
const pipelinesOf = (s: Source) => new Set((s.used_by ?? []).map((r) => r.pipeline ?? r.node)).size;

const FILTERS: Record<Filter, (s: Source) => boolean> = {
  all: () => true,
  unused: (s) => unused(s) && s.status !== "importing",
  temporary: (s) => expiry(s) !== null,
  failed: (s) => s.status === "failed" || s.status === "draft",
};

/**
 * The project's sources: counts, a filter for what can go (unused, temporary,
 * failed), then one row per source with who reads it. Selected sources are
 * removed together; an unused one takes its data with it, a used one keeps it.
 */
export function SourceList({ projectId, sources, open }: { projectId: string; sources: Source[]; open: (id: string) => void }) {
  const remove = useDeleteSource(projectId);
  const [filter, setFilter] = useState<Filter>("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState<Source[] | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [failures, setFailures] = useState<string[]>([]);

  const shown = useMemo(() => sources.filter(FILTERS[filter]), [sources, filter]);
  const removable = shown.filter((s) => s.status !== "importing");
  const chosen = sources.filter((s) => selected.has(s.id) && s.status !== "importing");
  const expired = sources.filter((s) => expiry(s)?.expired && unused(s) && s.status !== "importing");
  const datasets = sources.reduce((n, s) => n + (s.details?.datasets?.length ?? s.details?.tables?.length ?? 0), 0);
  const attention = sources.filter((s) => s.status === "failed").length;
  const allShownSelected = removable.length > 0 && removable.every((s) => selected.has(s.id));

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const toggleAll = () =>
    setSelected((prev) => {
      const next = new Set(prev);
      for (const s of removable) {
        if (allShownSelected) next.delete(s.id);
        else next.add(s.id);
      }
      return next;
    });

  const removeAll = async (targets: Source[]) => {
    setConfirm(null);
    setFailures([]);
    setProgress({ done: 0, total: targets.length });
    const failed: string[] = [];
    for (const [i, s] of targets.entries()) {
      await remove
        .mutateAsync({ id: s.id, data: unused(s) ? "delete" : "keep" })
        .catch((err: unknown) => failed.push(`${s.name} (${apiErrorMessage(err)})`));
      setProgress({ done: i + 1, total: targets.length });
    }
    setProgress(null);
    setFailures(failed);
    setSelected(new Set());
  };

  const busy = progress !== null;
  const unusedCount = (confirm ?? []).filter(unused).length;

  return (
    <>
      <div className="src-stats">
        <div className="src-stat"><span>{t.statSources}</span><strong>{sources.length}</strong></div>
        <div className="src-stat"><span>{t.statDatasets}</span><strong>{datasets}</strong></div>
        <div className="src-stat"><span>{t.statAttention}</span><strong className={attention ? "is-err" : undefined}>{attention}</strong></div>
      </div>

      {expired.length > 0 && (
        <div className="src-banner" role="status">
          <span>{t.expiredBanner(expired.length)}</span>
          <PermittedButton permission="source.write" variant="secondary" size="sm" disabled={busy} onClick={() => setConfirm(expired)}>
            {t.removeExpired}
          </PermittedButton>
        </div>
      )}

      <div className="src-list__bar">
        <SegmentedControl<Filter>
          aria-label={t.filterLabel}
          value={filter}
          onChange={setFilter}
          options={(Object.keys(FILTERS) as Filter[]).map((f) => ({
            value: f,
            label: t.filters[f],
            count: sources.filter(FILTERS[f]).length,
          }))}
        />
        <PermittedButton
          permission="source.write"
          variant="danger"
          size="sm"
          leftIcon={<IconTrash size={15} aria-hidden="true" />}
          disabled={!chosen.length || busy}
          onClick={() => setConfirm(chosen)}
        >
          {t.removeSelected(chosen.length)}
        </PermittedButton>
      </div>
      {progress && <p className="src-muted" role="status">{t.removingMany(progress.done, progress.total)}</p>}
      {failures.length > 0 && <p className="src-error" role="alert">{t.removeManyFailed(failures)}</p>}

      <section className="src-card src-list" aria-label={t.title}>
        {shown.length === 0 ? (
          <p className="src-muted src-list__empty">{t.noneMatch}</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th scope="col" className="src-list__check">
                  <input type="checkbox" aria-label={t.selectAll} checked={allShownSelected} disabled={!removable.length || busy} onChange={toggleAll} />
                </th>
                <th scope="col">{t.columns.name}</th>
                <th scope="col">{t.columns.type}</th>
                <th scope="col">{t.columns.status}</th>
                <th scope="col" className="is-num">{t.columns.rows}</th>
                <th scope="col">{t.columns.usedBy}</th>
                <th scope="col">{t.columns.added}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((s) => {
                const exp = expiry(s);
                const readers = readersOf(s);
                return (
                  <tr key={s.id} className={selected.has(s.id) ? "is-selected" : undefined}>
                    <td className="src-list__check">
                      <input
                        type="checkbox"
                        aria-label={t.select(s.name)}
                        checked={selected.has(s.id)}
                        disabled={s.status === "importing" || busy}
                        onChange={() => toggle(s.id)}
                      />
                    </td>
                    <td>
                      <Link to={`?source_id=${encodeURIComponent(s.id)}`} onClick={() => open(s.id)} className="src-list__name">
                        {s.name}
                      </Link>
                      {exp && (
                        <span className={`src-temp${exp.expired ? " is-expired" : ""}`}>
                          {exp.expired ? t.expired : `${t.temporary} · ${t.expiresIn(exp.days)}`}
                        </span>
                      )}
                      <span className={s.status === "failed" ? "src-list__sub is-err" : "src-list__sub"}>
                        {s.status === "failed" ? s.details?.last_error : s.description}
                      </span>
                    </td>
                    <td>{kindLine(s)}</td>
                    <td><StatusChip status={s.status} /></td>
                    <td className="is-num">{s.status === "ready" ? (s.details?.rows ?? 0).toLocaleString() : "—"}</td>
                    <td>
                      {readers.length ? (
                        <span title={readers.join("\n")}>{t.usedByPipelines(pipelinesOf(s))}</span>
                      ) : (
                        <span className="src-muted">{t.unused}</span>
                      )}
                    </td>
                    <td>{[s.owner, ago(s.created_at)].filter(Boolean).join(" · ")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      <ConfirmDialog
        open={confirm !== null}
        title={t.removeManyTitle(confirm?.length ?? 0)}
        description={t.removeManyDescription(unusedCount, (confirm?.length ?? 0) - unusedCount)}
        confirmLabel={t.remove}
        tone="danger"
        onCancel={() => setConfirm(null)}
        onConfirm={() => confirm && removeAll(confirm)}
      />
    </>
  );
}
