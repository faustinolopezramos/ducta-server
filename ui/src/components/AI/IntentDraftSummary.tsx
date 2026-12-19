import { useState } from "react";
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
  /** Name, type, and the rest of what it declares as text (its rule, its description). */
  columns: [string, string, string][];
  examples: { name: string; given: [string, Row[]][]; expect: Row[] }[];
  /** The words the intent itself uses (what it wants, its columns, grain and rules). */
  words: ReadonlySet<string>;
}

/** "Tuition_USD" → tuition, usd: a name or a text as words that can be compared. */
const wordsOf = (text: string): string[] =>
  (text.replace(/([a-z0-9])([A-Z])/g, "$1 $2").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).map((w) =>
    w.length > 3 ? w.replace(/s$/, "") : w,
  );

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
    ([name, spec]) =>
      [name, String(spec?.type ?? ""), JSON.stringify({ ...spec, type: undefined })] as [string, string, string],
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
    // Not `from`/`produces`: a dataset's name says nothing about which columns count.
    words: new Set(
      wordsOf(JSON.stringify({ ...data, examples: undefined, from: undefined, produces: undefined })),
    ),
  };
}

const cell = (v: unknown) => (v === null || v === undefined ? "null" : String(v));

/** More columns than this beside the ones the intent names, and they fold. */
const REST_SHOWN = 3;

const namesOf = (rows: Row[]) => [...new Set(rows.flatMap((row) => Object.keys(row ?? {})))];

/** Whether the intent speaks of a column: by a word of its name, or by a value it holds ("cancelled"). */
function isNamed(column: string, rows: Row[], words: ReadonlySet<string>): boolean {
  if (wordsOf(column).some((w) => words.has(w))) return true;
  return rows.some((row) => {
    const value = row?.[column];
    const [word, ...more] = typeof value === "string" ? wordsOf(value) : [];
    return word !== undefined && word.length > 2 && more.length === 0 && words.has(word);
  });
}

/**
 * The columns that must stay in sight for a person to check the examples, or null to show
 * them all: when a result column has no visible origin among the ones the intent names
 * (`revenue` from `amount`), folding could hide the very values it is computed from.
 */
function columnsToCheck(intent: DraftedIntent, given: [string, Row[]][]): ReadonlySet<string> | null {
  const named = given.flatMap(([, rows]) => namesOf(rows).filter((c) => isNamed(c, rows, intent.words)));
  // Short words are units and ids (usd, id): they do not tell where a value comes from.
  const origins = new Set(named.flatMap(wordsOf).filter((w) => w.length > 3));
  const exact = new Set(named.map((c) => c.toLowerCase()));
  const traced = intent.columns.every(
    ([name, , spec]) => exact.has(name.toLowerCase()) || wordsOf(`${name} ${spec}`).some((w) => origins.has(w)),
  );
  return traced ? new Set(named) : null;
}

/**
 * Rows under their column names, the ones the intent names first. A source with 31
 * columns hid the two that decide it: the rest wait behind a button.
 */
function Rows({ rows, label, keep }: { rows: Row[]; label: string; keep?: ReadonlySet<string> | null }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return <div className="ai-dim">no row</div>;
  const names = namesOf(rows);
  const kept = names.filter((c) => keep?.has(c));
  const rest = names.filter((c) => !keep?.has(c));
  const folds = kept.length > 0 && rest.length > REST_SHOWN;
  const columns = !folds ? names : all ? [...kept, ...rest] : kept;
  return (
    <>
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
    {folds && (
      <button type="button" className="intent-draft__more" aria-expanded={all} onClick={() => setAll(!all)}>
        {all ? "Only the columns the result names" : `Show ${rest.length} more columns the result does not name`}
      </button>
    )}
    </>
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
      <section className="intent-draft__card" aria-label="The result wanted">
        <div className="intent-draft__eyebrow">Result wanted · {intent.name}</div>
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
        {intent.examples.map((ex) => {
          const keep = columnsToCheck(intent, ex.given);
          return (
          <div key={ex.name} className="intent-draft__example">
            <div className="intent-draft__example-name">{ex.name}</div>
            {ex.given.map(([ds, rows]) => (
              <div key={ds}>
                <div className="intent-draft__label">Given {ds}</div>
                <Rows rows={rows} label={`${ex.name}: given ${ds}`} keep={keep} />
              </div>
            ))}
            <div className="intent-draft__label">Expected result</div>
            <Rows rows={ex.expect} label={`${ex.name}: expected result`} />
          </div>
          );
        })}
        <p className="ai-dim">
          They are the contract: the code is written until these rows come out, so each expected
          row must follow from the rows given in its own example.
        </p>
      </section>
    </div>
  );
}
