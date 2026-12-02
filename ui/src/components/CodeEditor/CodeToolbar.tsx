import { Button } from "../ui";
import "./CodeToolbar.styles.css";

interface CodeToolbarProps {
  onFormat: () => void;
  onLint: () => void;
  onSave: () => void;
  saving: boolean;
  dirty: boolean;
  lastSaved: Date | null;
  nodeName: string;
  modulePath?: string;
}

function formatTime(date: Date | null): string | null {
  if (!date) return null;
  return date.toLocaleTimeString("en", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function CodeToolbar({
  onFormat,
  onLint,
  onSave,
  saving,
  dirty,
  lastSaved,
  nodeName,
  modulePath,
}: CodeToolbarProps) {
  return (
    <div
      className="code-toolbar__s7"
      >
      {/* Left: module path and status */}
      <div className="code-toolbar__s1">
        {modulePath && (
          <span
            className="code-toolbar__s2"
            >
            {modulePath}
          </span>
        )}
        {nodeName && !modulePath && (
          <span className="code-toolbar__s2">
            {nodeName}
          </span>
        )}
        <span
          className="code-toolbar__s8"
          >
          Python
        </span>

        {/* Dirty / saved status */}
        {dirty ? (
          <span
            className="code-toolbar__s3"
            >
            <span className="code-toolbar__s4" />
            Unsaved
          </span>
        ) : lastSaved ? (
          <span className="code-toolbar__s5">
            ✓ Saved {formatTime(lastSaved)}
          </span>
        ) : null}
      </div>

      {/* Right: action buttons */}
      <div className="code-toolbar__s6">
        <Button
          variant="ghost"
          size="sm"
          onClick={onFormat}
          title="Format: normalize indentation and trim whitespace"
          className="u-transition"
        >
          ⌁ Format
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={onLint}
          title="Run basic static checks on the code"
          className="u-transition"
        >
          ✓ Lint
        </Button>
        <Button variant="ghost"
          size="sm"
          onClick={onSave}
          loading={saving}
          disabled={!dirty && !saving}
          title="Save (Ctrl+S)"
          className="u-transition code-toolbar__save"
        >
          {saving ? "Saving…" : dirty ? "Save *" : "Saved"}
        </Button>
      </div>
    </div>
  );
}
