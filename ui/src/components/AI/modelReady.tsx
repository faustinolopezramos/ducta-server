import { Link } from "react-router-dom";
import { useAISettings } from "../../api/aiApi";
import { routes } from "../../utils/routes";
import "../../pages/AIPage/ai.css";

/** Whether a model is configured, and what to say on a button that needs one. */
export function useModelReady(): { ready: boolean; blocked: string | undefined } {
  const { data } = useAISettings();
  const ready = Boolean(data?.configured && data.model);
  return { ready, blocked: ready ? undefined : "Needs an AI model: choose one in Server settings" };
}

/** The AI model is the server's: the notice links to Server settings, whatever the project. */
export function NoModelNotice() {
  return (
    <div role="status" className="ai-hub__notice">
      No AI model is configured yet.{" "}
      <Link to={routes.serverSettings("ai")}>Choose a provider and model</Link> to start.
    </div>
  );
}
