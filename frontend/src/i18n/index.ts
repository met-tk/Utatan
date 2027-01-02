import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  SUPPORTED_UI_LANGUAGES,
  UI_LANGUAGE_LIST,
  UI_LANGUAGE_META,
  defineMessages,
  type LocalizedText,
  type MessageModule,
  type TranslateParams,
  type UiLanguage,
  type UiLanguageMeta,
} from "./types";
import { COMMON_MESSAGES } from "./modules/common";
import { CHROME_MESSAGES } from "./modules/chrome";
import { EDITOR_MESSAGES } from "./modules/editor";
import { WINDOWS_MESSAGES } from "./modules/windows";

export {
  SUPPORTED_UI_LANGUAGES,
  UI_LANGUAGE_META,
  UI_LANGUAGE_LIST,
  defineMessages,
  type UiLanguage,
  type UiLanguageMeta,
  type LocalizedText,
  type MessageModule,
  type TranslateParams,
};

export const UI_LANG_STORAGE_KEY = "utatan_ui_language_v1";
export const UI_LANG_SYNC_CHANNEL = "utatan_i18n_sync_v1";

const STUDIO_SETTINGS_STORAGE_KEYS = [
  "utatan_settings_v1",
  "utatan_studio_settings_v1",
] as const;

const INSTANCE_SENDER_ID = `i18n_${Math.random().toString(36).slice(2, 10)}_${Date.now().toString(36)}`;

interface I18nSyncPacket {
  type: "ui_language";
  lang: UiLanguage;
  senderId: string;
}

const IS_DEV =
  typeof import.meta !== "undefined" &&
  Boolean((import.meta as { env?: { DEV?: boolean } }).env?.DEV);

function mergeMessageModules(
  entries: ReadonlyArray<readonly [string, MessageModule]>
): Record<string, LocalizedText> {
  const merged: Record<string, LocalizedText> = {};
  const ownerByKey = new Map<string, string>();
  for (const [moduleName, mod] of entries) {
    for (const [key, value] of Object.entries(mod)) {
      if (IS_DEV && ownerByKey.has(key)) {
        console.warn(
          `[i18n] Duplicate message key "${key}" in module "${moduleName}" (previously defined in "${ownerByKey.get(key)}")`
        );
      }
      ownerByKey.set(key, moduleName);
      merged[key] = value;
    }
  }
  return merged;
}

export const ALL_MESSAGES: Record<string, LocalizedText> = mergeMessageModules([
  ["common", COMMON_MESSAGES],
  ["chrome", CHROME_MESSAGES],
  ["editor", EDITOR_MESSAGES],
  ["windows", WINDOWS_MESSAGES],
]);

export function normalizeUiLanguage(raw: unknown): UiLanguage | null {
  if (typeof raw !== "string") return null;
  const norm = raw.trim().toLowerCase().replace(/_/g, "-");
  if (!norm) return null;
  if (
    norm === "zh" ||
    norm.startsWith("zh-") ||
    norm === "cn" ||
    norm === "chs" ||
    norm === "cht" ||
    norm === "chinese"
  ) {
    return "zh";
  }
  if (
    norm === "ja" ||
    norm.startsWith("ja-") ||
    norm === "jp" ||
    norm === "jpn" ||
    norm === "japanese"
  ) {
    return "ja";
  }
  if (norm === "en" || norm.startsWith("en-") || norm === "eng" || norm === "english") {
    return "en";
  }
  return null;
}

export function detectSystemUiLanguage(): UiLanguage {
  if (typeof navigator === "undefined") {
    return "zh";
  }
  const candidates: string[] = [];
  if (Array.isArray(navigator.languages)) {
    for (const item of navigator.languages) {
      if (typeof item === "string" && item.trim()) {
        candidates.push(item);
      }
    }
  }
  if (typeof navigator.language === "string" && navigator.language.trim()) {
    candidates.push(navigator.language);
  }
  for (const raw of candidates) {
    const low = raw.trim().toLowerCase().replace(/_/g, "-");
    if (low === "ja" || low.startsWith("ja-") || low === "jp") return "ja";
    if (low === "en" || low.startsWith("en-")) return "en";
    if (low === "zh" || low.startsWith("zh-")) return "zh";
  }
  return "zh";
}

function readLangFromSettingsJson(raw: string | null): UiLanguage | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as { uiLanguage?: unknown } | null;
    if (parsed && typeof parsed === "object") {
      return normalizeUiLanguage(parsed.uiLanguage);
    }
  } catch {
    // Ignore malformed JSON
  }
  return null;
}

export function loadInitialUiLanguage(): UiLanguage {
  if (typeof window !== "undefined") {
    for (const storageKey of STUDIO_SETTINGS_STORAGE_KEYS) {
      try {
        const fromSettings = readLangFromSettingsJson(window.localStorage.getItem(storageKey));
        if (fromSettings) return fromSettings;
      } catch {
        // Ignore storage errors
      }
    }
    try {
      const fromStandalone = normalizeUiLanguage(window.localStorage.getItem(UI_LANG_STORAGE_KEY));
      if (fromStandalone) return fromStandalone;
    } catch {
      // Ignore storage errors
    }
  }
  return detectSystemUiLanguage();
}

let currentLang: UiLanguage = loadInitialUiLanguage();
const listeners = new Set<(lang: UiLanguage) => void>();

function applyHtmlLang(lang: UiLanguage): void {
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.lang = UI_LANGUAGE_META[lang].htmlLang;
  }
}

applyHtmlLang(currentLang);

export function getUiLanguage(): UiLanguage {
  return currentLang;
}

export function subscribeUiLanguage(listener: (lang: UiLanguage) => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function broadcastUiLanguage(lang: UiLanguage): void {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return;
  }
  try {
    const ch = new BroadcastChannel(UI_LANG_SYNC_CHANNEL);
    const packet: I18nSyncPacket = {
      type: "ui_language",
      lang,
      senderId: INSTANCE_SENDER_ID,
    };
    ch.postMessage(packet);
    ch.close();
  } catch {
    // Ignore BroadcastChannel errors
  }
}

function notifyDesktopShellLanguage(lang: UiLanguage): void {
  if (typeof window === "undefined") return;
  const win = window as Window & {
    pywebview?: {
      api?: {
        set_ui_language?: (nextLang: string) => Promise<boolean>;
      };
    };
  };
  const fn = win.pywebview?.api?.set_ui_language;
  if (typeof fn === "function") {
    try {
      void Promise.resolve(fn(lang)).catch(() => {
        // Ignore bridge errors
      });
    } catch {
      // Ignore synchronous bridge errors
    }
  }
}

export function setUiLanguage(
  lang: UiLanguage,
  options?: { broadcast?: boolean; persistStandalone?: boolean }
): void {
  const normalized = normalizeUiLanguage(lang);
  if (!normalized) return;

  const changed = currentLang !== normalized;
  currentLang = normalized;
  applyHtmlLang(normalized);

  if (typeof window !== "undefined" && options?.persistStandalone !== false) {
    try {
      window.localStorage.setItem(UI_LANG_STORAGE_KEY, normalized);
    } catch {
      // Ignore storage errors
    }
  }

  if (options?.broadcast !== false) {
    broadcastUiLanguage(normalized);
    notifyDesktopShellLanguage(normalized);
  }

  if (changed) {
    for (const listener of Array.from(listeners)) {
      try {
        listener(normalized);
      } catch {
        // Isolate subscriber exceptions
      }
    }
  }
}

export function formatMessage(template: string, params?: TranslateParams): string {
  if (!params || !template.includes("{")) {
    return template;
  }
  return template.replace(/\{([a-zA-Z0-9_.-]+)\}/g, (match, key: string) => {
    if (!Object.prototype.hasOwnProperty.call(params, key)) {
      return match;
    }
    const value = params[key];
    if (value === null || value === undefined) {
      return "";
    }
    return String(value);
  });
}

export function t(key: string, params?: TranslateParams, langOverride?: UiLanguage): string {
  const entry = Object.prototype.hasOwnProperty.call(ALL_MESSAGES, key)
    ? ALL_MESSAGES[key]
    : undefined;
  if (!entry) {
    return formatMessage(key, params);
  }
  const targetLang = langOverride ?? currentLang;
  const template = entry[targetLang] || entry.zh || entry.en || key;
  return formatMessage(template, params);
}

export interface I18nContextValue {
  lang: UiLanguage;
  setLang: (lang: UiLanguage) => void;
  t: (key: string, params?: TranslateParams) => string;
  languages: readonly UiLanguageMeta[];
}

const I18nContext = createContext<I18nContextValue>({
  lang: currentLang,
  setLang: (next: UiLanguage) => setUiLanguage(next),
  t: (key: string, params?: TranslateParams) => t(key, params),
  languages: UI_LANGUAGE_LIST,
});

export const I18nProvider: React.FC<{
  language?: UiLanguage;
  children: React.ReactNode;
}> = ({ language, children }) => {
  const [lang, setLangState] = useState<UiLanguage>(() => {
    const fromProp = normalizeUiLanguage(language);
    return fromProp ?? getUiLanguage();
  });

  useEffect(() => {
    const fromProp = normalizeUiLanguage(language);
    if (fromProp && fromProp !== getUiLanguage()) {
      setUiLanguage(fromProp, { broadcast: false });
    }
  }, [language]);

  useEffect(() => {
    applyHtmlLang(lang);
  }, [lang]);

  useEffect(() => {
    const unsubscribe = subscribeUiLanguage((next) => {
      setLangState(next);
    });

    // Sync once in case currentLang changed before mount effect attached
    const latest = getUiLanguage();
    setLangState((prev) => (prev === latest ? prev : latest));

    const handleStorage = (event: StorageEvent) => {
      if (!event.key) return;
      if (event.key === UI_LANG_STORAGE_KEY) {
        const next = normalizeUiLanguage(event.newValue);
        if (next) {
          setUiLanguage(next, { broadcast: false, persistStandalone: false });
        }
        return;
      }
      if (
        event.key === STUDIO_SETTINGS_STORAGE_KEYS[0] ||
        event.key === STUDIO_SETTINGS_STORAGE_KEYS[1]
      ) {
        const next = readLangFromSettingsJson(event.newValue);
        if (next) {
          setUiLanguage(next, { broadcast: false, persistStandalone: false });
        }
      }
    };

    if (typeof window !== "undefined") {
      window.addEventListener("storage", handleStorage);
    }

    let channel: BroadcastChannel | null = null;
    if (typeof window !== "undefined" && typeof BroadcastChannel !== "undefined") {
      try {
        channel = new BroadcastChannel(UI_LANG_SYNC_CHANNEL);
        channel.onmessage = (event: MessageEvent<unknown>) => {
          const data = event.data;
          if (!data || typeof data !== "object") return;
          const packet = data as Partial<I18nSyncPacket>;
          if (packet.senderId === INSTANCE_SENDER_ID) return;
          if (packet.type === "ui_language") {
            const next = normalizeUiLanguage(packet.lang);
            if (next) {
              setUiLanguage(next, { broadcast: false, persistStandalone: false });
            }
          }
        };
      } catch {
        channel = null;
      }
    }

    return () => {
      unsubscribe();
      if (typeof window !== "undefined") {
        window.removeEventListener("storage", handleStorage);
      }
      if (channel) {
        try {
          channel.close();
        } catch {
          // Ignore close errors
        }
      }
    };
  }, []);

  const setLang = useCallback((next: UiLanguage) => {
    setUiLanguage(next);
  }, []);

  const translate = useCallback(
    (key: string, params?: TranslateParams) => t(key, params, lang),
    [lang]
  );

  const value = useMemo<I18nContextValue>(
    () => ({
      lang,
      setLang,
      t: translate,
      languages: UI_LANGUAGE_LIST,
    }),
    [lang, setLang, translate]
  );

  return React.createElement(I18nContext.Provider, { value }, children);
};

export function useI18n(): {
  lang: UiLanguage;
  setLang: (lang: UiLanguage) => void;
  t: (key: string, params?: TranslateParams) => string;
  languages: readonly UiLanguageMeta[];
} {
  return useContext(I18nContext);
}
