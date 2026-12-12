import { parse } from "yaml";
import type { AIDraft } from "../../api/aiApi";
import "./IntentDraftSummary.css";

type Row = Record<string, unknown>;

export interface DraftedIntent {
  name: string;
  want: string;
  from: string[];
  produces: string;
  grain: string[];
  columns: [string, string][];
  examples: { name: string; given: [string, Row[]][]; expect: Row[] }[];
}

const INTENT_FILE = /^intents\/[^/]+\.intent\.yaml$/;

/** The drafted intent, read from the draft's intent file (null when it does not parse). */
export function readDraftedIntent(draft: AIDraft): DraftedIntent | null {
  const file = draft.file_contents.find((f) => INTENT_FILE.test(f.path));
  return file ? readIntent(file.path, file.content) : null;
}

/** An intent file's text, read for a person (null when it does not parse). */
export function readIntent(path: string, content: string): DraftedIntent | null {
  let data: Record<string, unknown>;
  try {
    data = parse(content) as Record<string, unknown>;
  } catch {
    return null;
  }
  if (!data || typeof data !== "object") return null;
  const list = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : typeof v === "string" ? [v] : []);
  const columns = Object.entries((data.columns as Record<string, Record<string, unknown>>) ?? {}).map(
    ([name, spec]) => [name, String(spec?.type ?? "")] as [string, string],
  );
  const examples = (Array.isArray(data.examples) ? data.examples : []).map((raw: Record<string, unknown>, i) => ({
    name: String(raw?.name ?? `example ${i + 1}`),
    given: Object.entries((raw?.given as Record<string, Row[]>) ?? {}).map(
      ([ds, rows]) => [ds, Array.isArray(rows) ? rows : []] as [string, Row[]],
    ),
    expect: Array.isArray(raw?.expect) ? (raw.expect as Row[]) : [],
  }));
  return {
    name: path.replace(/^intents\//, "").replace(/\.intent\.yaml$/, ""),
    want: String(data.want ?? "").trim(),
    from: list(data.from),
    produces: String(data.produces ?? ""),
    grain: list(data.grain),
    columns,
    examples,
  };
}

const cell = (v: unknown) => (v === null || v === undefined ? "null" : String(v));

/** Rows under their column names: every key any row has, in the order first seen. */
function Rows({ rows, label }: { rows: Row[]; label: string }) {
  if (!rows.length) return <div className="ai-dim">no row</div>;
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row ?? {})))];
  return (
    <div className="intent-draft__table-wrap">
      <table className="intent-draft__table" aria-label={label}>
        <thead>
          <tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c} className={typeof row?.[c] === "number" ? "is-num" : undefined}>{cell(row?.[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * A drafted intent (`ducta-server new`): what it says, and its examples — the
 * contract a model proposed, which a person checks before compiling it.
 */
export function IntentDraftSummary({ draft }: { draft: AIDraft }) {
  const intent = readDraftedIntent(draft);
  if (!intent) return null;
  return <IntentSummary intent={intent} isNew={draft.new_datasets.includes(intent.produces)} />;
}

/** One intent as a person checks it: what it says, then its examples as tables. */
export function IntentSummary({ intent, isNew = false }: { intent: DraftedIntent; isNew?: boolean }) {
  return (
    <div className="intent-draft">
      <section className="intent-draft__card" aria-label="The intent">
        <div className="intent-draft__eyebrow">Intent · {intent.name}</div>
        <p className="intent-draft__want">{intent.want}</p>
        <p className="ai-dim">
          from <b>{intent.from.join(", ")}</b> → <b>{intent.produces}</b>
          {isNew && <span className="intent-draft__chip">new</span>}
        </p>
        {intent.grain.length > 0 && (
          <p className="ai-dim">
            grain <b>{intent.grain.join(", ")}</b>
          </p>
        )}
        <p className="ai-dim">
          columns{" "}
          {intent.columns.map(([name, type], i) => (
            <span key={name}>
              {i > 0 && " · "}
              <b>{name}</b> {type}
            </span>
          ))}
        </p>
      </section>
      <section className="intent-draft__card intent-draft__card--examples" aria-label="Examples to check">
        <div className="intent-draft__eyebrow intent-draft__eyebrow--warn">
          Examples proposed by the model: check every row
        </div>
        {intent.examples.map((ex) => (
          <div key={ex.name} className="intent-draft__example">
            <div className="intent-draft__example-name">{ex.name}</div>
            {ex.given.map(([ds, rows]) => (
              <div key={ds}>
                <div className="intent-draft__label">Given {ds}</div>
                <Rows rows={rows} label={`${ex.name}: given ${ds}`} />
              </div>
            ))}
            <div className="intent-draft__label">Expected result</div>
            <Rows rows={ex.expect} label={`${ex.name}: expected result`} />
          </div>
        ))}
        <p className="ai-dim">
          They are the contract: the code is written until these rows come out, so each expected
          row must follow from the rows given in its own example.
        </p>
      </section>
    </div>
  );
}
