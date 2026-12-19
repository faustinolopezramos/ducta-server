import { useEffect } from "react";
import { useMatches, type UIMatch } from "react-router-dom";

type Titled = { breadcrumb?: (match: UIMatch) => string };

/** `silver.clean · shop · Ducta`: the page, its project, the app. */
export function documentTitle(matches: UIMatch[]): string {
  const page = [...matches].reverse().find((m) => (m.handle as Titled | undefined)?.breadcrumb);
  if (!page) return "Ducta";
  const name = (page.handle as Titled).breadcrumb!(page);
  const project = page.pathname.startsWith("/p/") ? page.params.projectId : undefined;
  return [name, project, "Ducta"].filter(Boolean).join(" · ");
}

/** Name the browser tab after the page, from the same `handle.breadcrumb` the trail reads. */
export function useDocumentTitle(): void {
  const title = documentTitle(useMatches());
  useEffect(() => {
    document.title = title;
  }, [title]);
}
