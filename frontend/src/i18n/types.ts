export const SUPPORTED_UI_LANGUAGES = ["zh", "ja", "en"] as const;

export type UiLanguage = (typeof SUPPORTED_UI_LANGUAGES)[number];

export type LocalizedText = Record<UiLanguage, string>;

export type MessageModule = Record<string, LocalizedText>;

export type TranslateParams = Record<string, string | number | null | undefined>;

export interface UiLanguageMeta {
  id: UiLanguage;
  nativeLabel: string;
  htmlLang: string;
  shortLabel: string;
}

export const UI_LANGUAGE_META: Record<UiLanguage, UiLanguageMeta> = {
  zh: {
    id: "zh",
    nativeLabel: "简体中文",
    htmlLang: "zh-CN",
    shortLabel: "中文",
  },
  ja: {
    id: "ja",
    nativeLabel: "日本語",
    htmlLang: "ja",
    shortLabel: "日本語",
  },
  en: {
    id: "en",
    nativeLabel: "English",
    htmlLang: "en",
    shortLabel: "EN",
  },
};

export const UI_LANGUAGE_LIST: readonly UiLanguageMeta[] = SUPPORTED_UI_LANGUAGES.map(
  (id) => UI_LANGUAGE_META[id]
);

export function defineMessages<const T extends MessageModule>(messages: T): T {
  return messages;
}
