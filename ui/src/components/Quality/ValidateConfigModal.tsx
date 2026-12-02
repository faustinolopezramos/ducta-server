import { useMemo, useState } from "react";
import { Modal } from "../ui/Modal";
import { Button } from "../ui/Button";
import { StatusBadge } from "../ui/StatusBadge";
import { Field } from "../ui/Field";
import "../ui/Input.css"; // .input-field
import { useNodes } from "../../api/queries";
import { useSourceStore } from "../../store/workspace";
import { useValidateQualityConfig } from "../../api/qualityApi";
import { IconShieldCheck } from "@tabler/icons-react";
import "./ValidateConfigModal.styles.css";

// Section headings for lists (Errors/Warnings), not form-field labels — kept
// distinct from `Field` on purpose.

/**
 * Validate a node's quality config by picking the node from the workspace.
 * The server reads the node's project as the active environment sees it, so
 * profiles resolve against that environment's settings.
 */
export function ValidateConfigModal({ onClose }: { onClose: () => void }) {
  const activeEnv = useSourceStore((s) => s.activeEnv) ?? "base";
  const { data: nodesData, isLoading: nodesLoading } = useNodes();
  const validate = useValidateQualityConfig();

  const [nodeName, setNodeName] = useState("");

  const nodeNames = useMemo(
    () => Object.keys(nodesData?.nodes ?? {}).sort(),
    [nodesData]
  );

  const submit = () => {
    validate.mutate({ node_name: nodeName, env: activeEnv });
  };

  return (
    <Modal title="Validate node quality config" onClose={onClose} width={560}>
      <div className="validate-config-modal__s1">
        <Field label="Node">
          <select
            className="input-field"
            value={nodeName}
            onChange={(e) => setNodeName(e.target.value)}
            disabled={nodesLoading}
          >
            <option value="">{nodesLoading ? "Loading nodes…" : "Select a node…"}</option>
            {nodeNames.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </Field>

        <div className="validate-config-modal__s2">
          {`Checks the node as the ${activeEnv} environment configures it`}
        </div>

        <div className="validate-config-modal__s3">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={submit}
            disabled={validate.isPending || !nodeName}
            leftIcon={<IconShieldCheck size={15} />}
          >
            {validate.isPending ? "Validating…" : "Validate"}
          </Button>
        </div>

        {validate.data && (
          <div className="validate-config-modal__s7">
            <StatusBadge
              status={validate.data.valid ? "success" : "failed"}
              label={validate.data.valid ? "Valid" : "Invalid"}
            />
            {validate.data.errors.length > 0 && (
              <div className="validate-config-modal__s4">
                <span className="validate-config-modal__s8">Errors</span>
                <ul className="validate-config-modal__s5">
                  {validate.data.errors.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            )}
            {validate.data.warnings.length > 0 && (
              <div className="validate-config-modal__s4">
                <span className="validate-config-modal__s8">Warnings</span>
                <ul className="validate-config-modal__s6">
                  {validate.data.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
