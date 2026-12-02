import { useState } from "react";
import { IconCheck } from "@tabler/icons-react";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import {
  useCreateDatabase,
  useImportTables,
  useSchemas,
  useTablePreview,
  useTables,
  useTestDatabase,
  type DatabaseConnection,
  type DatabaseKind,
  type Source,
} from "../../api/sourcesApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { sourcesText as t } from "../../i18n/sources.en";
import { ColumnChips, PreviewTable } from "./PreviewTable";
import { TableInsight } from "./TableInsight";

const KINDS: DatabaseKind[] = ["postgresql", "mysql", "sqlserver", "sqlite"];
const PORTS: Record<DatabaseKind, number | undefined> = { postgresql: 5432, mysql: 3306, sqlserver: 1433, sqlite: undefined };

/** The connection form: test it, then save it (the password is encrypted server-side). */
function ConnectionForm({ projectId, onSaved }: { projectId: string; onSaved: (source: Source) => void }) {
  const [kind, setKind] = useState<DatabaseKind>("postgresql");
  const [form, setForm] = useState({ host: "", port: "5432", database: "", username: "", password: "", path: "" });
  const [name, setName] = useState("");
  const test = useTestDatabase(projectId);
  const create = useCreateDatabase(projectId);
  const sqlite = kind === "sqlite";
  const connection = (): DatabaseConnection =>
    sqlite
      ? { kind, path: form.path }
      : {
          kind,
          host: form.host.trim(),
          port: Number(form.port) || PORTS[kind],
          database: form.database.trim(),
          username: form.username.trim(),
          password: form.password || undefined,
        };
  const field = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
      setForm((f) => ({ ...f, [key]: e.target.value }));
      test.reset();
    },
  });

  return (
    <form
      className="src-card src-card--side"
      aria-labelledby="src-conn"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ name: name.trim(), connection: connection() }, { onSuccess: onSaved });
      }}
    >
      <h3 id="src-conn" className="src-h3">{t.connection}</h3>
      <fieldset className="src-fieldset src-kinds">
        <legend>{t.database}</legend>
        {KINDS.map((k) => (
          <label key={k} className={`src-kind${kind === k ? " is-on" : ""}`}>
            <input
              type="radio"
              name="src-kind"
              checked={kind === k}
              onChange={() => {
                setKind(k);
                setForm((f) => ({ ...f, port: String(PORTS[k] ?? "") }));
                test.reset();
              }}
            />
            {t.kind[k]}
          </label>
        ))}
      </fieldset>
      {sqlite ? (
        <Field label={t.sqliteFile}>
          <input placeholder="data/shop.db" {...field("path")} />
        </Field>
      ) : (
        <>
          <div className="src-grid-host">
            <Field label={t.server}>
              <input autoComplete="off" {...field("host")} />
            </Field>
            <Field label={t.port}>
              <input inputMode="numeric" {...field("port")} />
            </Field>
          </div>
          <Field label={t.databaseName}>
            <input autoComplete="off" {...field("database")} />
          </Field>
          <Field label={t.user}>
            <input autoComplete="off" {...field("username")} />
          </Field>
          <Field label={t.password} help={t.passwordHelp}>
            <input type="password" autoComplete="new-password" {...field("password")} />
          </Field>
        </>
      )}
      <Button type="button" variant="secondary" loading={test.isPending} onClick={() => test.mutate(connection())}>
        {t.test}
      </Button>
      {test.isSuccess && (
        <p role="status" className="src-ok">
          <IconCheck size={16} aria-hidden="true" /> {t.connected(test.data.server_version)}
        </p>
      )}
      {test.isError && <p role="alert" className="src-error">{apiErrorMessage(test.error)}</p>}
      <Field label={t.name} required>
        <input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
      </Field>
      {create.isError && <p role="alert" className="src-error">{apiErrorMessage(create.error)}</p>}
      <Button type="submit" variant="primary" loading={create.isPending} disabled={!name.trim() || !test.isSuccess}>
        {t.saveAndContinue}
      </Button>
    </form>
  );
}

/** Pick tables of a saved database source, see their first rows, import them. */
export function TablePicker({
  projectId,
  source,
  onImported,
}: {
  projectId: string;
  source: Source;
  onImported: (source: Source) => void;
}) {
  const schemas = useSchemas(projectId, source.id);
  const [chosen, setSchema] = useState<string | null>(null);
  // Until one is chosen: "public" when there is one, else the first.
  const schema = chosen ?? (schemas.data?.includes("public") ? "public" : schemas.data?.[0] ?? null);
  const tables = useTables(projectId, source.id, schema);
  const [picked, setPicked] = useState<{ schema: string | null; table: string }[]>([]);
  const [focus, setFocus] = useState<string | null>(null);
  const preview = useTablePreview(projectId, source.id, schema, focus);
  const importing = useImportTables(projectId);
  const isPicked = (table: string) => picked.some((p) => p.schema === schema && p.table === table);
  const toggle = (table: string) => {
    setFocus(table);
    setPicked((list) =>
      isPicked(table) ? list.filter((p) => !(p.schema === schema && p.table === table)) : [...list, { schema, table }],
    );
  };

  return (
    <div className="src-main">
      <section className="src-card" aria-labelledby="src-pick">
        <div className="src-card__row">
          <h3 id="src-pick" className="src-h3">{t.chooseTables}</h3>
          {(schemas.data?.length ?? 0) > 1 && (
            <label className="src-inline">
              {t.schema}
              <select value={schema ?? ""} onChange={(e) => setSchema(e.target.value)}>
                {schemas.data?.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {schemas.isError && <p role="alert" className="src-error">{apiErrorMessage(schemas.error)}</p>}
        {tables.data && tables.data.length === 0 && <p className="src-muted">{t.noTables}</p>}
        <ul className="src-tables">
          {tables.data?.map((tb) => (
            <li key={tb.name} className={isPicked(tb.name) ? "is-on" : undefined}>
              <label>
                <input type="checkbox" checked={isPicked(tb.name)} onChange={() => toggle(tb.name)} />
                <span className="src-tables__name">{tb.name}</span>
              </label>
              <button type="button" className="src-link" onClick={() => setFocus(tb.name)}>
                {tb.kind === "view" ? t.view : t.table}
              </button>
            </li>
          ))}
        </ul>
      </section>
      {focus && preview.data && (
        <section className="src-card" aria-labelledby="src-tprev">
          <h3 id="src-tprev" className="src-h3">{t.firstRowsOf(focus)}</h3>
          <ColumnChips columns={preview.data.columns} />
          <PreviewTable columns={preview.data.columns} rows={preview.data.rows} total={preview.data.total_rows} />
        </section>
      )}
      {focus && <TableInsight projectId={projectId} source={source} schema={schema} table={focus} />}
      {preview.isError && <p role="alert" className="src-error">{apiErrorMessage(preview.error)}</p>}
      {importing.isError && <p role="alert" className="src-error">{apiErrorMessage(importing.error)}</p>}
      <div className="src-actions">
        <Button
          variant="primary"
          disabled={picked.length === 0}
          loading={importing.isPending}
          onClick={() => importing.mutate({ id: source.id, tables: picked }, { onSuccess: onImported })}
        >
          {t.importTables(picked.length)}
        </Button>
      </div>
    </div>
  );
}

/** Connect a database: the form until it is saved, then its tables. */
export function DatabaseImport({
  projectId,
  source,
  onSaved,
  onImported,
}: {
  projectId: string;
  source: Source | null;
  onSaved: (source: Source) => void;
  onImported: (source: Source) => void;
}) {
  return (
    <div className="src-flow">
      <h2 className="src-h2">{t.databaseTitle}</h2>
      <div className="src-split">
        {source ? (
          <section className="src-card src-card--side">
            <h3 className="src-h3">{t.connection}</h3>
            <p className="src-ok">
              <IconCheck size={16} aria-hidden="true" /> {source.name} · {t.kind[source.kind]}
            </p>
          </section>
        ) : (
          <ConnectionForm projectId={projectId} onSaved={onSaved} />
        )}
        {source ? (
          <TablePicker projectId={projectId} source={source} onImported={onImported} />
        ) : (
          <div className="src-main src-muted src-placeholder">{t.chooseTables}</div>
        )}
      </div>
    </div>
  );
}
