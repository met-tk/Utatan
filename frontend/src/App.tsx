import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  alignSlotsApi,
  buildClipboardApi,
  bulkFillSlotsApi,
  cancelUpdateApi,
  checkUpdatesApi,
  detectStructureApi,
  downloadUpdateApi,
  exportProjectApi,
  externalHandoffApi,
  fetchDemoProject,
  getBuiltinSingerStatusApi,
  getUpdateStatusApi,
  importProjectFile,
  isDesktopShell,
  loadUtauVoicebankApi,
  openProjectByPath,
  openUpdateReleaseApi,
  renderBuiltinSingerWavApi,
  renderUtauWavApi,
  saveInPlaceApi,
  saveKrollApi,
  triggerDownload,
} from "./api";
import { audioEngine } from "./audio/synth";
import { PianoRoll } from "./canvas/PianoRoll";
import {
  IconGlue,
  IconImport,
  IconPen,
  IconPointer,
  IconRedo,
  IconScissors,
  IconSlotSlice,
  IconSpotlight,
  IconUndo,
  IconVelocity,
  IconZoomIn,
  IconZoomOut,
} from "./components/Icons";
import { MicroHeader, type FlashKey } from "./components/MicroHeader";
import { SettingsModal } from "./components/SettingsModal";
import { SlotDeck } from "./components/SlotDeck";
import { StudioTooltip } from "./components/StudioTooltip";
import { isUpdateBusy, UpdateDialog } from "./components/UpdateDialog";
import {
  DEFAULT_STUDIO_SETTINGS,
  ENGINE_META,
  SECTION_COLORS,
  THEME_PALETTES,
  type AuditionMode,
  type BuiltinSingerStatus,
  type EditTool,
  type EngineType,
  type KanaProject,
  type LoadedVoicebankInfo,
  type MoraUnit,
  type NoteItem,
  type PhraseSlot,
  type SectionItem,
  type StructuredAlignmentReport,
  type StudioSettings,
  type TrackItem,
  type UpdateState,
  type VocalRulesConfig,
} from "./types";

const GRID_STEPS = [480, 240, 120, 60, 0];
const MAX_HISTORY = 60;
const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
const SETTINGS_STORAGE_KEY = "utatan_settings_v1";

function loadPersistedSettings(): StudioSettings {
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return DEFAULT_STUDIO_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<Omit<StudioSettings, "auditionMode">> & {
      auditionMode?: string;
    };
    const migratedMode: AuditionMode =
      parsed.auditionMode === "voicevox"
        ? "ai"
        : parsed.auditionMode &&
            ["ai", "hybrid", "vocal", "piano", "utau"].includes(parsed.auditionMode)
          ? (parsed.auditionMode as AuditionMode)
          : DEFAULT_STUDIO_SETTINGS.auditionMode;
    return {
      ...DEFAULT_STUDIO_SETTINGS,
      ...parsed,
      auditionMode: migratedMode,
      theme: parsed.theme && parsed.theme in THEME_PALETTES ? parsed.theme : DEFAULT_STUDIO_SETTINGS.theme,
    };
  } catch {
    return DEFAULT_STUDIO_SETTINGS;
  }
}

function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) return `rgba(45, 212, 191, ${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/** Deepen bright neon studio accents into crisp jewel tones on light daylight themes for WCAG AA contrast. */
function adaptAccentForLight(hex: string): string {
  const presets: Record<string, string> = {
    "#2DD4BF": "#0D9488",
    "#38BDF8": "#0284C7",
    "#A78BFA": "#7C3AED",
    "#34D399": "#059669",
    "#C084FC": "#9333EA",
    "#60A5FA": "#2563EB",
    "#818CF8": "#4F46E5",
    "#FB7185": "#E11D48",
    "#F472B6": "#DB2777",
    "#F59E0B": "#D97706",
    "#FBBF24": "#B45309",
    "#94A3B8": "#475569",
  };
  const upper = hex.toUpperCase();
  if (presets[upper]) return presets[upper];
  const clean = upper.replace("#", "");
  if (clean.length !== 6) return "#0D9488";
  const r = Math.max(0, Math.round(parseInt(clean.slice(0, 2), 16) * 0.72));
  const g = Math.max(0, Math.round(parseInt(clean.slice(2, 4), 16) * 0.72));
  const b = Math.max(0, Math.round(parseInt(clean.slice(4, 6), 16) * 0.72));
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`;
}

function cloneTrack(t: TrackItem): TrackItem {
  return JSON.parse(JSON.stringify(t)) as TrackItem;
}

export const App: React.FC = () => {
  const [project, setProject] = useState<KanaProject | null>(null);
  const [report, setReport] = useState<StructuredAlignmentReport | null>(null);
  const [activeSlotId, setActiveSlotId] = useState<string | null>(null);
  const [tool, setTool] = useState<EditTool>("select");
  const [gridTicks, setGridTicks] = useState<number>(240);
  const [zoomX, setZoomX] = useState<number>(1.0);
  const [rowHeight, setRowHeight] = useState<number>(23);
  const [metronome, setMetronome] = useState<boolean>(false);
  const [rangeEnabled, setRangeEnabled] = useState<boolean>(false);
  const [customRange, setCustomRange] = useState<{ start: number; end: number } | null>(null);
  const [loopEnabled, setLoopEnabled] = useState<boolean>(false);
  const [showPhonemes, setShowPhonemes] = useState<boolean>(true);
  const [showVelocity, setShowVelocity] = useState<boolean>(false);
  const [spotlight, setSpotlight] = useState<boolean>(false);
  const [deckOpen, setDeckOpen] = useState<boolean>(true);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playheadTick, setPlayheadTick] = useState<number>(0);
  const [selectedNoteIds, setSelectedNoteIds] = useState<Set<string>>(new Set());
  const [hoveredMoraId, setHoveredMoraId] = useState<string | null>(null);
  const [hoveredNoteMoraId, setHoveredNoteMoraId] = useState<string | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState<boolean>(false);
  const [flash, setFlash] = useState<{ key: FlashKey; ok: boolean } | null>(null);
  const [focusTickTrigger, setFocusTickTrigger] = useState<{ tick: number; seq: number } | null>(null);

  // Studio appearance, embedded AI voicebank & GitHub auto-update state
  const [settings, setSettings] = useState<StudioSettings>(() => loadPersistedSettings());
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [builtinStatus, setBuiltinStatus] = useState<BuiltinSingerStatus | null>(null);
  const [updateState, setUpdateState] = useState<UpdateState | null>(null);
  const [updateDialogOpen, setUpdateDialogOpen] = useState<boolean>(false);
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);
  const [loadedUtau, setLoadedUtau] = useState<LoadedVoicebankInfo | null>(null);
  const [backingName, setBackingName] = useState<string | null>(null);

  const [undoStack, setUndoStack] = useState<TrackItem[]>([]);
  const [redoStack, setRedoStack] = useState<TrackItem[]>([]);

  const copiedNotesRef = useRef<NoteItem[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const alignSeqRef = useRef<number>(0);
  const playSeqRef = useRef<number>(0);
  const dragPreviewTimerRef = useRef<number | null>(null);

  const triggerFlash = useCallback((key: FlashKey, ok = true) => {
    setFlash({ key, ok });
    window.setTimeout(() => {
      setFlash((cur) => (cur?.key === key ? null : cur));
    }, 1100);
  }, []);

  const activeTrack: TrackItem | null = useMemo(() => {
    if (!project || project.tracks.length === 0) return null;
    const idx = Math.max(0, Math.min(project.active_track_index, project.tracks.length - 1));
    return project.tracks[idx];
  }, [project]);

  const activeSlot: PhraseSlot | null = useMemo(() => {
    if (!activeTrack || !activeSlotId) return null;
    return activeTrack.slots.find((s) => s.id === activeSlotId) ?? null;
  }, [activeTrack, activeSlotId]);

  const themePalette = useMemo(
    () => THEME_PALETTES[settings.theme] ?? THEME_PALETTES.obsidian,
    [settings.theme]
  );

  const baseEngineMeta = useMemo(
    () => ENGINE_META[project?.rules.target_engine ?? "v4"],
    [project?.rules.target_engine]
  );

  const engineMeta = useMemo(() => {
    const rawAccent = settings.accentMode === "custom" ? settings.customAccent : baseEngineMeta.accent;
    const effectiveAccent = themePalette.isLight ? adaptAccentForLight(rawAccent) : rawAccent;
    return {
      ...baseEngineMeta,
      accent: effectiveAccent,
      accentSoft: hexToRgba(effectiveAccent, themePalette.isLight ? 0.13 : 0.14),
      glow: hexToRgba(effectiveAccent, themePalette.isLight ? 0.28 : 0.42),
    };
  }, [baseEngineMeta, settings.accentMode, settings.customAccent, themePalette.isLight]);

  // Persist user studio settings
  useEffect(() => {
    try {
      window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
    } catch {
      // Ignore quota errors
    }
  }, [settings]);

  // Sync studio theme palette & accent variables dynamically
  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-theme-mode", themePalette.isLight ? "light" : "dark");
    root.style.setProperty("--bg-void", themePalette.voidBg);
    root.style.setProperty("--bg-canvas", themePalette.canvasBg);
    root.style.setProperty("--bg-rail", themePalette.railBg);
    root.style.setProperty("--bg-deck", themePalette.deckBg);
    root.style.setProperty("--bg-header", themePalette.headerBg);
    root.style.setProperty("--accent", engineMeta.accent);
    root.style.setProperty("--accent-soft", engineMeta.accentSoft);
    root.style.setProperty("--accent-glow", engineMeta.glow);
  }, [engineMeta, themePalette]);

  // Structured per-slot lyric alignment
  const runSlotAlignment = useCallback(
    async (track: TrackItem, rules: VocalRulesConfig, trackIdx: number) => {
      const seq = ++alignSeqRef.current;
      try {
        const res = await alignSlotsApi({
          notes: track.notes,
          sections: track.sections,
          slots: track.slots,
          rules,
        });
        if (seq !== alignSeqRef.current) return;
        setReport(res);
        setProject((prev) => {
          if (!prev || trackIdx >= prev.tracks.length) return prev;
          const nextTracks = prev.tracks.map((t, i) =>
            i === trackIdx
              ? { ...t, notes: res.notes, sections: res.sections, slots: res.slots }
              : t
          );
          return { ...prev, tracks: nextTracks };
        });
      } catch {
        // Retain current state gracefully
      }
    },
    []
  );

  const applyLoadedProject = useCallback(
    async (proj: KanaProject, showImportFlash = false) => {
      audioEngine.stop();
      setIsPlaying(false);
      setProject(proj);
      setUndoStack([]);
      setRedoStack([]);
      setSelectedNoteIds(new Set());
      setPlayheadTick(0);
      setCustomRange(null);
      setRangeEnabled(false);
      if (showImportFlash) triggerFlash("import", true);

      const trk = proj.tracks[0];
      if (trk) {
        setActiveSlotId(trk.slots[0]?.id ?? null);
        await runSlotAlignment(trk, proj.rules, 0);
      } else {
        setActiveSlotId(null);
      }
    },
    [runSlotAlignment, triggerFlash]
  );

  const loadDemo = useCallback(async () => {
    try {
      const proj = await fetchDemoProject();
      await applyLoadedProject(proj, false);
    } catch {
      // Backend still starting
    }
  }, [applyLoadedProject]);

  useEffect(() => {
    void loadDemo();
    let cancelled = false;
    void getBuiltinSingerStatusApi()
      .then((st) => {
        if (cancelled) return;
        setBuiltinStatus(st);
        if (st.ready && st.singers.length > 0) {
          setSettings((prev) => ({
            ...prev,
            aiSingerId: st.singers.some((s) => s.id === prev.aiSingerId)
              ? prev.aiSingerId
              : st.default_singer_id,
          }));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setBuiltinStatus({
            ready: false,
            default_singer_id: 6000,
            lead_in_frames: 15,
            frame_rate: 93.75,
            error: "内置 AI 歌声引擎暂不可用",
            singers: [],
          });
        }
      });
    return () => {
      cancelled = true;
      audioEngine.stop();
    };
  }, [loadDemo]);

  // Dual-channel GitHub auto-update status, 6-hour scheduled check, and download progress polling
  const handleCheckUpdates = useCallback(
    async (interactive = true) => {
      try {
        const next = await checkUpdatesApi(settings.useUpdateMirrors);
        setUpdateState(next);
        if (next.update) {
          if (interactive || settings.ignoredUpdateVersion !== next.update.version) {
            setUpdateDialogOpen(true);
          }
        }
      } catch {
        // Handled cleanly in backend state
      }
    },
    [settings.useUpdateMirrors, settings.ignoredUpdateVersion]
  );

  useEffect(() => {
    void getUpdateStatusApi()
      .then((st) => setUpdateState(st))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!settings.autoCheckUpdates) return;
    const bootTimer = window.setTimeout(() => {
      void handleCheckUpdates(false);
    }, 3500);
    const interval = window.setInterval(() => {
      void handleCheckUpdates(false);
    }, 6 * 60 * 60 * 1000);
    return () => {
      window.clearTimeout(bootTimer);
      window.clearInterval(interval);
    };
  }, [settings.autoCheckUpdates, handleCheckUpdates]);

  useEffect(() => {
    if (!isUpdateBusy(updateState?.phase)) return;
    const poll = window.setInterval(() => {
      void getUpdateStatusApi()
        .then((st) => setUpdateState(st))
        .catch(() => {});
    }, 400);
    return () => window.clearInterval(poll);
  }, [updateState?.phase]);

  // Mutate active track with full undo snapshot + real-time structured alignment
  const mutateTrack = useCallback(
    (updater: (track: TrackItem) => TrackItem, reAlign = true) => {
      if (!project || !activeTrack) return;
      const trackIdx = project.active_track_index;
      setUndoStack((prev) => [...prev.slice(-(MAX_HISTORY - 1)), cloneTrack(activeTrack)]);
      setRedoStack([]);

      const updated = updater(cloneTrack(activeTrack));
      const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? updated : t));
      const nextProj: KanaProject = { ...project, tracks: nextTracks };
      setProject(nextProj);
      if (reAlign) {
        void runSlotAlignment(updated, nextProj.rules, trackIdx);
      }
    },
    [project, activeTrack, runSlotAlignment]
  );

  // Undo / Redo
  const handleUndo = useCallback(() => {
    if (!project || !activeTrack || undoStack.length === 0) return;
    const prevSnapshot = undoStack[undoStack.length - 1];
    const trackIdx = project.active_track_index;
    setUndoStack((s) => s.slice(0, -1));
    setRedoStack((s) => [...s, cloneTrack(activeTrack)]);
    const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? prevSnapshot : t));
    setProject({ ...project, tracks: nextTracks });
    void runSlotAlignment(prevSnapshot, project.rules, trackIdx);
  }, [project, activeTrack, undoStack, runSlotAlignment]);

  const handleRedo = useCallback(() => {
    if (!project || !activeTrack || redoStack.length === 0) return;
    const nextSnapshot = redoStack[redoStack.length - 1];
    const trackIdx = project.active_track_index;
    setRedoStack((s) => s.slice(0, -1));
    setUndoStack((s) => [...s, cloneTrack(activeTrack)]);
    const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? nextSnapshot : t));
    setProject({ ...project, tracks: nextTracks });
    void runSlotAlignment(nextSnapshot, project.rules, trackIdx);
  }, [project, activeTrack, redoStack, runSlotAlignment]);

  // Target engine switching
  const handleEngineChange = useCallback(
    (engine: EngineType) => {
      if (!project || !activeTrack) return;
      const nextRules: VocalRulesConfig = {
        ...project.rules,
        target_engine: engine,
        sokuon_strategy:
          engine === "cevio" || engine === "synthv" || engine === "voisona"
            ? "native"
            : "shorten_prev",
      };
      setProject({ ...project, rules: nextRules });
      void runSlotAlignment(activeTrack, nextRules, project.active_track_index);
    },
    [project, activeTrack, runSlotAlignment]
  );

  const handleRulesChange = useCallback(
    (nextRules: VocalRulesConfig) => {
      if (!project || !activeTrack) return;
      setProject({ ...project, rules: nextRules });
      void runSlotAlignment(activeTrack, nextRules, project.active_track_index);
    },
    [project, activeTrack, runSlotAlignment]
  );

  // Active playback range (only active when user enables the Range switch)
  const activePlayRange = useMemo(() => {
    if (!rangeEnabled) return null;
    if (customRange && customRange.end > customRange.start) return customRange;
    if (activeSlot) {
      return {
        start: activeSlot.start_tick,
        end: Math.max(activeSlot.end_tick, activeSlot.start_tick + 480),
      };
    }
    return null;
  }, [rangeEnabled, customRange, activeSlot]);

  // Sing a clicked/dragged lyric note with the real active voicebank (AI singer / UTAU)
  const handlePreviewNote = useCallback(
    (note: NoteItem, overridePitch?: number, immediate = true) => {
      if (dragPreviewTimerRef.current !== null) {
        window.clearTimeout(dragPreviewTimerRef.current);
        dragPreviewTimerRef.current = null;
      }

      const pitch = overridePitch ?? note.key_number;
      const velNorm = Math.max(0.2, Math.min(1, (note.velocity || 86) / 127));
      const rawLyric = (note.custom_lyric || note.lyric || "").trim();
      const hasLyric = Boolean(rawLyric) && !note.is_skipped;

      // Resolve head lyric when clicking a slur continuation note ("-" / "ー")
      let previewNotes: NoteItem[] = [
        {
          ...note,
          start_pos: 0,
          length: 320,
          key_number: pitch,
          is_slur: false,
          is_skipped: false,
        },
      ];
      let cacheLyric = rawLyric;
      if (hasLyric && (note.is_slur || rawLyric === "-" || rawLyric === "ー") && activeTrack) {
        const idx = activeTrack.notes.findIndex((n) => n.id === note.id);
        let headLyric = "あ";
        for (let k = idx - 1; k >= 0; k--) {
          const cand = activeTrack.notes[k];
          const candLyr = (cand.custom_lyric || cand.lyric || "").trim();
          if (!cand.is_slur && candLyr && candLyr !== "-" && candLyr !== "ー") {
            headLyric = candLyr;
            break;
          }
        }
        cacheLyric = `slur:${headLyric}`;
        previewNotes = [
          {
            ...note,
            start_pos: 0,
            length: 320,
            key_number: pitch,
            lyric: headLyric,
            custom_lyric: null,
            is_slur: false,
            is_skipped: false,
          },
        ];
      }

      const run = () => {
        if (hasLyric && settings.auditionMode === "ai" && builtinStatus?.ready) {
          const leadFrames = builtinStatus.lead_in_frames ?? 15;
          const frameRate = builtinStatus.frame_rate ?? 93.75;
          const trimSec = Math.max(0, leadFrames / frameRate - 0.015);
          void audioEngine.triggerRenderedNotePreview({
            cacheKey: `ai:${settings.aiSingerId}:${pitch}:${cacheLyric}`,
            trimStartSec: trimSec,
            velocityNorm: velNorm,
            fallbackMidi: pitch,
            fallbackLyric: rawLyric,
            fetchWav: () =>
              renderBuiltinSingerWavApi({
                singer_id: settings.aiSingerId,
                notes: previewNotes,
                tempos: [{ position: 0, bpm: 120 }],
                ticks_per_beat: 480,
              }),
          });
          return;
        }

        if (hasLyric && settings.auditionMode === "utau" && loadedUtau) {
          void audioEngine.triggerRenderedNotePreview({
            cacheKey: `utau:${loadedUtau.voicebank_id}:${pitch}:${cacheLyric}`,
            trimStartSec: 0,
            velocityNorm: velNorm,
            fallbackMidi: pitch,
            fallbackLyric: rawLyric,
            fetchWav: () =>
              renderUtauWavApi({
                voicebank_id: loadedUtau.voicebank_id,
                notes: previewNotes,
                tempos: [{ position: 0, bpm: 120 }],
                ticks_per_beat: 480,
              }),
          });
          return;
        }

        audioEngine.triggerPreview(
          pitch,
          0.24,
          velNorm,
          hasLyric ? settings.auditionMode : "piano",
          rawLyric || "あ"
        );
      };

      if (immediate) {
        run();
      } else {
        dragPreviewTimerRef.current = window.setTimeout(run, 55);
      }
    },
    [
      activeTrack,
      settings.auditionMode,
      settings.aiSingerId,
      builtinStatus?.ready,
      builtinStatus?.lead_in_frames,
      builtinStatus?.frame_rate,
      loadedUtau,
    ]
  );

  const handlePreviewKeyboardKey = useCallback(
    (pitch: number) => {
      const vowelNote: NoteItem = {
        id: "__kbd_preview__",
        start_pos: 0,
        length: 320,
        key_number: pitch,
        velocity: 96,
        lyric: "あ",
        phoneme: null,
        custom_lyric: null,
        custom_phoneme: null,
        is_slur: false,
        is_sokuon_trimmed: false,
        is_skipped: false,
        locked: false,
        slot_id: null,
        token_id: null,
        mora_id: null,
        surface: null,
        reading_candidates: [],
        source_track_index: null,
        source_part_index: null,
        source_note_index: null,
        original_length: 320,
      };
      if (settings.auditionMode === "ai" && builtinStatus?.ready) {
        handlePreviewNote(vowelNote, pitch, true);
        return;
      }
      if (settings.auditionMode === "utau" && loadedUtau) {
        handlePreviewNote(vowelNote, pitch, true);
        return;
      }
      // Always sing default Japanese vowel "あ" (never electronic piano beep) on keyboard click
      audioEngine.triggerPreview(pitch, 0.28, 0.84, "vocal", "あ");
    },
    [settings.auditionMode, builtinStatus?.ready, loadedUtau, handlePreviewNote]
  );

  // Playback control (in-process embedded AI singer, built-in formant vocal, piano, UTAU WAV & synced backing track)
  const startAudition = useCallback(
    async (
      fromTick: number,
      overrideRange?: { start: number; end: number } | null,
      overrideLoop?: boolean
    ) => {
      if (!project || !activeTrack) return;
      const mySeq = ++playSeqRef.current;
      audioEngine.stop();
      setIsPlaying(true);

      const range = overrideRange !== undefined ? overrideRange : activePlayRange;
      const shouldLoop = overrideLoop !== undefined ? overrideLoop : loopEnabled;
      const effectiveStart =
        range && range.end > range.start
          ? fromTick >= range.start && fromTick < range.end
            ? fromTick
            : range.start
          : fromTick;
      const effectiveEnd = range && range.end > range.start ? range.end : Number.POSITIVE_INFINITY;

      let effectiveMode: AuditionMode = settings.auditionMode;
      let renderedWavBuffer: ArrayBuffer | null = null;
      let renderedStartTick: number | undefined;

      const slice = activeTrack.notes
        .filter(
          (n) =>
            !n.is_skipped &&
            n.length > 0 &&
            n.start_pos + n.length > effectiveStart &&
            n.start_pos < effectiveEnd
        )
        .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);

      if (effectiveMode === "ai") {
        if (slice.length > 0) {
          setIsSynthesizing(true);
          try {
            renderedWavBuffer = await renderBuiltinSingerWavApi({
              singer_id: settings.aiSingerId,
              notes: slice,
              tempos: project.tempos,
              ticks_per_beat: project.ticks_per_beat,
            });
            const bpm = project.tempos[0]?.bpm || 120;
            const secPerTick = 60 / (bpm * (project.ticks_per_beat || 480));
            const leadFrames = builtinStatus?.lead_in_frames ?? 15;
            const frameRate = builtinStatus?.frame_rate ?? 93.75;
            renderedStartTick = slice[0].start_pos - (leadFrames / frameRate) / secPerTick;
          } catch {
            effectiveMode = "hybrid";
          } finally {
            if (playSeqRef.current === mySeq) setIsSynthesizing(false);
          }
        } else {
          effectiveMode = "hybrid";
        }
      } else if (effectiveMode === "utau") {
        if (loadedUtau && slice.length > 0) {
          setIsSynthesizing(true);
          try {
            renderedWavBuffer = await renderUtauWavApi({
              voicebank_id: loadedUtau.voicebank_id,
              notes: slice,
              tempos: project.tempos,
              ticks_per_beat: project.ticks_per_beat,
            });
            renderedStartTick = slice[0].start_pos;
          } catch {
            effectiveMode = "hybrid";
          } finally {
            if (playSeqRef.current === mySeq) setIsSynthesizing(false);
          }
        } else {
          effectiveMode = "hybrid";
        }
      }

      // Guard against Stop or a newer play trigger arriving while async synthesis was running
      if (playSeqRef.current !== mySeq) return;

      await audioEngine.startPlayback({
        notes: activeTrack.notes,
        tempos: project.tempos,
        ticksPerBeat: project.ticks_per_beat,
        fromTick,
        playRange: range,
        loop: shouldLoop,
        metronome,
        mode: effectiveMode,
        backingVolume: settings.backingVolume,
        renderedWavBuffer,
        renderedStartTick,
        onTick: (tick) => setPlayheadTick(tick),
        onEnded: () => setIsPlaying(false),
      });
    },
    [
      project,
      activeTrack,
      activePlayRange,
      loopEnabled,
      metronome,
      settings.auditionMode,
      settings.backingVolume,
      settings.aiSingerId,
      builtinStatus?.lead_in_frames,
      builtinStatus?.frame_rate,
      loadedUtau,
    ]
  );

  const handleTogglePlay = useCallback(() => {
    if (isPlaying) {
      playSeqRef.current++;
      setIsSynthesizing(false);
      audioEngine.stop();
      setIsPlaying(false);
      return;
    }
    if (activePlayRange) {
      const startAt =
        playheadTick >= activePlayRange.start && playheadTick < activePlayRange.end
          ? playheadTick
          : activePlayRange.start;
      void startAudition(startAt, activePlayRange, loopEnabled);
      return;
    }
    const maxNoteEnd =
      activeTrack?.notes.reduce((acc, n) => Math.max(acc, n.start_pos + n.length), 0) ?? 0;
    const startAt = playheadTick >= maxNoteEnd && maxNoteEnd > 0 ? 0 : playheadTick;
    if (startAt !== playheadTick) setPlayheadTick(startAt);
    void startAudition(startAt, null, loopEnabled);
  }, [isPlaying, activePlayRange, loopEnabled, playheadTick, activeTrack, startAudition]);

  const handleToggleRange = useCallback(() => {
    if (rangeEnabled) {
      setRangeEnabled(false);
      return;
    }
    if (!customRange) {
      const seedSlot = activeSlot ?? activeTrack?.slots[0] ?? null;
      if (seedSlot) {
        setCustomRange({
          start: seedSlot.start_tick,
          end: Math.max(seedSlot.end_tick, seedSlot.start_tick + 480),
        });
      } else {
        setCustomRange({ start: 0, end: 1920 });
      }
    }
    setRangeEnabled(true);
  }, [rangeEnabled, customRange, activeSlot, activeTrack]);

  const handleChangePlayRange = useCallback(
    (nextRange: { start: number; end: number }, enableRange = true) => {
      if (nextRange.end <= nextRange.start) return;
      setCustomRange(nextRange);
      if (enableRange) setRangeEnabled(true);
    },
    []
  );

  const handlePlaySlotLoop = useCallback(
    (slot: PhraseSlot) => {
      setActiveSlotId(slot.id);
      const range = { start: slot.start_tick, end: Math.max(slot.end_tick, slot.start_tick + 480) };
      setCustomRange(range);
      setRangeEnabled(true);
      setLoopEnabled(true);
      setPlayheadTick(range.start);
      void startAudition(range.start, range, true);
    },
    [startAudition]
  );

  const handlePickUtauFolder = useCallback(async () => {
    if (!window.pywebview?.api?.pick_voicebank_dir) return;
    const dir = await window.pywebview.api.pick_voicebank_dir();
    if (!dir) return;
    try {
      const info = await loadUtauVoicebankApi(dir);
      setLoadedUtau(info);
      setSettings((prev) => ({ ...prev, auditionMode: "utau" }));
    } catch {
      // Invalid or unreadable voicebank directory
    }
  }, []);

  const handleLoadBackingFile = useCallback(async (file: File) => {
    try {
      const name = await audioEngine.loadBackingAudio(file);
      setBackingName(name);
    } catch {
      // Unsupported audio format
    }
  }, []);

  const handleClearBacking = useCallback(() => {
    audioEngine.clearBackingAudio();
    setBackingName(null);
  }, []);

  const handleExternalHandoff = useCallback(async () => {
    if (!project) return;
    try {
      await externalHandoffApi({
        project,
        target_engine: project.rules.target_engine,
        slot_id: loopEnabled && activeSlotId ? activeSlotId : null,
        launch_app: true,
      });
      triggerFlash("handoff", true);
    } catch {
      triggerFlash("handoff", false);
    }
  }, [project, loopEnabled, activeSlotId, triggerFlash]);

  // Slot & section editing actions
  const handleSelectSlot = useCallback(
    (slotId: string | null, scrollRoll = false) => {
      setActiveSlotId(slotId);
      if (scrollRoll && slotId && activeTrack) {
        const sl = activeTrack.slots.find((s) => s.id === slotId);
        if (sl) {
          setFocusTickTrigger((prev) => ({ tick: sl.start_tick, seq: (prev?.seq ?? 0) + 1 }));
        }
      }
    },
    [activeTrack]
  );

  const handleAutoDetectStructure = useCallback(async () => {
    if (!project || !activeTrack) return;
    try {
      const res = await detectStructureApi({
        notes: activeTrack.notes,
        phrase_gap_ticks: 360,
        section_gap_ticks: 1200,
        preserve_lyrics: true,
      });
      mutateTrack((t) => ({ ...t, sections: res.sections, slots: res.slots }));
      setActiveSlotId(res.slots[0]?.id ?? null);
    } catch {
      // Ignore
    }
  }, [project, activeTrack, mutateTrack]);

  const handleAddSection = useCallback(() => {
    if (!activeTrack) return;
    const maxEnd = Math.max(
      ...activeTrack.sections.map((s) => s.end_tick),
      ...activeTrack.notes.map((n) => n.start_pos + n.length),
      1920
    );
    const nextIdx = activeTrack.sections.length;
    const newSec: SectionItem = {
      id: `sec_${Date.now().toString(36)}`,
      index: nextIdx,
      label: ROMAN[nextIdx] ?? `S${nextIdx + 1}`,
      color: SECTION_COLORS[nextIdx % SECTION_COLORS.length],
      start_tick: maxEnd + 480,
      end_tick: maxEnd + 480 + 1920,
    };
    const newSlot: PhraseSlot = {
      id: `slot_${Date.now().toString(36)}`,
      section_id: newSec.id,
      index: activeTrack.slots.length,
      start_tick: newSec.start_tick,
      end_tick: newSec.end_tick,
      lyric_text: "",
      slur_spans: {},
      reading_overrides: {},
    };
    mutateTrack((t) => ({
      ...t,
      sections: [...t.sections, newSec],
      slots: [...t.slots, newSlot],
    }));
    setActiveSlotId(newSlot.id);
    setFocusTickTrigger((prev) => ({ tick: newSlot.start_tick, seq: (prev?.seq ?? 0) + 1 }));
  }, [activeTrack, mutateTrack]);

  const handleAddSlotInSection = useCallback(
    (sectionId: string) => {
      if (!activeTrack) return;
      const sec = activeTrack.sections.find((s) => s.id === sectionId);
      const secSlots = activeTrack.slots.filter((sl) => sl.section_id === sectionId);
      const lastEnd = secSlots.length
        ? Math.max(...secSlots.map((s) => s.end_tick))
        : (sec?.start_tick ?? 480);
      const startTick = lastEnd + 240;
      const endTick = startTick + 1440;
      const newSlot: PhraseSlot = {
        id: `slot_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        section_id: sectionId,
        index: activeTrack.slots.length,
        start_tick: startTick,
        end_tick: endTick,
        lyric_text: "",
        slur_spans: {},
        reading_overrides: {},
      };
      mutateTrack((t) => ({
        ...t,
        sections: t.sections.map((s) =>
          s.id === sectionId ? { ...s, end_tick: Math.max(s.end_tick, endTick) } : s
        ),
        slots: [...t.slots, newSlot],
      }));
      setActiveSlotId(newSlot.id);
      setFocusTickTrigger((prev) => ({ tick: newSlot.start_tick, seq: (prev?.seq ?? 0) + 1 }));
    },
    [activeTrack, mutateTrack]
  );

  const handleSplitSlotAtTick = useCallback(
    (slotId: string, tick: number) => {
      if (!activeTrack) return;
      const sl = activeTrack.slots.find((s) => s.id === slotId);
      if (!sl || tick <= sl.start_tick + 60 || tick >= sl.end_tick - 60) return;
      const leftSlot: PhraseSlot = { ...sl, end_tick: tick };
      const rightSlot: PhraseSlot = {
        id: `slot_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        section_id: sl.section_id,
        index: sl.index + 1,
        start_tick: tick,
        end_tick: sl.end_tick,
        lyric_text: "",
        slur_spans: {},
        reading_overrides: {},
      };
      mutateTrack((t) => ({
        ...t,
        slots: t.slots.flatMap((item) => (item.id === slotId ? [leftSlot, rightSlot] : [item])),
      }));
      setActiveSlotId(rightSlot.id);
    },
    [activeTrack, mutateTrack]
  );

  const handleMergeSlotWithNext = useCallback(
    (slotId: string) => {
      if (!activeTrack) return;
      const ordered = [...activeTrack.slots].sort((a, b) => a.start_tick - b.start_tick);
      const idx = ordered.findIndex((s) => s.id === slotId);
      if (idx < 0 || idx >= ordered.length - 1) return;
      const curr = ordered[idx];
      const nxt = ordered[idx + 1];
      const merged: PhraseSlot = {
        ...curr,
        end_tick: Math.max(curr.end_tick, nxt.end_tick),
        lyric_text: `${curr.lyric_text}${nxt.lyric_text}`,
      };
      mutateTrack((t) => ({
        ...t,
        slots: ordered.filter((s) => s.id !== nxt.id).map((s) => (s.id === curr.id ? merged : s)),
      }));
      setActiveSlotId(merged.id);
    },
    [activeTrack, mutateTrack]
  );

  const handleDeleteSlot = useCallback(
    (slotId: string) => {
      if (!activeTrack || activeTrack.slots.length <= 1) return;
      mutateTrack((t) => ({
        ...t,
        slots: t.slots.filter((s) => s.id !== slotId),
      }));
      if (activeSlotId === slotId) {
        const remaining = activeTrack.slots.filter((s) => s.id !== slotId);
        setActiveSlotId(remaining[0]?.id ?? null);
      }
    },
    [activeTrack, activeSlotId, mutateTrack]
  );

  const handleRenameSection = useCallback(
    (sectionId: string, label: string) => {
      mutateTrack(
        (t) => ({
          ...t,
          sections: t.sections.map((s) => (s.id === sectionId ? { ...s, label } : s)),
        }),
        false
      );
    },
    [mutateTrack]
  );

  const handleReorderSections = useCallback(
    (sourceSectionId: string, targetSectionId: string) => {
      if (sourceSectionId === targetSectionId) return;
      mutateTrack(
        (t) => {
          const ordered = [...t.sections].sort(
            (a, b) => a.index - b.index || a.start_tick - b.start_tick
          );
          const fromIdx = ordered.findIndex((s) => s.id === sourceSectionId);
          const toIdx = ordered.findIndex((s) => s.id === targetSectionId);
          if (fromIdx < 0 || toIdx < 0) return t;
          const [moved] = ordered.splice(fromIdx, 1);
          ordered.splice(toIdx, 0, moved);
          return {
            ...t,
            sections: ordered.map((s, i) => ({ ...s, index: i })),
          };
        },
        false
      );
    },
    [mutateTrack]
  );

  const handleDuplicateSlot = useCallback(
    (slotId: string) => {
      if (!activeTrack) return;
      const src = activeTrack.slots.find((s) => s.id === slotId);
      if (!src) return;
      const dur = Math.max(480, src.end_tick - src.start_tick);
      const secSlots = activeTrack.slots.filter((sl) => sl.section_id === src.section_id);
      const tailEnd = secSlots.length
        ? Math.max(...secSlots.map((s) => s.end_tick))
        : src.end_tick;
      const startTick = tailEnd + 240;
      const endTick = startTick + dur;
      const cloned: PhraseSlot = {
        id: `slot_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        section_id: src.section_id,
        index: activeTrack.slots.length,
        start_tick: startTick,
        end_tick: endTick,
        lyric_text: src.lyric_text,
        slur_spans: { ...src.slur_spans },
        reading_overrides: { ...src.reading_overrides },
      };
      mutateTrack((t) => ({
        ...t,
        sections: t.sections.map((s) =>
          s.id === src.section_id ? { ...s, end_tick: Math.max(s.end_tick, endTick) } : s
        ),
        slots: [...t.slots, cloned],
      }));
      setActiveSlotId(cloned.id);
      setFocusTickTrigger((prev) => ({ tick: cloned.start_tick, seq: (prev?.seq ?? 0) + 1 }));
    },
    [activeTrack, mutateTrack]
  );

  const handleSwapOrCopySlotLyric = useCallback(
    (sourceSlotId: string, targetSlotId: string, copyOnly: boolean) => {
      if (sourceSlotId === targetSlotId) return;
      mutateTrack((t) => {
        const src = t.slots.find((s) => s.id === sourceSlotId);
        const dst = t.slots.find((s) => s.id === targetSlotId);
        if (!src || !dst) return t;
        return {
          ...t,
          slots: t.slots.map((sl) => {
            if (sl.id === targetSlotId) {
              return {
                ...sl,
                lyric_text: src.lyric_text,
                slur_spans: { ...src.slur_spans },
                reading_overrides: { ...src.reading_overrides },
              };
            }
            if (!copyOnly && sl.id === sourceSlotId) {
              return {
                ...sl,
                lyric_text: dst.lyric_text,
                slur_spans: { ...dst.slur_spans },
                reading_overrides: { ...dst.reading_overrides },
              };
            }
            return sl;
          }),
        };
      });
      setActiveSlotId(targetSlotId);
    },
    [mutateTrack]
  );

  const handleMoveSlotToSection = useCallback(
    (slotId: string, targetSectionId: string) => {
      mutateTrack((t) => {
        const sl = t.slots.find((item) => item.id === slotId);
        if (!sl || sl.section_id === targetSectionId) return t;
        return {
          ...t,
          sections: t.sections.map((sec) =>
            sec.id === targetSectionId
              ? {
                  ...sec,
                  start_tick: Math.min(sec.start_tick, sl.start_tick),
                  end_tick: Math.max(sec.end_tick, sl.end_tick),
                }
              : sec
          ),
          slots: t.slots.map((item) =>
            item.id === slotId ? { ...item, section_id: targetSectionId } : item
          ),
        };
      });
    },
    [mutateTrack]
  );

  const handleBulkPour = useCallback(
    async (bulkText: string) => {
      if (!project || !activeTrack) return;
      const trackIdx = project.active_track_index;
      setUndoStack((prev) => [...prev.slice(-(MAX_HISTORY - 1)), cloneTrack(activeTrack)]);
      setRedoStack([]);
      try {
        const res = await bulkFillSlotsApi({
          notes: activeTrack.notes,
          sections: activeTrack.sections,
          slots: activeTrack.slots,
          bulk_text: bulkText,
          rules: project.rules,
        });
        setReport(res);
        setProject((prev) => {
          if (!prev) return prev;
          const nextTracks = prev.tracks.map((t, i) =>
            i === trackIdx
              ? { ...t, notes: res.notes, sections: res.sections, slots: res.slots }
              : t
          );
          return { ...prev, tracks: nextTracks };
        });
      } catch {
        // Ignore
      }
    },
    [project, activeTrack]
  );

  // File I/O handlers
  const handleImportClick = useCallback(async () => {
    if (isDesktopShell() && window.pywebview?.api?.pick_open_file) {
      const path = await window.pywebview.api.pick_open_file();
      if (path) {
        try {
          const proj = await openProjectByPath(path);
          await applyLoadedProject(proj, true);
        } catch {
          triggerFlash("import", false);
        }
      }
      return;
    }
    fileInputRef.current?.click();
  }, [applyLoadedProject, triggerFlash]);

  const handleFileSelected = useCallback(
    async (file: File) => {
      try {
        const proj = await importProjectFile(file);
        await applyLoadedProject(proj, true);
      } catch {
        triggerFlash("import", false);
      }
    },
    [applyLoadedProject, triggerFlash]
  );

  const handleExportEngine = useCallback(
    async (engine: EngineType) => {
      if (!project) return;
      try {
        const meta = ENGINE_META[engine];
        let outputPath: string | undefined;
        if (isDesktopShell() && window.pywebview?.api?.pick_save_file) {
          const chosen = await window.pywebview.api.pick_save_file(`${project.name}${meta.ext}`, meta.ext);
          if (!chosen) return;
          outputPath = chosen;
        }
        const res = await exportProjectApi(project, engine, outputPath);
        if (res.blob) triggerDownload(res.blob, res.filename);
        triggerFlash("export", true);
      } catch {
        triggerFlash("export", false);
      }
    },
    [project, triggerFlash]
  );

  const handleSaveInPlace = useCallback(async () => {
    if (!project || !project.can_in_place_patch) return;
    try {
      await saveInPlaceApi(project, project.active_track_index, true);
      triggerFlash("patch", true);
    } catch {
      triggerFlash("patch", false);
    }
  }, [project, triggerFlash]);

  const handleSaveKroll = useCallback(async () => {
    if (!project) return;
    try {
      const blob = await saveKrollApi(project);
      triggerDownload(blob, `${project.name || "Untitled"}.utatan`);
      triggerFlash("kroll", true);
    } catch {
      triggerFlash("kroll", false);
    }
  }, [project, triggerFlash]);

  const handleCopyClipboard = useCallback(async () => {
    if (!project || !activeTrack) return;
    try {
      const text = await buildClipboardApi(activeTrack.notes, project.rules.target_engine);
      await navigator.clipboard.writeText(text);
      triggerFlash("copy", true);
    } catch {
      triggerFlash("copy", false);
    }
  }, [project, activeTrack, triggerFlash]);

  // DAW-grade keyboard shortcuts (Transpose, Nudge, Copy/Paste/Duplicate, Select All, Tools, Playback)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      const inText = tag === "TEXTAREA" || tag === "INPUT";

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (project?.can_in_place_patch) void handleSaveInPlace();
        else void handleSaveKroll();
        return;
      }

      if (inText) return;

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        handleRedo();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && activeTrack) {
        e.preventDefault();
        const slotNoteIds = activeSlotId
          ? activeTrack.notes.filter((n) => n.slot_id === activeSlotId).map((n) => n.id)
          : [];
        const allSlotSelected =
          slotNoteIds.length > 0 && slotNoteIds.every((id) => selectedNoteIds.has(id));
        if (slotNoteIds.length > 0 && !allSlotSelected) {
          setSelectedNoteIds(new Set(slotNoteIds));
        } else {
          setSelectedNoteIds(new Set(activeTrack.notes.map((n) => n.id)));
        }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && activeTrack && selectedNoteIds.size > 0) {
        e.preventDefault();
        copiedNotesRef.current = activeTrack.notes
          .filter((n) => selectedNoteIds.has(n.id))
          .map((n) => ({ ...n }));
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v" && activeTrack && copiedNotesRef.current.length > 0) {
        e.preventDefault();
        const minStart = Math.min(...copiedNotesRef.current.map((n) => n.start_pos));
        const offset = Math.max(0, playheadTick - minStart);
        const pasted: NoteItem[] = copiedNotesRef.current.map((n, i) => ({
          ...n,
          id: `n_${Date.now().toString(36)}_${i}_${Math.random().toString(36).slice(2, 5)}`,
          start_pos: n.start_pos + offset,
          source_note_index: null,
        }));
        mutateTrack((t) => ({
          ...t,
          notes: [...t.notes, ...pasted].sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number),
        }));
        setSelectedNoteIds(new Set(pasted.map((n) => n.id)));
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d" && activeTrack && selectedNoteIds.size > 0) {
        e.preventDefault();
        const sel = activeTrack.notes.filter((n) => selectedNoteIds.has(n.id));
        const minStart = Math.min(...sel.map((n) => n.start_pos));
        const maxEnd = Math.max(...sel.map((n) => n.start_pos + n.length));
        const span = Math.max(240, maxEnd - minStart);
        const duped: NoteItem[] = sel.map((n, i) => ({
          ...n,
          id: `n_${Date.now().toString(36)}_d${i}_${Math.random().toString(36).slice(2, 5)}`,
          start_pos: n.start_pos + span,
          source_note_index: null,
        }));
        mutateTrack((t) => ({
          ...t,
          notes: [...t.notes, ...duped].sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number),
        }));
        setSelectedNoteIds(new Set(duped.map((n) => n.id)));
        return;
      }

      if (e.code === "Space") {
        e.preventDefault();
        handleTogglePlay();
      } else if (e.key === "1") {
        setTool("select");
      } else if (e.key === "2") {
        setTool("split");
      } else if (e.key === "3") {
        setTool("merge");
      } else if (e.key === "4") {
        setTool("draw");
      } else if (e.key === "5") {
        setTool("slot_slice");
      } else if ((e.key === "Delete" || e.key === "Backspace") && selectedNoteIds.size > 0) {
        e.preventDefault();
        mutateTrack((t) => ({
          ...t,
          notes: t.notes.filter((n) => !selectedNoteIds.has(n.id)),
        }));
        setSelectedNoteIds(new Set());
      } else if ((e.key === "ArrowUp" || e.key === "ArrowDown") && selectedNoteIds.size > 0 && activeTrack) {
        e.preventDefault();
        const delta = (e.key === "ArrowUp" ? 1 : -1) * (e.shiftKey ? 12 : 1);
        let previewNote: NoteItem | null = null;
        let previewPitch = 64;
        mutateTrack((t) => ({
          ...t,
          notes: t.notes.map((n) => {
            if (!selectedNoteIds.has(n.id)) return n;
            const p = Math.max(36, Math.min(96, n.key_number + delta));
            if (previewNote === null) {
              previewNote = n;
              previewPitch = p;
            }
            return { ...n, key_number: p };
          }),
        }));
        if (previewNote !== null) {
          handlePreviewNote(previewNote, previewPitch, true);
        }
      } else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && selectedNoteIds.size > 0) {
        e.preventDefault();
        const step = gridTicks > 0 ? gridTicks : 60;
        const delta = e.key === "ArrowRight" ? step : -step;
        mutateTrack((t) => ({
          ...t,
          notes: t.notes
            .map((n) => (selectedNoteIds.has(n.id) ? { ...n, start_pos: Math.max(0, n.start_pos + delta) } : n))
            .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number),
        }));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    project?.can_in_place_patch,
    activeTrack,
    activeSlotId,
    selectedNoteIds,
    playheadTick,
    gridTicks,
    handleUndo,
    handleRedo,
    handleSaveInPlace,
    handleSaveKroll,
    handleTogglePlay,
    handlePreviewNote,
    mutateTrack,
  ]);

  // Bidirectional roll <-> slot mora highlight set
  const hoveredNoteIds = useMemo(() => {
    const set = new Set<string>();
    if (hoveredMoraId && report) {
      for (const detail of Object.values(report.slot_reports)) {
        const hits = detail.mora_to_note_ids[hoveredMoraId];
        if (hits) {
          for (const nid of hits) set.add(nid);
        }
      }
    }
    return set;
  }, [hoveredMoraId, report]);

  return (
    <div
      className="studio-shell"
      data-theme-mode={themePalette.isLight ? "light" : "dark"}
      style={
        {
          "--bg-void": themePalette.voidBg,
          "--bg-canvas": themePalette.canvasBg,
          "--bg-rail": themePalette.railBg,
          "--bg-deck": themePalette.deckBg,
          "--bg-header": themePalette.headerBg,
          "--accent": engineMeta.accent,
          "--accent-soft": engineMeta.accentSoft,
          "--accent-glow": engineMeta.glow,
        } as React.CSSProperties
      }
      onDragOver={(e) => {
        const isExternalFiles = Array.from(e.dataTransfer.types).includes("Files");
        if (!isExternalFiles) return;
        e.preventDefault();
        if (!isDraggingFile) setIsDraggingFile(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
          setIsDraggingFile(false);
        }
      }}
      onDrop={(e) => {
        const hasFiles = e.dataTransfer.files && e.dataTransfer.files.length > 0;
        if (!hasFiles) {
          setIsDraggingFile(false);
          return;
        }
        e.preventDefault();
        setIsDraggingFile(false);
        const f = e.dataTransfer.files[0];
        if (f) void handleFileSelected(f);
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept=".mid,.midi,.vsqx,.vpr,.vprx,.ccs,.svp,.s5p,.tssln,.ustx,.ust,.acep,.ds,.musicxml,.xml,.utatan,.kroll"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void handleFileSelected(f);
          e.target.value = "";
        }}
      />

      <MicroHeader
        projectName={project?.name ?? "Utatan"}
        rules={
          project?.rules ?? {
            target_engine: "v4",
            kana_mode: "hiragana",
            particles: { ha_to_wa: true, he_to_e: true, wo_to_o: true },
            sokuon_strategy: "shorten_prev",
            choon_strategy: "slur",
            newline_align_rest: true,
            rest_threshold_ticks: 240,
            auto_fill_phonemes: true,
            shorten_sokuon_ticks: 60,
          }
        }
        bpm={project?.tempos[0]?.bpm ?? 128}
        gridTicks={gridTicks}
        metronome={metronome}
        rangeEnabled={rangeEnabled}
        loopEnabled={loopEnabled}
        isPlaying={isPlaying}
        isSynthesizing={isSynthesizing}
        showPhonemes={showPhonemes}
        deckOpen={deckOpen}
        auditionMode={settings.auditionMode}
        aiSingerId={settings.aiSingerId}
        builtinReady={Boolean(builtinStatus?.ready)}
        builtinSingers={builtinStatus?.singers ?? []}
        loadedUtau={loadedUtau}
        canInPlacePatch={Boolean(project?.can_in_place_patch)}
        flash={flash}
        onImportClick={() => void handleImportClick()}
        onSaveKroll={() => void handleSaveKroll()}
        onSaveInPlace={() => void handleSaveInPlace()}
        onExportEngine={(eng) => void handleExportEngine(eng)}
        onCopyClipboard={() => void handleCopyClipboard()}
        onResetDemo={() => void loadDemo()}
        onTogglePlay={handleTogglePlay}
        onToggleRange={handleToggleRange}
        onToggleLoop={() => setLoopEnabled((v) => !v)}
        onToggleMetronome={() => setMetronome((v) => !v)}
        onSelectAuditionMode={(mode) => setSettings((prev) => ({ ...prev, auditionMode: mode }))}
        onSelectAiSinger={(id) => setSettings((prev) => ({ ...prev, auditionMode: "ai", aiSingerId: id }))}
        onExternalHandoff={() => void handleExternalHandoff()}
        onBpmChange={(nextBpm) => {
          setProject((prev) =>
            prev
              ? {
                  ...prev,
                  tempos: prev.tempos.map((t, i) => (i === 0 ? { ...t, bpm: nextBpm } : t)),
                }
              : prev
          );
        }}
        onCycleGrid={() => {
          const nextIdx = (GRID_STEPS.indexOf(gridTicks) + 1) % GRID_STEPS.length;
          setGridTicks(GRID_STEPS[nextIdx]);
        }}
        onEngineChange={handleEngineChange}
        onRulesChange={handleRulesChange}
        onTogglePhonemes={() => setShowPhonemes((v) => !v)}
        onToggleDeck={() => setDeckOpen((v) => !v)}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <main className="spatial-stage">
        {/* Dedicated 42px Left Hardware Tool Rail (Clear Piano-to-Note Sightline Corridor) */}
        <aside className="tool-rail" aria-label="Edit Tools">
          <div className="tool-rail-group">
            <button
              className={`rail-btn ${tool === "select" ? "active" : ""}`}
              aria-label="Select"
              data-tip="选择 / 移动 / 框选音符（双击音符直改假名音素）"
              data-kbd="1"
              onClick={() => setTool("select")}
            >
              <IconPointer />
            </button>
            <button
              className={`rail-btn ${tool === "split" ? "active" : ""}`}
              aria-label="Split Note"
              data-tip="切分音符（激光切割）"
              data-kbd="2"
              onClick={() => setTool("split")}
            >
              <IconScissors />
            </button>
            <button
              className={`rail-btn ${tool === "merge" ? "active" : ""}`}
              aria-label="Merge Notes"
              data-tip="合并相邻音符"
              data-kbd="3"
              onClick={() => setTool("merge")}
            >
              <IconGlue />
            </button>
            <button
              className={`rail-btn ${tool === "draw" ? "active" : ""}`}
              aria-label="Draw Note"
              data-tip="绘制新音符"
              data-kbd="4"
              onClick={() => setTool("draw")}
            >
              <IconPen />
            </button>
            <button
              className={`rail-btn ${tool === "slot_slice" ? "active" : ""}`}
              aria-label="Slice Phrase Slot"
              data-tip="切分乐句槽位边界"
              data-kbd="5"
              onClick={() => setTool("slot_slice")}
            >
              <IconSlotSlice />
            </button>

            <div className="tool-rail-sep" />

            <button
              className="rail-btn"
              aria-label="Undo"
              data-tip="撤销"
              data-kbd="Ctrl+Z"
              disabled={undoStack.length === 0}
              onClick={handleUndo}
            >
              <IconUndo />
            </button>
            <button
              className="rail-btn"
              aria-label="Redo"
              data-tip="重做"
              data-kbd="Ctrl+Y"
              disabled={redoStack.length === 0}
              onClick={handleRedo}
            >
              <IconRedo />
            </button>

            <div className="tool-rail-sep" />

            <button
              className={`rail-btn ${spotlight ? "active" : ""}`}
              aria-label="Spotlight Focus"
              data-tip="当前乐句聚光灯聚焦开关"
              onClick={() => setSpotlight((v) => !v)}
            >
              <IconSpotlight />
            </button>
            <button
              className={`rail-btn ${showVelocity ? "active" : ""}`}
              aria-label="Velocity Lane"
              data-tip="展开 / 收起底部力度绘制轨"
              onClick={() => setShowVelocity((v) => !v)}
            >
              <IconVelocity />
            </button>

            {project && project.tracks.length > 1 && (
              <>
                <div className="tool-rail-sep" />
                {project.tracks.map((trk, idx) => (
                  <button
                    key={trk.id}
                    className={`track-node ${project.active_track_index === idx ? "active" : ""}`}
                    data-tip={`切换至音轨 ${idx + 1}（${trk.name}）`}
                    onClick={() => {
                      setProject({ ...project, active_track_index: idx });
                      setSelectedNoteIds(new Set());
                      setActiveSlotId(trk.slots[0]?.id ?? null);
                      void runSlotAlignment(trk, project.rules, idx);
                    }}
                  >
                    {idx + 1}
                  </button>
                ))}
              </>
            )}
          </div>

          <div className="tool-rail-group">
            <button
              className="rail-btn"
              aria-label="Zoom In"
              data-tip="放大时间轴（Ctrl+滚轮横向 / Ctrl+Shift+滚轮纵向缩放 / 中键拖动画布）"
              onClick={() => setZoomX((z) => Math.min(12.0, +(z * 1.25).toFixed(2)))}
            >
              <IconZoomIn />
            </button>
            <button
              className="rail-btn"
              aria-label="Zoom Out"
              data-tip="缩小时间轴（Ctrl+滚轮横向 / Ctrl+Shift+滚轮纵向缩放 / 中键拖动画布）"
              onClick={() => setZoomX((z) => Math.max(0.1, +(z * 0.8).toFixed(2)))}
            >
              <IconZoomOut />
            </button>
          </div>
        </aside>

        <div className="canvas-stage">
          <PianoRoll
            notes={activeTrack?.notes ?? []}
            sections={activeTrack?.sections ?? []}
            slots={activeTrack?.slots ?? []}
            slotReports={report?.slot_reports ?? {}}
            activeSlotId={activeSlotId}
            ticksPerBeat={project?.ticks_per_beat ?? 480}
            engineMeta={engineMeta}
            themePalette={themePalette}
            gridOpacity={settings.gridOpacity}
            spotlightDim={settings.spotlightDim}
            noteRadius={settings.noteRadius}
            auditionMode={settings.auditionMode}
            tool={tool}
            gridTicks={gridTicks}
            showPhonemes={showPhonemes}
            showVelocity={showVelocity}
            spotlight={spotlight}
            playRange={activePlayRange}
            playheadTick={playheadTick}
            isPlaying={isPlaying}
            hoveredNoteIds={hoveredNoteIds}
            selectedNoteIds={selectedNoteIds}
            zoomX={zoomX}
            rowHeight={rowHeight}
            focusTickTrigger={focusTickTrigger}
            onSelectSlot={(id) => handleSelectSlot(id, false)}
            onPlaySlotLoop={handlePlaySlotLoop}
            onSelectNotes={setSelectedNoteIds}
            onHoverNote={(n) => setHoveredNoteMoraId(n?.mora_id ?? null)}
            onSeekPlayhead={(tick) => {
              setPlayheadTick(tick);
              if (isPlaying) {
                playSeqRef.current++;
                setIsSynthesizing(false);
                audioEngine.stop();
                setIsPlaying(false);
              }
            }}
            onChangePlayRange={handleChangePlayRange}
            onPreviewNote={handlePreviewNote}
            onPreviewKeyboardKey={handlePreviewKeyboardKey}
            onCommitNotes={(nextNotes) => {
              mutateTrack((t) => ({ ...t, notes: nextNotes }));
            }}
            onCommitStructure={(nextSections, nextSlots) => {
              mutateTrack((t) => ({ ...t, sections: nextSections, slots: nextSlots }));
            }}
            onChangeSlotSlurSpan={(slotId, moraId, span) => {
              mutateTrack((t) => ({
                ...t,
                slots: t.slots.map((sl) => {
                  if (sl.id !== slotId) return sl;
                  const nextSpans = { ...sl.slur_spans };
                  if (span <= 0) delete nextSpans[moraId];
                  else nextSpans[moraId] = span;
                  return { ...sl, slur_spans: nextSpans };
                }),
              }));
            }}
            onSelectSlotReading={(slotId, tokenId, reading) => {
              mutateTrack((t) => ({
                ...t,
                slots: t.slots.map((sl) =>
                  sl.id === slotId
                    ? { ...sl, reading_overrides: { ...sl.reading_overrides, [tokenId]: reading } }
                    : sl
                ),
              }));
            }}
            onSplitSlotAtTick={handleSplitSlotAtTick}
            onMergeSlotWithNext={handleMergeSlotWithNext}
            onDeleteSlot={handleDeleteSlot}
            onZoomXChange={setZoomX}
            onRowHeightChange={setRowHeight}
          />
        </div>

        {deckOpen && (
          <SlotDeck
            sections={activeTrack?.sections ?? []}
            slots={activeTrack?.slots ?? []}
            notes={activeTrack?.notes ?? []}
            slotReports={report?.slot_reports ?? {}}
            totalAssigned={report?.total_assigned ?? 0}
            totalNotes={report?.total_notes ?? activeTrack?.notes.length ?? 0}
            totalOverflow={report?.total_overflow ?? 0}
            activeSlotId={activeSlotId}
            hoveredMoraId={hoveredMoraId ?? hoveredNoteMoraId}
            onSelectSlot={handleSelectSlot}
            onUpdateSlotLyric={(slotId, lyricText) => {
              mutateTrack((t) => ({
                ...t,
                slots: t.slots.map((sl) => (sl.id === slotId ? { ...sl, lyric_text: lyricText } : sl)),
              }));
            }}
            onPlaySlotLoop={handlePlaySlotLoop}
            onAutoDetectStructure={() => void handleAutoDetectStructure()}
            onAddSection={handleAddSection}
            onRenameSection={handleRenameSection}
            onReorderSections={handleReorderSections}
            onAddSlotInSection={handleAddSlotInSection}
            onDuplicateSlot={handleDuplicateSlot}
            onMergeSlotWithNext={handleMergeSlotWithNext}
            onDeleteSlot={handleDeleteSlot}
            onSwapOrCopySlotLyric={handleSwapOrCopySlotLyric}
            onMoveSlotToSection={handleMoveSlotToSection}
            onBulkPour={(txt) => void handleBulkPour(txt)}
            onHoverMora={setHoveredMoraId}
            onClickMora={(slotId, m: MoraUnit) => {
              const noteIds = report?.slot_reports[slotId]?.mora_to_note_ids[m.id] ?? [];
              if (noteIds.length > 0) {
                setSelectedNoteIds(new Set(noteIds));
                const hit = activeTrack?.notes.find((n) => n.id === noteIds[0]);
                if (hit) {
                  setPlayheadTick(hit.start_pos);
                  handlePreviewNote(hit, hit.key_number, true);
                }
              }
            }}
            onSelectReading={(slotId, tokenId, reading) => {
              mutateTrack((t) => ({
                ...t,
                slots: t.slots.map((sl) =>
                  sl.id === slotId
                    ? { ...sl, reading_overrides: { ...sl.reading_overrides, [tokenId]: reading } }
                    : sl
                ),
              }));
            }}
            onChangeSlurSpan={(slotId, moraId, span) => {
              mutateTrack((t) => ({
                ...t,
                slots: t.slots.map((sl) => {
                  if (sl.id !== slotId) return sl;
                  const nextSpans = { ...sl.slur_spans };
                  if (span <= 0) delete nextSpans[moraId];
                  else nextSpans[moraId] = span;
                  return { ...sl, slur_spans: nextSpans };
                }),
              }));
            }}
          />
        )}
      </main>

      {settingsOpen && (
        <SettingsModal
          settings={settings}
          builtinStatus={builtinStatus}
          updateState={updateState}
          loadedUtau={loadedUtau}
          backingName={backingName}
          onChange={setSettings}
          onPickUtauFolder={() => void handlePickUtauFolder()}
          onLoadBackingFile={(file) => void handleLoadBackingFile(file)}
          onClearBacking={handleClearBacking}
          onExternalHandoff={() => void handleExternalHandoff()}
          onCheckUpdates={() => void handleCheckUpdates(true)}
          onOpenUpdateDialog={() => {
            setSettingsOpen(false);
            setUpdateDialogOpen(true);
          }}
          onOpenReleasePage={() => void openUpdateReleaseApi().catch(() => {})}
          onClose={() => setSettingsOpen(false)}
        />
      )}

      {updateDialogOpen && updateState?.update && (
        <UpdateDialog
          state={updateState}
          onStart={() =>
            void downloadUpdateApi(settings.useUpdateMirrors)
              .then((st) => setUpdateState(st))
              .catch(() => {})
          }
          onCancel={() =>
            void cancelUpdateApi()
              .then((st) => setUpdateState(st))
              .catch(() => {})
          }
          onOpenRelease={() => void openUpdateReleaseApi().catch(() => {})}
          onIgnore={(ver) => {
            setSettings((prev) => ({ ...prev, ignoredUpdateVersion: ver }));
            setUpdateDialogOpen(false);
          }}
          onClose={() => setUpdateDialogOpen(false)}
        />
      )}

      <StudioTooltip enabled={settings.showTooltips} />

      {isDraggingFile && (
        <div className="drop-veil">
          <div className="drop-veil-ring">
            <IconImport size={32} />
          </div>
        </div>
      )}
    </div>
  );
};
