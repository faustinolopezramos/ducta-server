import { PIPELINE_TYPE_HINT, pipelineType, pipelineTypeLabel } from "../../utils/pipelineType";

/** A pipeline's kind, worded and drawn the same wherever a pipeline is named. */
export function PipelineTypeTag({ type, title }: { type: string | null | undefined; title?: string }) {
  return (
    <span className="pipeline-type-tag" data-type={pipelineType(type)} title={title ?? PIPELINE_TYPE_HINT[pipelineType(type)]}>
      {pipelineTypeLabel(type)}
    </span>
  );
}
