import { colors } from "../../theme/tokens";
import { useQueueStatus } from "../../api/queries";
import "./QueueIndicator.styles.css";

export function QueueIndicator() {
  const { data } = useQueueStatus();
  if (!data) return null;
  const { running, queued, max_concurrent } = data;
  if (running === 0 && queued === 0) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={`${running} of ${max_concurrent} executions running${queued > 0 ? `, ${queued} queued` : ""}`}
      className="queue-indicator__s3"
    >
      <span style={{ color: running > 0 ? colors.accent : colors.textMuted }}>
        {running}/{max_concurrent} running
      </span>
      {queued > 0 && (
        <>
          <span className="queue-indicator__s1">·</span>
          <span className="queue-indicator__s2">{queued} queued</span>
        </>
      )}
    </div>
  );
}
