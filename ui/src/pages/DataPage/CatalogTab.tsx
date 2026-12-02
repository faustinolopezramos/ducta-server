import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { IconDatabase } from "@tabler/icons-react";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { useProjectDatasets, type ProjectDataset } from "../../api/queries/datasets";
import { useUnderstandDatasets, type UnderstandDataset } from "../../api/understandApi";
import { ago } from "../../components/Understand/bits";
import { routes } from "../../utils/routes";

interface Row {
  dataset: ProjectDataset;
  profile: UnderstandDataset["profile"] | null;
}

const LAYER_ORDER: Record<string, number> = { bronze: 0, silver: 1, gold: 2 };

function endpoints(list: ProjectDataset["producers"]): string {
  const names = [...new Set(list.map((e) => e.pipeline ?? e.node))];
  return names.length ? names.join(", ") : "—";
}

/**
 * Every dataset the project declares — what its pipelines read and write — with
 * who produces it, who consumes it and whether it has been profiled. The one
 * list of "what data does this project have"; Sources only adds to it.
 */
export function CatalogTab({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const { data, isLoading, isError } = useProjectDatasets(projectId);
  const { data: understood = [] } = useUnderstandDatasets(projectId);
  const [query, setQuery] = useState("");

  const rows = useMemo<Row[]>(() => {
    const profiles = new Map(understood.map((u) => [u.name, u.profile]));
    const q = query.trim().toLowerCase();
    return (data?.datasets ?? [])
      .filter((d) => !q || d.name.toLowerCase().includes(q) || (d.description ?? "").toLowerCase().includes(q))
      .map((dataset) => ({ dataset, profile: profiles.get(dataset.name) ?? null }));
  }, [data, understood, query]);

  const columns: DataTableColumn<Row>[] = [
    {
      key: "name",
      header: "Dataset",
      sortable: true,
      sortValue: (r) => r.dataset.name,
      cell: (r) => (
        <span className="catalog-name">
          <span className="catalog-swatch" data-layer={r.dataset.layer ?? undefined} aria-hidden="true" />
          <Link className="mono" to={routes.dataset(projectId, r.dataset.name)} onClick={(e) => e.stopPropagation()}>
            {r.dataset.name}
          </Link>
        </span>
      ),
    },
    {
      key: "layer",
      header: "Layer",
      width: "96px",
      sortable: true,
      sortValue: (r) => LAYER_ORDER[r.dataset.layer ?? ""] ?? 9,
      cell: (r) => <span className="catalog-dim">{r.dataset.layer ?? "—"}</span>,
    },
    { key: "format", header: "Format", width: "96px", cell: (r) => <span className="catalog-dim">{r.dataset.format ?? "—"}</span> },
    { key: "producers", header: "Written by", cell: (r) => endpoints(r.dataset.producers) },
    { key: "consumers", header: "Read by", cell: (r) => endpoints(r.dataset.consumers) },
    {
      key: "profile",
      header: "Profile",
      width: "180px",
      cell: (r) =>
        r.profile ? (
          <span className="catalog-dim">
            {r.profile.rows.toLocaleString()} rows · {ago(r.profile.created_at)}
          </span>
        ) : (
          <span className="catalog-dim">Not profiled</span>
        ),
    },
  ];

  const total = data?.datasets.length ?? 0;
  if (!isLoading && !isError && total === 0) {
    return (
      <EmptyState
        icon={IconDatabase}
        title="No datasets in the catalog yet"
        description="Datasets appear here when a pipeline reads or writes them, or when you add a file or database in Sources."
        action={
          <Link className="tui-btn tui-btn--primary tui-btn--md" to={routes.data(projectId, "sources")}>
            <span className="tui-btn__content"><span className="tui-btn__label">Add a source</span></span>
          </Link>
        }
      />
    );
  }

  return (
    <div className="catalog">
      <div className="catalog-toolbar">
        <input
          className="input-field catalog-search"
          type="search"
          placeholder="Filter datasets"
          aria-label="Filter datasets"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span className="catalog-count">{total} dataset{total === 1 ? "" : "s"}</span>
      </div>
      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(r) => r.dataset.name}
        loading={isLoading}
        error={isError ? "Could not load the catalog." : undefined}
        empty="No dataset matches the filter."
        onRowClick={(r) => navigate(routes.dataset(projectId, r.dataset.name))}
      />
    </div>
  );
}
