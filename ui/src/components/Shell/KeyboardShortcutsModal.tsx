import { Modal } from "../ui/Modal";
import { KeyHint } from "../ui/KeyHint";
import { useShortcutsModal } from "./shortcutsStore";
import "./KeyboardShortcutsModal.styles.css";

interface ShortcutGroup {
  category: string;
  items: {
    label: string;
    keys: string;
    description?: string;
  }[];
}

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    category: "General & Navigation",
    items: [
      { label: "Command Menu & Search", keys: "mod+k", description: "Open global omnibar to find pipelines, datasets, files, or actions" },
      { label: "Keyboard Shortcuts", keys: "?", description: "Display this cheat sheet" },
      { label: "Close active dialog or drawer", keys: "esc", description: "Dismiss current overlay or sheet" },
    ],
  },
  {
    category: "Workbench & Panels",
    items: [
      { label: "Toggle Explorer", keys: "mod+b", description: "Show or hide the workspace and dataset file tree" },
      { label: "Toggle Bottom Dock", keys: "mod+j", description: "Show or hide the execution logs and problems panel" },
      { label: "Zen Mode (Fullscreen)", keys: "alt+z", description: "Collapse all panels for maximum canvas focus" },
      { label: "Jump Node ↔ Code", keys: "mod+shift+g", description: "Navigate between selected DAG node and its Python definition" },
    ],
  },
  {
    category: "DAG Canvas",
    items: [
      { label: "Cycle Nodes", keys: "Tab", description: "Select next node (Shift+Tab for previous)" },
      { label: "Center Node / Fit Graph", keys: "Space", description: "Focus viewport on selected node or fit view" },
      { label: "Run Selected Node", keys: "r", description: "Trigger individual node execution" },
      { label: "Find on Canvas", keys: "/", description: "Filter nodes by name, status, layer or problem" },
    ],
  },
  {
    category: "Tabs & Controls",
    items: [
      { label: "Next / Previous Tab", keys: "ArrowRight", description: "Navigate active tablist with arrow keys" },
      { label: "First / Last Tab", keys: "Home", description: "Jump to first or last tab" },
    ],
  },
];

export function KeyboardShortcutsModal() {
  const { open, hide } = useShortcutsModal();

  if (!open) return null;

  return (
    <Modal open={open} onClose={hide} title="Keyboard Shortcuts" width={580}>
      <div className="keyboard-shortcuts-modal__s1">
        {SHORTCUT_GROUPS.map((group) => (
          <div key={group.category}>
            <div
              className="keyboard-shortcuts-modal__s2"
            >
              {group.category}
            </div>
            <div
              className="keyboard-shortcuts-modal__s3"
            >
              {group.items.map((item) => (
                <div
                  key={item.label}
                  className="keyboard-shortcuts-modal__s4"
                >
                  <div className="keyboard-shortcuts-modal__s5">
                    <span className="keyboard-shortcuts-modal__s6">
                      {item.label}
                    </span>
                    {item.description && (
                      <span className="keyboard-shortcuts-modal__s7">
                        {item.description}
                      </span>
                    )}
                  </div>
                  <KeyHint keys={item.keys} />
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
