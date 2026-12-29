import React, { useEffect, useMemo, useRef, useState } from "react";
import { isDesktopShell } from "../api";
import { formatShortcutLabel, type ResolvedKeymap } from "../shortcuts";
import {
  ALL_EXPORT_ENGINES,
  ENGINE_META,
  LYRIC_LANGUAGE_LABELS,
  PRIMARY_ENGINES,
  formatLangShort,
  type AuditionMode,
  type BuiltinSingerInfo,
  type ChoonStrategy,
  type EngineType,
  type ExtendedFormatInfo,
  type InstalledDiffSingerBank,
  type KanaOutputMode,
  type LoadedVoicebankInfo,
  type LyricLanguage,
  type SokuonStrategy,
  type TrackItem,
  type VocalRulesConfig,
} from "../types";
import {
  IconAudioTrack,
  IconCheck,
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
  rangeEnabled: boolean;
  loopEnabled: boolean;
  isPlaying: boolean;
  isSynthesizing: boolean;
  showPhonemes: boolean;
  deckOpen: boolean;
  notepadOpen: boolean;
  auditionMode: AuditionMode;
  aiSingerId: number;
  diffsingerBankId: string | null;
  diffsingerSpeaker: string | null;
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
  onOpenSettings: () => void;
}

const GRID_LABEL: Record<number, string> = {
  480: "1/4",
  240: "1/8",
  120: "1/16",
  60: "1/32",
  0: "自由",
};

const VOICE_LANG_TABS: Array<{ id: LyricLanguage; label: string }> = [
  { id: "ja", label: "日语" },
  { id: "zh", label: "中文" },
  { id: "en", label: "英语" },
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

export const MicroHeader: React.FC<MicroHeaderProps> = ({
  projectName,
  tracks,
  activeTrackIndex,
  extendedFormats,
  rules,
  bpm,
  gridTicks,
  metronome,
  rangeEnabled,
  loopEnabled,
  isPlaying,
  isSynthesizing,
  showPhonemes,
  deckOpen,
  notepadOpen,
  auditionMode,
  aiSingerId,
  diffsingerBankId,
  diffsingerSpeaker,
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
  onOpenSettings,
}) => {
  const [exportOpen, setExportOpen] = useState(false);
  const [showMoreFormats, setShowMoreFormats] = useState(false);
  const [tracksOpen, setTracksOpen] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [voiceSearch, setVoiceSearch] = useState("");
  const currentLang: LyricLanguage = rules.lyric_language || "ja";
  const [voiceTab, setVoiceTab] = useState<LyricLanguage | "utau">(
    auditionMode === "utau" && loadedUtau ? "utau" : currentLang
  );
  const exportRef = useRef<HTMLDivElement | null>(null);
  const tracksRef = useRef<HTMLDivElement | null>(null);
  const rulesRef = useRef<HTMLDivElement | null>(null);
  const voiceRef = useRef<HTMLDivElement | null>(null);
  const bpmDragRef = useRef<{ startY: number; startBpm: number } | null>(null);

  useEffect(() => {
    if (auditionMode === "utau" && loadedUtau) {
      setVoiceTab("utau");
    } else {
      setVoiceTab(currentLang);
    }
  }, [currentLang, auditionMode, loadedUtau]);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (exportRef.current && !exportRef.current.contains(e.target as Node)) {
        setExportOpen(false);
        setShowMoreFormats(false);
      }
      if (tracksRef.current && !tracksRef.current.contains(e.target as Node)) setTracksOpen(false);
      if (rulesRef.current && !rulesRef.current.contains(e.target as Node)) setRulesOpen(false);
      if (voiceRef.current && !voiceRef.current.contains(e.target as Node)) setVoiceOpen(false);
    };
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, []);

  const activeAiSinger = builtinSingers.find((s) => s.id === aiSingerId) ?? builtinSingers[0] ?? null;
  const activeDiffSinger =
    diffsingerBankId
      ? installedDiffSingers.find((b) => b.id === diffsingerBankId) ?? null
      : null;

  const langShort = formatLangShort(currentLang);
  const activeVoiceLabel = useMemo(() => {
    if (auditionMode === "utau" && loadedUtau) {
      return `UTAU · ${loadedUtau.name}`;
    }
    if (auditionMode === "diffsinger" && activeDiffSinger) {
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
    auditionMode,
    loadedUtau,
    activeDiffSinger,
    currentLang,
    langShort,
    installedDiffSingers,
    activeAiSinger,
    builtinReady,
  ]);

  const tabDiffSingers = useMemo(() => {
    if (voiceTab === "utau") return [];
    const q = voiceSearch.trim().toLowerCase();
    return installedDiffSingers.filter((bank) => {
      if (!bankSupportsLanguage(bank.languages, voiceTab)) return false;
      if (!q) return true;
      return (
        bank.name.toLowerCase().includes(q) ||
        bank.id.toLowerCase().includes(q) ||
        (bank.author || "").toLowerCase().includes(q)
      );
    });
  }, [installedDiffSingers, voiceTab, voiceSearch]);

  const filteredBuiltinSingers = useMemo(() => {
    const q = voiceSearch.trim().toLowerCase();
    if (!q) return builtinSingers;
    return builtinSingers.filter(
      (sg) =>
        sg.name.toLowerCase().includes(q) ||
        sg.character.toLowerCase().includes(q) ||
        sg.style.toLowerCase().includes(q)
    );
  }, [builtinSingers, voiceSearch]);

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
                {ALL_EXPORT_ENGINES.map((eng) => {
                  const meta = ENGINE_META[eng];
                  return (
                    <button
                      key={eng}
                      className="export-tile"
                      style={{ "--tile-color": meta.accent } as React.CSSProperties}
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
                <button
                  className="export-tile"
                  style={{ "--tile-color": "#14b8a6" } as React.CSSProperties}
                  onClick={() => {
                    setExportOpen(false);
                    setShowMoreFormats(false);
                    onSaveKroll();
                  }}
                >
                  <span className="export-tile-badge">UTN</span>
                  <span className="export-tile-ext">.utatan</span>
                </button>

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
                      ? "循环试听标尺选定区间"
                      : "试听标尺选定区间"
                    : "从播放头开始试听整曲"
            }
            data-kbd={keymap["transport.playPause"] ? formatShortcutLabel(keymap["transport.playPause"]) : undefined}
            onClick={onTogglePlay}
          >
            {isPlaying ? <IconStop /> : <IconPlay />}
          </button>

          <button
            className={`icon-btn ${rangeEnabled ? "active" : ""}`}
            aria-label="Playback Range"
            data-tip={
              rangeEnabled
                ? "区间播放已开启（可拖动标尺左右定位标 L/R 自由调区，点击关闭限制）"
                : "当前整曲自由播放（点击开启可自由拖拽的区间播放限制）"
            }
            data-kbd={keymap["transport.toggleRange"] ? formatShortcutLabel(keymap["transport.toggleRange"]) : undefined}
            onClick={onToggleRange}
          >
            <IconRangeLock />
          </button>

          <button
            className={`icon-btn ${loopEnabled ? "active" : ""}`}
            aria-label="Loop Slot"
            data-tip={
              loopEnabled
                ? rangeEnabled
                  ? "区间循环已开启（点击改为单次播放）"
                  : "整曲循环已开启（点击改为单次播放）"
                : rangeEnabled
                  ? "单次播放区间（点击开启区间循环）"
                  : "单次播放整曲（点击开启循环播放）"
            }
            data-kbd={keymap["transport.toggleLoop"] ? formatShortcutLabel(keymap["transport.toggleLoop"]) : undefined}
            onClick={onToggleLoop}
          >
            <IconLoop />
          </button>

          <button
            className={`icon-btn ${metronome ? "active" : ""}`}
            aria-label="Metronome"
            data-tip="节拍器开关"
            data-kbd={keymap["transport.toggleMetronome"] ? formatShortcutLabel(keymap["transport.toggleMetronome"]) : undefined}
            onClick={onToggleMetronome}
          >
            <IconMetronome />
          </button>

          <span className="micro-sep" />

          <div className="popover-anchor" ref={voiceRef}>
            <button
              className={`icon-btn voice-trigger-btn ${voiceOpen ? "active" : ""}`}
              aria-label="Audition Voice"
              data-tip={`当前填词语言：${LYRIC_LANGUAGE_LABELS[currentLang]}，点击切换三语歌姬与声库中心`}
              onClick={() => {
                setVoiceOpen((v) => {
                  const next = !v;
                  if (next) {
                    setVoiceSearch("");
                    setVoiceTab(auditionMode === "utau" && loadedUtau ? "utau" : currentLang);
                  }
                  return next;
                });
              }}
            >
              <IconVoiceWave size={13} />
              <span className="micro-meta voice-crumb">{activeVoiceLabel}</span>
              {hasActiveDownloads && <span className="voice-dl-dot" />}
            </button>

            {voiceOpen && (
              <div className="glass-popover voice-popover">
                <div className="voice-mode-row">
                  {VOICE_LANG_TABS.map((tab) => (
                    <button
                      key={tab.id}
                      className={`rule-seg-btn ${voiceTab === tab.id ? "active" : ""}`}
                      onClick={() => {
                        setVoiceTab(tab.id);
                        setVoiceSearch("");
                        onSelectLyricLanguage(tab.id);
                      }}
                    >
                      {tab.label}
                    </button>
                  ))}
                  {loadedUtau && (
                    <button
                      className={`rule-seg-btn ${voiceTab === "utau" ? "active" : ""}`}
                      onClick={() => {
                        setVoiceTab("utau");
                        onSelectAuditionMode("utau");
                      }}
                    >
                      UTAU
                    </button>
                  )}
                </div>

                {voiceTab === "ja" && (
                  <>
                    <input
                      type="text"
                      className="voice-search-input"
                      placeholder="筛选日语歌姬..."
                      value={voiceSearch}
                      onChange={(e) => setVoiceSearch(e.target.value)}
                    />

                    <div className="voice-list">
                      {tabDiffSingers.length > 0 && (
                        <>
                          <div className="popover-caption voice-group-cap">
                            DiffSinger 多语歌姬（{tabDiffSingers.length}）
                          </div>
                          {tabDiffSingers.map((bank) => {
                            const isBankActive =
                              auditionMode === "diffsinger" && diffsingerBankId === bank.id;
                            return (
                              <div key={bank.id} className="voice-ds-wrap">
                                <button
                                  className={`voice-item ${isBankActive ? "active" : ""}`}
                                  onClick={() => {
                                    onSelectDiffSinger(
                                      bank.id,
                                      bank.speakers.length > 0 ? bank.speakers[0] : null,
                                      "ja"
                                    );
                                    setVoiceOpen(false);
                                  }}
                                >
                                  <span className="voice-item-name">{bank.name}</span>
                                  <span className="voice-item-badges">
                                    <LangBadgeGroup languages={bank.languages} compact />
                                  </span>
                                </button>
                                {isBankActive && bank.speakers.length > 1 && (
                                  <div className="voice-speaker-row">
                                    {bank.speakers.map((spk) => (
                                      <button
                                        key={spk}
                                        className={`voice-speaker-chip ${(diffsingerSpeaker || bank.speakers[0]) === spk ? "active" : ""}`}
                                        onClick={() => {
                                          onSelectDiffSinger(bank.id, spk, "ja");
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
                          })}
                        </>
                      )}

                      <div className="popover-caption voice-group-cap">
                        内置 VOICEVOX 歌姬（{builtinReady ? `${builtinSingers.length} 音色就绪` : "模型预热中..."}）
                      </div>
                      {filteredBuiltinSingers.map((sg) => {
                        const isActive = auditionMode === "ai" && sg.id === aiSingerId;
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
                    </div>
                  </>
                )}

                {(voiceTab === "zh" || voiceTab === "en") && (
                  <div className="voice-list">
                    {tabDiffSingers.length > 0 ? (
                      <>
                        <div className="popover-caption voice-group-cap">
                          已安装{voiceTab === "zh" ? "中文" : "英语"}歌姬（{tabDiffSingers.length}）
                        </div>
                        {tabDiffSingers.map((bank) => {
                          const isBankActive =
                            auditionMode === "diffsinger" && diffsingerBankId === bank.id;
                          return (
                            <div key={bank.id} className="voice-ds-wrap">
                              <button
                                className={`voice-item ${isBankActive ? "active" : ""}`}
                                onClick={() => {
                                  onSelectDiffSinger(
                                    bank.id,
                                    bank.speakers.length > 0 ? bank.speakers[0] : null,
                                    voiceTab
                                  );
                                  setVoiceOpen(false);
                                }}
                              >
                                <span className="voice-item-name">{bank.name}</span>
                                <span className="voice-item-badges">
                                  <LangBadgeGroup languages={bank.languages} compact />
                                </span>
                              </button>
                              {isBankActive && bank.speakers.length > 1 && (
                                <div className="voice-speaker-row">
                                  {bank.speakers.map((spk) => (
                                    <button
                                      key={spk}
                                      className={`voice-speaker-chip ${(diffsingerSpeaker || bank.speakers[0]) === spk ? "active" : ""}`}
                                      onClick={() => {
                                        onSelectDiffSinger(bank.id, spk, voiceTab);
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
                        })}
                      </>
                    ) : (
                      <div className="voice-empty-guide">
                        <div className="voice-empty-title">
                          尚未下载{voiceTab === "zh" ? "中文" : "英语"} AI 歌姬
                        </div>
                        <div className="voice-empty-desc">
                          {voiceTab === "zh"
                            ? "当前已切换至中文歌词识别与拼音对齐；可前往声库中心按需勾选下载绮萱、Alemon、CHiAKi、苡柠、Ria 等中文开源歌姬。"
                            : "当前已切换至英语音节拆词与 ARPABET 音素对齐；可前往声库中心按需勾选下载 TIGER、Canary、Nishiren Gard、Pururu、Apollo 等英语开源歌姬。"}
                        </div>
                        <button
                          className="action-pill accent voice-guide-cta"
                          onClick={() => {
                            setVoiceOpen(false);
                            onOpenVoicebankHub(voiceTab);
                          }}
                        >
                          <IconDownload size={12} />
                          <span>打开声库中心（{voiceTab === "zh" ? "中文" : "英语"}）</span>
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {voiceTab === "utau" && loadedUtau && (
                  <div className="voice-list">
                    <div className="popover-caption voice-group-cap">本地 UTAU 声库</div>
                    <button
                      className={`voice-item ${auditionMode === "utau" ? "active" : ""}`}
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
                  </div>
                )}

                <div className="voice-popover-footer">
                  <button
                    className="voice-hub-entry-btn"
                    onClick={() => {
                      setVoiceOpen(false);
                      onOpenVoicebankHub(voiceTab === "utau" ? "all" : voiceTab);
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

        <div className="glass-capsule" aria-label="Target Engine" data-tip="切换目标虚拟歌姬引擎与发音规则">
          {PRIMARY_ENGINES.map((eng) => {
            const meta = ENGINE_META[eng];
            const isAct = rules.target_engine === eng;
            return (
              <button
                key={eng}
                className={`engine-pill ${isAct ? "active" : ""}`}
                style={{ "--pill-color": meta.accent } as React.CSSProperties}
                onClick={() => onEngineChange(eng)}
              >
                <span className="engine-dot" />
                <span>{meta.badge}</span>
              </button>
            );
          })}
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
