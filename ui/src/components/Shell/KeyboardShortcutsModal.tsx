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
    category: "General",
    items: [
      { label: "Command menu", keys: "mod+k", description: "Find pipelines, datasets, files and actions" },
      { label: "Keyboard shortcuts", keys: "?", description: "Show this list" },
      { label: "Close dialog or drawer", keys: "esc", description: "Close the one that is open" },
    ],
  },
  {
    category: "Panels",
    items: [
      { label: "Toggle explorer", keys: "mod+b", description: "Show or hide the file tree" },
      { label: "Toggle bottom panel", keys: "mod+j", description: "Show or hide logs and problems" },
      { label: "Hide all panels (zen mode)", keys: "alt+z", description: "Leave only the canvas" },
      { label: "Jump between node and code", keys: "mod+shift+g", description: "Open the selected node's Python function, or go back to the node" },
    ],
  },
  {
    category: "Canvas",
    items: [
      { label: "Next node", keys: "Tab", description: "Select the next node (Shift+Tab: previous)" },
      { label: "Center node / fit graph", keys: "Space", description: "Center the selected node, or fit the whole graph" },
      { label: "Run selected node", keys: "r", description: "Run only the selected node" },
      { label: "Find on canvas", keys: "/", description: "Filter nodes by name, status, layer or problem" },
    ],
  },
  {
    category: "Tabs",
    items: [
      { label: "Next / previous tab", keys: "ArrowRight", description: "Move with the arrow keys in a tab strip" },
      { label: "First / last tab", keys: "Home", description: "Home or End jumps to either end" },
    ],
  },
];

export function KeyboardShortcutsModal() {
  const { open, hide } = useShortcutsModal();

  if (!open) return null;

  return (
    <Modal open={open} onClose={hide} title="Keyboard shortcuts" width={580}>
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
