import { colors } from "../../theme/tokens";
import { useQualityChecks } from "../../api/qualityApi";
import { IconListCheck } from "@tabler/icons-react";
import { sectionTitle } from "./shared";
import { Panel } from "../../components/ui/Panel";
import { Skeleton } from "../../components/ui/Skeleton";
import "./ChecksCard.styles.css";

// ─────────────────────────────────────────────
// REGISTERED CHECKS (compact reference)
// ─────────────────────────────────────────────

export function ChecksCard() {
  const { data: checks, isLoading } = useQualityChecks();
  // A reference, not a result: folded, so the page leads with the datasets.
  return (
    <Panel>
      {sectionTitle(<IconListCheck size={16} color={colors.accent} />, "Registered checks")}
      {isLoading && <Skeleton variant="text" width="60%" />}
      {checks && (
        <details className="checks-card">
          <summary className="checks-card__s1">
            {checks.length} check types available
          </summary>
        <div className="checks-card__s2">
          {checks.map((c) => (
            <span
              key={c.name}
              title={`${c.class_name} (${c.origin})`}
              className="checks-card__s3" style={{ background: c.origin === "built-in" ? "transparent" : `${colors.accent}15` }}
            >
              {c.name}
            </span>
          ))}
        </div>
        </details>
      )}
    </Panel>
  );
}
