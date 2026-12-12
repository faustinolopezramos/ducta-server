/**
 * Analysis (Horizon 2, ADR 0008): data products published from certified runs, and the
 * dashboards, reports and insights that read only them. Every number names its run.
 */
import { useState } from "react";
import { useParams } from "react-router-dom";
import { PageContainer, PageHeader } from "../../components/ui";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { apiErrorMessage } from "../../api/mutations/errors";
import { useProjectDatasets } from "../../api/queries/datasets";
import { Button } from "../../components/ui";
import {
  reportUrl, useAddTile, useCreateDashboard, useDashboard, useDashboards, useDataProducts,
  useInsights, usePublishProduct, useRefreshDashboard, type DataProduct, type Tile,
} from "../../api/analysisApi";
import { analysisText as t } from "../../i18n/analysis.en";
import "./analysis.css";

const list = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);

function Publish({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const publish = usePublishProduct(projectId);
  const { data: catalog } = useProjectDatasets(projectId);
  // Outputs first: a data product is published from what a pipeline writes.
  const names = (catalog?.datasets ?? [])
    .filter((d) => d.producers.length > 0)
    .map((d) => d.name)
    .sort();
  const [form, setForm] = useState({ dataset: "", name: "", metrics: "", dimensions: "", freshness: "" });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [k]: e.target.value });
  const submit = () =>
    publish.mutate(
      { dataset: form.dataset.trim(), name: form.name.trim(), metrics: list(form.metrics), dimensions: list(form.dimensions),
        freshness_hours: form.freshness ? Number(form.freshness) : null },
      {
        onSuccess: () => {
          setForm({ dataset: "", name: "", metrics: "", dimensions: "", freshness: "" });
          setOpen(false);
        },
      },
    );
  if (!open)
    return (
      <div className="ana-publish-cta">
        <PermittedButton permission="pipeline.write" variant="secondary" size="sm" onClick={() => setOpen(true)}>
          {t.publish}
        </PermittedButton>
      </div>
    );
  return (
    <section className="ana-card" aria-labelledby="ana-publish">
      <h3 id="ana-publish" className="ana-h3">{t.publish}</h3>
      <label className="ana-label">
        {t.dataset}
        {names.length > 0 ? (
          <select value={form.dataset} onChange={set("dataset")}>
            <option value="" disabled>{t.pickDataset}</option>
            {names.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        ) : (
          <input value={form.dataset} onChange={set("dataset")} />
        )}
        <span className="ana-help">{t.datasetHelp}</span>
      </label>
      <label className="ana-label">{t.name}<input value={form.name} onChange={set("name")} /></label>
      <label className="ana-label">
        {t.metrics}<input value={form.metrics} onChange={set("metrics")} />
        <span className="ana-help">{t.listHelp}</span>
      </label>
      <label className="ana-label">
        {t.dimensions}<input value={form.dimensions} onChange={set("dimensions")} />
        <span className="ana-help">{t.listHelp}</span>
      </label>
      <label className="ana-label">{t.freshness}<input type="number" min={1} value={form.freshness} onChange={set("freshness")} /></label>
      <div className="ana-actions">
        <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>{t.cancel}</Button>
        <PermittedButton permission="pipeline.write" size="sm" loading={publish.isPending}
          disabled={!form.dataset.trim() || !form.name.trim()} onClick={submit}>{t.publishShort}</PermittedButton>
      </div>
      {publish.isError && <p role="alert" className="ana-error">{apiErrorMessage(publish.error)}</p>}
    </section>
  );
}

function ProductLine({ product }: { product: DataProduct }) {
  const f = product.freshness;
  return (
    <>
      <span>{product.name}</span>
      <span className="ana-muted">{product.dataset}</span>
      <span className="ana-muted">
        {f?.certified ? t.certifiedRun(f.certified.run_id, f.certified.certified_by?.username) : t.notCertified}
      </span>
      {f?.newer_uncertified && <span className="ana-warn">{t.newerUncertified}</span>}
    </>
  );
}

function Insights({ projectId, productId }: { projectId: string; productId: string }) {
  const insights = useInsights(projectId, productId);
  if (insights.isLoading) return null;
  if (insights.isError) return <p role="alert" className="ana-error">{apiErrorMessage(insights.error)}</p>;
  const found = insights.data?.insights ?? [];
  return (
    <section className="ana-card" aria-labelledby="ana-insights">
      <h3 id="ana-insights" className="ana-h3">{t.insights}</h3>
      {found.length === 0 && <p className="ana-muted">{t.noInsights}</p>}
      {found.map((i) => (
        <details key={`${i.kind}-${i.metric}`}>
          <summary>{i.sentence}</summary>
          <p className="ana-muted">{t.evidence}: {i.evidence.periods.map((p, n) => `${p}: ${i.evidence.values[n]}`).join(" · ")}</p>
          {i.evidence.sql && <pre className="ana-pre">{i.evidence.sql}</pre>}
        </details>
      ))}
    </section>
  );
}

function TileCard({ tile }: { tile: Tile }) {
  const result = tile.snapshot?.answer.result;
  return (
    <article className="ana-card">
      <h4 className="ana-h3">{tile.title}</h4>
      <span className="ana-muted">{tile.data_product}</span>
      {result ? (
        <div className="ana-table-wrap">
          <table className="ana-table">
            <thead><tr>{result.columns.map((c) => <th key={c.name}>{c.name}</th>)}</tr></thead>
            <tbody>{result.rows.slice(0, 50).map((r, i) => (
              <tr key={i}>{r.map((v, j) => <td key={j}>{v == null ? "" : String(v)}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className="ana-muted">{t.notComputed}</p>}
      {tile.snapshot && <span className="ana-muted">{t.fromRun(tile.snapshot.run_id)}</span>}
      {(tile.warnings ?? []).filter((w) => !tile.snapshot || !w.startsWith("Not computed")).map((w) => (
        <span key={w} className="ana-warn">{w}</span>
      ))}
    </article>
  );
}

function AddTile({ projectId, dashboardId, products }: { projectId: string; dashboardId: string; products: DataProduct[] }) {
  const add = useAddTile(projectId, dashboardId);
  const [title, setTitle] = useState("");
  const [productId, setProductId] = useState("");
  const [metric, setMetric] = useState("");
  const [dimension, setDimension] = useState("");
  const product = products.find((p) => p.id === productId);
  const submit = () =>
    add.mutate(
      { title: title.trim(), product_id: productId,
        plan: dimension ? { intent: "breakdown", metrics: [metric], dimensions: [dimension] } : { intent: "value", metrics: [metric] } },
      { onSuccess: () => { setTitle(""); setMetric(""); setDimension(""); } },
    );
  return (
    <section className="ana-card" aria-labelledby="ana-add-tile">
      <h3 id="ana-add-tile" className="ana-h3">{t.addTile}</h3>
      <label className="ana-label">{t.tileTitle}<input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <label className="ana-label">{t.tileProduct}
        <select value={productId} onChange={(e) => { setProductId(e.target.value); setMetric(""); setDimension(""); }}>
          <option value="" />
          {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      <label className="ana-label">{t.tileMetric}
        <select value={metric} onChange={(e) => setMetric(e.target.value)}>
          <option value="" />
          {(product?.metrics ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
      </label>
      <label className="ana-label">{t.tileDimension}
        <select value={dimension} onChange={(e) => setDimension(e.target.value)}>
          <option value="" />
          {(product?.dimensions ?? []).map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </label>
      <PermittedButton permission="pipeline.write" variant="secondary" loading={add.isPending}
        disabled={!title.trim() || !productId || !metric} onClick={submit}>{t.add}</PermittedButton>
      {add.isError && <p role="alert" className="ana-error">{apiErrorMessage(add.error)}</p>}
    </section>
  );
}

function DashboardView({ projectId, dashboardId, products }: { projectId: string; dashboardId: string; products: DataProduct[] }) {
  const board = useDashboard(projectId, dashboardId);
  const refresh = useRefreshDashboard(projectId, dashboardId);
  if (!board.data) return null;
  return (
    <section className="ana-col" aria-label={board.data.name}>
      <div className="ana-actions">
        <h3 className="ana-h3">{board.data.name}</h3>
        <PermittedButton permission="pipeline.write" variant="secondary" loading={refresh.isPending}
          onClick={() => refresh.mutate()}>{t.refresh}</PermittedButton>
        <a href={reportUrl(projectId, dashboardId)} target="_blank" rel="noreferrer">{t.report}</a>
      </div>
      {refresh.isError && <p role="alert" className="ana-error">{apiErrorMessage(refresh.error)}</p>}
      <div className="ana-tiles">{board.data.tiles.map((tile) => <TileCard key={tile.id} tile={tile} />)}</div>
      <AddTile projectId={projectId} dashboardId={dashboardId} products={products} />
    </section>
  );
}

export function AnalysisPage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const products = useDataProducts(projectId);
  const dashboards = useDashboards(projectId);
  const create = useCreateDashboard(projectId);
  const [product, setProduct] = useState<string | null>(null);
  const [board, setBoard] = useState<string | null>(null);
  const [name, setName] = useState("");
  const items = products.data ?? [];
  return (
    <PageContainer>
      <PageHeader title={t.title} description={t.subtitle} />
      <div className="ana-layout">
        <div className="ana-col">
          <section className="ana-card" aria-labelledby="ana-products">
            <h3 id="ana-products" className="ana-h3">{t.products}</h3>
            {products.isError && <p role="alert" className="ana-error">{apiErrorMessage(products.error)}</p>}
            {items.length === 0 && !products.isLoading && <p className="ana-muted">{t.noProducts}</p>}
            <ul className="ana-list">
              {items.map((p) => (
                <li key={p.id} className={p.id === product ? "is-on" : undefined}>
                  <button type="button" onClick={() => setProduct(p.id)}><ProductLine product={p} /></button>
                </li>
              ))}
            </ul>
          </section>
          <Publish projectId={projectId} />
          <section className="ana-card" aria-labelledby="ana-dashboards">
            <h3 id="ana-dashboards" className="ana-h3">{t.dashboards}</h3>
            <ul className="ana-list">
              {(dashboards.data ?? []).map((d) => (
                <li key={d.id} className={d.id === board ? "is-on" : undefined}>
                  <button type="button" onClick={() => setBoard(d.id)}>{d.name}</button>
                </li>
              ))}
            </ul>
            <label className="ana-label">{t.newDashboard}<input value={name} onChange={(e) => setName(e.target.value)} /></label>
            <PermittedButton permission="pipeline.write" variant="secondary" loading={create.isPending} disabled={!name.trim()}
              onClick={() => create.mutate(name.trim(), { onSuccess: (d) => { setName(""); setBoard(d.id); } })}>{t.create}</PermittedButton>
            {create.isError && <p role="alert" className="ana-error">{apiErrorMessage(create.error)}</p>}
          </section>
        </div>
        <div className="ana-col">
          {product && <Insights projectId={projectId} productId={product} />}
          {board && <DashboardView projectId={projectId} dashboardId={board} products={items} />}
        </div>
      </div>
    </PageContainer>
  );
}
