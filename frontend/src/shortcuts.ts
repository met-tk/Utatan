/**
 * Extensible DAW shortcut registry, physical-code key normalization (IME-safe),
 * preset profiles, and conflict detection for Utatan.
 *
 * Adding a new shortcut in future versions requires only:
 * 1. Adding one declarative descriptor to SHORTCUT_ACTIONS.
 * 2. Registering its handler in App.tsx's shortcut dispatch map.
 * Settings UI, key recorder, conflict detector, sparse override persistence,
 * and tooltip badges all update automatically.
 */

import { t, type UiLanguage } from "./i18n";

export type ShortcutCategory = "note" | "tool" | "curve" | "transport" | "project" | "view";

export type ShortcutActionId =
  | "note.delete"
  | "note.transposeUp"
  | "note.transposeDown"
  | "note.octaveUp"
  | "note.octaveDown"
  | "note.nudgeLeft"
  | "note.nudgeRight"
  | "note.lengthen"
  | "note.shorten"
  | "note.quantize"
  | "note.splitHalf"
  | "note.mergeSelected"
  | "note.toggleLock"
  | "note.copy"
  | "note.paste"
  | "note.duplicate"
  | "note.selectAll"
  | "tool.select"
  | "tool.split"
  | "tool.merge"
  | "tool.draw"
  | "tool.slotSlice"
  | "tool.pitchPen"
  | "tool.pitchAnchor"
  | "tool.pitchSmooth"
  | "tool.pitchEraser"
  | "curve.aiRetake"
  | "transport.playPause"
  | "transport.toggleLoop"
  | "transport.toggleRange"
  | "transport.toggleMetronome"
  | "project.save"
  | "project.undo"
  | "project.redo"
  | "view.toggleTrackDock"
  | "view.toggleDeck"
  | "view.toggleNotepad"
  | "view.toggleAiChat"
  | "view.toggleVelocity"
  | "view.togglePitchOverlay"
  | "view.toggleSpotlight"
  | "view.togglePhonemes";

export interface ShortcutActionDef {
  id: ShortcutActionId;
  category: ShortcutCategory;
  labelKey: string;
  readonly label: string;
  defaultKey: string;
  allowInTextInput?: boolean;
}

export type ShortcutOverrides = Partial<Record<ShortcutActionId, string>>;
export type ResolvedKeymap = Record<ShortcutActionId, string>;

export function getShortcutCategoryLabel(cat: ShortcutCategory, lang?: UiLanguage): string {
  return t(`shortcut.cat.${cat}`, undefined, lang);
}

export function getShortcutActionLabel(id: ShortcutActionId, lang?: UiLanguage): string {
  return t(`shortcut.action.${id}`, undefined, lang);
}

export function getShortcutPresetName(id: string, lang?: UiLanguage): string {
  return t(`shortcut.preset.${id}`, undefined, lang);
}

export const SHORTCUT_CATEGORY_LABELS: Record<ShortcutCategory, string> = {
  get note() {
    return getShortcutCategoryLabel("note");
  },
  get tool() {
    return getShortcutCategoryLabel("tool");
  },
  get curve() {
    return getShortcutCategoryLabel("curve");
  },
  get transport() {
    return getShortcutCategoryLabel("transport");
  },
  get project() {
    return getShortcutCategoryLabel("project");
  },
  get view() {
    return getShortcutCategoryLabel("view");
  },
};

export const SHORTCUT_CATEGORIES_ORDER: readonly ShortcutCategory[] = [
  "note",
  "tool",
  "curve",
  "transport",
  "project",
  "view",
];

function defineShortcutAction(
  id: ShortcutActionId,
  category: ShortcutCategory,
  defaultKey: string,
  allowInTextInput?: boolean
): ShortcutActionDef {
  const labelKey = `shortcut.action.${id}`;
  return {
    id,
    category,
    labelKey,
    get label() {
      return t(labelKey);
    },
    defaultKey,
    ...(allowInTextInput ? { allowInTextInput } : {}),
  };
}

export const SHORTCUT_ACTIONS: readonly ShortcutActionDef[] = [
  // Note Editing
  defineShortcutAction("note.delete", "note", "Delete"),
  defineShortcutAction("note.transposeUp", "note", "ArrowUp"),
  defineShortcutAction("note.transposeDown", "note", "ArrowDown"),
  defineShortcutAction("note.octaveUp", "note", "Shift+ArrowUp"),
  defineShortcutAction("note.octaveDown", "note", "Shift+ArrowDown"),
  defineShortcutAction("note.nudgeLeft", "note", "ArrowLeft"),
  defineShortcutAction("note.nudgeRight", "note", "ArrowRight"),
  defineShortcutAction("note.lengthen", "note", "Alt+ArrowRight"),
  defineShortcutAction("note.shorten", "note", "Alt+ArrowLeft"),
  defineShortcutAction("note.quantize", "note", "Q"),
  defineShortcutAction("note.splitHalf", "note", "X"),
  defineShortcutAction("note.mergeSelected", "note", "J"),
  defineShortcutAction("note.toggleLock", "note", "L"),
  defineShortcutAction("note.copy", "note", "Ctrl+C"),
  defineShortcutAction("note.paste", "note", "Ctrl+V"),
  defineShortcutAction("note.duplicate", "note", "Ctrl+D"),
  defineShortcutAction("note.selectAll", "note", "Ctrl+A"),

  // Edit Tools
  defineShortcutAction("tool.select", "tool", "1"),
  defineShortcutAction("tool.split", "tool", "2"),
  defineShortcutAction("tool.merge", "tool", "3"),
  defineShortcutAction("tool.draw", "tool", "4"),
  defineShortcutAction("tool.slotSlice", "tool", "5"),
  defineShortcutAction("tool.pitchPen", "tool", "6"),
  defineShortcutAction("tool.pitchAnchor", "tool", "7"),
  defineShortcutAction("tool.pitchSmooth", "tool", "8"),
  defineShortcutAction("tool.pitchEraser", "tool", "9"),

  // Expression & Curves
  defineShortcutAction("curve.aiRetake", "curve", "Shift+R"),

  // Transport
  defineShortcutAction("transport.playPause", "transport", "Space"),
  defineShortcutAction("transport.toggleLoop", "transport", "R"),
  defineShortcutAction("transport.toggleRange", "transport", "P"),
  defineShortcutAction("transport.toggleMetronome", "transport", "K"),

  // Project & History
  defineShortcutAction("project.save", "project", "Ctrl+S", true),
  defineShortcutAction("project.undo", "project", "Ctrl+Z"),
  defineShortcutAction("project.redo", "project", "Ctrl+Shift+Z"),

  // Workspace Views
  defineShortcutAction("view.toggleTrackDock", "view", "T"),
  defineShortcutAction("view.toggleDeck", "view", "B"),
  defineShortcutAction("view.toggleNotepad", "view", "N"),
  defineShortcutAction("view.toggleAiChat", "view", "Alt+A"),
  defineShortcutAction("view.toggleVelocity", "view", "V"),
  defineShortcutAction("view.togglePitchOverlay", "view", "G"),
  defineShortcutAction("view.toggleSpotlight", "view", "F"),
  defineShortcutAction("view.togglePhonemes", "view", "H"),
];

export const SHORTCUT_ACTION_MAP: Record<ShortcutActionId, ShortcutActionDef> = Object.fromEntries(
  SHORTCUT_ACTIONS.map((a) => [a.id, a])
) as Record<ShortcutActionId, ShortcutActionDef>;

export interface ShortcutPreset {
  id: string;
  nameKey: string;
  readonly name: string;
  overrides: ShortcutOverrides;
}

export const SHORTCUT_PRESETS: readonly ShortcutPreset[] = [
  {
    id: "utatan",
    nameKey: "shortcut.preset.utatan",
    get name() {
      return getShortcutPresetName("utatan");
    },
    overrides: {},
  },
  {
    id: "daw_studio",
    nameKey: "shortcut.preset.daw_studio",
    get name() {
      return getShortcutPresetName("daw_studio");
    },
    overrides: {
      "tool.select": "1",
      "tool.draw": "2",
      "tool.split": "3",
      "tool.merge": "4",
      "tool.slotSlice": "5",
      "transport.toggleMetronome": "C",
      "transport.toggleLoop": "Slash",
      "note.quantize": "Q",
      "note.splitHalf": "Alt+X",
      "note.mergeSelected": "Alt+J",
    },
  },
];

const CODE_TO_KEY: Record<string, string> = {
  Space: "Space",
  Enter: "Enter",
  Backspace: "Backspace",
  Delete: "Delete",
  Tab: "Tab",
  ArrowUp: "ArrowUp",
  ArrowDown: "ArrowDown",
  ArrowLeft: "ArrowLeft",
  ArrowRight: "ArrowRight",
  Home: "Home",
  End: "End",
  PageUp: "PageUp",
  PageDown: "PageDown",
  Minus: "Minus",
  Equal: "Equal",
  BracketLeft: "BracketLeft",
  BracketRight: "BracketRight",
  Backslash: "Backslash",
  Semicolon: "Semicolon",
  Quote: "Quote",
  Comma: "Comma",
  Period: "Period",
  Slash: "Slash",
  Backquote: "Backquote",
};

const MODIFIER_CODES = new Set([
  "ControlLeft",
  "ControlRight",
  "ShiftLeft",
  "ShiftRight",
  "AltLeft",
  "AltRight",
  "MetaLeft",
  "MetaRight",
]);

/**
 * Normalize a KeyboardEvent into a canonical, IME-independent shortcut combo string
 * (e.g. "Ctrl+Shift+Z", "Alt+ArrowRight", "Q", "Space"), or null for bare modifiers / Escape.
 */
export function eventToShortcutCombo(e: KeyboardEvent): string | null {
  const code = typeof e.code === "string" ? e.code : "";
  if (MODIFIER_CODES.has(code) || e.key === "Escape" || code === "Escape") {
    return null;
  }

  let mainKey: string | null = null;
  if (code.startsWith("Key") && code.length === 4) {
    mainKey = code.slice(3).toUpperCase();
  } else if (code.startsWith("Digit") && code.length === 6) {
    mainKey = code.slice(5);
  } else if (/^F(?:[1-9]|1[0-2])$/.test(code)) {
    mainKey = code;
  } else if (code in CODE_TO_KEY) {
    mainKey = CODE_TO_KEY[code];
  } else if (e.key && e.key.length === 1 && /^[a-z0-9]$/i.test(e.key)) {
    mainKey = e.key.toUpperCase();
  }

  if (!mainKey) return null;

  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Ctrl");
  if (e.altKey) parts.push("Alt");
  if (e.shiftKey) parts.push("Shift");
  parts.push(mainKey);
  return parts.join("+");
}

/** Merge sparse persisted user overrides with registry defaults (future-proof when new actions are added). */
export function resolveKeymap(overrides?: ShortcutOverrides | null): ResolvedKeymap {
  const map = {} as ResolvedKeymap;
  for (const def of SHORTCUT_ACTIONS) {
    const custom = overrides && def.id in overrides ? overrides[def.id] : undefined;
    map[def.id] = typeof custom === "string" ? custom : def.defaultKey;
  }
  return map;
}

/** Detect duplicate active key combos across actions. */
export function findShortcutConflicts(keymap: ResolvedKeymap): Partial<Record<ShortcutActionId, ShortcutActionId[]>> {
  const byCombo = new Map<string, ShortcutActionId[]>();
  for (const def of SHORTCUT_ACTIONS) {
    const combo = keymap[def.id];
    if (!combo) continue;
    const list = byCombo.get(combo) ?? [];
    list.push(def.id);
    byCombo.set(combo, list);
  }
  const conflicts: Partial<Record<ShortcutActionId, ShortcutActionId[]>> = {};
  for (const ids of byCombo.values()) {
    if (ids.length > 1) {
      for (const id of ids) {
        conflicts[id] = ids.filter((other) => other !== id);
      }
    }
  }
  return conflicts;
}

const DISPLAY_TOKEN: Record<string, string> = {
  ArrowUp: "↑",
  ArrowDown: "↓",
  ArrowLeft: "←",
  ArrowRight: "→",
  Space: "Space",
  Delete: "Del",
  Backspace: "Bksp",
  Minus: "-",
  Equal: "=",
  BracketLeft: "[",
  BracketRight: "]",
  Slash: "/",
  Comma: ",",
  Period: ".",
  Semicolon: ";",
  Quote: "'",
  Backquote: "`",
  Backslash: "\\",
};

/** Format canonical combo string into compact human-readable studio badge text. */
export function formatShortcutLabel(combo: string, lang?: UiLanguage): string {
  if (!combo) return t("shortcut.unbound", undefined, lang);
  return combo
    .split("+")
    .map((p) => DISPLAY_TOKEN[p] ?? p)
    .join("+");
}
