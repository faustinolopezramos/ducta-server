import type React from "react";
import { colors } from "../../theme/tokens";
import "./shared.styles.css";

// ─────────────────────────────────────────────
// SHARED STYLES
// ─────────────────────────────────────────────

export const label: React.CSSProperties = {
  display: "block",
  fontSize: "var(--text-2xs)",
  fontWeight: 600,
  color: colors.textMuted,
  textTransform: "uppercase",
  letterSpacing: "0.04em",
  marginBottom: 4,
};

export const input: React.CSSProperties = {
  width: "100%",
  padding: "6px 8px",
  borderRadius: 6,
  border: `1px solid ${colors.border}`,
  background: colors.bg,
  color: colors.text,
  fontFamily: "var(--font-mono)",
  fontSize: "var(--text-xs)",
  outline: "none",
};

export function sectionTitle(icon: React.ReactNode, text: string) {
  return (
    <div className="shared__s1">
      {icon}
      <h2 className="shared__s2">{text}</h2>
    </div>
  );
}


export function scoreColor(score?: number | null): string {
  if (typeof score !== "number") return colors.textMuted;
  if (score >= 0.9) return "var(--success)";
  if (score >= 0.7) return "var(--warning)";
  return "var(--danger)";
}
