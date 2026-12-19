import { Navigate, useNavigate, useParams } from "react-router-dom";
import { PageContainer, PageHeader } from "../../components/ui";
import { Tabs, TabPanel } from "../../components/ui/Tabs";
import { AISettings } from "../ProjectSettingsPage/AISettings";
import { AboutPanel } from "../ProjectSettingsPage/AboutPanel";
import { routes, type ServerSettingsTab } from "../../utils/routes";

const TABS: { id: ServerSettingsTab; label: string }[] = [
  { id: "ai", label: "AI model" },
  { id: "about", label: "About" },
];

const DESCRIPTIONS: Record<ServerSettingsTab, string> = {
  ai: "The AI model that drafts, reviews and answers, for every project on this server.",
  about: "This installation: the Ducta version and the runtime the server found.",
};

/**
 * `/workspace/settings/:tab`: what belongs to the server, not to one project.
 * The AI model and its measurement lived under each project's AI and Settings,
 * where a change looked local and was not.
 */
export function ServerSettingsPage() {
  const { tab: raw } = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  if (!TABS.some((t) => t.id === raw)) return <Navigate to={routes.serverSettings()} replace />;
  const tab = raw as ServerSettingsTab;
  return (
    <PageContainer>
      <PageHeader
        title="Server settings"
        description={DESCRIPTIONS[tab]}
        tabs={<Tabs items={TABS} value={tab} onChange={(id) => navigate(routes.serverSettings(id))} label="Server settings" />}
      />
      <TabPanel id={tab}>{tab === "ai" ? <AISettings /> : <AboutPanel />}</TabPanel>
    </PageContainer>
  );
}
