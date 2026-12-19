/**
 * The connections a person can see: create (personal, or the
 * organization's with connection.manage), test, suspend/resume/retire, grant, add one's own
 * credential, and make one available to the current project within a scope.
 */
import { useState } from "react";
import { IconPlugConnected } from "@tabler/icons-react";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { PermittedButton } from "../ui/PermittedButton";
import { apiErrorMessage } from "../../api/mutations/errors";
import {
  KIND_FIELDS,
  useBind,
  useConnections,
  useCreateConnection,
  useGrant,
  useGrants,
  useLifeCycle,
  useNewCredential,
  useRevokeGrant,
  useTestConnection,
  type Connection,
} from "../../api/connectionsApi";
import { usePermission } from "../../hooks/usePermission";
import { connectionsText as t } from "../../i18n/connections.en";
import "./connections.css";

/** A config or secret key as a label: from the catalogue, or the key itself in sentence case. */
export function fieldLabel(key: string): string {
  const known = t.fields[key];
  if (known) return known;
  const words = key.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function NewConnection({ onClose }: { onClose: () => void }) {
  const create = useCreateConnection();
  const canShare = usePermission("connection.manage");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("postgresql");
  const [scope, setScope] = useState<"personal" | "organization">("personal");
  const [mode, setMode] = useState<"shared" | "per_user">("shared");
  const [values, setValues] = useState<Record<string, string>>({});
  const fields = KIND_FIELDS[kind] ?? { config: [], secrets: [] };
  const submit = () => {
    const config: Record<string, unknown> = {};
    for (const f of fields.config) if (values[f]) config[f] = f === "port" ? Number(values[f]) : values[f];
    const credentials: Record<string, string> = {};
    for (const f of fields.secrets) if (values[f]) credentials[f] = values[f];
    create.mutate({ name, kind, config, credentials, scope, credential_mode: mode }, { onSuccess: onClose });
  };
  return (
    <form className="cn-card" aria-labelledby="cn-new" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <h3 id="cn-new" className="cn-h3">{t.add}</h3>
      <label className="cn-label">{t.name}<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="cn-label">{t.kind}
        <select value={kind} onChange={(e) => { setKind(e.target.value); setValues({}); }}>
          {Object.keys(KIND_FIELDS).map((k) => <option key={k} value={k}>{t.kinds[k] ?? k}</option>)}
        </select>
      </label>
      {[...fields.config, ...fields.secrets].map((f) => (
        <label key={f} className="cn-label">{fieldLabel(f)}
          <input type={fields.secrets.includes(f) ? "password" : "text"} value={values[f] ?? ""}
                 onChange={(e) => setValues((v) => ({ ...v, [f]: e.target.value }))} autoComplete="off" />
        </label>
      ))}
      <fieldset className="cn-choice">
        <legend>{t.whoLegend}</legend>
        {(["personal", "organization"] as const).map((s) => (
          <label key={s}><input type="radio" checked={scope === s} disabled={s === "organization" && !canShare}
                                onChange={() => setScope(s)} /> {t.scope[s]}</label>
        ))}
      </fieldset>
      <fieldset className="cn-choice">
        <legend>{t.credentialLegend}</legend>
        {(["shared", "per_user"] as const).map((m) => (
          <label key={m}><input type="radio" checked={mode === m} onChange={() => setMode(m)} /> {t.mode[m]}</label>
        ))}
      </fieldset>
      <div className="cn-inline">
        <PermittedButton permission="connection.create" type="submit" variant="primary" loading={create.isPending} disabled={!name.trim()}>
          {t.save}
        </PermittedButton>
        <Button variant="ghost" onClick={onClose}>{t.cancel}</Button>
      </div>
      {create.isError && <p role="alert" className="cn-error">{apiErrorMessage(create.error)}</p>}
    </form>
  );
}

function Grants({ connection }: { connection: Connection }) {
  const grants = useGrants(connection.id, connection.access === "manage" && connection.scope === "organization");
  const grant = useGrant();
  const revoke = useRevokeGrant();
  const [user, setUser] = useState("");
  const [permission, setPermission] = useState<"browse" | "use" | "manage">("use");
  if (connection.scope !== "organization" || connection.access !== "manage") return null;
  return (
    <div className="cn-grants">
      <h4 className="cn-h4">{t.grants}</h4>
      <ul>
        {grants.data?.map((g) => (
          <li key={g.username}>{g.username}: {t.permission[g.permission]}
            <Button variant="secondary" onClick={() => revoke.mutate({ id: connection.id, username: g.username })}>{t.revoke}</Button>
          </li>
        ))}
      </ul>
      <div className="cn-inline">
        <input aria-label={t.grantUser} placeholder={t.grantUser} value={user} onChange={(e) => setUser(e.target.value)} />
        <select aria-label="Permission" value={permission} onChange={(e) => setPermission(e.target.value as typeof permission)}>
          {(["browse", "use", "manage"] as const).map((p) => <option key={p} value={p}>{t.permission[p]}</option>)}
        </select>
        <Button variant="secondary" disabled={!user.trim()} onClick={() => grant.mutate({ id: connection.id, username: user.trim(), permission })}>
          {t.grant}
        </Button>
      </div>
      {(grant.isError || revoke.isError) && <p role="alert" className="cn-error">{apiErrorMessage(grant.error ?? revoke.error)}</p>}
    </div>
  );
}

function ConnectionCard({ connection, projectId }: { connection: Connection; projectId: string }) {
  const test = useTestConnection();
  const life = useLifeCycle();
  const bind = useBind(projectId);
  const credential = useNewCredential();
  const [alias, setAlias] = useState(connection.slug);
  const [tables, setTables] = useState("");
  const [reference, setReference] = useState("");
  const manage = connection.access === "manage";
  const canUse = connection.access !== "browse" && connection.status === "registered";
  const list = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);
  return (
    <li className="cn-card">
      <div className="cn-row">
        <strong>{connection.name}</strong>
        <span className="cn-muted">{connection.kind} · {t.scope[connection.scope]} · {t.status[connection.status]}</span>
      </div>
      <p className="cn-muted">{t.owner(connection.owner)} · {t.tested(connection.last_test?.ok)} · {t.mode[connection.credential_mode]}</p>
      <div className="cn-inline">
        <Button variant="secondary" loading={test.isPending} onClick={() => test.mutate(connection.id)}>{t.test}</Button>
        {manage && connection.status === "registered" && (
          <Button variant="secondary" onClick={() => life.mutate({ id: connection.id, action: "suspend" })}>{t.suspend}</Button>
        )}
        {manage && connection.status === "suspended" && (
          <Button variant="secondary" onClick={() => life.mutate({ id: connection.id, action: "resume" })}>{t.resume}</Button>
        )}
        {manage && connection.status !== "retired" && (
          <Button variant="secondary" onClick={() => life.mutate({ id: connection.id, action: "retire" })}>{t.retire}</Button>
        )}
      </div>
      {test.data != null && <p className="cn-muted" role="status">{(test.data as any).ok ? t.tested(true) : (test.data as any).error}</p>}
      {(test.isError || life.isError) && <p role="alert" className="cn-error">{apiErrorMessage(test.error ?? life.error)}</p>}
      {connection.credential_mode === "per_user" && canUse && (
        <div className="cn-inline">
          <input aria-label={t.reference} placeholder={t.reference} value={reference} onChange={(e) => setReference(e.target.value)} />
          <Button variant="secondary" disabled={!reference.trim()}
                  onClick={() => credential.mutate({ id: connection.id, reference: reference.trim(), mine: true })}>
            {t.myCredential}
          </Button>
        </div>
      )}
      {credential.isError && <p role="alert" className="cn-error">{apiErrorMessage(credential.error)}</p>}
      <Grants connection={connection} />
      {canUse && projectId && (
        <form className="cn-bind" onSubmit={(e) => { e.preventDefault(); bind.mutate({ connectionId: connection.id, name: alias, tables: list(tables), schemas: [] }); }}>
          <h4 className="cn-h4">{t.bind}</h4>
          <label className="cn-label">{t.bindName}<input value={alias} onChange={(e) => setAlias(e.target.value)} /></label>
          <label className="cn-label">{t.bindTables}<input value={tables} onChange={(e) => setTables(e.target.value)} /></label>
          <PermittedButton permission="source.write" type="submit" variant="primary" loading={bind.isPending} disabled={!alias.trim()}>
            {t.bind}
          </PermittedButton>
          {bind.isSuccess && <p className="cn-muted" role="status">{t.bound}</p>}
          {bind.isError && <p role="alert" className="cn-error">{apiErrorMessage(bind.error)}</p>}
        </form>
      )}
    </li>
  );
}

export function ConnectionsPanel({ projectId }: { projectId: string }) {
  const connections = useConnections();
  // The form waits folded: the page is first about the connections there are.
  const [adding, setAdding] = useState(false);
  const none = connections.data?.length === 0;
  const add = (
    <PermittedButton permission="connection.create" variant="primary" onClick={() => setAdding(true)}>{t.addButton}</PermittedButton>
  );
  return (
    <div className={`cn-layout${adding ? " cn-layout--adding" : ""}`}>
      <section className="cn-main" aria-label={t.title}>
        <div className="cn-head">
          <p className="cn-muted">{t.description}</p>
          {!none && !adding && add}
        </div>
        {none && (
          <EmptyState icon={IconPlugConnected} title={t.none} description={t.noneHelp} action={adding ? undefined : add} />
        )}
        {connections.isError && <p role="alert" className="cn-error">{apiErrorMessage(connections.error)}</p>}
        <ul className="cn-list">
          {connections.data?.map((c) => <ConnectionCard key={c.id} connection={c} projectId={projectId} />)}
        </ul>
      </section>
      {adding && <NewConnection onClose={() => setAdding(false)} />}
    </div>
  );
}
