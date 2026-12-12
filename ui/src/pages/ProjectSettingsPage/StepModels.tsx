import type { AIProviderInfo, AIStepModel } from "../../api/aiApi";
import { Select } from "../../components/ui/Select";

/** The steps of a build that may use another model, in the order they happen. */
export const BUILD_STEPS = [
  { id: "interpret", label: "Writing the result wanted", hint: "Turns the request into columns and examples" },
  { id: "design", label: "Designing the pipelines", hint: "Only when the design does not follow from the examples" },
  { id: "configure", label: "Configuring the steps", hint: "The hardest step: a stronger model helps most here" },
  { id: "diagnose", label: "Diagnosing a failed run", hint: "Says why a run failed" },
] as const;

export type StepDraft = Record<string, { provider: string; model: string; base_url: string }>;

export const stepDraft = (steps: Record<string, AIStepModel> | undefined): StepDraft =>
  Object.fromEntries(
    BUILD_STEPS.map(({ id }) => [
      id,
      {
        provider: steps?.[id]?.provider ?? "",
        model: steps?.[id]?.model ?? "",
        base_url: steps?.[id]?.base_url ?? "",
      },
    ]),
  );

/** What is sent: only the steps that name a model of their own. */
export const stepBody = (draft: StepDraft, saved: Record<string, AIStepModel> | undefined) =>
  Object.fromEntries(
    Object.entries(draft)
      .filter(([, s]) => s.model.trim())
      .map(([id, s]) => {
        const before = saved?.[id];
        // What this form does not show is kept while the step keeps its provider.
        const same = (before?.provider ?? "") === s.provider;
        return [
          id,
          {
            provider: s.provider || null,
            model: s.model.trim(),
            base_url: s.base_url.trim() || null,
            api_key_env: (same && before?.api_key_env) || null,
            effort: (same && before?.effort) || null,
          },
        ];
      }),
  );

/**
 * Settings → AI: a model per step of a build. Empty means the model above, so
 * the section stays closed until someone wants a different one.
 */
export function StepModels({
  draft,
  onChange,
  saved,
  providers,
  disabled,
}: {
  draft: StepDraft;
  onChange: (draft: StepDraft) => void;
  saved: Record<string, AIStepModel> | undefined;
  providers: AIProviderInfo[];
  disabled: boolean;
}) {
  const own = Object.values(draft).filter((s) => s.model.trim()).length;
  const set = (id: string, change: Partial<StepDraft[string]>) =>
    onChange({ ...draft, [id]: { ...draft[id], ...change } });
  return (
    <details className="ai-steps" open={own > 0 || undefined}>
      <summary>
        A model per step <span className="projects-modal__hint">{own ? `${own} of ${BUILD_STEPS.length} set` : "Optional"}</span>
      </summary>
      <p className="projects-modal__hint">
        Build asks the model at these steps. Leave one empty to use the model above.
      </p>
      <ul className="ai-steps__list">
        {BUILD_STEPS.map(({ id, label, hint }) => {
          const step = draft[id];
          const chosen = providers.find((p) => p.name === step.provider);
          const info = saved?.[id];
          const asSaved = info && (info.provider ?? "") === step.provider;
          return (
            <li key={id}>
              <div>
                <b>{label}</b>
                <small>{hint}</small>
              </div>
              <Select
                aria-label={`Provider for: ${label}`}
                value={step.provider}
                disabled={disabled}
                onChange={(e) => {
                  const next = providers.find((p) => p.name === e.target.value);
                  set(id, { provider: e.target.value, model: next?.default_model ?? "", base_url: "" });
                }}
              >
                <option value="">Same provider</option>
                {providers.map((p) => (
                  <option key={p.name} value={p.name}>{p.label}</option>
                ))}
              </Select>
              <input
                className="projects-modal__input"
                aria-label={`Model for: ${label}`}
                value={step.model}
                onChange={(e) => set(id, { model: e.target.value })}
                placeholder="Same model"
                list={step.provider ? undefined : "ai-model-options"}
                disabled={disabled}
                autoComplete="off"
              />
              {chosen && chosen.name !== "anthropic" && (
                <input
                  className="projects-modal__input ai-mono ai-steps__endpoint"
                  aria-label={`Endpoint for: ${label}`}
                  value={step.base_url}
                  onChange={(e) => set(id, { base_url: e.target.value })}
                  placeholder={chosen.default_base_url ?? "http://localhost:8000/v1"}
                  disabled={disabled}
                  autoComplete="off"
                />
              )}
              {step.provider && !step.model.trim() && (
                <p className="projects-modal__hint ai-steps__note">Name a model, or this step uses the one above.</p>
              )}
              {asSaved && info.error && <p className="dash-form-error ai-steps__note" role="alert">{info.error}</p>}
              {asSaved && chosen?.needs_key && info.key && !info.key.present && (
                <p className="projects-modal__hint dash-hint-error ai-steps__note" role="alert">
                  No key for {chosen.label}: set {info.api_key_env ?? chosen.api_key_env} in the server's environment.
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
