import type { NotepadSyncState } from "./api";
import { normalizeUiLanguage, setUiLanguage, type UiLanguage } from "./i18n";
import { THEME_PALETTES, type StickyNotePrefs, type ThemePresetId } from "./types";

export const NOTEPAD_SYNC_CHANNEL = "utatan_notepad_sync_v1";

const SAFE_HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;
const SAFE_RGBA_COLOR_RE =
  /^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$/;

export type NotepadSyncMessage =
  | { type: "state_push"; senderId: string; state: NotepadSyncState }
  | { type: "request_state"; senderId: string }
  | { type: "prefs_update"; senderId: string; prefs: StickyNotePrefs }
  | { type: "visibility"; senderId: string; open: boolean }
  | { type: "request_save"; senderId: string };

export function openNotepadSyncChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  try {
    return new BroadcastChannel(NOTEPAD_SYNC_CHANNEL);
  } catch {
    return null;
  }
}

export function applyNotepadThemeToDocument(state: {
  theme: string;
  accent: string;
  accent_soft: string;
  accent_glow: string;
  is_light: boolean;
  ui_language?: UiLanguage | string;
}): void {
  const syncedLang = normalizeUiLanguage(state.ui_language);
  if (syncedLang) {
    setUiLanguage(syncedLang, { broadcast: false, persistStandalone: false });
  }
  const hasOwnTheme =
    typeof state.theme === "string" &&
    Object.prototype.hasOwnProperty.call(THEME_PALETTES, state.theme);
  const palette = hasOwnTheme
    ? THEME_PALETTES[state.theme as ThemePresetId]
    : THEME_PALETTES.obsidian;
  const isLight = typeof state.is_light === "boolean" ? state.is_light : palette.isLight;
  const safeAccent =
    typeof state.accent === "string" && SAFE_HEX_COLOR_RE.test(state.accent.trim())
      ? state.accent.trim()
      : "#2DD4BF";
  const safeAccentSoft =
    typeof state.accent_soft === "string" && SAFE_RGBA_COLOR_RE.test(state.accent_soft.trim())
      ? state.accent_soft.trim()
      : "rgba(45, 212, 191, 0.14)";
  const safeAccentGlow =
    typeof state.accent_glow === "string" && SAFE_RGBA_COLOR_RE.test(state.accent_glow.trim())
      ? state.accent_glow.trim()
      : "rgba(45, 212, 191, 0.42)";

  const root = document.documentElement;
  root.setAttribute("data-theme-mode", isLight ? "light" : "dark");
  root.style.setProperty("--bg-void", palette.voidBg);
  root.style.setProperty("--bg-canvas", palette.canvasBg);
  root.style.setProperty("--bg-rail", palette.railBg);
  root.style.setProperty("--bg-deck", palette.deckBg);
  root.style.setProperty("--bg-header", palette.headerBg);
  root.style.setProperty("--accent", safeAccent);
  root.style.setProperty("--accent-soft", safeAccentSoft);
  root.style.setProperty("--accent-glow", safeAccentGlow);
}
