import { useCallback, useMemo, useState } from "react";
import type React from "react";
import { DATASET_DRAG_TYPE, FUNCTION_DRAG_TYPE } from "../../components/Explorer/PipelineExplorer";
import { toastStore } from "../../hooks/useModalStack";
import type { NewNode } from "./AddNodeForm";
import { aliasFor, datasetForParam, datasetsToConnect, moduleOf, suggestNodeName } from "./canvasEdits";
import type { useAddNodeSuggestions } from "./useAddNodeSuggestions";
import type { useCanvasEditing } from "./useCanvasEditing";
import type { usePipelineGraph } from "./usePipelineGraph";

type Suggestions = ReturnType<typeof useAddNodeSuggestions>;

interface Options {
  editing: ReturnType<typeof useCanvasEditing>;
  itemById: ReturnType<typeof usePipelineGraph>["itemById"];
  codeIndex: Suggestions["codeIndex"];
  datasetNames: Suggestions["datasetNames"];
  setAddNodeOpen: (open: boolean) => void;
  selectNodeById: (id: string) => void;
}

export interface PendingConnection {
  from: string;
  to: string;
  outputs: string[];
  targetInputs: string[];
}

/**
 * Adding a node and joining two: the Add node form's start (a dataset or a function
 * dropped from the explorer), the node it adds, and an edge drawn on the canvas between
 * two nodes (asking which dataset when the first writes several).
 */
export function useAddNodeFlow({ editing, itemById, codeIndex, datasetNames, setAddNodeOpen, selectNodeById }: Options) {
  const [addNodeInitial, setAddNodeInitial] = useState<Partial<NewNode> | undefined>(undefined);
  // Data imported in Sources, offered as a start for an empty pipeline.
  const startable = useMemo(() => datasetNames.filter((d) => d.startsWith("sources.")).slice(0, 5), [datasetNames]);
  // A refusal from the server, shown in the form that made it rather than in a toast.
  const [addNodeError, setAddNodeError] = useState<string | null>(null);

  /** A dataset or a function dropped from the explorer: a new node that reads / runs it. */
  const onCanvasDragOver = (e: React.DragEvent) => {
    if (e.dataTransfer.types.includes(DATASET_DRAG_TYPE) || e.dataTransfer.types.includes(FUNCTION_DRAG_TYPE)) {
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    }
  };
  const onCanvasDrop = (e: React.DragEvent) => {
    const dataset = e.dataTransfer.getData(DATASET_DRAG_TYPE);
    const fn = e.dataTransfer.getData(FUNCTION_DRAG_TYPE);
    if (!dataset && !fn) return;
    e.preventDefault();
    // A function: a node that runs it, named after it in the module's layer.
    if (dataset) {
      setAddNodeInitial({ reads: dataset });
    } else {
      // Its first parameter, when a dataset is named so, is what it reads.
      const [module, name] = fn.split(":");
      const def = Object.entries(codeIndex?.files ?? {}).find(([file]) => moduleOf(file) === module)?.[1].find((f) => f.name === name);
      const reads = datasetForParam(def?.params?.[0], datasetNames);
      setAddNodeInitial({ run: fn, name: suggestNodeName(fn), ...(reads ? { reads } : {}) });
    }
    setAddNodeOpen(true);
  };

  const handleAddNode = useCallback(
    async (n: NewNode) => {
      let inputsPayload: Record<string, string> | undefined = undefined;
      if (n.inputsList && n.inputsList.length > 0) {
        inputsPayload = {};
        for (const inp of n.inputsList) {
          if (inp.dataset.trim()) {
            const alias = inp.alias?.trim() || aliasFor(inp.dataset.trim());
            inputsPayload[alias] = inp.dataset.trim();
          }
        }
      } else if (n.reads) {
        inputsPayload = { [aliasFor(n.reads)]: n.reads };
      }

      let outputsPayload: string[] | undefined = undefined;
      if (n.outputsList && n.outputsList.length > 0) {
        outputsPayload = n.outputsList.map((o) => o.trim()).filter(Boolean);
      } else if (n.writes) {
        outputsPayload = [n.writes];
      }

      const catalogSeed: Record<string, Record<string, unknown>> = {};
      if (outputsPayload) {
        for (const out of outputsPayload) {
          catalogSeed[out] = {};
        }
      }

      const ok = await editing.apply(`Add ${n.name}`, [{
        op: "add_node", node: n.name,
        ...(n.template ? { use: n.template, ...(n.with && Object.keys(n.with).length ? { with: n.with } : {}) } : {}),
        ...(n.run ? { run: n.run } : {}),
        ...(inputsPayload && Object.keys(inputsPayload).length ? { inputs: inputsPayload } : {}),
        ...(outputsPayload && outputsPayload.length ? { outputs: outputsPayload } : {}),
      }], Object.keys(catalogSeed).length ? catalogSeed : undefined, setAddNodeError);
      if (ok) { setAddNodeOpen(false); setAddNodeInitial(undefined); setAddNodeError(null); selectNodeById(n.name); }
    },
    [editing, setAddNodeOpen, selectNodeById],
  );

  const [pendingConnection, setPendingConnection] = useState<PendingConnection | null>(null);

  const handleConnectNodes = useCallback(
    (from: string, to: string) => {
      const fromItem = itemById.get(from);
      const toItem = itemById.get(to);
      const fromOutputs = (fromItem?.outputs ?? []).map((o) => o.name);
      const toInputs = (toItem?.inputs ?? []).map((i) => i.name);
      const available = datasetsToConnect(fromOutputs, toInputs);

      if (available.length === 0) {
        toastStore.getState().show(`${from} writes nothing ${to} does not already read`, "info");
        return;
      }

      if (available.length > 1) {
        setPendingConnection({ from, to, outputs: available, targetInputs: toInputs });
      } else {
        void editing.addInput(to, available[0], aliasFor(available[0]));
      }
    },
    [itemById, editing],
  );

  return {
    addNodeInitial, setAddNodeInitial, startable, addNodeError, setAddNodeError,
    onCanvasDragOver, onCanvasDrop, handleAddNode,
    pendingConnection, setPendingConnection, handleConnectNodes,
  };
}
