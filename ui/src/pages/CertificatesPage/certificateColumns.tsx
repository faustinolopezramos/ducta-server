import type { DataTableColumn } from "../../components/ui/DataTable";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { formatDuration } from "../ExecutionHistoryPage/helpers";
import { formatDate } from "../../utils/formatDate";
import type { Execution } from "../../types/execution";

export type CertificateListItem = Execution & { project_id?: string };

export const certificateColumns = (
  projectName: (id: string | null | undefined) => string = (id) => id ?? "—",
  { showProject = true }: { showProject?: boolean } = {},
): DataTableColumn<CertificateListItem>[] => [
  {
    key: "status",
    header: "Status",
    sortable: true,
    cell: (ex) => <StatusBadge status={ex.status} size="sm" variant={ex.status === "success" ? "dot" : "subtle"} />,
  },
  { key: "pipeline_name", header: "Pipeline", sortable: true },
  // Inside a project every row is that project's: the column only repeats it.
  ...(showProject
    ? [{ key: "project_id", header: "Project", sortable: true, cell: (ex: CertificateListItem) => projectName(ex.project_id) }]
    : []),
  { key: "env", header: "Env", mono: true, sortable: true },
  { key: "started_at", header: "Started", sortable: true, cell: (ex) => formatDate(ex.started_at) },
  {
    key: "duration_seconds",
    header: "Duration",
    align: "right",
    mono: true,
    sortable: true,
    cell: (ex) => formatDuration(ex.duration_seconds),
  },
  {
    key: "certificate_run_id",
    header: "Certificate",
    mono: true,
    cell: (ex) => (ex.certificate_run_id ? ex.certificate_run_id.slice(0, 8) : "—"),
  },
  {
    // Shown on hover/focus: the row opens the certificate.
    key: "open",
    header: "",
    align: "right",
    cell: () => (
      <span className="cert-row-go" aria-hidden="true">
        ›
      </span>
    ),
  },
];
