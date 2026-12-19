import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { IconBell } from "@tabler/icons-react";
import client from "../../api/client";
import { apiErrorMessage } from "../../api/mutations/errors";
import { Button, EmptyState, PermittedButton, Skeleton } from "../../components/ui";
import { toastStore } from "../../hooks/useModalStack";
import { routes } from "../../utils/routes";
import { useWorkMode } from "../../hooks/useWorkMode";

interface Channel {
  type: string;
  webhook_env?: string | null;
  url_env?: string | null;
  to: string[];
  configured: boolean;
}
interface Rule {
  when: string[];
  pipelines: string[];
  channels: Channel[];
}

/** What a rule can listen for, in the words the page uses. */
export const ALERT_EVENTS: { id: string; label: string }[] = [
  { id: "failure", label: "A run fails" },
  { id: "quality_gate", label: "A quality gate blocks a run" },
  { id: "sla_miss", label: "A pipeline misses its SLA" },
  { id: "slow", label: "A run is much slower than usual" },
  { id: "sentinel", label: "Sentinel escalates or resolves an incident" },
];

const CHANNELS: { id: "slack" | "teams" | "webhook" | "email"; label: string }[] = [
  { id: "slack", label: "Slack" },
  { id: "teams", label: "Microsoft Teams" },
  { id: "webhook", label: "Webhook" },
  { id: "email", label: "Email" },
];

const alertsKey = (projectId: string) => ["server-projects", projectId, "alerts"];

/**
 * A new rule in `server.alerts`. Secrets never pass through here: a Slack, Teams or
 * webhook channel names the server's environment variable that holds the URL.
 */
export function AddAlertForm({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const qc = useQueryClient();
  const [when, setWhen] = useState<string[]>(["failure"]);
  const [pipelines, setPipelines] = useState("*");
  const [channel, setChannel] = useState<(typeof CHANNELS)[number]["id"]>("slack");
  const [target, setTarget] = useState("");
  const add = useMutation({
    mutationFn: () => {
      const dest =
        channel === "email"
          ? { to: target.split(",").map((s) => s.trim()).filter(Boolean) }
          : channel === "webhook"
            ? { url_env: target.trim() }
            : { webhook_env: target.trim() };
      const globs = pipelines.split(",").map((s) => s.trim()).filter(Boolean);
      return client
        .post(`/projects/${projectId}/alerts`, { when, pipelines: globs.length ? globs : ["*"], channels: [{ type: channel, ...dest }] })
        .then((r) => r.data);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: alertsKey(projectId) });
      toastStore.getState().show("Alert added", "success");
      onDone();
    },
  });
  const toggle = (id: string) => setWhen((w) => (w.includes(id) ? w.filter((x) => x !== id) : [...w, id]));
  const isEmail = channel === "email";
  return (
    <form
      className="alert-form"
      aria-label="New alert"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <fieldset className="alert-form__group">
        <legend>Send an alert when</legend>
        {ALERT_EVENTS.map((ev) => (
          <label key={ev.id} className="alert-form__check">
            <input type="checkbox" checked={when.includes(ev.id)} onChange={() => toggle(ev.id)} /> {ev.label}
          </label>
        ))}
      </fieldset>
      <label className="alert-form__field">
        Pipelines
        <input value={pipelines} onChange={(e) => setPipelines(e.target.value)} />
        <span className="alert-form__help">* means every pipeline. Separate several with commas; silver.* matches by prefix.</span>
      </label>
      <label className="alert-form__field">
        Send to
        <select value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
          {CHANNELS.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </label>
      <label className="alert-form__field">
        {isEmail ? "Recipients" : "Environment variable with the URL"}
        <input
          className={isEmail ? undefined : "mono"}
          value={target}
          placeholder={isEmail ? "data-team@example.com" : channel === "webhook" ? "ALERT_WEBHOOK_URL" : `${channel.toUpperCase()}_WEBHOOK_URL`}
          onChange={(e) => setTarget(e.target.value)}
        />
        <span className="alert-form__help">
          {isEmail
            ? "Separate several addresses with commas."
            : "Set this variable on the server with the webhook URL. The URL itself is never written to the project's files."}
        </span>
      </label>
      {add.isError && <p role="alert" className="alert-form__error">{apiErrorMessage(add.error)}</p>}
      <div className="alert-form__actions">
        <Button type="button" variant="ghost" onClick={onDone}>Cancel</Button>
        <PermittedButton permission="project.write" type="submit" variant="primary" loading={add.isPending} disabled={when.length === 0 || !target.trim()}>
          Add alert
        </PermittedButton>
      </div>
    </form>
  );
}

/**
 * The project's `server.alerts` rules, read from ducta.yaml: what each listens for,
 * where it sends, whether its secret is set in the server's environment — and
 * a test message to prove the route works before a real failure does.
 */
export function AlertRules({ projectId }: { projectId: string }) {
  const engineering = useWorkMode().mode === "engineering";
  const [adding, setAdding] = useState(false);
  const { data, isLoading, isError } = useQuery<{ rules: Rule[] }>({
    queryKey: alertsKey(projectId),
    queryFn: () => client.get(`/projects/${projectId}/alerts`).then((r) => r.data),
    enabled: !!projectId,
  });
  const test = useMutation({
    mutationFn: (rule: number) => client.post(`/projects/${projectId}/alerts/test`, { rule }).then((r) => r.data),
    onSuccess: (d: { results: { channel: string; ok: boolean; error?: string }[] }) => {
      const failed = d.results.filter((r) => !r.ok);
      if (failed.length) toastStore.getState().show(`Not sent: ${failed.map((f) => `${f.channel}: ${f.error}`).join("; ")}`, "error");
      else toastStore.getState().show("Test alert sent", "success");
    },
  });

  if (isLoading) return <Skeleton variant="block" height="160px" />;
  if (isError || !data) return <p className="focus-empty">The alert rules could not be read. Check Problems.</p>;
  if (adding) return <AddAlertForm projectId={projectId} onDone={() => setAdding(false)} />;
  if (data.rules.length === 0)
    return (
      <EmptyState
        icon={IconBell}
        title="No alerts"
        description="Get a message in Slack, Teams, email or a webhook when a run fails, a quality gate blocks it or a pipeline misses its SLA."
        action={
          <PermittedButton permission="project.write" variant="primary" onClick={() => setAdding(true)}>
            Add alert
          </PermittedButton>
        }
      />
    );
  return (
    <div className="alert-rules">
      <div className="alert-rules__head">
        <PermittedButton permission="project.write" variant="secondary" size="sm" onClick={() => setAdding(true)}>
          Add alert
        </PermittedButton>
      </div>
      <ul className="alert-rules__list">
        {data.rules.map((rule, i) => (
          <li key={i} className="alert-rules__rule">
            <div>
              <p className="alert-rules__on">
                On <strong>{rule.when.join(", ")}</strong> in <span className="mono">{rule.pipelines.join(", ")}</span>
              </p>
              <ul className="alert-rules__channels">
                {rule.channels.map((c, j) => (
                  <li key={j}>
                    <span className="mono">{c.type}</span>{" "}
                    {c.webhook_env || c.url_env ? <>via environment variable <span className="mono">{c.webhook_env || c.url_env}</span></> : c.to.join(", ")}{" "}
                    <span className={c.configured ? "alert-rules__ok" : "alert-rules__missing"}>
                      {c.configured ? "configured" : "not set on the server"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
            <PermittedButton permission="project.write" variant="secondary" size="sm" loading={test.isPending && test.variables === i} onClick={() => test.mutate(i)}>
              Send test
            </PermittedButton>
          </li>
        ))}
      </ul>
      {engineering && (
        <p className="focus-empty">
          Rules are saved in <Link to={routes.code(projectId, "ducta.yaml")}>ducta.yaml</Link>. Missed SLAs are checked when a
          schedule calls POST /api/projects/{projectId}/alerts/check.
        </p>
      )}
    </div>
  );
}
