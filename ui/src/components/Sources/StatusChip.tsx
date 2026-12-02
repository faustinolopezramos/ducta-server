import type { SourceStatus } from "../../api/sourcesApi";
import { sourcesText as t } from "../../i18n/sources.en";

/** A source's status in words, with a dot of its tone. */
export function StatusChip({ status }: { status: SourceStatus }) {
  return (
    <span className={`src-chip src-chip--${status}`}>
      <span aria-hidden="true" className="src-chip__dot" />
      {t.status[status] ?? status}
    </span>
  );
}
