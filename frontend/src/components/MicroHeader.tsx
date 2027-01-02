import React, { useEffect, useMemo, useRef, useState } from "react";
import { isDesktopShell } from "../api";
import { useI18n } from "../i18n";
import { formatShortcutLabel, type ResolvedKeymap } from "../shortcuts";
import {
  ALL_EXPORT_ENGINES,
  ENGINE_META,
  SCORE_ENGINES,
  VOCAL_ENGINES,
  formatLangShort,
  getEngineRuleTip,
  getLyricLanguageLabel,
  getSupportedLyricLanguages,
  type AuditionMode,
  type BuiltinSingerInfo,
  type ChoonStrategy,
  type EngineType,
  type ExtendedFormatInfo,
  type InstalledDiffSingerBank,
  type KanaOutputMode,
  type LoadedVoicebankInfo,
  type LyricLanguage,
  type MetronomeTimbre,
  type SokuonStrategy,
  type TrackItem,
  type VocalRulesConfig,
} from "../types";
import {
  IconAiStudio,
  IconAudioTrack,
  IconCheck,
  IconChevronDown,
  IconClipboard,
  IconDownload,
  IconExport,
  IconImport,
  IconLogo,
  IconLoop,
  IconMagnet,
  IconMetronome,
  IconNewFile,
  IconNotebook,
  IconPhoneme,
  IconPlay,
  IconRangeLock,
  IconSaveDisk,
  IconSettings,
  IconSidebar,
  IconSliders,
  IconStop,
  IconVoiceWave,
  IconWinClose,
  IconWinMax,
  IconWinMin,
} from "./Icons";
import {
  LangBadgeGroup,
  bankSupportsLanguage,
  type HubLangFilter,
} from "./VoicebankHubModal";

export type FlashKey = "export" | "copy" | "kroll" | "import" | null;

interface MicroHeaderProps {
  projectName: string;
  tracks: TrackItem[];
  activeTrackIndex: number;
  extendedFormats: ExtendedFormatInfo[];
  rules: VocalRulesConfig;
  bpm: number;
  gridTicks: number;
  metronome: boolean;
  metronomeVolume: number;
  metronomeTimbre: MetronomeTimbre;
  metronomeAccent: boolean;
  rangeEnabled: boolean;
  loopEnabled: boolean;
  isPlaying: boolean;
  isSynthesizing: boolean;
  showPhonemes: boolean;
  deckOpen: boolean;
  notepadOpen: boolean;
  aiChatOpen: boolean;
  aiBusy?: boolean;
  aiBusyLabel?: string;
  auditionMode: AuditionMode;
  aiSingerId: number;
  diffsingerBankId: string | null;
  diffsingerSpeaker: string | null;
  effectiveAuditionMode?: AuditionMode;
  effectiveAiSingerId?: number;
  effectiveDiffsingerBankId?: string | null;
  effectiveDiffsingerSpeaker?: string | null;
  effectiveLanguage?: LyricLanguage;
  effectiveSupportedLanguages?: LyricLanguage[];
  builtinReady: boolean;
  builtinSingers: BuiltinSingerInfo[];
  installedDiffSingers: InstalledDiffSingerBank[];
  hasActiveDownloads: boolean;
  loadedUtau: LoadedVoicebankInfo | null;
  backingName: string | null;
  backingOffsetMs: number;
  flash: { key: FlashKey; ok: boolean } | null;
  keymap: ResolvedKeymap;
  onImportClick: () => void;
  onImportBackingClick: () => void;
  onSaveKroll: () => void;
  onExportEngine: (engine: EngineType) => void;
  onExportPlugin: (fmt: ExtendedFormatInfo) => void;
  onSelectTrack: (trackIndex: number) => void;
  onCopyClipboard: () => void;
  onNewProject: () => void;
  onTogglePlay: () => void;
  onToggleRange: () => void;
  onToggleLoop: () => void;
  onToggleMetronome: () => void;
  onChangeMetronomeVolume: (volume: number) => void;
  onChangeMetronomeTimbre: (timbre: MetronomeTimbre) => void;
  onToggleMetronomeAccent: () => void;
  onPreviewMetronome: () => void;
  onSelectAuditionMode: (mode: AuditionMode) => void;
  onSelectLyricLanguage: (lang: LyricLanguage) => void;
  onSelectAiSinger: (singerId: number) => void;
  onSelectDiffSinger: (bankId: string, speaker?: string | null, lang?: LyricLanguage) => void;
  onOpenVoicebankHub: (initialLang?: HubLangFilter) => void;
  onBpmChange: (bpm: number) => void;
  onCycleGrid: () => void;
  onEngineChange: (engine: EngineType) => void;
  onRulesChange: (next: VocalRulesConfig) => void;
  onTogglePhonemes: () => void;
  onToggleDeck: () => void;
  onToggleNotepad: () => void;
  onToggleAiChat: () => void;
  onOpenSettings: () => void;
}

const VOICE_LANG_IDS: readonly LyricLanguage[] = ["ja", "zh", "en"];

type VoiceFilterId = "all" | LyricLanguage | "utau";

const VOICE_FILTER_IDS: readonly Exclude<VoiceFilterId, "utau">[] = ["all", "zh", "ja", "en"];

const KANA_OPTS: Array<{ v: KanaOutputMode; s: string }> = [
  { v: "hiragana", s: "あ" },
  { v: "katakana", s: "ア" },
  { v: "romaji", s: "a" },
];

const SOKUON_OPTS: Array<{ v: SokuonStrategy; s: string; tipKey: string }> = [
  { v: "shorten_prev", s: "っ|", tipKey: "header.rules.sokuon.shortenPrevTip" },
  { v: "native", s: "っ", tipKey: "header.rules.sokuon.nativeTip" },
  { v: "phoneme_cl", s: "cl", tipKey: "header.rules.sokuon.phonemeClTip" },
  { v: "drop", s: "×", tipKey: "header.rules.sokuon.dropTip" },
];

const CHOON_OPTS: Array<{ v: ChoonStrategy; s: string; tipKey: string }> = [
  { v: "slur", s: "ー→-", tipKey: "header.rules.choon.slurTip" },
  { v: "expand_vowel", s: "ー→あ", tipKey: "header.rules.choon.expandVowelTip" },
  { v: "keep", s: "ー", tipKey: "header.rules.choon.keepTip" },
];

const METRONOME_TIMBRE_IDS: readonly MetronomeTimbre[] = ["woodblock", "click", "stick", "sine"];

export const MicroHeader: React.FC<MicroHeaderProps> = ({
  projectName,
  tracks,
  activeTrackIndex,
  extendedFormats,
  rules,
  bpm,
  gridTicks,
  metronome,
  metronomeVolume,
  metronomeTimbre,
  metronomeAccent,
  rangeEnabled,
  loopEnabled,
  isPlaying,
  isSynthesizing,
  showPhonemes,
  deckOpen,
  notepadOpen,
  aiChatOpen,
  aiBusy = false,
  aiBusyLabel = "",
  auditionMode,
  aiSingerId,
  diffsingerBankId,
  diffsingerSpeaker,
  effectiveAuditionMode,
  effectiveAiSingerId,
  effectiveDiffsingerBankId,
  effectiveDiffsingerSpeaker,
  effectiveLanguage,
  effectiveSupportedLanguages,
  builtinReady,
  builtinSingers,
  installedDiffSingers,
  hasActiveDownloads,
  loadedUtau,
  backingName,
  backingOffsetMs,
  flash,
  keymap,
  onImportClick,
  onImportBackingClick,
  onSaveKroll,
  onExportEngine,
  onExportPlugin,
  onSelectTrack,
  onCopyClipboard,
  onNewProject,
  onTogglePlay,
  onToggleRange,
  onToggleLoop,
  onToggleMetronome,
  onChangeMetronomeVolume,
  onChangeMetronomeTimbre,
  onToggleMetronomeAccent,
  onPreviewMetronome,
  onSelectAuditionMode,
  onSelectLyricLanguage,
  onSelectAiSinger,
  onSelectDiffSinger,
  onOpenVoicebankHub,
  onBpmChange,
  onCycleGrid,
  onEngineChange,
  onRulesChange,
  onTogglePhonemes,
  onToggleDeck,
  onToggleNotepad,
  onToggleAiChat,
  onOpenSettings,
}) => {
  const { lang: uiLang, t } = useI18n();
  const [exportOpen, setExportOpen] = useState(false);
  const [showMoreFormats, setShowMoreFormats] = useState(false);
  const [tracksOpen, setTracksOpen] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [engineOpen, setEngineOpen] = useState(false);
  const [metroOpen, setMetroOpen] = useState(false);
  const [voiceSearch, setVoiceSearch] = useState("");
  const [voiceFilter, setVoiceFilter] = useState<VoiceFilterId>("all");

  const activeEngineMeta = ENGINE_META[rules.target_engine] ?? ENGINE_META.v4;

  const effAuditionMode: AuditionMode = effectiveAuditionMode ?? auditionMode;
  const effAiSingerId: number = effectiveAiSingerId ?? aiSingerId;
  const effDiffsingerBankId: string | null =
    effectiveDiffsingerBankId !== undefined ? effectiveDiffsingerBankId : diffsingerBankId;
  const effDiffsingerSpeaker: string | null =
    effectiveDiffsingerSpeaker !== undefined ? effectiveDiffsingerSpeaker : diffsingerSpeaker;
  const currentLang: LyricLanguage = effectiveLanguage ?? (rules.lyric_language || "ja");
  const currentLangLabel = getLyricLanguageLabel(currentLang, uiLang);

  const exportRef = useRef<HTMLDivElement | null>(null);
  const tracksRef = useRef<HTMLDivElement | null>(null);
  const rulesRef = useRef<HTMLDivElement | null>(null);
  const voiceRef = useRef<HTMLDivElement | null>(null);
  const engineRef = useRef<HTMLDivElement | null>(null);
  const metroRef = useRef<HTMLDivElement | null>(null);
  const bpmDragRef = useRef<{ startY: number; startBpm: number } | null>(null);

  useEffect(() => {
    if (voiceFilter === "utau" && !loadedUtau) {
      setVoiceFilter("all");
    }
  }, [voiceFilter, loadedUtau]);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (exportRef.current && !exportRef.current.contains(e.target as Node)) {
        setExportOpen(false);
        setShowMoreFormats(false);
      }
      if (tracksRef.current && !tracksRef.current.contains(e.target as Node)) setTracksOpen(false);
      if (rulesRef.current && !rulesRef.current.contains(e.target as Node)) setRulesOpen(false);
      if (voiceRef.current && !voiceRef.current.contains(e.target as Node)) setVoiceOpen(false);
      if (engineRef.current && !engineRef.current.contains(e.target as Node)) setEngineOpen(false);
      if (metroRef.current && !metroRef.current.contains(e.target as Node)) setMetroOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setExportOpen(false);
        setShowMoreFormats(false);
        setTracksOpen(false);
        setRulesOpen(false);
        setVoiceOpen(false);
        setEngineOpen(false);
        setMetroOpen(false);
      }
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const activeAiSinger =
    builtinSingers.find((s) => s.id === effAiSingerId) ?? builtinSingers[0] ?? null;
  const activeDiffSinger =
    effDiffsingerBankId
      ? installedDiffSingers.find((b) => b.id === effDiffsingerBankId) ?? null
      : null;
  const activeMissingVocoder =
    effAuditionMode === "diffsinger" && activeDiffSinger?.vocoder_ready === false;

  const effSupportedLangs: LyricLanguage[] = useMemo(() => {
    if (effectiveSupportedLanguages && effectiveSupportedLanguages.length > 0) {
      return effectiveSupportedLanguages;
    }
    if (effAuditionMode === "diffsinger" && activeDiffSinger) {
      return getSupportedLyricLanguages(activeDiffSinger.languages);
    }
    if (effAuditionMode === "utau") {
      return ["ja"];
    }
    return getSupportedLyricLanguages(activeAiSinger?.languages ?? ["ja"]);
  }, [effectiveSupportedLanguages, effAuditionMode, activeDiffSinger, activeAiSinger]);

  const gridText =
    gridTicks === 480
      ? "1/4"
      : gridTicks === 240
        ? "1/8"
        : gridTicks === 120
          ? "1/16"
          : gridTicks === 60
            ? "1/32"
            : gridTicks === 0
              ? t("header.grid.free")
              : "1/8";

  const renderDiffSingerBankItem = (bank: InstalledDiffSingerBank) => {
    const isBankActive = effAuditionMode === "diffsinger" && effDiffsingerBankId === bank.id;
    const missingVocoder = bank.vocoder_ready === false;
    return (
      <div key={bank.id} className="voice-ds-wrap">
        <button
          className={`voice-item ${isBankActive ? "active" : ""}`}
          aria-label={
            missingVocoder
              ? t("header.voice.missingVocoderAria", { name: bank.name })
              : bank.name
          }
          data-tip={
            missingVocoder
              ? t("header.voice.missingVocoderTip", { name: bank.name })
              : undefined
          }
          onClick={() => {
            onSelectDiffSinger(
              bank.id,
              bank.speakers.length > 0 ? bank.speakers[0] : null
            );
            setVoiceOpen(false);
          }}
        >
          <span className="voice-item-name">{bank.name}</span>
          <span className="voice-item-badges">
            {missingVocoder && (
              <span
                className="lang-pill compact"
                style={{
                  background: "color-mix(in srgb, var(--danger) 14%, transparent)",
                  color: "var(--danger)",
                  borderColor: "color-mix(in srgb, var(--danger) 38%, transparent)",
                }}
              >
                {t("header.voice.missingVocoderBadge")}
              </span>
            )}
            <LangBadgeGroup languages={bank.languages} compact />
          </span>
        </button>
        {isBankActive && bank.speakers.length > 1 && (
          <div className="voice-speaker-row">
            {bank.speakers.map((spk) => (
              <button
                key={spk}
                className={`voice-speaker-chip ${(effDiffsingerSpeaker || bank.speakers[0]) === spk ? "active" : ""}`}
                onClick={() => {
                  onSelectDiffSinger(bank.id, spk);
                  setVoiceOpen(false);
                }}
              >
                {spk}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  };

  const langShort = formatLangShort(currentLang, uiLang);
  const activeVoiceLabel = useMemo(() => {
    if (effAuditionMode === "utau" && loadedUtau) {
      return `UTAU · ${loadedUtau.name}`;
    }
    if (effAuditionMode === "diffsinger" && activeDiffSinger) {
      return `${langShort} · ${activeDiffSinger.name}`;
    }
    if (currentLang !== "ja") {
      const firstForLang = installedDiffSingers.find((b) =>
        bankSupportsLanguage(b.languages, currentLang)
      );
      if (firstForLang) {
        return `${langShort} · ${firstForLang.name}`;
      }
      return `${langShort} · ${t("header.voice.pendingDownload")}`;
    }
    const baseName = activeAiSinger
      ? activeAiSinger.character
      : builtinReady
        ? t("header.voice.aiSingerFallback")
        : t("header.voice.loading");
    return `${langShort} · ${baseName}`;
  }, [
    effAuditionMode,
    loadedUtau,
    activeDiffSinger,
    currentLang,
    langShort,
    installedDiffSingers,
    activeAiSinger,
    builtinReady,
    t,
  ]);

  const filteredDiffSingers = useMemo(() => {
    if (voiceFilter === "utau") return [];
    const q = voiceSearch.trim().toLowerCase();
    return installedDiffSingers.filter((bank) => {
      if (voiceFilter !== "all" && !bankSupportsLanguage(bank.languages, voiceFilter)) {
        return false;
      }
      if (!q) return true;
      return (
        bank.name.toLowerCase().includes(q) ||
        bank.id.toLowerCase().includes(q) ||
        (bank.author || "").toLowerCase().includes(q)
      );
    });
  }, [installedDiffSingers, voiceFilter, voiceSearch]);

  const filteredBuiltinSingers = useMemo(() => {
    if (voiceFilter !== "all" && voiceFilter !== "ja") return [];
    const q = voiceSearch.trim().toLowerCase();
    if (!q) return builtinSingers;
    return builtinSingers.filter(
      (sg) =>
        sg.name.toLowerCase().includes(q) ||
        sg.character.toLowerCase().includes(q) ||
        sg.style.toLowerCase().includes(q)
    );
  }, [builtinSingers, voiceFilter, voiceSearch]);

  const showUtauInList = useMemo(() => {
    if (!loadedUtau) return false;
    if (voiceFilter !== "all" && voiceFilter !== "utau") return false;
    const q = voiceSearch.trim().toLowerCase();
    if (!q) return true;
    return loadedUtau.name.toLowerCase().includes(q) || "utau".includes(q);
  }, [loadedUtau, voiceFilter, voiceSearch]);

  const flashClass = (key: FlashKey) => {
    if (!flash || flash.key !== key) return "";
    return flash.ok ? "flash-ok" : "flash-err";
  };

  const handleBpmMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    bpmDragRef.current = { startY: e.clientY, startBpm: bpm };
    const onMove = (ev: MouseEvent) => {
      if (!bpmDragRef.current) return;
      const delta = Math.round((bpmDragRef.current.startY - ev.clientY) / 2);
      onBpmChange(Math.max(40, Math.min(280, bpmDragRef.current.startBpm + delta)));
    };
    const onUp = () => {
      bpmDragRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const particlesOn = rules.particles.ha_to_wa || rules.particles.he_to_e || rules.particles.wo_to_o;
  const desktop = isDesktopShell();
  const handleToggleMaximize = () => {
    const fn = window.pywebview?.api?.toggle_maximize;
    if (typeof fn !== "function") return;
    void fn()
      .then((isMax) => {
        window.dispatchEvent(new CustomEvent("utatan:window-max-change", { detail: Boolean(isMax) }));
      })
      .catch(() => {});
  };

  const backingOffsetFormatted =
    backingOffsetMs >= 0
      ? `+${Math.round(backingOffsetMs)}`
      : String(Math.round(backingOffsetMs));

  return (
    <header
      className="micro-header pywebview-drag-region"
      onDoubleClick={(e) => {
        if ((e.target as HTMLElement).classList.contains("pywebview-drag-region")) {
          handleToggleMaximize();
        }
      }}
    >
      {/* Left: Brand + Compact File Capsule + Project Name Pill */}
      <div className="header-left pywebview-drag-region">
        <div
          className="brand-orb pywebview-drag-region"
          data-tip={t("header.brandTip")}
        >
          <IconLogo size={20} />
        </div>

        <div className="glass-capsule">
          <button
            className={`icon-btn ${flashClass("import")}`}
            aria-label={t("header.import.aria")}
            data-tip={t("header.import.tip")}
            onClick={onImportClick}
          >
            {flash?.key === "import" && flash.ok ? <IconCheck /> : <IconImport />}
          </button>

          <button
            className={`icon-btn ${backingName ? "active" : ""}`}
            aria-label={t("header.backing.aria")}
            data-tip={
              backingName
                ? t("header.backing.loadedTip", {
                    name: backingName,
                    offset: backingOffsetFormatted,
                  })
                : t("header.backing.emptyTip")
            }
            onClick={onImportBackingClick}
          >
            <IconAudioTrack />
          </button>

          <div className="popover-anchor" ref={exportRef}>
            <button
              className={`icon-btn ${exportOpen ? "active" : ""} ${flashClass("export")}`}
              aria-label={t("header.export.aria")}
              data-tip={t("header.export.tip")}
              onClick={() => setExportOpen((v) => !v)}
            >
              {flash?.key === "export" && flash.ok ? <IconCheck /> : <IconExport />}
            </button>

            {exportOpen && (
              <div className="glass-popover export-grid">
                <div className="popover-caption">{t("header.export.caption")}</div>
                <button
                  className="export-tile"
                  style={{ "--tile-color": "#14b8a6" } as React.CSSProperties}
                  data-tip={t("header.export.utatanTip")}
                  onClick={() => {
                    setExportOpen(false);
                    setShowMoreFormats(false);
                    onSaveKroll();
                  }}
                >
                  <span className="export-tile-badge">UTN</span>
                  <span className="export-tile-ext">.utatan</span>
                </button>
                {ALL_EXPORT_ENGINES.map((eng) => {
                  const meta = ENGINE_META[eng];
                  return (
                    <button
                      key={eng}
                      className="export-tile"
                      style={{ "--tile-color": meta.accent } as React.CSSProperties}
                      data-tip={`${meta.name} (${meta.ext})`}
                      onClick={() => {
                        setExportOpen(false);
                        setShowMoreFormats(false);
                        onExportEngine(eng);
                      }}
                    >
                      <span className="export-tile-badge">{meta.badge}</span>
                      <span className="export-tile-ext">{meta.ext}</span>
                    </button>
                  );
                })}

                {extendedFormats.length > 0 && (
                  <button
                    className="export-more-toggle"
                    onClick={() => setShowMoreFormats((v) => !v)}
                  >
                    <span>
                      {showMoreFormats
                        ? t("header.export.hideMore")
                        : t("header.export.showMore", { count: extendedFormats.length })}
                    </span>
                  </button>
                )}

                {showMoreFormats && extendedFormats.length > 0 && (
                  <div className="export-extended-list">
                    {extendedFormats.map((fmt) => (
                      <button
                        key={fmt.plugin}
                        className="export-tile compact"
                        style={{ "--tile-color": "#94a3b8" } as React.CSSProperties}
                        data-tip={`${fmt.label} (${fmt.ext})`}
                        onClick={() => {
                          setExportOpen(false);
                          setShowMoreFormats(false);
                          onExportPlugin(fmt);
                        }}
                      >
                        <span className="export-tile-badge">{fmt.tag}</span>
                        <span className="export-tile-ext">{fmt.ext}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          <button
            className={`icon-btn ${flashClass("kroll")}`}
            aria-label={t("header.save.aria")}
            data-tip={t("header.save.tip")}
            data-kbd={keymap["project.save"] ? formatShortcutLabel(keymap["project.save"], uiLang) : undefined}
            onClick={onSaveKroll}
          >
            {flash?.key === "kroll" && flash.ok ? <IconCheck /> : <IconSaveDisk />}
          </button>

          <button
            className={`icon-btn ${flashClass("copy")}`}
            aria-label={t("header.copyLyrics.aria")}
            data-tip={t("header.copyLyrics.tip")}
            onClick={onCopyClipboard}
          >
            {flash?.key === "copy" && flash.ok ? <IconCheck /> : <IconClipboard />}
          </button>

          <span className="micro-sep" />

          <button
            className="icon-btn"
            aria-label={t("header.newProject.aria")}
            data-tip={t("header.newProject.tip")}
            onClick={onNewProject}
          >
            <IconNewFile />
          </button>
        </div>

        <span className="project-crumb pywebview-drag-region">
          {projectName || t("header.untitledProject")}
        </span>

        {tracks.length > 1 && (
          <div className="popover-anchor" ref={tracksRef}>
            <button
              className={`track-switcher-pill ${tracksOpen ? "active" : ""}`}
              aria-label={t("header.tracks.switchAria")}
              data-tip={t("header.tracks.switchTip", {
                current: activeTrackIndex + 1,
                total: tracks.length,
              })}
              onClick={() => setTracksOpen((v) => !v)}
            >
              <span className="track-switcher-idx">
                T{activeTrackIndex + 1}/{tracks.length}
              </span>
              <span className="track-switcher-name">
                {tracks[activeTrackIndex]?.name || `Vocal ${activeTrackIndex + 1}`}
              </span>
            </button>

            {tracksOpen && (
              <div className="glass-popover track-popover">
                <div className="popover-caption">
                  {t("header.tracks.popoverCaption", { total: tracks.length })}
                </div>
                <div className="track-list">
                  {tracks.map((trk, idx) => {
                    const isAct = idx === activeTrackIndex;
                    const filledCount = trk.notes.filter((n) => Boolean((n.custom_lyric || n.lyric || "").trim())).length;
                    return (
                      <button
                        key={trk.id}
                        className={`track-item ${isAct ? "active" : ""}`}
                        onClick={() => {
                          setTracksOpen(false);
                          onSelectTrack(idx);
                        }}
                      >
                        <span className="track-item-idx">T{idx + 1}</span>
                        <span className="track-item-name">{trk.name || `Vocal ${idx + 1}`}</span>
                        <span className="track-item-meta">
                          {filledCount}/{trk.notes.length}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="window-drag-spacer pywebview-drag-region" />
      </div>

      {/* Center: Studio Transport OLED Capsule + Audition Source */}
      <div className="header-center pywebview-drag-region">
        <div className="glass-capsule">
          <button
            className={`icon-btn ${isPlaying ? "playing" : "play-primary"} ${isSynthesizing ? "synthesizing" : ""}`}
            aria-label={isPlaying ? t("header.play.stop") : t("header.play.start")}
            data-tip={
              isSynthesizing
                ? t("header.play.synthesizing")
                : isPlaying
                  ? t("header.play.stop")
                  : rangeEnabled
                    ? loopEnabled
                      ? t("header.play.loopRange")
                      : t("header.play.range")
                    : t("header.play.fromPlayhead")
            }
            data-kbd={
              keymap["transport.playPause"]
                ? formatShortcutLabel(keymap["transport.playPause"], uiLang)
                : undefined
            }
            onClick={onTogglePlay}
          >
            {isPlaying ? <IconStop /> : <IconPlay />}
          </button>

          <button
            className={`icon-btn ${rangeEnabled ? "active" : ""}`}
            aria-label={t("header.range.aria")}
            aria-pressed={rangeEnabled}
            data-tip={
              rangeEnabled ? t("header.range.disableTip") : t("header.range.enableTip")
            }
            data-kbd={
              keymap["transport.toggleRange"]
                ? formatShortcutLabel(keymap["transport.toggleRange"], uiLang)
                : undefined
            }
            onClick={onToggleRange}
            style={
              rangeEnabled
                ? {
                    position: "relative",
                    borderRadius: 999,
                    padding: "0 7px",
                    background: "color-mix(in srgb, var(--accent) 20%, transparent)",
                    borderColor: "color-mix(in srgb, var(--accent) 72%, transparent)",
                    boxShadow:
                      "0 0 0 1px color-mix(in srgb, var(--accent) 28%, transparent), 0 0 10px -2px var(--accent-glow)",
                  }
                : { position: "relative" }
            }
          >
            <IconRangeLock />
            {rangeEnabled && (
              <span
                aria-hidden="true"
                style={{
                  position: "absolute",
                  top: 2,
                  right: 2,
                  width: 5.5,
                  height: 5.5,
                  borderRadius: 999,
                  background: "var(--accent)",
                  boxShadow: "0 0 6px var(--accent-glow)",
                  animation: "synth-pulse 1.8s ease-in-out infinite",
                  pointerEvents: "none",
                }}
              />
            )}
          </button>

          <button
            className={`icon-btn ${rangeEnabled && loopEnabled ? (rules.target_engine === "midi" ? "loop-active-alt" : "loop-active") : ""}`}
            aria-label={t("header.loop.aria")}
            aria-pressed={rangeEnabled && loopEnabled}
            data-tip={
              rangeEnabled && loopEnabled
                ? t("header.loop.disableTip")
                : rangeEnabled
                  ? t("header.loop.enableTip")
                  : t("header.loop.enableRangeTip")
            }
            data-kbd={
              keymap["transport.toggleLoop"]
                ? formatShortcutLabel(keymap["transport.toggleLoop"], uiLang)
                : undefined
            }
            onClick={onToggleLoop}
          >
            <IconLoop />
          </button>

          <div className="popover-anchor" ref={metroRef}>
            <button
              className={`icon-btn ${metronome ? "active" : ""} ${metroOpen ? "metro-menu-open" : ""}`}
              aria-label={t("header.metro.aria")}
              aria-pressed={metronome}
              data-tip={t("header.metro.tip")}
              data-kbd={
                keymap["transport.toggleMetronome"]
                  ? formatShortcutLabel(keymap["transport.toggleMetronome"], uiLang)
                  : undefined
              }
              onClick={onToggleMetronome}
              onContextMenu={(e) => {
                e.preventDefault();
                e.stopPropagation();
                setMetroOpen((v) => !v);
              }}
            >
              <IconMetronome />
            </button>

            {metroOpen && (
              <div
                className="glass-popover metro-popover"
                role="dialog"
                aria-label={t("header.metro.settingsAria")}
                onContextMenu={(e) => e.preventDefault()}
              >
                <div className="metro-popover-head">
                  <span className="popover-caption" style={{ marginBottom: 0 }}>
                    {t("header.metro.title")}
                  </span>
                  <div className="metro-head-acts">
                    <button
                      type="button"
                      className={`metro-accent-btn ${metronomeAccent ? "active" : ""}`}
                      aria-pressed={metronomeAccent}
                      data-tip={
                        metronomeAccent
                          ? t("header.metro.accentOnTip")
                          : t("header.metro.accentOffTip")
                      }
                      onClick={() => {
                        onToggleMetronomeAccent();
                        onPreviewMetronome();
                      }}
                    >
                      {t("header.metro.accentLabel")}
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      style={{ height: 22, minWidth: 22, padding: 0 }}
                      aria-label={t("header.metro.previewAria")}
                      data-tip={t("header.metro.previewTip")}
                      onClick={onPreviewMetronome}
                    >
                      <IconPlay size={11} />
                    </button>
                  </div>
                </div>

                <div className="metro-vol-row">
                  <input
                    type="range"
                    className="metro-vol-slider"
                    aria-label={t("header.metro.volumeAria")}
                    min={0}
                    max={150}
                    step={5}
                    value={Math.round(metronomeVolume * 100)}
                    data-tip={t("header.metro.volumeTip", {
                      pct: Math.round(metronomeVolume * 100),
                    })}
                    onChange={(e) => onChangeMetronomeVolume(Number(e.target.value) / 100)}
                    onPointerUp={onPreviewMetronome}
                  />
                  <span className="metro-vol-val">{Math.round(metronomeVolume * 100)}%</span>
                </div>

                <div
                  className="metro-timbre-grid"
                  role="radiogroup"
                  aria-label={t("header.metro.timbreAria")}
                >
                  {METRONOME_TIMBRE_IDS.map((timbreId) => {
                    const isAct = metronomeTimbre === timbreId;
                    return (
                      <button
                        key={timbreId}
                        type="button"
                        role="radio"
                        aria-checked={isAct}
                        className={`metro-timbre-btn ${isAct ? "active" : ""}`}
                        data-tip={t(`header.metro.timbre.${timbreId}Tip`)}
                        onClick={() => {
                          onChangeMetronomeTimbre(timbreId);
                          onPreviewMetronome();
                        }}
                      >
                        {t(`header.metro.timbre.${timbreId}`)}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          <span className="micro-sep" />

          <div className="popover-anchor" ref={voiceRef}>
            <button
              className={`icon-btn voice-trigger-btn ${voiceOpen ? "active" : ""}`}
              aria-label={
                activeMissingVocoder && activeDiffSinger
                  ? t("header.voice.triggerMissingVocoderAria", {
                      name: activeDiffSinger.name,
                    })
                  : t("header.voice.triggerAria")
              }
              data-tip={
                activeMissingVocoder && activeDiffSinger
                  ? t("header.voice.triggerMissingVocoderTip", {
                      name: activeDiffSinger.name,
                    })
                  : t("header.voice.triggerTip", { lang: currentLangLabel })
              }
              onClick={() => {
                setVoiceOpen((v) => {
                  const next = !v;
                  if (next) {
                    setVoiceSearch("");
                    setVoiceFilter("all");
                  }
                  return next;
                });
              }}
            >
              <IconVoiceWave size={13} />
              <span className="micro-meta voice-crumb">{activeVoiceLabel}</span>
              {hasActiveDownloads ? (
                <span className="voice-dl-dot" />
              ) : activeMissingVocoder ? (
                <span
                  aria-hidden="true"
                  style={{
                    width: 5.5,
                    height: 5.5,
                    borderRadius: 999,
                    background: "var(--danger)",
                    flexShrink: 0,
                  }}
                />
              ) : null}
            </button>

            {voiceOpen && (
              <div className="glass-popover voice-popover">
                {/* Area A: Active Track Render Language Selector (Independent from Singer Browse Filter) */}
                <div className="voice-render-lang-bar">
                  <span className="voice-render-lang-label">
                    {t("header.voice.renderLangLabel")}
                  </span>
                  <div
                    className="voice-render-lang-seg"
                    role="group"
                    aria-label={t("header.voice.renderLangAria")}
                  >
                    {VOICE_LANG_IDS.map((langCode) => {
                      const isActive = currentLang === langCode;
                      const isSupported = effSupportedLangs.includes(langCode);
                      const langName = getLyricLanguageLabel(langCode, uiLang);
                      return (
                        <button
                          key={langCode}
                          type="button"
                          className={`voice-render-lang-btn lang-${langCode} ${isActive ? "active" : ""} ${!isSupported ? "unsupported" : ""}`}
                          aria-pressed={isActive}
                          data-tip={
                            isSupported
                              ? isActive
                                ? t("header.voice.renderLangActiveTip", { lang: langName })
                                : t("header.voice.renderLangSwitchTip", { lang: langName })
                              : t("header.voice.renderLangUnsupportedTip", { lang: langName })
                          }
                          onClick={() => onSelectLyricLanguage(langCode)}
                        >
                          {formatLangShort(langCode, uiLang)}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Area B: Pure Local Singer List Filter + Search + Singer Selection */}
                <div
                  className="voice-filter-row"
                  role="tablist"
                  aria-label={t("header.voice.filterAria")}
                >
                  {VOICE_FILTER_IDS.map((tabId) => (
                    <button
                      key={tabId}
                      type="button"
                      className={`voice-filter-btn ${voiceFilter === tabId ? "active" : ""}`}
                      onClick={() => setVoiceFilter(tabId)}
                    >
                      {tabId === "all"
                        ? t("header.voice.filterAll")
                        : formatLangShort(tabId, uiLang)}
                    </button>
                  ))}
                  {loadedUtau && (
                    <button
                      type="button"
                      className={`voice-filter-btn ${voiceFilter === "utau" ? "active" : ""}`}
                      onClick={() => setVoiceFilter("utau")}
                    >
                      UTAU
                    </button>
                  )}
                </div>

                {voiceFilter !== "utau" && (
                  <input
                    type="text"
                    className="voice-search-input"
                    placeholder={t("header.voice.searchPlaceholder")}
                    value={voiceSearch}
                    onChange={(e) => setVoiceSearch(e.target.value)}
                  />
                )}

                <div className="voice-list">
                  {filteredDiffSingers.length > 0 && (
                    <>
                      <div className="popover-caption voice-group-cap">
                        {t("header.voice.groupDiffSinger", {
                          count: filteredDiffSingers.length,
                        })}
                      </div>
                      {filteredDiffSingers.map((bank) => renderDiffSingerBankItem(bank))}
                    </>
                  )}

                  {(voiceFilter === "all" || voiceFilter === "ja") && (
                    <>
                      <div className="popover-caption voice-group-cap">
                        {builtinReady
                          ? t("header.voice.groupVoicevoxReady", {
                              count: builtinSingers.length,
                            })
                          : t("header.voice.groupVoicevoxWarming")}
                      </div>
                      {filteredBuiltinSingers.map((sg) => {
                        const isActive = effAuditionMode === "ai" && sg.id === effAiSingerId;
                        return (
                          <button
                            key={sg.id}
                            className={`voice-item ${isActive ? "active" : ""}`}
                            onClick={() => {
                              onSelectAiSinger(sg.id);
                              setVoiceOpen(false);
                            }}
                          >
                            <span className="voice-item-name">{sg.name}</span>
                            <span className="voice-item-badges">
                              {sg.kind === "sing" && (
                                <span className="voice-item-tag">
                                  {t("header.voice.leadTag")}
                                </span>
                              )}
                              <LangBadgeGroup languages={sg.languages ?? ["ja"]} compact />
                            </span>
                          </button>
                        );
                      })}
                    </>
                  )}

                  {showUtauInList && loadedUtau && (
                    <>
                      <div className="popover-caption voice-group-cap">
                        {t("header.voice.groupUtau")}
                      </div>
                      <button
                        className={`voice-item ${effAuditionMode === "utau" ? "active" : ""}`}
                        onClick={() => {
                          onSelectAuditionMode("utau");
                          setVoiceOpen(false);
                        }}
                      >
                        <span className="voice-item-name">
                          {t("header.voice.utauItem", {
                            name: loadedUtau.name,
                            count: loadedUtau.entry_count,
                          })}
                        </span>
                        <span className="voice-item-badges">
                          <LangBadgeGroup languages={["ja"]} compact />
                        </span>
                      </button>
                    </>
                  )}

                  {(voiceFilter === "zh" || voiceFilter === "en") &&
                    filteredDiffSingers.length === 0 &&
                    !voiceSearch.trim() && (
                      <div className="voice-empty-guide">
                        <div className="voice-empty-title">
                          {t("header.voice.emptyTitle", {
                            lang: getLyricLanguageLabel(voiceFilter, uiLang),
                          })}
                        </div>
                        <div className="voice-empty-desc">
                          {voiceFilter === "zh"
                            ? t("header.voice.emptyDescZh")
                            : t("header.voice.emptyDescEn")}
                        </div>
                        <button
                          className="action-pill accent voice-guide-cta"
                          onClick={() => {
                            setVoiceOpen(false);
                            onOpenVoicebankHub(voiceFilter);
                          }}
                        >
                          <IconDownload size={12} />
                          <span>
                            {t("header.voice.openHubForLang", {
                              lang: getLyricLanguageLabel(voiceFilter, uiLang),
                            })}
                          </span>
                        </button>
                      </div>
                    )}

                  {voiceSearch.trim() &&
                    filteredDiffSingers.length === 0 &&
                    filteredBuiltinSingers.length === 0 &&
                    !showUtauInList && (
                      <div className="voice-empty-search">{t("header.voice.emptySearch")}</div>
                    )}
                </div>

                <div className="voice-popover-footer">
                  <button
                    className="voice-hub-entry-btn"
                    onClick={() => {
                      setVoiceOpen(false);
                      onOpenVoicebankHub(voiceFilter === "utau" ? "all" : voiceFilter);
                    }}
                  >
                    <IconDownload size={12} />
                    <span>{t("header.voice.hubTitle")}</span>
                    <span className="voice-hub-entry-meta">
                      {hasActiveDownloads
                        ? t("header.voice.hubDownloading")
                        : installedDiffSingers.length > 0
                          ? t("header.voice.hubInstalledCount", {
                              count: installedDiffSingers.length,
                            })
                          : t("header.voice.hubEmptyMeta")}
                    </span>
                  </button>
                </div>
              </div>
            )}
          </div>

          <span className="micro-sep" />

          <div
            className="bpm-scrubber"
            aria-label="BPM"
            data-tip={t("header.bpm.tip")}
            onMouseDown={handleBpmMouseDown}
            onWheel={(e) => {
              e.preventDefault();
              onBpmChange(Math.max(40, Math.min(280, Math.round(bpm + (e.deltaY < 0 ? 1 : -1)))));
            }}
          >
            <span className="bpm-unit">BPM</span>
            <span>{Math.round(bpm)}</span>
          </div>

          <span className="micro-sep" />

          <button
            className="icon-btn"
            aria-label={t("header.grid.aria")}
            data-tip={t("header.grid.tip")}
            onClick={onCycleGrid}
          >
            <IconMagnet size={13} />
            <span>{gridText}</span>
          </button>
        </div>
      </div>

      {/* Right: Engine Switcher + Vocal Rules + Settings + Deck Toggle + Frameless Window Controls */}
      <div className="header-right pywebview-drag-region">
        <div className="window-drag-spacer pywebview-drag-region" />

        <div className="popover-anchor" ref={engineRef}>
          <button
            type="button"
            className={`engine-trigger-capsule ${engineOpen ? "open" : ""}`}
            style={{ "--pill-color": activeEngineMeta.accent } as React.CSSProperties}
            aria-label={t("header.engine.aria")}
            aria-haspopup="listbox"
            aria-expanded={engineOpen}
            data-tip={t("header.engine.triggerTip", {
              name: activeEngineMeta.name,
              ext: activeEngineMeta.ext,
            })}
            onClick={() => setEngineOpen((v) => !v)}
          >
            <span className="engine-dot" />
            <span className="engine-trigger-badge">{activeEngineMeta.badge}</span>
            <IconChevronDown size={11} className="engine-trigger-caret" />
          </button>

          {engineOpen && (
            <div
              className="glass-popover engine-popover"
              role="listbox"
              aria-label={t("header.engine.aria")}
            >
              <div className="engine-popover-scroll">
                <div className="popover-caption engine-group-caption">
                  {t("header.engine.vocalGroup")}
                </div>
                <div className="engine-list">
                  {VOCAL_ENGINES.map((eng) => {
                    const meta = ENGINE_META[eng];
                    const isAct = rules.target_engine === eng;
                    return (
                      <button
                        key={eng}
                        type="button"
                        role="option"
                        aria-selected={isAct}
                        className={`engine-option ${isAct ? "active" : ""}`}
                        style={{ "--pill-color": meta.accent } as React.CSSProperties}
                        data-tip={getEngineRuleTip(eng, uiLang)}
                        onClick={() => {
                          onEngineChange(eng);
                          setEngineOpen(false);
                        }}
                      >
                        <span className="engine-dot" />
                        <span className="engine-option-badge">{meta.badge}</span>
                        <span className="engine-option-name">{meta.name}</span>
                        <span className="engine-option-ext">{meta.ext}</span>
                        <span className="engine-option-check" aria-hidden="true">
                          {isAct && <IconCheck size={13} />}
                        </span>
                      </button>
                    );
                  })}
                </div>

                <div className="engine-group-divider" />

                <div className="popover-caption engine-group-caption">
                  {t("header.engine.scoreGroup")}
                </div>
                <div className="engine-list">
                  {SCORE_ENGINES.map((eng) => {
                    const meta = ENGINE_META[eng];
                    const isAct = rules.target_engine === eng;
                    return (
                      <button
                        key={eng}
                        type="button"
                        role="option"
                        aria-selected={isAct}
                        className={`engine-option ${isAct ? "active" : ""}`}
                        style={{ "--pill-color": meta.accent } as React.CSSProperties}
                        data-tip={getEngineRuleTip(eng, uiLang)}
                        onClick={() => {
                          onEngineChange(eng);
                          setEngineOpen(false);
                        }}
                      >
                        <span className="engine-dot" />
                        <span className="engine-option-badge">{meta.badge}</span>
                        <span className="engine-option-name">{meta.name}</span>
                        <span className="engine-option-ext">{meta.ext}</span>
                        <span className="engine-option-check" aria-hidden="true">
                          {isAct && <IconCheck size={13} />}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="glass-capsule">
          <div className="popover-anchor" ref={rulesRef}>
            <button
              className={`icon-btn ${rulesOpen ? "active" : ""}`}
              aria-label={t("header.rules.aria")}
              data-tip={t("header.rules.tip", { lang: currentLangLabel })}
              onClick={() => setRulesOpen((v) => !v)}
            >
              <IconSliders />
            </button>

            {rulesOpen && (
              <div className="glass-popover rules-popover">
                <div className="rules-group">
                  <span className="rules-title">{t("header.rules.lyricLang")}</span>
                  <div className="rule-seg">
                    {VOICE_LANG_IDS.map((langCode) => (
                      <button
                        key={langCode}
                        className={`rule-seg-btn ${currentLang === langCode ? "active" : ""}`}
                        onClick={() => onSelectLyricLanguage(langCode)}
                      >
                        {getLyricLanguageLabel(langCode, uiLang)}
                      </button>
                    ))}
                  </div>
                </div>

                {currentLang === "ja" && (
                  <>
                    <div className="rules-group">
                      <span className="rules-title">{t("header.rules.kanaMode")}</span>
                      <div className="rule-seg">
                        {KANA_OPTS.map((opt) => (
                          <button
                            key={opt.v}
                            className={`rule-seg-btn ${rules.kana_mode === opt.v ? "active" : ""}`}
                            onClick={() => onRulesChange({ ...rules, kana_mode: opt.v })}
                          >
                            {opt.s}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="rules-group">
                      <span className="rules-title">{t("header.rules.sokuon")}</span>
                      <div className="rule-seg">
                        {SOKUON_OPTS.map((opt) => (
                          <button
                            key={opt.v}
                            className={`rule-seg-btn ${rules.sokuon_strategy === opt.v ? "active" : ""}`}
                            data-tip={t(opt.tipKey)}
                            onClick={() => onRulesChange({ ...rules, sokuon_strategy: opt.v })}
                          >
                            {opt.s}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="rules-group">
                      <span className="rules-title">{t("header.rules.choon")}</span>
                      <div className="rule-seg">
                        {CHOON_OPTS.map((opt) => (
                          <button
                            key={opt.v}
                            className={`rule-seg-btn ${rules.choon_strategy === opt.v ? "active" : ""}`}
                            data-tip={t(opt.tipKey)}
                            onClick={() => onRulesChange({ ...rules, choon_strategy: opt.v })}
                          >
                            {opt.s}
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}

                {currentLang === "zh" && (
                  <div className="rules-group">
                    <span className="rules-title">{t("header.rules.zhDisplay")}</span>
                    <div className="rule-seg">
                      <button
                        className={`rule-seg-btn ${rules.kana_mode !== "romaji" ? "active" : ""}`}
                        onClick={() => onRulesChange({ ...rules, kana_mode: "hiragana" })}
                      >
                        {t("header.rules.zhHanzi")}
                      </button>
                      <button
                        className={`rule-seg-btn ${rules.kana_mode === "romaji" ? "active" : ""}`}
                        onClick={() => onRulesChange({ ...rules, kana_mode: "romaji" })}
                      >
                        {t("header.rules.zhPinyin")}
                      </button>
                    </div>
                  </div>
                )}

                <div className="rules-group">
                  <span className="rules-title">
                    {currentLang === "ja"
                      ? t("header.rules.particlesAndPhonemes")
                      : t("header.rules.phonemesOnly")}
                  </span>
                  <div className="rules-row">
                    {currentLang === "ja" && (
                      <button
                        className={`rule-seg-btn ${particlesOn ? "active" : ""}`}
                        style={{ border: "1px solid var(--border-hairline)" }}
                        data-tip={t("header.rules.particlesTip")}
                        onClick={() => {
                          const next = !particlesOn;
                          onRulesChange({
                            ...rules,
                            particles: { ha_to_wa: next, he_to_e: next, wo_to_o: next },
                          });
                        }}
                      >
                        は→わ
                      </button>
                    )}
                    <button
                      className={`rule-seg-btn ${showPhonemes ? "active" : ""}`}
                      style={{ border: "1px solid var(--border-hairline)" }}
                      data-tip={t("header.rules.phonemesTip")}
                      onClick={onTogglePhonemes}
                    >
                      <IconPhoneme size={13} />
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          <button
            className="icon-btn"
            aria-label={t("header.settings.aria")}
            data-tip={t("header.settings.tip")}
            onClick={onOpenSettings}
          >
            <IconSettings />
          </button>

          <button
            className={`icon-btn ${aiChatOpen ? "active" : ""} ${aiBusy ? "ai-busy" : ""}`.trim()}
            aria-label={t("header.ai.aria")}
            data-tip={
              aiBusy
                ? t("header.ai.busyTip", {
                    label: aiBusyLabel || t("header.ai.busyDefault"),
                  })
                : t("header.ai.idleTip")
            }
            data-kbd={
              keymap["view.toggleAiChat"]
                ? formatShortcutLabel(keymap["view.toggleAiChat"], uiLang)
                : undefined
            }
            onClick={onToggleAiChat}
          >
            <IconAiStudio />
          </button>

          <button
            className={`icon-btn ${notepadOpen ? "active" : ""}`}
            aria-label={t("header.notepad.aria")}
            data-tip={t("header.notepad.tip")}
            data-kbd={
              keymap["view.toggleNotepad"]
                ? formatShortcutLabel(keymap["view.toggleNotepad"], uiLang)
                : undefined
            }
            onClick={onToggleNotepad}
          >
            <IconNotebook />
          </button>

          <button
            className={`icon-btn ${deckOpen ? "active" : ""}`}
            aria-label={t("header.deck.aria")}
            data-tip={t("header.deck.tip")}
            data-kbd={
              keymap["view.toggleDeck"]
                ? formatShortcutLabel(keymap["view.toggleDeck"], uiLang)
                : undefined
            }
            onClick={onToggleDeck}
          >
            <IconSidebar />
          </button>
        </div>

        {desktop && (
          <div className="win-controls">
            <button
              className="win-btn"
              aria-label={t("header.win.minimize")}
              data-tip={t("header.win.minimize")}
              onClick={() => void window.pywebview?.api?.minimize_window?.()}
            >
              <IconWinMin />
            </button>
            <button
              className="win-btn"
              aria-label={t("header.win.maximize")}
              data-tip={t("header.win.maximize")}
              onClick={handleToggleMaximize}
            >
              <IconWinMax />
            </button>
            <button
              className="win-btn close"
              aria-label={t("header.win.close")}
              data-tip={t("header.win.close")}
              onClick={() => void window.pywebview?.api?.close_window?.()}
            >
              <IconWinClose />
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
