import { useState } from "react";
import { apiErrorMessage, useExtractNodeTemplate, useExtractSubpipeline } from "../../api/mutations";
import { toastStore } from "../../hooks/useModalStack";
import { ExtractSubpipelineDialog } from "./ExtractSubpipelineDialog";
import { ExtractTemplateDialog } from "./ExtractTemplateDialog";

/**
 * Turning nodes of this pipeline into a node template or a subpipeline: the two
 * dialogs, what opens them, and the toast when the file is written.
 */
export function useExtractDialogs(projectId: string | undefined, pipelineId: string | undefined, nodes: string[]) {
  const extractTemplate = useExtractNodeTemplate(projectId ?? "");
  const extractSub = useExtractSubpipeline(projectId ?? "");
  const [extractFor, setExtractFor] = useState<string | null>(null);
  const [subFrom, setSubFrom] = useState<string | null>(null);

  const openTemplate = (node: string) => {
    extractTemplate.reset();
    setExtractFor(node);
  };
  const openSubpipeline = (node: string) => {
    extractSub.reset();
    setSubFrom(node);
  };

  const subDialog = subFrom && (
    <ExtractSubpipelineDialog
      from={subFrom}
      nodes={nodes}
      busy={extractSub.isPending}
      error={extractSub.error ? apiErrorMessage(extractSub.error) : null}
      onCancel={() => setSubFrom(null)}
      onExtract={(template, chosen) =>
        extractSub.mutate(
          { pipeline: pipelineId ?? "", nodes: chosen, template },
          {
            onSuccess: (r) => {
              setSubFrom(null);
              toastStore.getState().show(`${chosen.length} node(s) now come from ${r.file}`, "success");
            },
          },
        )
      }
    />
  );

  const extractDialog = extractFor && (
    <ExtractTemplateDialog
      node={extractFor}
      busy={extractTemplate.isPending}
      error={extractTemplate.error ? apiErrorMessage(extractTemplate.error) : null}
      onCancel={() => setExtractFor(null)}
      onExtract={(template, params) =>
        extractTemplate.mutate(
          { pipeline: pipelineId ?? "", node: extractFor, template, params },
          {
            onSuccess: (r) => {
              setExtractFor(null);
              toastStore.getState().show(`${extractFor} now uses ${r.file}`, "success");
            },
          },
        )
      }
    />
  );

  return { subDialog, extractDialog, openTemplate, openSubpipeline };
}
