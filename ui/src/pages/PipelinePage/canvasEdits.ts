/** Pure rules for editing the graph on the canvas. */

/** Would `to` reading from `from` close a loop? True when `to` is already upstream of `from`. */
export function wouldCycle(from: string, to: string, parents: Map<string, string[]>): boolean {
  if (from === to) return true;
  const seen = new Set<string>();
  const stack = [from];
  while (stack.length) {
    const id = stack.pop()!;
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...(parents.get(id) ?? []));
  }
  return false;
}

/** Of what `from` writes, what `to` does not read yet — what a connection would add. */
export function datasetsToConnect(fromOutputs: string[], toInputs: string[]): string[] {
  const reads = new Set(toInputs);
  return fromOutputs.filter((d) => !reads.has(d));
}

const NODE_NAME = /^[A-Za-z_][A-Za-z0-9_.-]*$/;

/** A node name the format-2 loader accepts, not taken. Null when fine. */
export function nodeNameError(name: string, taken: ReadonlySet<string>): string | null {
  if (!name) return "A node needs a name.";
  if (!NODE_NAME.test(name)) return "Start with a letter or _, then letters, digits, _, - or .";
  if (taken.has(name)) return `“${name}” already exists. Node names are unique in the project.`;
  return null;
}

/** `src.silver:clean` — a module path and a function. Null when fine. */
export function runError(run: string): string | null {
  if (!run) return null; // optional: an ingest node has none
  return /^[A-Za-z_][\w.]*:[A-Za-z_]\w*$/.test(run) ? null : "Write it as module.path:function, e.g. src.silver:clean";
}

/**
 * A new output the catalog can place: its name has exactly three parts
 * (`layer.folder.table`), from which Ducta derives where it is written. A
 * dataset the catalog already declares is fine whatever its name.
 */
export function outputNameError(name: string, known: readonly string[]): string | null {
  if (!name || known.includes(name)) return null;
  const parts = name.replace(/\//g, ".").split(".").filter(Boolean);
  if (parts.length === 3) return null;
  return `A new dataset is named layer.folder.table, e.g. ${suggestOutputName(name)}`;
}

/** A three-part name close to *name*: `silver.orders_clean` → `silver.orders.orders_clean`. */
export function suggestOutputName(name: string): string {
  const parts = name.replace(/\//g, ".").split(".").filter(Boolean);
  if (parts.length === 3) return parts.join(".");
  const table = parts[parts.length - 1] || "table";
  const layer = parts.length > 1 ? parts[0] : "silver";
  const folder = parts.length > 3 ? parts[1] : table.split("_")[0] || table;
  return `${layer}.${folder}.${table}`;
}

/** A server refusal without the file:line it points at in the catalog or a pipeline. */
export function plainServerError(message: string): string {
  return message
    .replace(/^The change would leave the project invalid:\s*/i, "")
    .replace(/\b[\w./-]+\.ya?ml:\d+\s*/g, "")
    .replace(/\s+—\s+/g, ": ")
    .replace(/^[\s—:-]+/, "")
    .trim();
}

/** The parameter name a dataset gets: its last segment as an identifier (as the server does). */
export function aliasFor(dataset: string): string {
  const base = (dataset.split(".").pop() ?? "data").replace(/[^A-Za-z0-9_]/g, "_") || "data";
  return /^\d/.test(base) ? `_${base}` : base;
}

/** `src/silver.py` → `src.silver`. */
export function moduleOf(file: string): string {
  return file.replace(/\.py$/, "").replace(/\/__init__$/, "").split("/").join(".");
}

/**
 * A node name for a function dropped on the canvas: its module's last part as
 * the namespace (`src.silver:clean_orders` → `silver.clean_orders`).
 */
export function suggestNodeName(run: string): string {
  const [module, fn = ""] = run.split(":");
  const ns = module.split(".").filter((p) => p !== "src").pop();
  return ns ? `${ns}.${fn}` : fn;
}

/** The dataset a function's first parameter names, if one does (`def clean(orders)` → `bronze.sales.orders`). */
export function datasetForParam(param: string | undefined, datasets: string[]): string | undefined {
  if (!param) return undefined;
  return datasets.find((d) => aliasFor(d) === param) ?? datasets.find((d) => aliasFor(d).endsWith(param));
}

/** What "Use in a pipeline" proposes for a dataset: `sources.orders` → pipeline, node, output and function. */
export function proposalFor(dataset: string) {
  const slug = aliasFor(dataset).toLowerCase();
  return {
    pipeline: `silver.${slug}`,
    node: `silver.clean_${slug}`,
    output: `silver.${slug}.${slug}_clean`,
    run: `src.silver:clean_${slug}`,
    alias: aliasFor(dataset),
  };
}
