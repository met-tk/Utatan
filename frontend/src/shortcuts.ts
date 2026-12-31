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
  label: string;
  defaultKey: string;
  allowInTextInput?: boolean;
}

export type ShortcutOverrides = Partial<Record<ShortcutActionId, string>>;
export type ResolvedKeymap = Record<ShortcutActionId, string>;

export const SHORTCUT_CATEGORY_LABELS: Record<ShortcutCategory, string> = {
  note: "音符编辑",
  tool: "编辑工具",
  curve: "曲线与表现力",
  transport: "播放与走带",
  project: "工程与撤销",
  view: "工作区视图",
};

export const SHORTCUT_CATEGORIES_ORDER: readonly ShortcutCategory[] = [
  "note",
  "tool",
  "curve",
  "transport",
  "project",
  "view",
];

export const SHORTCUT_ACTIONS: readonly ShortcutActionDef[] = [
  // Note Editing
  { id: "note.delete", category: "note", label: "删除选中音符", defaultKey: "Delete" },
  { id: "note.transposeUp", category: "note", label: "升高半音", defaultKey: "ArrowUp" },
  { id: "note.transposeDown", category: "note", label: "降低半音", defaultKey: "ArrowDown" },
  { id: "note.octaveUp", category: "note", label: "升高八度", defaultKey: "Shift+ArrowUp" },
  { id: "note.octaveDown", category: "note", label: "降低八度", defaultKey: "Shift+ArrowDown" },
  { id: "note.nudgeLeft", category: "note", label: "左移一格", defaultKey: "ArrowLeft" },
  { id: "note.nudgeRight", category: "note", label: "右移一格", defaultKey: "ArrowRight" },
  { id: "note.lengthen", category: "note", label: "延长音符时值（+1 格）", defaultKey: "Alt+ArrowRight" },
  { id: "note.shorten", category: "note", label: "缩短音符时值（-1 格）", defaultKey: "Alt+ArrowLeft" },
  { id: "note.quantize", category: "note", label: "量化对齐至当前网格", defaultKey: "Q" },
  { id: "note.splitHalf", category: "note", label: "对半切分选中音符", defaultKey: "X" },
  { id: "note.mergeSelected", category: "note", label: "合并选中的相邻音符", defaultKey: "J" },
  { id: "note.toggleLock", category: "note", label: "锁定 / 解锁选中音符", defaultKey: "L" },
  { id: "note.copy", category: "note", label: "复制选中音符", defaultKey: "Ctrl+C" },
  { id: "note.paste", category: "note", label: "在播放头粘贴音符", defaultKey: "Ctrl+V" },
  { id: "note.duplicate", category: "note", label: "向后连贴复制音符", defaultKey: "Ctrl+D" },
  { id: "note.selectAll", category: "note", label: "全选当前乐句 / 整轨", defaultKey: "Ctrl+A" },

  // Edit Tools
  { id: "tool.select", category: "tool", label: "选择 / 移动工具", defaultKey: "1" },
  { id: "tool.split", category: "tool", label: "音符切分工具", defaultKey: "2" },
  { id: "tool.merge", category: "tool", label: "音符合并工具", defaultKey: "3" },
  { id: "tool.draw", category: "tool", label: "音符绘制工具", defaultKey: "4" },
  { id: "tool.slotSlice", category: "tool", label: "乐句槽位切分工具", defaultKey: "5" },
  { id: "tool.pitchPen", category: "tool", label: "音高画笔工具", defaultKey: "6" },
  { id: "tool.pitchAnchor", category: "tool", label: "智能音高锚点工具", defaultKey: "7" },
  { id: "tool.pitchSmooth", category: "tool", label: "曲线平滑笔工具", defaultKey: "8" },
  { id: "tool.pitchEraser", category: "tool", label: "曲线橡皮擦工具", defaultKey: "9" },

  // Expression & Curves
  { id: "curve.aiRetake", category: "curve", label: "选区 AI 重抽表现力", defaultKey: "Shift+R" },

  // Transport
  { id: "transport.playPause", category: "transport", label: "播放 / 暂停", defaultKey: "Space" },
  { id: "transport.toggleLoop", category: "transport", label: "循环播放开关", defaultKey: "R" },
  { id: "transport.toggleRange", category: "transport", label: "区间限制开关", defaultKey: "P" },
  { id: "transport.toggleMetronome", category: "transport", label: "节拍器开关", defaultKey: "K" },

  // Project & History
  { id: "project.save", category: "project", label: "保存 Utatan 工程 (.utatan)", defaultKey: "Ctrl+S", allowInTextInput: true },
  { id: "project.undo", category: "project", label: "撤销", defaultKey: "Ctrl+Z" },
  { id: "project.redo", category: "project", label: "重做", defaultKey: "Ctrl+Shift+Z" },

  // Workspace Views
  { id: "view.toggleTrackDock", category: "view", label: "展开 / 收起多轨轨道台", defaultKey: "T" },
  { id: "view.toggleDeck", category: "view", label: "展开 / 收起乐句槽位栏", defaultKey: "B" },
  { id: "view.toggleNotepad", category: "view", label: "展开 / 收起歌词本 / 笔记本", defaultKey: "N" },
  { id: "view.toggleAiChat", category: "view", label: "打开 / 隐藏 AI 助手悬浮窗", defaultKey: "Alt+A" },
  { id: "view.toggleVelocity", category: "view", label: "展开 / 收起表现力曲线面板", defaultKey: "V" },
  { id: "view.togglePitchOverlay", category: "view", label: "显示 / 隐藏音高曲线叠层", defaultKey: "G" },
  { id: "view.toggleSpotlight", category: "view", label: "当前乐句聚光灯开关", defaultKey: "F" },
  { id: "view.togglePhonemes", category: "view", label: "显示 / 隐藏音素标注", defaultKey: "H" },
];

export const SHORTCUT_ACTION_MAP: Record<ShortcutActionId, ShortcutActionDef> = Object.fromEntries(
  SHORTCUT_ACTIONS.map((a) => [a.id, a])
) as Record<ShortcutActionId, ShortcutActionDef>;

export interface ShortcutPreset {
  id: string;
  name: string;
  overrides: ShortcutOverrides;
}

export const SHORTCUT_PRESETS: readonly ShortcutPreset[] = [
  {
    id: "utatan",
    name: "Utatan 默认",
    overrides: {},
  },
  {
    id: "daw_studio",
    name: "DAW 常用（Cubase / SynthV 风格）",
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
export function formatShortcutLabel(combo: string): string {
  if (!combo) return "未绑定";
  return combo
    .split("+")
    .map((p) => DISPLAY_TOKEN[p] ?? p)
    .join("+");
}
