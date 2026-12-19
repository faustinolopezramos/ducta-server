import { useRef, useState, type DragEvent } from "react";
import { IconDatabase, IconPlugConnected, IconUpload } from "@tabler/icons-react";
import { Link } from "react-router-dom";
import { routes } from "../../utils/routes";
import { Modal } from "../ui/Modal";
import { Button } from "../ui/Button";
import { useUploadFile, type Upload } from "../../api/sourcesApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { sourcesText as t } from "../../i18n/sources.en";

const ACCEPT = ".csv,.tsv,.txt,.xlsx,.xls";

/**
 * "Add a source": drop or choose a file (uploaded at once, so the next screen
 * starts with its preview), or go on to connect a database.
 */
export function AddSourceDialog({
  projectId,
  onClose,
  onUploaded,
  onDatabase,
}: {
  projectId: string;
  onClose: () => void;
  onUploaded: (upload: Upload) => void;
  onDatabase: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const upload = useUploadFile(projectId);

  const send = (file: File | undefined) => {
    if (!file || upload.isPending) return;
    upload.mutate(file, { onSuccess: onUploaded });
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    send(e.dataTransfer.files?.[0]);
  };

  return (
    <Modal title={t.addTitle} onClose={onClose} width={860}>
      <p className="src-muted">{t.addDescription}</p>
      <div className="src-choices">
        <div
          className={`src-choice src-choice--drop${dragging ? " is-dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          data-testid="src-dropzone"
        >
          <span className="src-choice__icon" aria-hidden="true">
            <IconUpload size={22} />
          </span>
          <h3 className="src-choice__title">{t.uploadTitle}</h3>
          <p className="src-muted">{t.uploadHelp}</p>
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            className="src-visually-hidden"
            aria-label={t.chooseFile}
            aria-hidden="true"
            tabIndex={-1}
            onChange={(e) => send(e.target.files?.[0])}
          />
          <Button variant="primary" loading={upload.isPending} onClick={() => input.current?.click()}>
            {upload.isPending ? t.uploading : t.chooseFile}
          </Button>
          {upload.isError && (
            <p role="alert" className="src-error">
              {apiErrorMessage(upload.error)}
            </p>
          )}
        </div>
        <button type="button" className="src-choice" onClick={onDatabase}>
          <span className="src-choice__icon src-choice__icon--brand" aria-hidden="true">
            <IconDatabase size={22} />
          </span>
          <span className="src-choice__title">{t.databaseTitle}</span>
          <span className="src-muted">{t.databaseHelp}</span>
          <span className="src-tags">
            {(["postgresql", "mysql", "sqlserver", "sqlite"] as const).map((k) => (
              <span key={k} className="src-tag">
                {t.kind[k]}
              </span>
            ))}
          </span>
        </button>
        {/* A connection made once (yours or the organization's) serves many projects. */}
        <Link className="src-choice" to={routes.data(projectId, "connections")} onClick={onClose}>
          <span className="src-choice__icon src-choice__icon--brand" aria-hidden="true">
            <IconPlugConnected size={22} />
          </span>
          <span className="src-choice__title">{t.existingTitle}</span>
          <span className="src-muted">{t.existingHelp}</span>
        </Link>
      </div>
      <div className="src-next">
        <strong>{t.next}</strong>
        <ol>
          {t.nextSteps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </div>
    </Modal>
  );
}
