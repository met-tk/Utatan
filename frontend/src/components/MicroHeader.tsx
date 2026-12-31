import React, { useEffect, useMemo, useRef, useState } from "react";
import { isDesktopShell } from "../api";
import { formatShortcutLabel, type ResolvedKeymap } from "../shortcuts";
import {
  ALL_EXPORT_ENGINES,
  ENGINE_META,
  LYRIC_LANGUAGE_LABELS,
  SCORE_ENGINES,
  VOCAL_ENGINES,
  formatLangShort,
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
  IconSavePatch,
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

export type FlashKey = "patch" | "export" | "copy" | "kroll" | "import" | null;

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
  canInPlacePatch: boolean;
  flash: { key: FlashKey; ok: boolean } | null;
  keymap: ResolvedKeymap;
  onImportClick: () => void;
  onImportBackingClick: () => void;
  onSaveKroll: () => void;
  onSaveInPlace: () => void;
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

const GRID_LABEL: Record<number, string> = {
  480: "1/4",
  240: "1/8",
  120: "1/16",
  60: "1/32",
  0: "自由",
};

const VOICE_LANG_TABS: Array<{ id: LyricLanguage; label: string; short: string }> = [
  { id: "ja", label: "日语", short: "日" },
  { id: "zh", label: "中文", short: "中" },
  { id: "en", label: "英语", short: "英" },
];

type VoiceFilterId = "all" | LyricLanguage | "utau";

const VOICE_FILTER_TABS: Array<{ id: Exclude<VoiceFilterId, "utau">; label: string }> = [
  { id: "all", label: "全部" },
  { id: "zh", label: "中" },
  { id: "ja", label: "日" },
  { id: "en", label: "英" },
];

const KANA_OPTS: Array<{ v: KanaOutputMode; s: string }> = [
  { v: "hiragana", s: "あ" },
  { v: "katakana", s: "ア" },
  { v: "romaji", s: "a" },
];

const SOKUON_OPTS: Array<{ v: SokuonStrategy; s: string; tip: string }> = [
  { v: "shorten_prev", s: "っ|", tip: "微缩前音尾长形成断奏（V4 推荐）" },
  { v: "native", s: "っ", tip: "促音独立占用音符（CeVIO / SV 推荐）" },
  { v: "phoneme_cl", s: "cl", tip: "显式写入 cl 音素" },
  { v: "drop", s: "×", tip: "忽略促音不占拍" },
];

const CHOON_OPTS: Array<{ v: ChoonStrategy; s: string; tip: string }> = [
  { v: "slur", s: "ー→-", tip: "转为当前引擎连音符" },
  { v: "expand_vowel", s: "ー→あ", tip: "展开为前音母音" },
  { v: "keep", s: "ー", tip: "保持原样长音棒" },
];

const METRONOME_TIMBRES: Array<{ id: MetronomeTimbre; label: string; tip: string }> = [
  { id: "woodblock", label: "木鱼", tip: "温润木质敲击共鸣（默认）" },
  { id: "click", label: "清脆", tip: "短促高穿透电子点击" },
  { id: "stick", label: "鼓棒", tip: "鼓棒敲击边击数拍" },
  { id: "sine", label: "柔和", tip: "干净纯正弦滴答声" },
];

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
  canInPlacePatch,
  flash,
  keymap,
  onImportClick,
  onImportBackingClick,
  onSaveKroll,
  onSaveInPlace,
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

  const renderDiffSingerBankItem = (bank: InstalledDiffSingerBank) => {
    const isBankActive = effAuditionMode === "diffsinger" && effDiffsingerBankId === bank.id;
    const missingVocoder = bank.vocoder_ready === false;
    return (
      <div key={bank.id} className="voice-ds-wrap">
        <button
          className={`voice-item ${isBankActive ? "active" : ""}`}
          aria-label={
            missingVocoder
              ? `${bank.name}（缺声码器，点击后可一键下载共享声码器）`
              : bank.name
          }
          data-tip={
            missingVocoder
              ? `「${bank.name}」缺少共享声码器，点击后可一键下载共享声码器`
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
                缺声码器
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

  const langShort = formatLangShort(currentLang);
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
      return `${langShort} · 待下载`;
    }
    const baseName = activeAiSinger
      ? activeAiSinger.character
      : builtinReady
        ? "AI歌姬"
        : "载入中";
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
          data-tip="Utatan 跨引擎填词工作台（拖动标题栏空白处移动窗口，双击最大化）"
        >
          <IconLogo size={20} />
        </div>

        <div className="glass-capsule">
          <button
            className={`icon-btn ${flashClass("import")}`}
            aria-label="Import"
            data-tip="导入旋律 MIDI / 歌姬工程"
            onClick={onImportClick}
          >
            {flash?.key === "import" && flash.ok ? <IconCheck /> : <IconImport />}
          </button>

          <button
            className={`icon-btn ${backingName ? "active" : ""}`}
            aria-label="Import Backing Audio"
            data-tip={
              backingName
                ? `伴奏：${backingName}（偏移 ${backingOffsetMs >= 0 ? `+${Math.round(backingOffsetMs)}` : Math.round(backingOffsetMs)}ms，点击替换）`
                : "导入伴奏音频（.wav / .mp3 / .ogg / .flac / .m4a）"
            }
            onClick={onImportBackingClick}
          >
            <IconAudioTrack />
          </button>

          <button
            className={`icon-btn ${canInPlacePatch ? "patch-ready" : ""} ${flashClass("patch")}`}
            aria-label="In-Place Patch"
            data-tip={canInPlacePatch ? "原位无损回写原工程（自动 .bak 备份）" : "仅打开本地 V4/V6/CeVIO/SV 工程后可用原位回写"}
            data-kbd={keymap["project.save"] ? formatShortcutLabel(keymap["project.save"]) : undefined}
            disabled={!canInPlacePatch}
            onClick={onSaveInPlace}
          >
            {flash?.key === "patch" && flash.ok ? <IconCheck /> : <IconSavePatch />}
          </button>

          <div className="popover-anchor" ref={exportRef}>
            <button
              className={`icon-btn ${exportOpen ? "active" : ""} ${flashClass("export")}`}
              aria-label="Export"
              data-tip="导出至目标虚拟歌姬工程格式"
              onClick={() => setExportOpen((v) => !v)}
            >
              {flash?.key === "export" && flash.ok ? <IconCheck /> : <IconExport />}
            </button>

            {exportOpen && (
              <div className="glass-popover export-grid">
                <div className="popover-caption">导出目标歌姬工程</div>
                <button
                  className="export-tile"
                  style={{ "--tile-color": "#14b8a6" } as React.CSSProperties}
                  data-tip="Utatan 原生无损工程 (.utatan)"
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
                        ? "收起扩展虚拟乐器格式"
                        : `更多虚拟乐器格式（+${extendedFormats.length}）`}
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
            aria-label="Save Draft"
            data-tip="保存工作区草稿 (.utatan)"
            data-kbd={keymap["project.save"] ? formatShortcutLabel(keymap["project.save"]) : undefined}
            onClick={onSaveKroll}
          >
            {flash?.key === "kroll" && flash.ok ? <IconCheck /> : <IconSaveDisk />}
          </button>

          <button
            className={`icon-btn ${flashClass("copy")}`}
            aria-label="Copy Lyrics"
            data-tip="复制适配当前引擎的批量歌词"
            onClick={onCopyClipboard}
          >
            {flash?.key === "copy" && flash.ok ? <IconCheck /> : <IconClipboard />}
          </button>

          <span className="micro-sep" />

          <button
            className="icon-btn"
            aria-label="New Project"
            data-tip="新建空白工程"
            onClick={onNewProject}
          >
            <IconNewFile />
          </button>
        </div>

        <span className="project-crumb pywebview-drag-region">{projectName}</span>

        {tracks.length > 1 && (
          <div className="popover-anchor" ref={tracksRef}>
            <button
              className={`track-switcher-pill ${tracksOpen ? "active" : ""}`}
              aria-label="Switch Track"
              data-tip={`多轨工程：当前第 ${activeTrackIndex + 1} / ${tracks.length} 轨，点击切换音轨`}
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
                <div className="popover-caption">多轨切换（共 {tracks.length} 轨）</div>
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
            aria-label="Play"
            data-tip={
              isSynthesizing
                ? "正在合成内置 AI 歌声..."
                : isPlaying
                  ? "停止试听"
                  : rangeEnabled
                    ? loopEnabled
                      ? "循环试听当前选区"
                      : "试听当前选区"
                    : "从播放头开始播放"
            }
            data-kbd={keymap["transport.playPause"] ? formatShortcutLabel(keymap["transport.playPause"]) : undefined}
            onClick={onTogglePlay}
          >
            {isPlaying ? <IconStop /> : <IconPlay />}
          </button>

          <button
            className={`icon-btn ${rangeEnabled ? "active" : ""}`}
            aria-label="Playback Range"
            aria-pressed={rangeEnabled}
            data-tip={
              rangeEnabled
                ? "取消播放选区（当前仅播放标尺选定区间）"
                : "激活播放选区（标尺 Ctrl+左键设起点 / Alt+左键设终点 / Shift+拖拽划区）"
            }
            data-kbd={keymap["transport.toggleRange"] ? formatShortcutLabel(keymap["transport.toggleRange"]) : undefined}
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
            aria-label="Loop Selection"
            aria-pressed={rangeEnabled && loopEnabled}
            data-tip={
              rangeEnabled && loopEnabled
                ? "选区循环已开启（点击关闭循环）"
                : rangeEnabled
                  ? "开启选区循环播放"
                  : "激活选区并循环播放当前选区"
            }
            data-kbd={keymap["transport.toggleLoop"] ? formatShortcutLabel(keymap["transport.toggleLoop"]) : undefined}
            onClick={onToggleLoop}
          >
            <IconLoop />
          </button>

          <div className="popover-anchor" ref={metroRef}>
            <button
              className={`icon-btn ${metronome ? "active" : ""} ${metroOpen ? "metro-menu-open" : ""}`}
              aria-label="Metronome"
              aria-pressed={metronome}
              data-tip="节拍器开关（右键调整音量与音色）"
              data-kbd={keymap["transport.toggleMetronome"] ? formatShortcutLabel(keymap["transport.toggleMetronome"]) : undefined}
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
                aria-label="Metronome Settings"
                onContextMenu={(e) => e.preventDefault()}
              >
                <div className="metro-popover-head">
                  <span className="popover-caption" style={{ marginBottom: 0 }}>
                    节拍器
                  </span>
                  <div className="metro-head-acts">
                    <button
                      type="button"
                      className={`metro-accent-btn ${metronomeAccent ? "active" : ""}`}
                      aria-pressed={metronomeAccent}
                      data-tip={metronomeAccent ? "强拍重音已开启（每小节首拍高音强调）" : "强拍重音已关闭（每拍等重）"}
                      onClick={() => {
                        onToggleMetronomeAccent();
                        onPreviewMetronome();
                      }}
                    >
                      重拍
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      style={{ height: 22, minWidth: 22, padding: 0 }}
                      aria-label="Preview Metronome"
                      data-tip="试听当前音色与音量"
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
                    aria-label="Metronome Volume"
                    min={0}
                    max={150}
                    step={5}
                    value={Math.round(metronomeVolume * 100)}
                    data-tip={`节拍器音量 ${Math.round(metronomeVolume * 100)}%`}
                    onChange={(e) => onChangeMetronomeVolume(Number(e.target.value) / 100)}
                    onPointerUp={onPreviewMetronome}
                  />
                  <span className="metro-vol-val">{Math.round(metronomeVolume * 100)}%</span>
                </div>

                <div className="metro-timbre-grid" role="radiogroup" aria-label="Metronome Timbre">
                  {METRONOME_TIMBRES.map((t) => {
                    const isAct = metronomeTimbre === t.id;
                    return (
                      <button
                        key={t.id}
                        type="button"
                        role="radio"
                        aria-checked={isAct}
                        className={`metro-timbre-btn ${isAct ? "active" : ""}`}
                        data-tip={t.tip}
                        onClick={() => {
                          onChangeMetronomeTimbre(t.id);
                          onPreviewMetronome();
                        }}
                      >
                        {t.label}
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
                  ? `Audition Voice (${activeDiffSinger.name} missing vocoder)`
                  : "Audition Voice"
              }
              data-tip={
                activeMissingVocoder && activeDiffSinger
                  ? `当前歌姬「${activeDiffSinger.name}」缺声码器，点击列表项后可一键下载共享声码器`
                  : `当前填词语言：${LYRIC_LANGUAGE_LABELS[currentLang]}，点击切换三语歌姬与声库中心`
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
                  <span className="voice-render-lang-label">演唱语言</span>
                  <div className="voice-render-lang-seg" role="group" aria-label="Render Language">
                    {VOICE_LANG_TABS.map((opt) => {
                      const isActive = currentLang === opt.id;
                      const isSupported = effSupportedLangs.includes(opt.id);
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          className={`voice-render-lang-btn lang-${opt.id} ${isActive ? "active" : ""} ${!isSupported ? "unsupported" : ""}`}
                          aria-pressed={isActive}
                          data-tip={
                            isSupported
                              ? isActive
                                ? `当前轨演唱语言：${opt.label}`
                                : `切换当前轨演唱语言为${opt.label}（保留兼容的多语歌姬）`
                              : `当前歌姬不支持${opt.label}，点击将自动切换兼容歌姬或前往声库中心`
                          }
                          onClick={() => onSelectLyricLanguage(opt.id)}
                        >
                          {opt.short}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Area B: Pure Local Singer List Filter + Search + Singer Selection */}
                <div className="voice-filter-row" role="tablist" aria-label="Filter Singers">
                  {VOICE_FILTER_TABS.map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      className={`voice-filter-btn ${voiceFilter === tab.id ? "active" : ""}`}
                      onClick={() => setVoiceFilter(tab.id)}
                    >
                      {tab.label}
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
                    placeholder="筛选歌姬..."
                    value={voiceSearch}
                    onChange={(e) => setVoiceSearch(e.target.value)}
                  />
                )}

                <div className="voice-list">
                  {filteredDiffSingers.length > 0 && (
                    <>
                      <div className="popover-caption voice-group-cap">
                        DiffSinger 多语歌姬（{filteredDiffSingers.length}）
                      </div>
                      {filteredDiffSingers.map((bank) => renderDiffSingerBankItem(bank))}
                    </>
                  )}

                  {(voiceFilter === "all" || voiceFilter === "ja") && (
                    <>
                      <div className="popover-caption voice-group-cap">
                        内置 VOICEVOX 歌姬（{builtinReady ? `${builtinSingers.length} 音色就绪` : "模型预热中..."}）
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
                              {sg.kind === "sing" && <span className="voice-item-tag">主唱</span>}
                              <LangBadgeGroup languages={sg.languages ?? ["ja"]} compact />
                            </span>
                          </button>
                        );
                      })}
                    </>
                  )}

                  {showUtauInList && loadedUtau && (
                    <>
                      <div className="popover-caption voice-group-cap">本地 UTAU 声库</div>
                      <button
                        className={`voice-item ${effAuditionMode === "utau" ? "active" : ""}`}
                        onClick={() => {
                          onSelectAuditionMode("utau");
                          setVoiceOpen(false);
                        }}
                      >
                        <span className="voice-item-name">
                          {loadedUtau.name}（{loadedUtau.entry_count} 音素）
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
                          尚未安装{voiceFilter === "zh" ? "中文" : "英语"} DiffSinger 歌姬
                        </div>
                        <div className="voice-empty-desc">
                          {voiceFilter === "zh"
                            ? "可前往声库中心按需勾选下载绮萱、Alemon、CHiAKi、苡柠、Ria 等中文开源歌姬。"
                            : "可前往声库中心按需勾选下载 TIGER、Canary、Nishiren Gard、Pururu、Apollo 等英语开源歌姬。"}
                        </div>
                        <button
                          className="action-pill accent voice-guide-cta"
                          onClick={() => {
                            setVoiceOpen(false);
                            onOpenVoicebankHub(voiceFilter);
                          }}
                        >
                          <IconDownload size={12} />
                          <span>打开声库中心（{voiceFilter === "zh" ? "中文" : "英语"}）</span>
                        </button>
                      </div>
                    )}

                  {voiceSearch.trim() &&
                    filteredDiffSingers.length === 0 &&
                    filteredBuiltinSingers.length === 0 &&
                    !showUtauInList && (
                      <div className="voice-empty-search">未找到匹配歌姬</div>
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
                    <span>声库中心</span>
                    <span className="voice-hub-entry-meta">
                      {hasActiveDownloads
                        ? "下载中"
                        : installedDiffSingers.length > 0
                          ? `已装 ${installedDiffSingers.length}`
                          : "按需下载 / 导入"}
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
            data-tip="上下拖动或滚轮调整曲速"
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
            aria-label="Grid"
            data-tip="切换音符吸附量化网格"
            onClick={onCycleGrid}
          >
            <IconMagnet size={13} />
            <span>{GRID_LABEL[gridTicks] ?? "1/8"}</span>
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
            aria-label="Target Engine"
            aria-haspopup="listbox"
            aria-expanded={engineOpen}
            data-tip={`目标引擎：${activeEngineMeta.name} (${activeEngineMeta.ext})，点击切换填词与发音规则`}
            onClick={() => setEngineOpen((v) => !v)}
          >
            <span className="engine-dot" />
            <span className="engine-trigger-badge">{activeEngineMeta.badge}</span>
            <IconChevronDown size={11} className="engine-trigger-caret" />
          </button>

          {engineOpen && (
            <div className="glass-popover engine-popover" role="listbox" aria-label="Target Engine">
              <div className="engine-popover-scroll">
                <div className="popover-caption engine-group-caption">虚拟歌姬引擎</div>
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
                        data-tip={meta.ruleTip}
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

                <div className="popover-caption engine-group-caption">通用乐谱</div>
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
                        data-tip={meta.ruleTip}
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
              aria-label="Vocal Rules"
              data-tip={`声乐与音素规则（当前：${LYRIC_LANGUAGE_LABELS[currentLang]}）`}
              onClick={() => setRulesOpen((v) => !v)}
            >
              <IconSliders />
            </button>

            {rulesOpen && (
              <div className="glass-popover rules-popover">
                <div className="rules-group">
                  <span className="rules-title">填词语言</span>
                  <div className="rule-seg">
                    {VOICE_LANG_TABS.map((opt) => (
                      <button
                        key={opt.id}
                        className={`rule-seg-btn ${currentLang === opt.id ? "active" : ""}`}
                        onClick={() => onSelectLyricLanguage(opt.id)}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                {currentLang === "ja" && (
                  <>
                    <div className="rules-group">
                      <span className="rules-title">假名输出形式</span>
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
                      <span className="rules-title">促音「っ」处理策略</span>
                      <div className="rule-seg">
                        {SOKUON_OPTS.map((opt) => (
                          <button
                            key={opt.v}
                            className={`rule-seg-btn ${rules.sokuon_strategy === opt.v ? "active" : ""}`}
                            data-tip={opt.tip}
                            onClick={() => onRulesChange({ ...rules, sokuon_strategy: opt.v })}
                          >
                            {opt.s}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="rules-group">
                      <span className="rules-title">长音棒「ー」策略</span>
                      <div className="rule-seg">
                        {CHOON_OPTS.map((opt) => (
                          <button
                            key={opt.v}
                            className={`rule-seg-btn ${rules.choon_strategy === opt.v ? "active" : ""}`}
                            data-tip={opt.tip}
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
                    <span className="rules-title">中文音符显示</span>
                    <div className="rule-seg">
                      <button
                        className={`rule-seg-btn ${rules.kana_mode !== "romaji" ? "active" : ""}`}
                        onClick={() => onRulesChange({ ...rules, kana_mode: "hiragana" })}
                      >
                        汉字
                      </button>
                      <button
                        className={`rule-seg-btn ${rules.kana_mode === "romaji" ? "active" : ""}`}
                        onClick={() => onRulesChange({ ...rules, kana_mode: "romaji" })}
                      >
                        拼音
                      </button>
                    </div>
                  </div>
                )}

                <div className="rules-group">
                  <span className="rules-title">
                    {currentLang === "ja" ? "助词发声与音素显示" : "音素标注显示"}
                  </span>
                  <div className="rules-row">
                    {currentLang === "ja" && (
                      <button
                        className={`rule-seg-btn ${particlesOn ? "active" : ""}`}
                        style={{ border: "1px solid var(--border-hairline)" }}
                        data-tip="助词 は→わ / へ→え / を→お 自动变音"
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
                      data-tip="在音符下方显示音素标注"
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
            aria-label="Settings"
            data-tip="外观配色与声库试听设置"
            onClick={onOpenSettings}
          >
            <IconSettings />
          </button>

          <button
            className={`icon-btn ${aiChatOpen ? "active" : ""} ${aiBusy ? "ai-busy" : ""}`.trim()}
            aria-label="AI Assistant"
            data-tip={
              aiBusy
                ? `Utatan AI 正在处理中：${aiBusyLabel || "运行中..."}`
                : "打开 / 隐藏 AI 助手悬浮窗"
            }
            data-kbd={keymap["view.toggleAiChat"] ? formatShortcutLabel(keymap["view.toggleAiChat"]) : undefined}
            onClick={onToggleAiChat}
          >
            <IconAiStudio />
          </button>

          <button
            className={`icon-btn ${notepadOpen ? "active" : ""}`}
            aria-label="Lyrics Notepad"
            data-tip="打开 / 隐藏独立歌词本悬浮窗"
            data-kbd={keymap["view.toggleNotepad"] ? formatShortcutLabel(keymap["view.toggleNotepad"]) : undefined}
            onClick={onToggleNotepad}
          >
            <IconNotebook />
          </button>

          <button
            className={`icon-btn ${deckOpen ? "active" : ""}`}
            aria-label="Slot Deck"
            data-tip="展开 / 收起曲式结构与乐句槽位栏"
            data-kbd={keymap["view.toggleDeck"] ? formatShortcutLabel(keymap["view.toggleDeck"]) : undefined}
            onClick={onToggleDeck}
          >
            <IconSidebar />
          </button>
        </div>

        {desktop && (
          <div className="win-controls">
            <button
              className="win-btn"
              aria-label="Minimize"
              data-tip="最小化"
              onClick={() => void window.pywebview?.api?.minimize_window?.()}
            >
              <IconWinMin />
            </button>
            <button
              className="win-btn"
              aria-label="Maximize"
              data-tip="最大化 / 还原"
              onClick={handleToggleMaximize}
            >
              <IconWinMax />
            </button>
            <button
              className="win-btn close"
              aria-label="Close"
              data-tip="关闭"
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
