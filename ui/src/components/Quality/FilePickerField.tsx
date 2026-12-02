import React, { useId, useState } from "react";
import { useWorkspaceFiles } from "../../api/queries";
import { colors } from "../../theme/tokens";
import { Skeleton } from "../ui/Skeleton";
import {
  IconFolder,
  IconFile,
  IconArrowUp,
  IconFolderOpen,
  IconX,
} from "@tabler/icons-react";
import "./FilePickerField.styles.css";

/**
 * Workspace file input with an inline browser (backed by GET /workspace/files)
 * so users pick real files instead of typing workspace-relative paths blind.
 */
export function FilePickerField({
  value,
  onChange,
  placeholder,
  extensions,
  label,
  id,
}: {
  value: string;
  onChange: (path: string) => void;
  placeholder?: string;
  /** When set, only files with one of these extensions are selectable. */
  extensions?: string[];
  /** Accessible name for the path input — visually-labelled callers should
   *  pass the same text as their <label>/<span> via `id` instead (see below). */
  label?: string;
  /** Associates an external <label htmlFor={id}> with the internal input. */
  id?: string;
}) {
  const [browsing, setBrowsing] = useState(false);
  const [dir, setDir] = useState("");
  const { data, isLoading } = useWorkspaceFiles(browsing ? dir : "");
  const generatedId = useId();
  const inputId = id ?? generatedId;

  const matchesExt = (name: string) =>
    !extensions || extensions.some((ext) => name.toLowerCase().endsWith(ext));

  const parentDir = dir.includes("/") ? dir.slice(0, dir.lastIndexOf("/")) : "";

  return (
    <div>
      <div className="file-picker-field__s1">
        <input
          id={inputId}
          aria-label={id ? undefined : label}
          className="file-picker-field__s10"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
        />
        <button
          type="button"
          onClick={() => setBrowsing((b) => !b)}
          title={browsing ? "Close browser" : "Browse workspace files"}
          className="file-picker-field__s8" style={{ border: `1px solid ${browsing ? colors.accent : colors.border}`, background: browsing ? `${colors.accent}12` : colors.bg, color: browsing ? colors.accent : colors.textMuted }}
        >
          {browsing ? <IconX size={14} /> : <IconFolderOpen size={14} />}
          Browse
        </button>
      </div>

      {browsing && (
        <div
          className="file-picker-field__s6"
          >
          <div
            className="file-picker-field__s7"
            >
            {dir && (
              <button
                type="button"
                onClick={() => setDir(parentDir)}
                title="Up one level"
                className="file-picker-field__s2"
              >
                <IconArrowUp size={13} />
              </button>
            )}
            <span className="file-picker-field__s3">
              /{dir}
            </span>
          </div>

          {isLoading && (
            <div className="file-picker-field__s4">
              <Skeleton variant="text" width="50%" />
            </div>
          )}
          {!isLoading && (data?.entries ?? []).length === 0 && (
            <p className="file-picker-field__s5">
              Empty directory.
            </p>
          )}
          {(data?.entries ?? []).map((entry) => {
            const isDir = entry.type === "dir";
            const selectable = isDir || matchesExt(entry.name);
            return (
              <button
                key={entry.path}
                type="button"
                disabled={!selectable}
                onClick={() => {
                  if (isDir) setDir(entry.path);
                  else {
                    onChange(entry.path);
                    setBrowsing(false);
                  }
                }}
                className="file-picker-field__s9" style={{ cursor: selectable ? "pointer" : "default", color: selectable ? colors.text : colors.textDim }}
              >
                {isDir ? (
                  <IconFolder size={13} color={colors.accent} className="u-shrink-0" />
                ) : (
                  <IconFile size={13} className="u-shrink-0" />
                )}
                <span className="file-picker-field__s3">
                  {entry.name}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
