import { useState } from "react";
import { Button } from "../../components/ui";
import { Modal } from "../../components/ui/Modal";
import { Field } from "../../components/ui/Field";
import "../../components/ui/Input.css";
import { useCreateIntent } from "../../api/intentsApi";
import { extractError } from "../../api/mutations/errors";

/** A complete intent to start from: every field the checker asks for, filled with an example. */
export const INTENT_TEMPLATE = `intent: 1
want: Net sales per store and calendar day.
from: [raw_sales]
produces: gold.sales.daily_store_sales
grain: [store_id, sale_date]
columns:
  store_id:   {type: string, not_null: true}
  sale_date:  {type: date, not_null: true}
  net_amount: {type: "decimal(12,2)", min: 0, tolerance: 0.01}
rules:
  row_count: {min: 1}
examples:
  - name: two sales of one store on one day add up
    given:
      raw_sales:
        - {store_id: s1, sale_date: 2026-01-01, amount: 10.00}
        - {store_id: s1, sale_date: 2026-01-01, amount: 5.00}
    expect: [{store_id: s1, sale_date: 2026-01-01, net_amount: 15.00}]
`;

function problemsOf(error: unknown): string[] {
  const { detail, message } = extractError(error);
  if (detail && typeof detail === "object" && Array.isArray((detail as { problems?: unknown }).problems)) {
    return (detail as { problems: string[] }).problems;
  }
  return [message];
}

/**
 * Write an intent by hand: what one dataset must be, with examples. Ducta checks
 * its shape before writing; compiling it (the model writes the code, Ducta proves
 * it) is the next step.
 */
export function IntentEditor({
  projectId,
  onClose,
  onCreated,
}: {
  projectId: string;
  onClose: () => void;
  onCreated: (name: string) => void;
}) {
  const [name, setName] = useState("");
  const [text, setText] = useState(INTENT_TEMPLATE);
  const create = useCreateIntent(projectId);
  const validName = /^[A-Za-z_][A-Za-z0-9_]*$/.test(name);

  return (
    <Modal title="Write a result wanted" onClose={onClose} width={720}>
      <form
        className="ai-intent-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (!validName) return;
          create.mutate({ name, text }, { onSuccess: () => onCreated(name) });
        }}
      >
        <p className="ai-hub__lead">
          An intent says what one dataset must be: where it comes from, its grain, its columns, its rules and
          examples of rows in and rows out. Ducta checks it before saving; then the model writes its code and
          Ducta proves it against the examples.
        </p>
        <Field label="Name" help="Letters, digits and _. Saved as intents/<name>.intent.yaml" error={name && !validName ? "Use letters, digits and _" : undefined}>
          <input className="input-field" value={name} onChange={(e) => setName(e.target.value)} placeholder="daily_store_sales" />
        </Field>
        <Field label="Result wanted (YAML)">
          <textarea
            className="input-field ai-intent-form__yaml"
            rows={18}
            spellCheck={false}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        {create.isError && (
          <div role="alert" className="ai-intent-form__problems">
            <strong>Not saved.</strong>
            <ul>
              {problemsOf(create.error).map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        <div className="ai-intent-form__actions">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={!validName} loading={create.isPending}>
            Save and compile
          </Button>
        </div>
      </form>
    </Modal>
  );
}
