import { useState } from "react";
import { Modal } from "../ui/Modal";
import { Button } from "../ui/Button";
import { IconArrowRight, IconCheck, IconLink } from "@tabler/icons-react";
import { aliasFor } from "../../pages/PipelinePage/canvasEdits";
import "./ConnectionModal.styles.css";

export interface ConnectionModalProps {
  open: boolean;
  onClose: () => void;
  sourceNode: string;
  targetNode: string;
  availableOutputs: string[];
  targetInputs?: string[];
  onConnect: (dataset: string, alias?: string) => void;
  onConnectAll?: (datasets: string[]) => void;
}

export function ConnectionModal({
  open,
  onClose,
  sourceNode,
  targetNode,
  availableOutputs,
  targetInputs = [],
  onConnect,
  onConnectAll,
}: ConnectionModalProps) {
  const [selectedOutput, setSelectedOutput] = useState<string>(availableOutputs[0] ?? "");
  const [alias, setAlias] = useState<string>(() => (availableOutputs[0] ? aliasFor(availableOutputs[0]) : ""));

  const handleSelectOutput = (ds: string) => {
    setSelectedOutput(ds);
    setAlias(aliasFor(ds));
  };

  const handleConnectSingle = () => {
    if (!selectedOutput) return;
    onConnect(selectedOutput, alias.trim() || undefined);
    onClose();
  };

  const handleConnectAll = () => {
    if (onConnectAll) {
      onConnectAll(availableOutputs);
      onClose();
    }
  };

  if (!open) return null;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Connect nodes"
      width={520}
    >
      <div className="pipeline-connection-modal__s1">
        <p className="pipeline-connection-modal__s2">
          Choose which output from <strong>{sourceNode}</strong> connects to <strong>{targetNode}</strong>.
        </p>

        {/* Visual wiring flow preview */}
        <div
          className="pipeline-connection-modal__s16 pipeline-connection-modal__hint"
          >
          <div className="pipeline-connection-modal__s3">
            <span className="pipeline-connection-modal__s4">Source</span>
            <span className="pipeline-connection-modal__s5">{sourceNode}</span>
          </div>

          <div className="pipeline-connection-modal__s6">
            <span
              className="pipeline-connection-modal__s7"
              >
              {selectedOutput || "select output"}
            </span>
            <IconArrowRight size={14} />
          </div>

          <div className="pipeline-connection-modal__s8">
            <span className="pipeline-connection-modal__s4">Target</span>
            <span className="pipeline-connection-modal__s5">{targetNode}</span>
            {alias && (
              <span className="pipeline-connection-modal__s9">
                param: <code>{alias}</code>
              </span>
            )}
          </div>
        </div>

        {/* Output selection list */}
        <div className="pipeline-connection-modal__s10">
          <label
            htmlFor="connection-output-select"
            className="pipeline-connection-modal__s11"
          >
            Source Output ({availableOutputs.length})
          </label>
          <div
            id="connection-output-select"
            role="radiogroup"
            aria-label="Select source output"
            className="pipeline-connection-modal__s12"
          >
            {availableOutputs.map((ds) => {
              const isSelected = ds === selectedOutput;
              return (
                <button
                  key={ds}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  onClick={() => handleSelectOutput(ds)}
                  className="pipeline-connection-modal__s17" style={{ border: `1px solid ${isSelected ? "var(--primary)" : "var(--border)"}`, background: isSelected
                      ? "color-mix(in srgb, var(--primary) 8%, transparent)"
                      : "var(--surface)" }}
                >
                  <span>{ds}</span>
                  {isSelected && <IconCheck size={14} className="u-text-primary" />}
                </button>
              );
            })}
          </div>
        </div>

        {/* Parameter alias input */}
        <div className="pipeline-connection-modal__s10">
          <label
            htmlFor="connection-alias-input"
            className="pipeline-connection-modal__s11"
          >
            Target Function Parameter Alias
          </label>
          <input
            id="connection-alias-input"
            type="text"
            value={alias}
            onChange={(e) => setAlias(e.target.value)}
            placeholder="e.g. clean_df"
            className="pipeline-connection-modal__s13"
          />
          <span className="pipeline-connection-modal__s14">
            The Python function argument name this dataset will bind to in <code>{targetNode}</code>.
          </span>
        </div>

        {targetInputs.length > 0 && (
          <div className="pipeline-connection-modal__s14">
            Already reading: {targetInputs.join(", ")}
          </div>
        )}

        {/* Action buttons */}
        <div
          className="pipeline-connection-modal__s15"
          >
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          {availableOutputs.length > 1 && onConnectAll && (
            <Button variant="secondary" size="sm" onClick={handleConnectAll}>
              Connect all ({availableOutputs.length})
            </Button>
          )}
          <Button
            variant="primary"
            size="sm"
            onClick={handleConnectSingle}
            disabled={!selectedOutput}
            leftIcon={<IconLink size={14} />}
          >
            Connect
          </Button>
        </div>
      </div>
    </Modal>
  );
}
