import { useState } from "react";
import {
  IconChevronDown,
  IconChevronRight,
  IconBrandPython,
  IconFile,
  IconFileSettings,
  IconFileCode,
  IconMarkdown,
  IconFileTypeSql,
  IconFolder,
  IconFolderOpen,
  IconPlus,
} from "@tabler/icons-react";
import { useWorkspaceFiles, type FileEntry } from "../api/queries";
import { useWriteWorkspaceFile } from "../api/mutations";
import { SkeletonText } from "./ui/Skeleton";
import { colors } from "../theme/tokens";
import "./FileTree.styles.css";

interface FileTreeProps {
  activePath?: string;
  onSelectFile: (path: string) => void;
  /** Directory to show, relative to the workspace root ("" = the whole workspace). */
  rootPath?: string;
  /** Header label; defaults to "Workspace". */
  title?: string;
  /** Where "New file" puts a file, relative to `rootPath`. */
  newFileDir?: string;
  /** Top-level directories a run writes (logs, data…), folded away until asked for. */
  generated?: string[];
}

/** Operating-system, tooling and editor/agent litter nobody opens on purpose in Ducta. */
const NOISE = new Set([
  ".DS_Store", "Thumbs.db", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".ipynb_checkpoints",
  ".claude", ".idea", ".vscode",
]);
const visible = <T extends { name: string }>(entries: T[] | undefined): T[] => (entries ?? []).filter((e) => !NOISE.has(e.name));

function FileIcon({ name }: { name: string }) {
  if (name.endsWith(".py")) return <IconBrandPython size={15} stroke={1.8} color={colors.accent} />;
  if (/\.(ya?ml|toml|ini|cfg)$/.test(name)) return <IconFileSettings size={15} stroke={1.8} color={colors.warning} />;
  if (name.endsWith(".json")) return <IconFileCode size={15} stroke={1.8} color={colors.warning} />;
  if (name.endsWith(".md")) return <IconMarkdown size={15} stroke={1.8} color={colors.textMuted} />;
  if (name.endsWith(".sql")) return <IconFileTypeSql size={15} stroke={1.8} color={colors.accent} />;
  return <IconFile size={15} stroke={1.8} color={colors.textDim} />;
}

/** Hover/focus highlight shared by the tree rows. Both are the same visual
 *  state: a row that reacts to the mouse must react to the keyboard too. */
const highlight = (e: { currentTarget: HTMLElement }) => {
  e.currentTarget.style.background = colors.surfaceElevated ?? colors.surface;
};
const clearHighlight = (e: { currentTarget: HTMLElement }) => {
  e.currentTarget.style.background = "transparent";
};

interface TreeNodeProps {
  entry: FileEntry;
  activePath?: string;
  depth: number;
  onSelectFile: (path: string) => void;
}

function TreeNode({ entry, activePath, depth, onSelectFile }: TreeNodeProps) {
  // Top-level folders start open, except dot-folders (.agents, .claude…): tooling, not the project.
  const [expanded, setExpanded] = useState(
    (depth === 0 && !entry.name.startsWith(".")) || Boolean(activePath?.startsWith(`${entry.path}/`)),
  );
  const { data } = useWorkspaceFiles(entry.type === "dir" && expanded ? entry.path : undefined!);

  const isActive = entry.path === activePath;
  const indent = depth * 12 + 8;

  if (entry.type === "dir") {
    return (
      <div>
        <button
          type="button"
          onClick={() => setExpanded(v => !v)}
          title={entry.path}
          aria-expanded={expanded}
          className="file-tree__s18" style={{ padding: `4px 8px 4px ${indent}px` }}
          // Focus mirrors hover so keyboard users get the same affordance.
          onMouseOver={highlight}
          onFocus={highlight}
          onMouseOut={clearHighlight}
          onBlur={clearHighlight}
        >
          <span className="file-tree__s1">
            {expanded ? <IconChevronDown size={13} stroke={2} /> : <IconChevronRight size={13} stroke={2} />}
          </span>
          <span className="file-tree__s2">
            {expanded ? <IconFolderOpen size={15} stroke={1.8} color={colors.textMuted} /> : <IconFolder size={15} stroke={1.8} color={colors.textMuted} />}
          </span>
          <span className="file-tree__s3">{entry.name}</span>
        </button>
        {expanded && visible(data?.entries).map(child => (
          <TreeNode
            key={child.path}
            entry={child}
            activePath={activePath}
            depth={depth + 1}
            onSelectFile={onSelectFile}
          />
        ))}
      </div>
    );
  }

  return (
    <button
      type="button"
      onClick={() => onSelectFile(entry.path)}
      title={entry.path}
      aria-current={isActive ? "true" : undefined}
      className="file-tree__s19" style={{ padding: `4px 8px 4px ${indent}px`, background: isActive ? colors.accentBg : "transparent", borderLeft: isActive ? `2px solid ${colors.accent}` : "2px solid transparent", color: isActive ? colors.text : colors.textMuted }}
      onMouseOver={isActive ? undefined : highlight}
      onFocus={isActive ? undefined : highlight}
      onMouseOut={isActive ? undefined : clearHighlight}
      onBlur={isActive ? undefined : clearHighlight}
    >
      <span className="file-tree__s4">
        <FileIcon name={entry.name} />
      </span>
      <span className="file-tree__s5">
        {entry.name}
      </span>
    </button>
  );
}

interface NewFileRowProps {
  onConfirm: (name: string) => void;
  onCancel: () => void;
}

function NewFileRow({ onConfirm, onCancel }: NewFileRowProps) {
  const [name, setName] = useState("new_file.py");

  return (
    <div className="file-tree__s6">
      <input
        // eslint-disable-next-line jsx-a11y/no-autofocus -- the inline new-file row appears on demand; focusing it is the point.
        autoFocus
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") onConfirm(name.trim());
          if (e.key === "Escape") onCancel();
        }}
        className="file-tree__s20" style={{ background: colors.surfaceElevated ?? colors.surface }}
      />
      <button
        onClick={() => onConfirm(name.trim())}
        className="file-tree__s7"
      >✓</button>
      <button
        onClick={onCancel}
        className="file-tree__s8"
        >✕</button>
    </div>
  );
}

export function FileTree({
  activePath,
  onSelectFile,
  rootPath = "",
  title = "Workspace",
  newFileDir = "nodes",
  generated = [],
}: FileTreeProps) {
  const [addingFile, setAddingFile] = useState(false);
  const [showGenerated, setShowGenerated] = useState(false);
  const { data, isLoading } = useWorkspaceFiles(rootPath);
  const rootEntries = visible(data?.entries);
  const generatedHere = rootEntries.filter((e) => e.type === "dir" && generated.includes(e.name));
  // A file opened inside a folded directory unfolds it rather than hiding what is open.
  const relActive = activePath && rootPath && activePath.startsWith(`${rootPath}/`) ? activePath.slice(rootPath.length + 1) : activePath ?? "";
  const unfold = showGenerated || generatedHere.some((e) => relActive.startsWith(`${e.name}/`));
  const shownEntries = unfold ? rootEntries : rootEntries.filter((e) => !generatedHere.includes(e));
  const { mutate: writeFile } = useWriteWorkspaceFile();

  const handleCreate = (name: string) => {
    if (!name) return;
    const path = [rootPath, newFileDir, name].filter(Boolean).join("/");
    writeFile({ path, content: "" }, {
      onSuccess: () => {
        setAddingFile(false);
        onSelectFile(path);
      },
    });
  };

  return (
    <div
      className="file-tree__s14"
      >
      {/* Header */}
      <div
        className="file-tree__s15"
        >
        <span>{title}</span>
        <button
          type="button"
          title="New file"
          onClick={() => setAddingFile(true)}
          className="file-tree__s16"
        >
          <IconPlus size={14} stroke={2} />
        </button>
      </div>

      {/* Tree. `minHeight: 0` is what lets this scroll: a flex item defaults to
          `min-height: auto` and will not shrink below its content, so without it
          the list grows past the panel and is clipped instead of scrolled. */}
      <div className="file-tree__s9">
        {isLoading ? (
          <div className="file-tree__s10">
            <SkeletonText lines={4} />
          </div>
        ) : !data?.entries?.length ? (
          <div className="file-tree__s11">
            No files found in this workspace.
          </div>
        ) : (
          <>
            {shownEntries.map(entry => (
              <TreeNode
                key={entry.path}
                entry={entry}
                activePath={activePath}
                depth={0}
                onSelectFile={onSelectFile}
              />
            ))}
            {generatedHere.length > 0 && (
              <button
                type="button"
                onClick={() => setShowGenerated(!unfold)}
                title={generatedHere.map((e) => e.name).join(", ")}
                className="file-tree__s12"
              >
                {unfold ? "Hide generated folders" : `Show generated folders (${generatedHere.length})`}
              </button>
            )}
          </>
        )}
      </div>

      {/* Footer: new file */}
      <div className="file-tree__s17">
        {addingFile ? (
          <NewFileRow onConfirm={handleCreate} onCancel={() => setAddingFile(false)} />
        ) : activePath ? (
          <div
            title={activePath}
            className="file-tree__s13"
            >
            {activePath}
          </div>
        ) : null}
      </div>
    </div>
  );
}
