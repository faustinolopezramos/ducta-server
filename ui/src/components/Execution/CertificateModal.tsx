/**
 * Run Certificate quick-look — a fast, low-commitment glance at a run's proof
 * while scanning Execution History. Shows identity + a compact three-level
 * verdict; the full inspection (nodes, datasets, quality, code, raw JSON)
 * lives on the dedicated certificate page this links to.
 *
 * Verify state is keyed off `runId` by remounting, not by an effect — render
 * it with `key={runId}` so switching certificates starts from a clean slate.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Modal, Button, Skeleton } from "../ui";
import {
  isMissingCertificate,
  useCertificate,
  useVerifyCertificate,
  type CertificateVerifyResult,
} from "../../api/certificatesApi";
import { ProofLadder } from "../Certificate/ProofLadder";
import { StatusBadge } from "../ui/StatusBadge";
import "./CertificateModal.styles.css";

export function CertificateModal({
  projectId,
  runId,
  onClose,
}: {
  projectId: string;
  runId: string;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const { data: cert, isLoading, error } = useCertificate(projectId, runId);
  const { mutate: verify, isPending: verifying } = useVerifyCertificate();
  const [verdict, setVerdict] = useState<CertificateVerifyResult | null>(null);

  // Integrity + authenticity are free to check — do it the moment the
  // certificate loads rather than making the quick-look glance require an
  // extra click.
  useEffect(() => {
    if (cert) verify({ projectId, runId }, { onSuccess: setVerdict });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- fire once per certificate load, not on every `verify` identity change
  }, [cert?.run_id]);

  const openFull = () => {
    navigate(`/workspace/certificates/${projectId}/${runId}`);
    onClose();
  };

  return (
    <Modal open title={`Run Certificate — ${runId.slice(0, 12)}`} onClose={onClose} width={520}>
      {isLoading && (
        <div className="certificate-modal__s1">
          <Skeleton variant="text" width="60%" />
          <Skeleton variant="text" width="40%" />
        </div>
      )}
      {error != null &&
        (isMissingCertificate(error) ? (
          <p className="certificate-modal__s2">There is no certificate for this run in this workspace.</p>
        ) : (
          <p className="certificate-modal__s3">Could not load certificate.</p>
        ))}
      {cert && (
        <div className="certificate-modal__s4">
          <div className="certificate-modal__s5">
            <StatusBadge status={cert.status} size="sm" />
            <span className="certificate-modal__s6">{cert.pipeline}</span>
            <span className="certificate-modal__s2">{cert.environment_name}</span>
          </div>

          <ProofLadder compact verify={verdict} verifying={verifying} reproduce={{ status: "unavailable" }} />

          <Button variant="primary" onClick={openFull}>
            Open full certificate →
          </Button>
        </div>
      )}
    </Modal>
  );
}
