import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { IconBrain, IconDatabaseImport, IconTarget, IconTopologyStar3 } from "@tabler/icons-react";
import { Button, PageContainer, PageHeader } from "../../components/ui";
import { Field } from "../../components/ui/Field";
import "../../components/ui/Input.css";
import { useCreateServerProject } from "../../api/queries";
import { useAISettings } from "../../api/aiApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { routes, type BuildStart } from "../../utils/routes";
import "./ai.css";

const STARTS: { id: BuildStart; icon: typeof IconBrain; title: string; detail: string }[] = [
  {
    id: "goal",
    icon: IconTopologyStar3,
    title: "A goal",
    detail: "Describe the result you need. Build proposes it, you approve each step, and it runs and checks it.",
  },
  {
    id: "ml",
    icon: IconBrain,
    title: "An ML model to train",
    detail: "Say what to predict. The AI model designs the features and an ML pipeline that trains and evaluates the ML model.",
  },
  {
    id: "source",
    icon: IconDatabaseImport,
    title: "Your data",
    detail: "Add a spreadsheet or connect a database; the AI model designs the pipelines that shape it.",
  },
  {
    id: "intent",
    icon: IconTarget,
    title: "A result wanted",
    detail: "Declare what one dataset must be, with examples; the AI model writes the code and Ducta checks it against the examples.",
  },
];

/** "Fraud detection" → "fraud_detection": a name the server accepts as a folder. */
export function projectSlug(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 64);
}

/**
 * `/ai/new` — a project the model starts: from a goal, a model to train, data
 * or an intent. Creates the project, then hands over to its AI section, which
 * opens the matching step.
 */
export function NewAIProject() {
  const navigate = useNavigate();
  const create = useCreateServerProject();
  const { data: settings } = useAISettings();
  const [start, setStart] = useState<BuildStart>("goal");
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [touchedName, setTouchedName] = useState(false);
  const slug = projectSlug(name);
  const needsGoal = start === "goal" || start === "ml";
  const canSubmit = slug.length > 0 && (!needsGoal || goal.trim().length > 0) && !create.isPending;
  const aiReady = Boolean(settings?.configured && settings.model);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    create.mutate(
      { name: slug, description: needsGoal ? goal.trim().slice(0, 500) : undefined },
      {
        onSuccess: (project) =>
          navigate(
            start === "goal"
              ? routes.build(project.id, undefined, { want: goal.trim() })
              : routes.build(project.id, undefined, { start, goal: needsGoal ? goal.trim() : null }),
          ),
      },
    );
  };

  return (
    <PageContainer>
      <PageHeader title="New project with AI" backTo={routes.projects()} backLabel="Projects" />
      <form className="ai-new" onSubmit={submit} noValidate>
        <fieldset className="ai-new__starts">
          <legend>Start from</legend>
          {STARTS.map((s) => (
            <label key={s.id} className={`ai-new__start${start === s.id ? " is-selected" : ""}`}>
              <input type="radio" name="ai-start" value={s.id} checked={start === s.id} onChange={() => setStart(s.id)} />
              <s.icon size={20} stroke={1.6} aria-hidden="true" />
              <span className="ai-new__start-title">{s.title}</span>
              <span className="ai-new__start-detail">{s.detail}</span>
            </label>
          ))}
        </fieldset>

        {needsGoal && (
          <Field
            label={start === "ml" ? "What should the ML model predict, and from what?" : "What do you need?"}
            help={
              start === "ml"
                ? "In your own words. The AI model asks what it cannot assume before designing anything."
                : "In your own words. You will see it on your data before anything is built."
            }
          >
            <textarea
              className="input-field"
              rows={4}
              value={goal}
              onChange={(e) => {
                setGoal(e.target.value);
                if (!touchedName) setName(e.target.value.split(/[.,;\n]/)[0].split(" ").slice(0, 4).join(" "));
              }}
              placeholder={
                start === "ml"
                  ? "Predict which card transactions are fraud, from amount, time and the anonymised features"
                  : "Daily revenue per store and the top products per week, from the sales and returns files"
              }
            />
          </Field>
        )}

        <Field label="Project name" help={slug && slug !== name ? `Saved as ${slug}` : "Letters, digits, - and _"}>
          <input
            className="input-field"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setTouchedName(true);
            }}
            placeholder="fraud_detection"
          />
        </Field>

        {!aiReady && (start === "goal" || start === "ml") && (
          <p role="status" className="ai-hub__notice">
            No AI model is configured yet: the project is created, and its AI section asks you to choose one.
          </p>
        )}
        {create.isError && (
          <p role="alert" className="ai-new__error">{apiErrorMessage(create.error, "Could not create the project")}</p>
        )}

        <div className="ai-new__actions">
          <Link className="tui-btn tui-btn--ghost tui-btn--md" to={routes.projects()}>
            <span className="tui-btn__content"><span className="tui-btn__label">Cancel</span></span>
          </Link>
          <Button variant="primary" type="submit" disabled={!canSubmit} loading={create.isPending}>
            Create and continue
          </Button>
        </div>
      </form>
    </PageContainer>
  );
}
