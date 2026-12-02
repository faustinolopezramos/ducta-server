import { useState } from "react";
import { Button } from "../ui";
import { Modal } from "../ui/Modal";
import { Field } from "../ui/Field";
import "../ui/Input.css";
import { useGitConfig } from "../../api/queries";
import { useSetGitConfig } from "../../api/mutations";
import { apiErrorMessage } from "../../api/mutations/errors";
import { useToastStack } from "../../hooks/useModalStack";

/**
 * The commit author for this workspace: written to its .git/config, never to
 * the global gitconfig. Opened from the Git page.
 */
export function GitIdentityDialog({ onClose }: { onClose: () => void }) {
  const { data: existing } = useGitConfig();
  const { mutate: setConfig, isPending } = useSetGitConfig();
  const { show } = useToastStack();
  const [name, setName] = useState(existing?.name ?? "");
  const [email, setEmail] = useState(existing?.email ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = () => {
    const e: Record<string, string> = {};
    if (!name.trim()) e.name = "Author name is required";
    if (!email.trim()) e.email = "Email address is required";
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) e.email = "Enter a valid email address";
    setErrors(e);
    if (Object.keys(e).length) return;
    setConfig(
      { name: name.trim(), email: email.trim() },
      {
        onSuccess: () => {
          show("Git author saved", "success");
          onClose();
        },
        onError: (err: unknown) => setErrors({ api: apiErrorMessage(err, "Could not save the Git author") }),
      },
    );
  };

  return (
    <Modal title="Commit author" onClose={onClose} width={460}>
      <form
        className="git-identity"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <Field label="Name" error={errors.name} help="Written to this workspace's .git/config only.">
          <input className={`input-field${errors.name ? " input-error" : ""}`} value={name} onChange={(e) => setName(e.target.value)} placeholder="Ada Lovelace" />
        </Field>
        <Field label="Email" error={errors.email}>
          <input className={`input-field${errors.email ? " input-error" : ""}`} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ada@example.com" />
        </Field>
        {errors.api && <p role="alert" className="git-identity__error">{errors.api}</p>}
        <div className="git-identity__actions">
          <Button variant="ghost" onClick={onClose} disabled={isPending}>Cancel</Button>
          <Button variant="primary" type="submit" loading={isPending}>Save</Button>
        </div>
      </form>
    </Modal>
  );
}
