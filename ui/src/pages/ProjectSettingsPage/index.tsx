import { Navigate, useParams } from "react-router-dom";
import { PageContainer, PageHeader } from "../../components/ui";
import { SETTINGS_TABS, SettingsTabs, type SettingsTab } from "../../components/App/SectionTabs";
import { routes } from "../../utils/routes";
import { AboutPanel } from "./AboutPanel";
import { EnvironmentsDiff } from "./EnvironmentsDiff";
import { AlertRules } from "./AlertRules";

const DESCRIPTIONS: Record<SettingsTab, string> = {
  environments: "What each environment changes, side by side.",
  alerts: "Who hears about failures, quality gates and missed SLAs.",
  about: "This installation: the Ducta version and the runtime the server found.",
};

/** `/p/:projectId/settings[/:tab]` — the project's configuration, by topic. */
export function ProjectSettingsPage() {
  const { projectId = "", tab } = useParams<{ projectId: string; tab?: string }>();
  // Connections moved to Data: old links land there.
  if (tab === "connections") return <Navigate to={routes.data(projectId, "connections")} replace />;
  const current: SettingsTab = SETTINGS_TABS.some((t) => t.id === tab) ? (tab as SettingsTab) : "environments";
  const header = {
    title: "Settings",
    description: DESCRIPTIONS[current],
    tabs: <SettingsTabs projectId={projectId} current={current} />,
  };


  return (
    <PageContainer>
      <PageHeader title={header.title} description={header.description} tabs={header.tabs} />
      {current === "alerts" ? (
        <AlertRules projectId={projectId} />
      ) : current === "about" ? (
        <AboutPanel />
      ) : (
        <EnvironmentsDiff projectId={projectId} />
      )}
    </PageContainer>
  );
}
