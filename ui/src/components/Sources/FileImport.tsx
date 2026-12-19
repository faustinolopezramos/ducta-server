import { useState } from "react";
import { IconAlertTriangle, IconCopy, IconFileSpreadsheet } from "@tabler/icons-react";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { useImportUpload, useUploadPreview, type FileOptions, type Source, type Upload } from "../../api/sourcesApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { sourcesText as t } from "../../i18n/sources.en";
import { ColumnChips, PreviewTable } from "./PreviewTable";

const ENCODINGS = ["utf-8", "cp1252", "latin-1", "utf-16", "utf-8-sig"];

function sizeOf(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function nameFor(filename: string): string {
  const stem = filename.replace(/\.(csv|tsv|txt|xlsx|xls)$/i, "").replace(/[_-]+/g, " ").trim();
  return stem ? stem.charAt(0).toUpperCase() + stem.slice(1) : filename;
}

/**
 * Check a file before importing it: how it is read (sheet, header, separator,
 * decimals, encoding — each starts as detected), what Ducta found (columns in
 * words, the first rows, the rows it cannot read), then a name and Import.
 */
export function FileImport({
  projectId,
  upload,
  onImported,
  onCancel,
  onAnother,
  onOpenSource,
}: {
  projectId: string;
  upload: Upload;
  onImported: (source: Source) => void;
  onCancel: () => void;
  onAnother: () => void;
  /** Show a source of the project (the one this file duplicates). */
  onOpenSource?: (id: string) => void;
}) {
  const [options, setOptions] = useState<FileOptions>({});
  const { data, isFetching, error } = useUploadPreview(projectId, upload.upload_id, options);
  const current = data ?? upload;
  const preview = current.preview;
  const detected = preview.detected as Record<string, string | boolean>;
  const [name, setName] = useState(nameFor(upload.filename));
  const [description, setDescription] = useState("");
  const [skip, setSkip] = useState(true);
  const duplicate = upload.duplicate_of ?? null;
  // null: not decided yet; a source id: replace it; "": a new source.
  const [replace, setReplace] = useState<string | null>(duplicate ? null : "");
  const [temporary, setTemporary] = useState(false);
  const [days, setDays] = useState(7);
  const importing = useImportUpload(projectId);
  const csv = preview.kind === "csv";
  const effective = preview.options;
  const set = (patch: FileOptions) => setOptions((o) => ({ ...o, ...patch }));
  const rows = preview.total_rows;

  const submit = () =>
    importing.mutate(
      {
        uploadId: upload.upload_id,
        name: name.trim(),
        description: description.trim(),
        options: effective,
        skipInvalidRows: skip,
        ...(replace ? { replace } : {}),
        ...(temporary ? { temporaryDays: days } : {}),
      },
      { onSuccess: onImported },
    );

  return (
    <div className="src-flow">
      <header className="src-flow__head">
        <span className="src-file-icon" aria-hidden="true">
          <IconFileSpreadsheet size={22} />
        </span>
        <div>
          <h2 className="src-h2">{upload.filename}</h2>
          <p className="src-muted">
            {upload.kind === "csv" ? "CSV" : "Excel workbook"} · {sizeOf(upload.size)} · {t.checkedSafe}
          </p>
        </div>
        <button type="button" className="src-link" onClick={onAnother}>
          {t.anotherFile}
        </button>
      </header>

      <div className="src-split">
        <section className="src-card src-card--side" aria-labelledby="src-read">
          <h3 id="src-read" className="src-h3">{t.howToRead}</h3>
          {preview.sheets && preview.sheets.length > 0 && (
            <Field label={t.sheet}>
              <select value={effective.sheet} onChange={(e) => set({ sheet: e.target.value })}>
                {preview.sheets.map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.name}
                    {s.visible ? "" : ` (${t.hiddenSheet})`}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <label className="src-check">
            <input type="checkbox" checked={!!effective.header} onChange={(e) => set({ header: e.target.checked })} />
            {t.header}
          </label>
          {csv && (
            <fieldset className="src-fieldset">
              <legend>{t.csvOptions}</legend>
              <Field label={t.separator}>
                <select value={effective.delimiter} onChange={(e) => set({ delimiter: e.target.value })}>
                  {Object.entries(t.separators).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                      {detected.delimiter === value ? ` (${t.detected})` : ""}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t.decimal}>
                <select value={effective.decimal} onChange={(e) => set({ decimal: e.target.value as "." | "," })}>
                  {Object.entries(t.decimals).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                      {detected.decimal === value ? ` (${t.detected})` : ""}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t.encoding}>
                <select value={effective.encoding} onChange={(e) => set({ encoding: e.target.value })}>
                  {Array.from(new Set([String(effective.encoding ?? ""), ...ENCODINGS]))
                    .filter(Boolean)
                    .map((enc) => (
                      <option key={enc} value={enc}>
                        {enc}
                        {detected.encoding === enc ? ` (${t.detected})` : ""}
                      </option>
                    ))}
                </select>
              </Field>
            </fieldset>
          )}
        </section>

        <div className="src-main">
          <section className="src-card" aria-labelledby="src-found" aria-busy={isFetching}>
            <div className="src-card__row">
              <h3 id="src-found" className="src-h3">{t.found}</h3>
              <span className="src-muted">{t.rowsColumns(rows, preview.columns.length)}</span>
            </div>
            {error ? (
              <p role="alert" className="src-error">{apiErrorMessage(error)}</p>
            ) : (
              <>
                <ColumnChips columns={preview.columns} />
                <PreviewTable columns={preview.columns} rows={preview.rows.slice(0, 10)} total={rows} />
              </>
            )}
          </section>

          {preview.invalid_rows > 0 && (
            <div role="status" className="src-warn">
              <IconAlertTriangle size={20} aria-hidden="true" />
              <div>
                <strong>{t.invalidTitle(preview.invalid_rows)}</strong>
                <ul>
                  {preview.errors.slice(0, 5).map((e) => (
                    <li key={e.line}>{t.line(e.line, e.message)}</li>
                  ))}
                </ul>
                <span>{t.invalidHelp}</span>
              </div>
            </div>
          )}

          <form
            className="src-card"
            aria-label="Import"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            {duplicate && replace === null && (
              <div className="src-dup" role="status">
                <IconCopy size={20} aria-hidden="true" />
                <div>
                  <strong>{t.duplicateTitle(duplicate.name)}</strong>
                  <p>{t.duplicateHelp}</p>
                  <div className="src-dup__actions">
                    <Button type="button" variant="primary" size="sm" onClick={() => { setReplace(duplicate.id); setName(duplicate.name); }}>
                      {t.replaceSource(duplicate.name)}
                    </Button>
                    {onOpenSource && (
                      <Button type="button" variant="secondary" size="sm" onClick={() => onOpenSource(duplicate.id)}>
                        {t.openSource(duplicate.name)}
                      </Button>
                    )}
                    <Button type="button" variant="ghost" size="sm" onClick={() => setReplace("")}>
                      {t.importAsNew}
                    </Button>
                  </div>
                </div>
              </div>
            )}
            {duplicate && replace === duplicate.id && <p className="src-muted">{t.replacing(duplicate.name)}</p>}
            <div className="src-grid2">
              <Field label={t.name} required>
                <input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label={`${t.descriptionLabel} ${t.optional}`}>
                <input value={description} maxLength={2000} onChange={(e) => setDescription(e.target.value)} />
              </Field>
            </div>
            {preview.invalid_rows > 0 && (
              <label className="src-check">
                <input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} />
                {t.skipInvalid(preview.invalid_rows)}
              </label>
            )}
            {!replace && (
              <div className="src-temp-row">
                <label className="src-check">
                  <input type="checkbox" checked={temporary} onChange={(e) => setTemporary(e.target.checked)} />
                  {t.temporaryLabel}
                </label>
                {temporary && (
                  <label className="src-temp-row">
                    {t.keepFor}
                    <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
                      {Object.entries(t.temporaryDays).map(([value, label]) => (
                        <option key={value} value={value}>{label}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            )}
            {temporary && !replace && <p className="src-muted">{t.temporaryHelp}</p>}
            {importing.isError && (
              <p role="alert" className="src-error">{apiErrorMessage(importing.error)}</p>
            )}
            <div className="src-actions">
              <Button variant="secondary" type="button" onClick={onCancel}>
                {t.cancel}
              </Button>
              <Button
                variant="primary"
                type="submit"
                loading={importing.isPending}
                disabled={!name.trim() || !!error || (preview.invalid_rows > 0 && !skip) || replace === null}
              >
                {t.importRows(rows)}
              </Button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
