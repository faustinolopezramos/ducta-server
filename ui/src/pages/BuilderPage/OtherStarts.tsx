import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { IconBrain, IconDatabaseImport, IconTarget } from "@tabler/icons-react";
import { Button } from "../../components/ui";
import { AIDraftDialog, type AIDraftMode } from "../../components/AI/AIDraftDialog";
import { ActionRow } from "../../components/AI/ActionRow";
import { useModelReady } from "../../components/AI/modelReady";
import { useSources } from "../../api/sourcesApi";
import { routes, type BuildStart } from "../../utils/routes";
import { IntentEditor } from "../AIPage/IntentEditor";

/**
 * Build's other doors: a model to train, the data itself, or an intent. Each ends in a
 * draft to review and apply, where a goal is carried to a checked result.
 */
export function OtherStarts({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  // Arriving from another screen (`?start=`): open what it asked for.
  const start = params.get("start") as BuildStart | null;
  const [dialog, setDialog] = useState<AIDraftMode | null>(() =>
    start === "ml" ? { kind: "new", scale: "several", trains: true, request: params.get("goal") ?? "" } : null,
  );
  const [writingIntent, setWritingIntent] = useState(start === "intent");
  const [fromData, setFromData] = useState(start === "source");
  const { data: sources = [] } = useSources(projectId);
  const { ready, blocked } = useModelReady();

  // Once opened, the request leaves the address: Back and reload do not open it again.
  useEffect(() => {
    if (start) setParams({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the arrival matters
  }, []);

  const fromSource = (name: string) =>
    setDialog({
      kind: "new",
      scale: "several",
      request: `Build the pipelines for the data in the source "${name}": land it in bronze, clean and conform it in silver, and aggregate it in gold for its main uses.`,
    });

  return (
    <section className="ai-hub" aria-labelledby="bld-other">
      {fromData && (
        <section className="ai-hub__start" aria-labelledby="bld-your-sources">
          <h3 id="bld-your-sources">Your sources</h3>
          {sources.length === 0 ? (
            <p>
              Add a spreadsheet or connect a database first; the AI model then designs the pipelines that land, clean
              and shape it.
            </p>
          ) : (
            <ul className="ai-hub__sources">
              {sources.map((s) => (
                <li key={s.id}>
                  <span>{s.name}</span>
                  <Button size="sm" variant="primary" disabled={!ready} title={blocked} onClick={() => fromSource(s.name)}>
                    Design pipelines from it
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <Link className="tui-btn tui-btn--secondary tui-btn--sm" to={routes.data(projectId, "sources", { add: "new" })}>
            <span className="tui-btn__content"><span className="tui-btn__label">Add data</span></span>
          </Link>
        </section>
      )}

      <h2 id="bld-other" className="bld-h3">Other ways to start</h2>
      <ul className="ai-actions-list">
        <ActionRow
          icon={IconBrain}
          title="Train an ML model"
          action={<Button disabled={!ready} title={blocked} onClick={() => setDialog({ kind: "new", scale: "several", trains: true })}>Describe the ML model</Button>}
        >
          Say what to predict and from what. The AI model designs the features and an ML pipeline that trains against a
          baseline and evaluates, with the split and hyperparameters declared in the pipeline.
        </ActionRow>
        <ActionRow
          icon={IconDatabaseImport}
          title="Start from your data"
          action={<Button onClick={() => setFromData(true)}>Choose data</Button>}
        >
          Pick a file or database the project already has, or add one, and let the AI model design the pipelines that
          land, clean and shape it.
        </ActionRow>
        <ActionRow
          icon={IconTarget}
          title="Start from a result wanted"
          action={
            <div className="ai-action__pair">
              <Button disabled={!ready} title={blocked} onClick={() => setDialog({ kind: "new", scale: "one" })}>Draft with AI</Button>
              <Button variant="ghost" onClick={() => setWritingIntent(true)}>Write it</Button>
            </div>
          }
        >
          Declare what one dataset must be: its grain, columns, rules and examples. The AI model writes its code, then
          Ducta checks that code against the examples on its own, without the AI model.
        </ActionRow>
      </ul>

      {dialog && (
        <AIDraftDialog
          projectId={projectId}
          mode={dialog}
          onClose={() => setDialog(null)}
          onApplied={(pipeline) => {
            setDialog(null);
            if (pipeline) navigate(routes.pipeline(projectId, pipeline));
          }}
        />
      )}
      {writingIntent && (
        <IntentEditor
          projectId={projectId}
          onClose={() => setWritingIntent(false)}
          onCreated={(name) => {
            setWritingIntent(false);
            setDialog({ kind: "intent", intent: name, env: "dev" });
          }}
        />
      )}
    </section>
  );
}
