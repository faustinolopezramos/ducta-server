import { type AIDocsGaps } from "../../../api/aiApi";

/** What the dialog is asked to do: build a pipeline, fix one, propose a node's checks, document. */
export type AIDraftMode =
  /** A new intent ("one") or several pipelines designed first ("several"); `request` pre-fills it. */
  | {
      kind: "new";
      request?: string;
      scale?: "one" | "several";
      /** A model to train: the person says what to predict, and `mlRequest` adds how to build it. */
      trains?: boolean;
    }
  | { kind: "fix"; pipeline: string; executionId?: string; problems?: number; note?: string }
  | {
      kind: "extend";
      pipeline: string;
      /** The pipeline's nodes and what each writes, shown as what the model reads. */
      nodes?: { name: string; outputs: string[] }[];
      /** A request to start from (an idea from the pipeline's review). */
      request?: string;
    }
  | { kind: "quality"; pipeline: string; node: string; env: string }
  | { kind: "docs"; gaps?: AIDocsGaps }
  /** Compile an intent: the model writes its function, Ducta proves it. */
  | { kind: "intent"; intent: string; env: string };
