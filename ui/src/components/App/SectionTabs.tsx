import { useNavigate } from "react-router-dom";
import { Tabs } from "../ui";
import { routes } from "../../utils/routes";

/**
 * Sections that share one rail item and one header, told apart by a tab:
 * Runs (history · schedules · reliability · certificates), Quality (overview ·
 * intents) and Settings (environments · alerts · about). AI has its own section.
 * Each tab keeps its own URL, so links and the back button still work.
 */

export type RunsTab = "history" | "schedules" | "reliability" | "certificates";

export function RunsTabs({ projectId, current }: { projectId: string; current: RunsTab }) {
  const navigate = useNavigate();
  return (
    <Tabs
      label="Runs"
      value={current}
      items={[
        { id: "history" as const, label: "History" },
        { id: "schedules" as const, label: "Schedules" },
        { id: "reliability" as const, label: "Reliability" },
        { id: "certificates" as const, label: "Certificates" },
      ]}
      onChange={(id) => {
        if (id === "history") navigate(routes.runs(projectId));
        else if (id === "schedules") navigate(routes.section(projectId, "schedules"));
        else if (id === "certificates") navigate(routes.certificates(projectId));
        else navigate(routes.section(projectId, "reliability"));
      }}
    />
  );
}

export type SettingsTab = "environments" | "alerts" | "about";

export const SETTINGS_TABS: { id: SettingsTab; label: string; tag?: string; hint?: string }[] = [
  { id: "environments", label: "Environments" },
  { id: "alerts", label: "Alerts" },
  { id: "about", label: "About" },
];

export function SettingsTabs({ projectId, current }: { projectId: string; current: SettingsTab }) {
  const navigate = useNavigate();
  return (
    <Tabs
      label="Settings"
      value={current}
      items={SETTINGS_TABS}
      onChange={(id) => navigate(routes.section(projectId, "settings", id))}
    />
  );
}

export type QualityTab = "overview" | "intents";

export function QualityTabs({ projectId, current }: { projectId: string; current: QualityTab }) {
  const navigate = useNavigate();
  return (
    <Tabs
      label="Quality"
      value={current}
      items={[
        { id: "overview" as const, label: "Overview" },
        { id: "intents" as const, label: "Intents" },
      ]}
      onChange={(id) => navigate(id === "intents" ? routes.intents(projectId) : routes.section(projectId, "quality"))}
    />
  );
}

/** A page shown inside a section group: the group's title and tabs replace its own. */
export interface SectionHeader {
  title: string;
  description?: string;
  tabs?: React.ReactNode;
}
