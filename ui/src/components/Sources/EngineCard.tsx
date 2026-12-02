/**
 * The engine the project runs on, and the one its data calls for (ADR 0003 §7):
 * pandas (no Java) for small local files, Spark otherwise. Advice only: switching is the
 * person's choice, and needs `config.write`.
 */
import { PermittedButton } from "../ui/PermittedButton";
import { useEngineAdvice, useSetEngine } from "../../api/sourcesApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { sourcesText as t } from "../../i18n/sources.en";

export function EngineCard({ projectId }: { projectId: string }) {
  const advice = useEngineAdvice(projectId);
  const setEngine = useSetEngine(projectId);
  const a = advice.data;
  if (!a) return null;
  const differs = a.recommended !== a.current;

  return (
    <section className="src-card src-engine" aria-labelledby="src-engine">
      <h3 id="src-engine" className="src-h3">{t.engineTitle}</h3>
      <p>{t.engineNow(a.current)}</p>
      {differs && (
        <>
          <p className="src-muted">{t.engineAdvice(a.recommended)}</p>
          <ul className="src-keys">
            {a.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          {a.has_pipelines && <p className="src-muted">{t.engineHasPipelines}</p>}
          {!a.ready[a.recommended] && <p className="src-muted">{t.engineNotReady(a.recommended)}</p>}
          <PermittedButton
            permission="config.write"
            variant="secondary"
            loading={setEngine.isPending}
            disabled={!a.ready[a.recommended]}
            onClick={() => setEngine.mutate(a.recommended)}
          >
            {t.engineUse(a.recommended)}
          </PermittedButton>
        </>
      )}
      {setEngine.isError && <p role="alert" className="src-error">{apiErrorMessage(setEngine.error)}</p>}
    </section>
  );
}
