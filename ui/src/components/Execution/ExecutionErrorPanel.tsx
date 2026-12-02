import { IconAlertTriangle, IconX, IconChevronDown } from "@tabler/icons-react";
import { Button } from "../ui";
import { useExecutionErrors, type ExecutionErrorDetail } from "../../api/queries";
import "./ExecutionErrorPanel.styles.css";

const CATEGORY_LABELS: Record<string, string> = {
  temporary: "Temporary",
  permanent: "Permanent",
  resource: "Resource",
  configuration: "Configuration",
  timeout: "Timeout",
  cancelled: "Cancelled",
  unknown: "Unknown",
};

/** Category → (fg, bg) from the semantic status tokens, never color alone. */
function categoryColors(category: string): { fg: string; bg: string } {
  switch (category) {
    case "permanent":
    case "configuration":
      return { fg: "var(--status-failed-fg)", bg: "var(--status-failed-bg)" };
    case "temporary":
    case "resource":
    case "timeout":
      return { fg: "var(--status-warning-fg)", bg: "var(--status-warning-bg)" };
    default:
      return { fg: "var(--status-pending-fg)", bg: "var(--status-pending-bg)" };
  }
}

function CategoryBadge({ category }: { category: string }) {
  const { fg, bg } = categoryColors(category);
  return (
    <span
      className="execution-error-panel__s13" style={{ background: bg, border: `1px solid color-mix(in srgb, ${fg} 32%, transparent)`, color: fg }}
      >
      {CATEGORY_LABELS[category] ?? category}
    </span>
  );
}

function ErrorBlock({ error, index }: { error: ExecutionErrorDetail; index: number }) {
  const { fg, bg } = categoryColors(error.category);
  const tracebackLines = error.traceback ? error.traceback.trim().split("\n").length : 0;
  return (
    <div
      className="execution-error-panel__s14" style={{ marginTop: index === 0 ? 0 : "var(--space-2)" }}
      >
      <div
        className="execution-error-panel__s15" style={{ background: bg }}
        >
        <CategoryBadge category={error.category} />
        <span
          className="execution-error-panel__s1"
          >
          {error.error_type}
          {error.node_id ? ` · ${error.node_id}` : ""}
        </span>
        {error.attempt > 1 && (
          <span
            className="execution-error-panel__s2"
            >
            attempt {error.attempt}
          </span>
        )}
      </div>

      <div className="execution-error-panel__s3">
        <p
          className="execution-error-panel__s4"
          >
          {error.message}
        </p>

        {error.hint && (
          <p
            className="execution-error-panel__s5"
            >
            <span className="execution-error-panel__s16" style={{ color: fg }}>Hint</span>
            {` — ${error.hint}`}
          </p>
        )}

        {error.traceback && (
          <details>
            <summary
              className="execution-error-panel__s6"
              >
              <IconChevronDown size={12} aria-hidden />
              Full traceback ({tracebackLines} line{tracebackLines !== 1 ? "s" : ""})
            </summary>
            <pre
              className="execution-error-panel__s7"
              >
              {error.traceback}
            </pre>
          </details>
        )}
      </div>
    </div>
  );
}

export function ExecutionErrorPanel({
  errorMsg,
  onDismiss,
  executionId,
}: {
  errorMsg: string;
  onDismiss: () => void;
  /** When provided, the panel enriches the message with categorized details
   * (type, category, recovery suggestion, full traceback) from the API. */
  executionId?: string | null;
}) {
  const { data: errorData, isLoading } = useExecutionErrors(executionId);

  const errors: ExecutionErrorDetail[] = errorData?.errors ?? [];
  const showDetails = !isLoading && errors.length > 0;

  return (
    <div
      role="alert"
      className="execution-error-panel__s8"
    >
      <div className="execution-error-panel__s9">
        <span
          className="execution-error-panel__s10"
          >
          <IconAlertTriangle size={15} aria-hidden /> Execution failed
          {showDetails && errorData!.error_count > 1 && (
            <span className="execution-error-panel__s11">
              · {errorData!.error_count} error{errorData!.error_count !== 1 ? "s" : ""}
            </span>
          )}
        </span>
        <Button
          variant="ghost"
          size="sm"
          iconOnly
          onClick={onDismiss}
          aria-label="Dismiss error"
          title="Dismiss error"
          className="u-ml-auto"
          leftIcon={<IconX size={15} />}
        />
      </div>

      {showDetails ? (
        errors.map((err, i) => <ErrorBlock key={`${err.timestamp}-${i}`} error={err} index={i} />)
      ) : (
        <pre
          className="execution-error-panel__s12"
          >
          {isLoading ? "Loading error details…" : errorMsg}
        </pre>
      )}
    </div>
  );
}
