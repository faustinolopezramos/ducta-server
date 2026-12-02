import { colors } from "../../theme/tokens";
import { Button } from "../ui";
import "./SyntaxErrorDisplay.styles.css";

type SyntaxLevel = 'error' | 'warning' | 'info';

export interface SyntaxIssue {
  level?: SyntaxLevel;
  message: string;
  line?: number | null;
}

interface SyntaxErrorDisplayProps {
  errors: SyntaxIssue[];
  onDismiss?: () => void;
}

const LEVEL_STYLES: Record<SyntaxLevel, { bg: string; border: string; text: string; icon: string }> = {
  error:   { bg: colors.redA12,    border: colors.redA30,    text: colors.red,   icon: "✗" },
  warning: { bg: colors.amberA15,  border: colors.amberA30,  text: colors.warningStrong, icon: "⚠" },
  info:    { bg: colors.blueA12,   border: colors.blueA30,   text: colors.blue,  icon: "ℹ" },
};

export function SyntaxErrorDisplay({ errors, onDismiss }: SyntaxErrorDisplayProps) {
  if (!errors?.length) return null;

  const errorCount   = errors.filter((e) => e.level === "error").length;
  const warningCount = errors.filter((e) => e.level === "warning").length;

  const summaryParts = [];
  if (errorCount)   summaryParts.push(`${errorCount} error${errorCount   !== 1 ? "s" : ""}`);
  if (warningCount) summaryParts.push(`${warningCount} warning${warningCount !== 1 ? "s" : ""}`);
  const infoCount = errors.length - errorCount - warningCount;
  if (infoCount)    summaryParts.push(`${infoCount} hint${infoCount !== 1 ? "s" : ""}`);

  return (
    <div
      className="syntax-error-display__s4"
      >
      {/* Header */}
      <div
        className="syntax-error-display__s5"
        >
        <span
          className="syntax-error-display__s6" style={{ color: errorCount ? colors.red : colors.warningStrong }}
          >
          {summaryParts.join("  ·  ")}
        </span>
        {onDismiss && (
          <Button variant="ghost" size="sm" onClick={onDismiss} className="u-transition syntax-error-display__dismiss">
            Clear
          </Button>
        )}
      </div>

      {/* Error rows */}
      <div className="syntax-error-display__s1">
        {errors.map((err, i) => {
          const lvl = LEVEL_STYLES[err.level ?? "error"];
          return (
            <div
              key={i}
              className="syntax-error-display__s7" style={{ borderBottom:
              i < errors.length - 1 ? `1px solid ${colors.border}` : "none", background: lvl.bg }}
              onMouseEnter={(e) => {
                e.currentTarget.style.background = `color-mix(in srgb, ${lvl.bg}, ${colors.surface} 20%)`;
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.background = lvl.bg;
              }}
            >
              <span
                className="syntax-error-display__s8" style={{ color: lvl.text }}
                >
                {lvl.icon}
              </span>
              {err.line != null && (
                <span
                  className="syntax-error-display__s2"
                  >
                  L{err.line}
                </span>
              )}
              <span
                className="syntax-error-display__s3"
                >
                {err.message}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
