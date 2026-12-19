import { errorParts } from "../../utils/errorText";

/** An error's cause in one line, with Spark's plan and stack folded under it. */
export function FoldedError({ text }: { text: string | null | undefined }) {
  const parts = errorParts(text);
  if (!parts) return null;
  return (
    <>
      <span>{parts.headline}</span>
      {parts.detail && (
        <details className="folded-error">
          <summary>Technical details</summary>
          <pre>{parts.detail}</pre>
        </details>
      )}
    </>
  );
}
