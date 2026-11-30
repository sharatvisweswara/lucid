export interface KeyboardCombo {
  key: string;
  metaKey?: boolean;
  ctrlKey?: boolean;
  shiftKey?: boolean;
}

export interface KeyboardShortcut {
  id: string;
  label: string;
  description: string;
  combos?: readonly KeyboardCombo[];
}

export const GO_TO_ROUTES = {
  i: "/",
  a: "/intelligence",
  l: "/library",
  g: "/graph",
  s: "/settings",
} as const;

export const KEYBOARD_SHORTCUTS = {
  goBack: {
    id: "go-back",
    label: "Command+[ (macOS) / Alt+Left (Windows/Linux)",
    description: "Go back",
  },
  commandPalette: {
    id: "command-palette",
    label: "/ or Cmd+K or Ctrl+K",
    description: "Command palette",
    combos: [
      { key: "/", metaKey: false, ctrlKey: false },
      { key: "k", metaKey: true, ctrlKey: false },
      { key: "k", metaKey: false, ctrlKey: true },
    ],
  },
  help: {
    id: "help",
    label: "?",
    description: "Keyboard help",
    combos: [{ key: "?", metaKey: false, ctrlKey: false }],
  },
  dismiss: {
    id: "dismiss",
    label: "Esc",
    description: "Clear selection / close overlay",
    combos: [{ key: "Escape" }],
  },
  moveDown: {
    id: "move-down",
    label: "j",
    description: "Move selection down",
    combos: [{ key: "j", metaKey: false, ctrlKey: false }],
  },
  moveUp: {
    id: "move-up",
    label: "k",
    description: "Move selection up",
    combos: [{ key: "k", metaKey: false, ctrlKey: false }],
  },
  archive: {
    id: "archive",
    label: "e",
    description: "Archive / unarchive",
    combos: [{ key: "e", metaKey: false, ctrlKey: false }],
  },
  mark: {
    id: "mark",
    label: "x",
    description: "Mark focused inbox item; Shift-click selects a visible range",
    combos: [{ key: "x", metaKey: false, ctrlKey: false }],
  },
  admit: {
    id: "admit",
    label: "a",
    description: "Admit from quarantine",
    combos: [{ key: "a", metaKey: false, ctrlKey: false }],
  },
  reject: {
    id: "reject",
    label: "r",
    description: "Reject from quarantine",
    combos: [{ key: "r", metaKey: false, ctrlKey: false }],
  },
  goToPrefix: {
    id: "go-to-prefix",
    label: "g",
    description: "Start page jump",
    combos: [{ key: "g", metaKey: false, ctrlKey: false }],
  },
  goTo: {
    id: "go-to",
    label: "g then i / a / l / g / s",
    description: "Go to Inbox / Ask / Library / Graph / Settings",
  },
} as const satisfies Record<string, KeyboardShortcut>;

export const KEYBOARD_HELP_SECTIONS = [
  {
    title: "Everywhere",
    items: [
      KEYBOARD_SHORTCUTS.goBack,
      KEYBOARD_SHORTCUTS.commandPalette,
      KEYBOARD_SHORTCUTS.goTo,
      KEYBOARD_SHORTCUTS.dismiss,
      KEYBOARD_SHORTCUTS.help,
    ],
  },
  {
    title: "Lists",
    items: [KEYBOARD_SHORTCUTS.moveDown, KEYBOARD_SHORTCUTS.moveUp],
  },
  {
    title: "Inbox",
    items: [KEYBOARD_SHORTCUTS.mark, KEYBOARD_SHORTCUTS.archive],
  },
  {
    title: "Quarantine",
    items: [KEYBOARD_SHORTCUTS.admit, KEYBOARD_SHORTCUTS.reject],
  },
] as const;

export function matchesShortcut(
  event: Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "shiftKey">,
  shortcut: Pick<KeyboardShortcut, "combos">,
): boolean {
  return (
    shortcut.combos?.some((combo) => {
      if (event.key !== combo.key) return false;
      if (combo.metaKey !== undefined && event.metaKey !== combo.metaKey) return false;
      if (combo.ctrlKey !== undefined && event.ctrlKey !== combo.ctrlKey) return false;
      if (combo.shiftKey !== undefined && event.shiftKey !== combo.shiftKey) return false;
      return true;
    }) ?? false
  );
}

export function matchesGoBack(event: KeyboardEvent, mac: boolean) {
  if (event.ctrlKey || event.shiftKey) return false;
  return mac
    ? event.metaKey && !event.altKey && event.key === "["
    : event.altKey && !event.metaKey && event.key === "ArrowLeft";
}
