import type { SourceColumn } from "../../api/sourcesApi";
import { sourcesText as t } from "../../i18n/sources.en";

/** The columns, each with the word for what it holds. */
export function ColumnChips({ columns }: { columns: SourceColumn[] }) {
  return (
    <ul className="src-cols" aria-label="Columns">
      {columns.map((c) => (
        <li key={c.name} className="src-cols__item" title={c.type}>
          <strong>{c.name}</strong> · {c.label}
        </li>
      ))}
    </ul>
  );
}

function cell(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  // Whole numbers are often ids and codes (1001, 2024): no thousands separator.
  if (typeof value === "number")
    return Number.isInteger(value) ? String(value) : value.toLocaleString(undefined, { maximumFractionDigits: 6 });
  return String(value);
}

/** The first rows, numbers to the right. */
export function PreviewTable({
  columns,
  rows,
  total,
}: {
  columns: SourceColumn[];
  rows: Record<string, unknown>[];
  total: number;
}) {
  const numeric = new Set(columns.filter((c) => c.kind === "integer" || c.kind === "decimal").map((c) => c.name));
  return (
    <div className="src-table">
      <table>
        <caption>{t.firstRows(rows.length, total)}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.name} scope="col" className={numeric.has(c.name) ? "is-num" : undefined}>
                {c.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c.name} className={numeric.has(c.name) ? "is-num" : undefined}>
                  {cell(row[c.name])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
