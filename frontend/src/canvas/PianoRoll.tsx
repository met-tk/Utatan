import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { audioEngine, TempoTimeline, type BackingAudioMeta } from "../audio/synth";
import {
  IconCheck,
  IconGlue,
  IconLock,
  IconScissors,
  IconSlotSlice,
  IconTrash,
} from "../components/Icons";
import type {
  AuditionMode,
  EditTool,
  EngineMeta,
  LyricLanguage,
  NoteItem,
  PhraseSlot,
  SectionItem,
  SlotAlignmentDetail,
  TempoPoint,
  ThemePalette,
} from "../types";
import {
  MIN_NOTE_TICKS,
  quantizeFloor,
  resolveMonophonicOverlap,
} from "../utils/noteOverlap";

interface GhostTrackLayer {
  id: string;
  trackIndex: number;
  name: string;
  color: string;
  notes: NoteItem[];
}

interface PianoRollProps {
  notes: NoteItem[];
  ghostTracks?: GhostTrackLayer[];
  sections: SectionItem[];
  slots: PhraseSlot[];
  slotReports: Record<string, SlotAlignmentDetail>;
  activeSlotId: string | null;
  ticksPerBeat: number;
  tempos?: TempoPoint[];
  backingMeta?: BackingAudioMeta | null;
  backingOffsetMs?: number;
  backingMuted?: boolean;
  backingWaveHeight?: number;
  engineMeta: EngineMeta;
  themePalette: ThemePalette;
  gridOpacity: number;
  spotlightDim: number;
  noteRadius: number;
  auditionMode: AuditionMode;
  lyricLanguage?: LyricLanguage;
  tool: EditTool;
  gridTicks: number;
  showPhonemes: boolean;
  showVelocity: boolean;
  spotlight: boolean;
  playRange: { start: number; end: number } | null;
  playheadTick: number;
  isPlaying: boolean;
  hoveredNoteIds: Set<string>;
  selectedNoteIds: Set<string>;
  zoomX: number;
  rowHeight: number;
  focusTickTrigger: {
    tick?: number;
    pitch?: number;
    scrollX?: number;
    scrollY?: number;
    seq: number;
  } | null;
  onViewportChange?: (viewport: { scrollX: number; scrollY: number }) => void;
  onSelectSlot: (slotId: string | null) => void;
  onSelectGhostTrack?: (trackIndex: number, note: NoteItem) => void;
  onPlaySlotLoop: (slot: PhraseSlot) => void;
  onSelectNotes: (ids: Set<string>) => void;
  onHoverNote: (note: NoteItem | null) => void;
  onSeekPlayhead: (tick: number) => void;
  onChangePlayRange: (range: { start: number; end: number }, enableRange?: boolean) => void;
  onChangeBackingOffsetMs?: (nextMs: number) => void;
  onBackingWaveHeightChange?: (nextH: number) => void;
  onPreviewBackingOffsetMs?: (nextMs: number) => void;
  onPreviewNote: (note: NoteItem, overridePitch?: number, immediate?: boolean) => void;
  onPreviewKeyboardKey: (pitch: number) => void;
  onStartNoteSustain?: (note: NoteItem, overridePitch?: number) => void;
  onUpdateNoteSustainPitch?: (note: NoteItem, nextPitch: number) => void;
  onStartPitchSustain?: (pitch: number) => void;
  onUpdatePitchSustain?: (pitch: number) => void;
  onStopSustain?: () => void;
  onCommitNotes: (nextNotes: NoteItem[]) => void;
  onChangeNotesLanguage: (noteIds: string[], lang: LyricLanguage | null) => void;
  onCommitStructure: (nextSections: SectionItem[], nextSlots: PhraseSlot[]) => void;
  onChangeSlotSlurSpan: (slotId: string, moraId: string, span: number) => void;
  onSelectSlotReading: (slotId: string, tokenId: string, reading: string) => void;
  onSplitSlotAtTick: (slotId: string, tick: number) => void;
  onMergeSlotWithNext: (slotId: string) => void;
  onDeleteSlot: (slotId: string) => void;
  onZoomXChange: (nextZoom: number) => void;
  onRowHeightChange: (nextH: number) => void;
}

const KEY_WIDTH = 64;
const BLACK_KEY_W = 39;
const RULER_H = 22;
const SECTION_H = 22;
const SLOT_H = 28;
const HEADER_H = RULER_H + SECTION_H + SLOT_H; // 72px unified multi-lane timeline header
const MIN_WAVE_LANE_H = 28;
const MAX_WAVE_LANE_H = 160;
const DEFAULT_WAVE_LANE_H = 44;
const VELOCITY_H = 74;
const MIN_PITCH = 36;
const MAX_PITCH = 96;
const BLACK_KEYS = new Set([1, 3, 6, 8, 10]);

// Crisp custom studio stylus SVG cursor for Draw tool (hotspot accurately pinned to nib tip at 2, 22)
const DRAW_PEN_CURSOR = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Cpath d='M2 22L4.6 14.4L16.3 2.7C17.2 1.8 18.7 1.8 19.6 2.7L21.3 4.4C22.2 5.3 22.2 6.8 21.3 7.7L9.6 19.4L2 22Z' fill='%23ffffff' stroke='%230f172a' stroke-width='1.6' stroke-linejoin='round'/%3E%3Cpath d='M13.8 5.2L18.8 10.2' stroke='%230f172a' stroke-width='1.5'/%3E%3Cpath d='M4.6 14.4L9.6 19.4' stroke='%230f172a' stroke-width='1.4'/%3E%3Cpath d='M2 22L4.9 15.2L8.8 19.1L2 22Z' fill='%232dd4bf'/%3E%3C/svg%3E") 2 22, crosshair`;

/** Exact real-piano vertical key bounds [topY, botY] for any white-key MIDI pitch. */
function getWhiteKeyBounds(
  p: number,
  pitchToYFn: (pitch: number) => number,
  h: number
): [number, number] {
  const yTop = pitchToYFn(p);
  const yBot = yTop + h;
  const pc = ((p % 12) + 12) % 12;
  // White key widens half a row upward when a black key sits directly above (C, D, F, G, A)
  const extTop = pc === 0 || pc === 2 || pc === 5 || pc === 7 || pc === 9 ? h * 0.5 : 0;
  // White key widens half a row downward when a black key sits directly below (D, E, G, A, B)
  const extBot = pc === 2 || pc === 4 || pc === 7 || pc === 9 || pc === 11 ? h * 0.5 : 0;
  return [yTop - extTop, yBot + extBot];
}

const NOTE_LANG_OPTIONS: Array<{
  value: LyricLanguage | null;
  label: string;
  cls: string;
  desc: string;
}> = [
  { value: null, label: "轨", cls: "", desc: "跟随乐句/轨道" },
  { value: "zh", label: "中", cls: "lang-zh", desc: "中文" },
  { value: "ja", label: "日", cls: "lang-ja", desc: "日语" },
  { value: "en", label: "英", cls: "lang-en", desc: "英语" },
];

const NOTE_LANG_BADGE_LABELS: Record<LyricLanguage, string> = {
  zh: "中",
  ja: "日",
  en: "英",
};

interface ContextBubbleState {
  x: number;
  y: number;
  note: NoteItem;
  noteIndex: number;
}

interface InlineEditState {
  x: number;
  y: number;
  note: NoteItem;
  lyric: string;
  phoneme: string;
  lyricLanguage: LyricLanguage | null;
  lyricDirty: boolean;
  phonemeDirty: boolean;
}

interface SlotContextState {
  x: number;
  y: number;
  slot: PhraseSlot;
  tick: number;
}

type DragMode =
  | { kind: "none" }
  | { kind: "ruler" }
  | {
      kind: "pan";
      startClientX: number;
      startClientY: number;
      originScrollX: number;
      originScrollY: number;
    }
  | { kind: "range_left"; originEnd: number }
  | { kind: "range_right"; originStart: number }
  | { kind: "range_move"; offsetTick: number; span: number }
  | { kind: "range_create"; anchorTick: number }
  | {
      kind: "move";
      anchorNoteId: string;
      startClientX: number;
      startClientY: number;
      originNotes: Map<string, { start_pos: number; key_number: number }>;
      lastPreviewPitch: number;
    }
  | {
      kind: "resize_right";
      noteId: string;
      startClientX: number;
      originStart: number;
      originLength: number;
      maxEndTick: number | null;
    }
  | {
      kind: "resize_left";
      noteId: string;
      startClientX: number;
      originStart: number;
      originEnd: number;
      minStartTick: number;
    }
  | {
      kind: "slur";
      slotId: string;
      moraId: string;
      sourceIndex: number;
      originSpan: number;
      previewSpan: number;
    }
  | {
      kind: "draw";
      draftId: string;
      anchorTick: number;
      startTick: number;
      pitch: number;
      currentEndTick: number;
    }
  | {
      kind: "keyboard";
      lastPitch: number;
    }
  | {
      kind: "wave_height";
      startClientY: number;
      originH: number;
      currentH: number;
    }
  | {
      kind: "wave_offset";
      anchorSec: number;
      originOffsetMs: number;
      currentOffsetMs: number;
      guideX: number;
      snapped: boolean;
      moved: boolean;
      startClientX: number;
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
    }
  | {
      kind: "marquee";
      x0: number;
      y0: number;
      x1: number;
      y1: number;
    }
  | {
      kind: "slot_edge";
      slotId: string;
      edge: "left" | "right";
    }
  | {
      kind: "section_edge";
      sectionId: string;
      edge: "left" | "right";
    }
  | {
      kind: "velocity";
    };

function quantize(tick: number, grid: number): number {
  if (grid <= 0) return Math.max(0, Math.round(tick));
  return Math.max(0, Math.round(tick / grid) * grid);
}

function pitchName(midi: number): string {
  const names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  const oct = Math.floor(midi / 12) - 1;
  return `${names[midi % 12]}${oct}`;
}

function shadeHex(hex: string, delta: number): string {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) return hex;
  const r = Math.max(0, Math.min(255, parseInt(clean.slice(0, 2), 16) + delta));
  const g = Math.max(0, Math.min(255, parseInt(clean.slice(2, 4), 16) + delta));
  const b = Math.max(0, Math.min(255, parseInt(clean.slice(4, 6), 16) + delta));
  return `rgb(${r}, ${g}, ${b})`;
}

function createDraftNote(
  id: string,
  startPos: number,
  length: number,
  pitch: number,
  slotId: string | null
): NoteItem {
  const safeStart = Math.max(0, Math.round(startPos));
  const safeLen = Math.max(MIN_NOTE_TICKS, Math.round(length));
  return {
    id,
    start_pos: safeStart,
    length: safeLen,
    original_length: safeLen,
    key_number: pitch,
    velocity: 88,
    lyric: "",
    phoneme: null,
    custom_lyric: null,
    custom_phoneme: null,
    lyric_language: null,
    is_slur: false,
    is_sokuon_trimmed: false,
    is_skipped: false,
    locked: false,
    slot_id: slotId,
    token_id: null,
    mora_id: null,
    surface: null,
    reading_candidates: [],
    source_track_index: null,
    source_part_index: null,
    source_note_index: null,
  };
}

function formatOffsetMs(ms: number): string {
  const rounded = Math.round(ms);
  if (rounded === 0) return "0ms";
  return `${rounded > 0 ? "+" : ""}${rounded}ms`;
}

function defaultCursorForTool(tool: EditTool): string {
  if (tool === "draw") return DRAW_PEN_CURSOR;
  if (tool === "split" || tool === "slot_slice") return "crosshair";
  if (tool === "merge") return "copy";
  return "default";
}

export const PianoRoll: React.FC<PianoRollProps> = ({
  notes,
  ghostTracks = [],
  sections,
  slots,
  slotReports,
  activeSlotId,
  ticksPerBeat,
  tempos,
  backingMeta = null,
  backingOffsetMs = 0,
  backingMuted = false,
  backingWaveHeight,
  engineMeta,
  themePalette,
  gridOpacity,
  spotlightDim,
  noteRadius,
  auditionMode,
  lyricLanguage = "ja",
  tool,
  gridTicks,
  showPhonemes,
  showVelocity,
  spotlight,
  playRange,
  playheadTick,
  isPlaying,
  hoveredNoteIds,
  selectedNoteIds,
  zoomX,
  rowHeight,
  focusTickTrigger,
  onViewportChange,
  onSelectSlot,
  onSelectGhostTrack,
  onPlaySlotLoop,
  onSelectNotes,
  onHoverNote,
  onSeekPlayhead,
  onChangePlayRange,
  onChangeBackingOffsetMs,
  onBackingWaveHeightChange,
  onPreviewBackingOffsetMs,
  onPreviewNote,
  onPreviewKeyboardKey,
  onStartNoteSustain,
  onUpdateNoteSustainPitch,
  onStartPitchSustain,
  onUpdatePitchSustain,
  onStopSustain,
  onCommitNotes,
  onChangeNotesLanguage,
  onCommitStructure,
  onChangeSlotSlurSpan,
  onSelectSlotReading,
  onSplitSlotAtTick,
  onMergeSlotWithNext,
  onDeleteSlot,
  onZoomXChange,
  onRowHeightChange,
}) => {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);

  const [scrollX, setScrollX] = useState(0);
  const [scrollY, setScrollY] = useState((MAX_PITCH - 76) * rowHeight);
  const [viewport, setViewport] = useState({ width: 980, height: 640 });
  const [hoverPos, setHoverPos] = useState<{ x: number; y: number } | null>(null);
  const [previewNotes, setPreviewNotes] = useState<NoteItem[] | null>(null);
  const [previewSlots, setPreviewSlots] = useState<PhraseSlot[] | null>(null);
  const [previewSections, setPreviewSections] = useState<SectionItem[] | null>(null);
  const [previewRange, setPreviewRange] = useState<{ start: number; end: number } | null>(null);
  const [previewBackingOffsetMs, setPreviewBackingOffsetMs] = useState<number | null>(null);
  const [previewWaveH, setPreviewWaveH] = useState<number | null>(null);
  const [pressedKey, setPressedKey] = useState<number | null>(null);
  const [bubble, setBubble] = useState<ContextBubbleState | null>(null);
  const [inlineEdit, setInlineEdit] = useState<InlineEditState | null>(null);
  const inlineComposingRef = useRef<boolean>(false);
  const [slotMenu, setSlotMenu] = useState<SlotContextState | null>(null);
  const [hoveredGhost, setHoveredGhost] = useState<{ trackIndex: number; noteId: string } | null>(null);

  const dragRef = useRef<DragMode>({ kind: "none" });
  const sustainActiveRef = useRef<boolean>(false);
  const latestPreviewNotesRef = useRef<NoteItem[] | null>(null);
  const latestPreviewRangeRef = useRef<{ start: number; end: number } | null>(null);
  const latestPreviewSlotsRef = useRef<PhraseSlot[] | null>(null);
  const latestPreviewSectionsRef = useRef<SectionItem[] | null>(null);
  const liveZoomXRef = useRef<number>(zoomX);
  const liveRowHeightRef = useRef<number>(rowHeight);
  const liveScrollXRef = useRef<number>(scrollX);
  const liveScrollYRef = useRef<number>(scrollY);
  const lastFocusSeqRef = useRef<number>(-1);
  const lastWavePreviewTimeRef = useRef<number>(0);
  const lastWavePreviewMsRef = useRef<number | null>(null);
  const wavePreviewTimerRef = useRef<number | null>(null);

  const setPreviewNotesSynced = useCallback((next: NoteItem[] | null) => {
    latestPreviewNotesRef.current = next;
    setPreviewNotes(next);
  }, []);

  const setPreviewRangeSynced = useCallback((next: { start: number; end: number } | null) => {
    latestPreviewRangeRef.current = next;
    setPreviewRange(next);
  }, []);

  const setPreviewSlotsSynced = useCallback((next: PhraseSlot[] | null) => {
    latestPreviewSlotsRef.current = next;
    setPreviewSlots(next);
  }, []);

  const setPreviewSectionsSynced = useCallback((next: SectionItem[] | null) => {
    latestPreviewSectionsRef.current = next;
    setPreviewSections(next);
  }, []);

  const stopSustainSafely = useCallback(() => {
    if (sustainActiveRef.current) {
      sustainActiveRef.current = false;
      onStopSustain?.();
    }
  }, [onStopSustain]);

  useEffect(() => {
    return () => {
      if (wavePreviewTimerRef.current !== null) {
        window.clearTimeout(wavePreviewTimerRef.current);
        wavePreviewTimerRef.current = null;
      }
      if (sustainActiveRef.current) {
        sustainActiveRef.current = false;
        onStopSustain?.();
      }
    };
  }, [onStopSustain]);

  useEffect(() => {
    liveZoomXRef.current = zoomX;
  }, [zoomX]);
  useEffect(() => {
    liveRowHeightRef.current = rowHeight;
  }, [rowHeight]);
  useEffect(() => {
    liveScrollXRef.current = scrollX;
  }, [scrollX]);
  useEffect(() => {
    liveScrollYRef.current = scrollY;
  }, [scrollY]);

  useEffect(() => {
    if (canvasRef.current && dragRef.current.kind === "none") {
      canvasRef.current.style.cursor = defaultCursorForTool(tool);
    }
  }, [tool]);

  const hasBackingWave = Boolean(backingMeta);
  const waveLaneH = hasBackingWave
    ? Math.max(
        MIN_WAVE_LANE_H,
        Math.min(MAX_WAVE_LANE_H, Math.round(previewWaveH ?? backingWaveHeight ?? DEFAULT_WAVE_LANE_H))
      )
    : 0;
  const effectiveHeaderH = HEADER_H + waveLaneH;
  const effectiveBackingOffsetMs = previewBackingOffsetMs ?? backingOffsetMs;

  const tempoTimeline = useMemo(
    () =>
      new TempoTimeline(
        tempos && tempos.length > 0 ? tempos : [{ position: 0, bpm: 120 }],
        ticksPerBeat
      ),
    [tempos, ticksPerBeat]
  );

  const openingBpm = useMemo(() => {
    if (!tempos || tempos.length === 0) return 120;
    const sorted = [...tempos].sort((a, b) => a.position - b.position);
    const b = sorted[0]?.bpm;
    return Number.isFinite(b) ? Math.max(20, Math.min(400, b)) : 120;
  }, [tempos]);

  const tickToSecSigned = useCallback(
    (tick: number) => {
      if (tick >= 0) return tempoTimeline.tickToSec(tick);
      return (tick * 60) / (openingBpm * tempoTimeline.tpb);
    },
    [tempoTimeline, openingBpm]
  );

  const secToTickSigned = useCallback(
    (sec: number) => {
      if (sec >= 0) return tempoTimeline.secToTick(sec);
      return (sec * openingBpm * tempoTimeline.tpb) / 60;
    },
    [tempoTimeline, openingBpm]
  );

  const activeNotes = previewNotes ?? notes;
  const activeSlots = previewSlots ?? slots;
  const activeSections = previewSections ?? sections;
  const effectivePlayRange = previewRange ?? playRange;

  const pxPerTick = 0.16 * zoomX;
  const velPaneH = showVelocity ? VELOCITY_H : 0;
  const rollBottom = viewport.height - velPaneH;

  const latestLayoutRef = useRef({ pxPerTick, rowHeight, rollBottom, effectiveHeaderH });
  latestLayoutRef.current = { pxPerTick, rowHeight, rollBottom, effectiveHeaderH };

  const tickToX = useCallback(
    (tick: number) => KEY_WIDTH + tick * pxPerTick - scrollX,
    [pxPerTick, scrollX]
  );

  const xToTick = useCallback(
    (x: number) => Math.max(0, (x - KEY_WIDTH + scrollX) / pxPerTick),
    [pxPerTick, scrollX]
  );

  const pitchToY = useCallback(
    (pitch: number) => effectiveHeaderH + (MAX_PITCH - pitch) * rowHeight - scrollY,
    [effectiveHeaderH, rowHeight, scrollY]
  );

  const yToPitch = useCallback(
    (y: number) => {
      const row = Math.floor((y - effectiveHeaderH + scrollY) / rowHeight);
      return Math.max(MIN_PITCH, Math.min(MAX_PITCH, MAX_PITCH - row));
    },
    [effectiveHeaderH, rowHeight, scrollY]
  );

  // Smoothly scroll viewport ONLY when a new focusTickTrigger.seq arrives (never re-fires on zoom/resize!)
  useEffect(() => {
    if (!focusTickTrigger || focusTickTrigger.seq === lastFocusSeqRef.current) return;
    lastFocusSeqRef.current = focusTickTrigger.seq;
    const {
      pxPerTick: curPxPerTick,
      rowHeight: curRowH,
      rollBottom: curRollBottom,
      effectiveHeaderH: curHeaderH,
    } = latestLayoutRef.current;
    const totalRows = MAX_PITCH - MIN_PITCH + 1;
    const maxScrollY = Math.max(0, totalRows * curRowH - (curRollBottom - curHeaderH));
    if (typeof focusTickTrigger.scrollX === "number") {
      const nextX = Math.max(0, focusTickTrigger.scrollX);
      liveScrollXRef.current = nextX;
      setScrollX(nextX);
    } else if (typeof focusTickTrigger.tick === "number") {
      const targetX = focusTickTrigger.tick * curPxPerTick;
      const nextX = Math.max(0, targetX - 96);
      liveScrollXRef.current = nextX;
      setScrollX(nextX);
    }
    if (typeof focusTickTrigger.scrollY === "number") {
      const nextY = Math.max(0, Math.min(maxScrollY, focusTickTrigger.scrollY));
      liveScrollYRef.current = nextY;
      setScrollY(nextY);
    } else if (typeof focusTickTrigger.pitch === "number") {
      const centerPitch = Math.min(MAX_PITCH - 4, Math.max(MIN_PITCH + 6, Math.round(focusTickTrigger.pitch + 3)));
      const nextY = Math.max(
        0,
        Math.min(maxScrollY, (MAX_PITCH - centerPitch) * curRowH - (curRollBottom - curHeaderH) * 0.28)
      );
      liveScrollYRef.current = nextY;
      setScrollY(nextY);
    }
  }, [focusTickTrigger]);

  // Clamp scrollY gently when viewport height, backing lane, or velocity lane visibility shrinks scrollable bounds
  useEffect(() => {
    const totalRows = MAX_PITCH - MIN_PITCH + 1;
    const maxScrollY = Math.max(0, totalRows * rowHeight - (rollBottom - effectiveHeaderH));
    setScrollY((prev) => {
      const clamped = Math.max(0, Math.min(maxScrollY, prev));
      if (clamped !== prev) liveScrollYRef.current = clamped;
      return clamped;
    });
  }, [rollBottom, rowHeight, effectiveHeaderH]);

  // Report viewport scroll position for .utatan / autosave editor_state persistence
  useEffect(() => {
    if (!onViewportChange) return;
    const timer = window.setTimeout(() => {
      onViewportChange({ scrollX, scrollY });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [scrollX, scrollY, onViewportChange]);

  // Keep latest layout/theme/note refs for zero-re-render 60fps playhead overlay canvas
  const overlayStateRef = useRef({
    viewport,
    scrollX,
    scrollY,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    accent: engineMeta.accent,
    isLight: themePalette.isLight,
    noteRadius,
    activeNotes,
  });
  overlayStateRef.current = {
    viewport,
    scrollX,
    scrollY,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    accent: engineMeta.accent,
    isLight: themePalette.isLight,
    noteRadius,
    activeNotes,
  };

  const drawPlayheadOverlay = useCallback((tick: number, playing: boolean) => {
    const ov = overlayCanvasRef.current;
    if (!ov) return;
    const st = overlayStateRef.current;
    const dpr = window.devicePixelRatio || 1;
    const targetW = Math.floor(st.viewport.width * dpr);
    const targetH = Math.floor(st.viewport.height * dpr);
    if (ov.width !== targetW || ov.height !== targetH) {
      ov.width = targetW;
      ov.height = targetH;
    }
    const ctx = ov.getContext("2d");
    if (!ctx) return;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const W = st.viewport.width;
    const H = st.viewport.height;
    ctx.clearRect(0, 0, W, H);

    const phX = Math.round(KEY_WIDTH + tick * st.pxPerTick - st.scrollX) + 0.5;

    // Highlight active sounding notes & piano key lightly during playback
    if (playing) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(KEY_WIDTH, st.effectiveHeaderH, W - KEY_WIDTH, st.rollBottom - st.effectiveHeaderH);
      ctx.clip();
      let soundingPitch: number | null = null;
      for (let i = 0; i < st.activeNotes.length; i++) {
        const n = st.activeNotes[i];
        if (n.is_skipped) continue;
        if (tick < n.start_pos || tick > n.start_pos + n.length) continue;
        if (soundingPitch === null) soundingPitch = n.key_number;
        const nx = KEY_WIDTH + n.start_pos * st.pxPerTick - st.scrollX;
        const nw = Math.max(10, n.length * st.pxPerTick);
        const ny = st.effectiveHeaderH + (MAX_PITCH - n.key_number) * st.rowHeight - st.scrollY + 1.5;
        const nh = st.rowHeight - 3;
        if (nx + nw < KEY_WIDTH || nx > W || ny + nh < st.effectiveHeaderH || ny > st.rollBottom) continue;
        ctx.fillStyle = st.isLight ? "rgba(255,255,255,0.34)" : "rgba(255,255,255,0.28)";
        ctx.strokeStyle = st.isLight ? "#0f172a" : "#ffffff";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.roundRect(nx, ny, nw, nh, st.noteRadius);
        ctx.fill();
        ctx.stroke();
      }
      ctx.restore();

      if (soundingPitch !== null) {
        const ky = st.effectiveHeaderH + (MAX_PITCH - soundingPitch) * st.rowHeight - st.scrollY;
        const clampedTop = Math.max(st.effectiveHeaderH, ky);
        const clampedBot = Math.min(st.rollBottom, ky + st.rowHeight);
        if (clampedBot > clampedTop) {
          ctx.fillStyle = `${st.accent}48`;
          ctx.fillRect(0, clampedTop, KEY_WIDTH - 1, clampedBot - clampedTop);
        }
      }
    }

    // Playhead vertical laser line (sweeps through waveform lane & roll) + ruler cap
    if (phX >= KEY_WIDTH && phX <= W) {
      ctx.strokeStyle = st.accent;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(phX, HEADER_H);
      ctx.lineTo(phX, st.rollBottom);
      ctx.stroke();

      ctx.fillStyle = st.accent;
      ctx.beginPath();
      ctx.moveTo(phX - 5, RULER_H - 9);
      ctx.lineTo(phX + 5, RULER_H - 9);
      ctx.lineTo(phX, RULER_H);
      ctx.closePath();
      ctx.fill();
    }
    ctx.restore();
  }, []);

  // Subscribe directly to audioEngine 60fps playhead pub/sub (zero React state updates during playback!)
  useEffect(() => {
    const unsub = audioEngine.subscribePlayhead((tick, playing) => {
      drawPlayheadOverlay(tick, playing);
      if (playing) {
        const st = overlayStateRef.current;
        const x = KEY_WIDTH + tick * st.pxPerTick - st.scrollX;
        if (x > st.viewport.width - 110) {
          setScrollX((prev) => prev + (st.viewport.width - KEY_WIDTH) * 0.55);
        } else if (x < KEY_WIDTH) {
          setScrollX(Math.max(0, tick * st.pxPerTick - 80));
        }
      }
    });
    return unsub;
  }, [drawPlayheadOverlay]);

  // Redraw playhead overlay whenever static playheadTick, scroll, zoom, or viewport changes
  useEffect(() => {
    const t = isPlaying ? audioEngine.getCurrentTick() : playheadTick;
    drawPlayheadOverlay(t, isPlaying);
  }, [
    playheadTick,
    isPlaying,
    viewport,
    scrollX,
    scrollY,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    engineMeta.accent,
    themePalette.isLight,
    drawPlayheadOverlay,
  ]);

  // Observe container resize
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setViewport({
          width: Math.max(260, Math.floor(entry.contentRect.width)),
          height: Math.max(220, Math.floor(entry.contentRect.height)),
        });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Hit-testing helpers
  const hitTestNote = useCallback(
    (x: number, y: number) => {
      if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return null;
      for (let i = activeNotes.length - 1; i >= 0; i--) {
        const n = activeNotes[i];
        const nx = tickToX(n.start_pos);
        const nw = Math.max(12, n.length * pxPerTick);
        const ny = pitchToY(n.key_number) + 1.5;
        const nh = rowHeight - 3;

        if (
          selectedNoteIds.has(n.id) &&
          !n.is_slur &&
          n.mora_id &&
          n.slot_id &&
          Math.hypot(x - (nx + nw + 7), y - (ny + nh / 2)) <= 8
        ) {
          return { note: n, index: i, zone: "slur_handle" as const };
        }

        if (x >= nx && x <= nx + nw && y >= ny && y <= ny + nh) {
          if (n.reading_candidates.length > 1 && x >= nx + nw - 13 && y <= ny + 11) {
            return { note: n, index: i, zone: "candidate" as const };
          }
          if (x <= nx + 6 && nw >= 22) {
            return { note: n, index: i, zone: "resize_left" as const };
          }
          if (x >= nx + nw - 6 && nw >= 18) {
            return { note: n, index: i, zone: "resize_right" as const };
          }
          return { note: n, index: i, zone: "body" as const };
        }
      }
      return null;
    },
    [activeNotes, effectiveHeaderH, tickToX, pxPerTick, pitchToY, rowHeight, rollBottom, selectedNoteIds]
  );

  // Hit-test translucent ghost notes from other visible tracks (click to switch track)
  const hitTestGhostNote = useCallback(
    (x: number, y: number) => {
      if (ghostTracks.length === 0 || x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return null;
      for (let ti = ghostTracks.length - 1; ti >= 0; ti--) {
        const gt = ghostTracks[ti];
        for (let gi = gt.notes.length - 1; gi >= 0; gi--) {
          const gn = gt.notes[gi];
          if (gn.is_skipped) continue;
          const gnx = tickToX(gn.start_pos);
          const gnw = Math.max(8, gn.length * pxPerTick);
          const gny = pitchToY(gn.key_number) + 2;
          const gnh = Math.max(4, rowHeight - 4);
          if (x >= gnx && x <= gnx + gnw && y >= gny && y <= gny + gnh) {
            return { trackIndex: gt.trackIndex, note: gn };
          }
        }
      }
      return null;
    },
    [ghostTracks, effectiveHeaderH, tickToX, pxPerTick, pitchToY, rowHeight, rollBottom]
  );

  const hitTestSlot = useCallback(
    (x: number, y: number) => {
      if (x < KEY_WIDTH || y < RULER_H + SECTION_H || y >= HEADER_H) return null;
      for (const sl of activeSlots) {
        const x0 = tickToX(sl.start_tick);
        const x1 = tickToX(sl.end_tick);
        if (x >= x0 - 4 && x <= x1 + 4) {
          if (Math.abs(x - x0) <= 6) return { slot: sl, edge: "left" as const };
          if (Math.abs(x - x1) <= 6) return { slot: sl, edge: "right" as const };
          return { slot: sl, edge: "body" as const };
        }
      }
      return null;
    },
    [activeSlots, tickToX]
  );

  const hitTestSection = useCallback(
    (x: number, y: number) => {
      if (x < KEY_WIDTH || y < RULER_H || y > RULER_H + SECTION_H) return null;
      for (const sec of activeSections) {
        const x0 = tickToX(sec.start_tick);
        const x1 = tickToX(sec.end_tick);
        if (x >= x0 - 4 && x <= x1 + 4) {
          if (Math.abs(x - x0) <= 6) return { section: sec, edge: "left" as const };
          if (Math.abs(x - x1) <= 6) return { section: sec, edge: "right" as const };
          return { section: sec, edge: "body" as const };
        }
      }
      return null;
    },
    [activeSections, tickToX]
  );

  const hitTestPlayRange = useCallback(
    (x: number, y: number) => {
      if (!effectivePlayRange || x < KEY_WIDTH || y < 0 || y > RULER_H) return null;
      const lx0 = tickToX(effectivePlayRange.start);
      const lx1 = tickToX(effectivePlayRange.end);
      if (Math.abs(x - lx0) <= 7) return "left" as const;
      if (Math.abs(x - lx1) <= 7) return "right" as const;
      if (x > lx0 + 7 && x < lx1 - 7 && y <= 11) return "body" as const;
      return null;
    },
    [effectivePlayRange, tickToX]
  );

  const hitTestKeyboardPitch = useCallback(
    (x: number, y: number): number | null => {
      if (x < 0 || x >= KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return null;
      const rowPitch = yToPitch(y);
      // Clicking left black-key zone on a black-key row plays the black key
      if (x <= BLACK_KEY_W && BLACK_KEYS.has(((rowPitch % 12) + 12) % 12)) {
        return rowPitch;
      }
      // Otherwise resolve exact white key body spanning y
      for (let p = Math.max(MIN_PITCH, rowPitch - 1); p <= Math.min(MAX_PITCH, rowPitch + 1); p++) {
        if (BLACK_KEYS.has(((p % 12) + 12) % 12)) continue;
        const [topY, botY] = getWhiteKeyBounds(p, pitchToY, rowHeight);
        if (y >= topY && y <= botY) return p;
      }
      return rowPitch;
    },
    [effectiveHeaderH, rollBottom, yToPitch, pitchToY, rowHeight]
  );

  // Static High-DPI Studio Base Layer (NEVER re-runs on 60fps playhead ticks!)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const targetW = Math.floor(viewport.width * dpr);
    const targetH = Math.floor(viewport.height * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const W = viewport.width;
    const H = viewport.height;
    const accent = engineMeta.accent;
    const isLight = themePalette.isLight;
    const gridRgb = isLight ? "15,23,42" : "255,255,255";
    const ticksPerBar = ticksPerBeat * 4;
    const gridAlpha = (base: number) =>
      Math.min(0.45, Math.max(0.01, base * (isLight ? 1.45 : 1.0) * gridOpacity));

    // 1. Studio Theme Base
    ctx.fillStyle = themePalette.voidBg;
    ctx.fillRect(0, 0, W, H);

    // 2. Main Piano Roll Clip Area
    ctx.save();
    ctx.beginPath();
    ctx.rect(KEY_WIDTH, effectiveHeaderH, W - KEY_WIDTH, rollBottom - effectiveHeaderH);
    ctx.clip();

    // Pitch rows (Theme-aware, with E/F and B/C real-piano octave & half-octave grouping lines)
    for (let p = MIN_PITCH; p <= MAX_PITCH; p++) {
      const y = pitchToY(p);
      if (y + rowHeight < effectiveHeaderH || y > rollBottom) continue;
      const pc = p % 12;
      const isBlack = BLACK_KEYS.has(pc);
      ctx.fillStyle = isBlack ? themePalette.laneBlack : themePalette.laneWhite;
      ctx.fillRect(KEY_WIDTH, y, W - KEY_WIDTH, rowHeight);
      const isOctaveSeam = pc === 0;
      const isEFSeam = pc === 5;
      ctx.strokeStyle = isOctaveSeam
        ? `rgba(${gridRgb},${gridAlpha(0.11)})`
        : isEFSeam
          ? `rgba(${gridRgb},${gridAlpha(0.065)})`
          : `rgba(${gridRgb},${gridAlpha(0.028)})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(KEY_WIDTH, y + rowHeight - 0.5);
      ctx.lineTo(W, y + rowHeight - 0.5);
      ctx.stroke();
    }

    // Active Playback Range Boundary Shading (clearly distinguishes active [L, R] when range lock is ON)
    if (effectivePlayRange && effectivePlayRange.end > effectivePlayRange.start) {
      const rx0 = tickToX(effectivePlayRange.start);
      const rx1 = tickToX(effectivePlayRange.end);
      const veil = isLight ? "rgba(15,23,42,0.05)" : "rgba(0,0,0,0.24)";
      ctx.fillStyle = veil;
      if (rx0 > KEY_WIDTH) {
        ctx.fillRect(KEY_WIDTH, effectiveHeaderH, Math.min(W, rx0) - KEY_WIDTH, rollBottom - effectiveHeaderH);
      }
      if (rx1 < W) {
        ctx.fillRect(Math.max(KEY_WIDTH, rx1), effectiveHeaderH, W - Math.max(KEY_WIDTH, rx1), rollBottom - effectiveHeaderH);
      }
      ctx.save();
      ctx.strokeStyle = `${accent}70`;
      ctx.lineWidth = 1.2;
      ctx.setLineDash([4, 4]);
      if (rx0 >= KEY_WIDTH && rx0 <= W) {
        ctx.beginPath();
        ctx.moveTo(Math.round(rx0) + 0.5, effectiveHeaderH);
        ctx.lineTo(Math.round(rx0) + 0.5, rollBottom);
        ctx.stroke();
      }
      if (rx1 >= KEY_WIDTH && rx1 <= W) {
        ctx.beginPath();
        ctx.moveTo(Math.round(rx1) + 0.5, effectiveHeaderH);
        ctx.lineTo(Math.round(rx1) + 0.5, rollBottom);
        ctx.stroke();
      }
      ctx.restore();
    }

    // Active Slot Spotlight Band (Atmospheric focus highlight)
    const activeSlotObj = activeSlotId ? activeSlots.find((s) => s.id === activeSlotId) : null;
    if (activeSlotObj) {
      const sx0 = tickToX(activeSlotObj.start_tick);
      const sx1 = tickToX(activeSlotObj.end_tick);
      if (sx1 >= KEY_WIDTH && sx0 <= W) {
        const bandGrad = ctx.createLinearGradient(0, effectiveHeaderH, 0, rollBottom);
        bandGrad.addColorStop(0, `${accent}14`);
        bandGrad.addColorStop(0.5, `${accent}07`);
        bandGrad.addColorStop(1, `${accent}04`);
        ctx.fillStyle = bandGrad;
        ctx.fillRect(
          Math.max(KEY_WIDTH, sx0),
          effectiveHeaderH,
          Math.max(0, sx1 - Math.max(KEY_WIDTH, sx0)),
          rollBottom - effectiveHeaderH
        );

        // Delicate spotlight side boundaries
        ctx.strokeStyle = `${accent}30`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(Math.round(sx0) + 0.5, effectiveHeaderH);
        ctx.lineTo(Math.round(sx0) + 0.5, rollBottom);
        ctx.moveTo(Math.round(sx1) + 0.5, effectiveHeaderH);
        ctx.lineTo(Math.round(sx1) + 0.5, rollBottom);
        ctx.stroke();
      }
    }

    // Bar, beat, and quantization vertical lines
    const startTickVis = Math.max(0, Math.floor(xToTick(KEY_WIDTH) / ticksPerBeat) * ticksPerBeat);
    const endTickVis = xToTick(W) + ticksPerBeat * 2;
    const stepGrid = gridTicks > 0 ? Math.min(gridTicks, ticksPerBeat) : ticksPerBeat / 2;

    for (let t = Math.floor(startTickVis / stepGrid) * stepGrid; t <= endTickVis; t += stepGrid) {
      const x = Math.round(tickToX(t)) + 0.5;
      if (x < KEY_WIDTH) continue;
      const isBar = t % ticksPerBar === 0;
      const isBeat = t % ticksPerBeat === 0;
      ctx.strokeStyle = isBar
        ? `rgba(${gridRgb},${gridAlpha(0.11)})`
        : isBeat
          ? `rgba(${gridRgb},${gridAlpha(0.05)})`
          : `rgba(${gridRgb},${gridAlpha(0.02)})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, effectiveHeaderH);
      ctx.lineTo(x, rollBottom);
      ctx.stroke();
    }

    // Slur connecting Bezier arcs
    let idx = 0;
    while (idx < activeNotes.length) {
      const head = activeNotes[idx];
      if (!head.is_slur) {
        let endIdx = idx;
        while (
          endIdx + 1 < activeNotes.length &&
          activeNotes[endIdx + 1].is_slur &&
          activeNotes[endIdx + 1].slot_id === head.slot_id
        ) {
          endIdx++;
        }
        if (endIdx > idx) {
          const tail = activeNotes[endIdx];
          const dimmed = spotlight && activeSlotId && head.slot_id !== activeSlotId;
          const x1 = tickToX(head.start_pos) + Math.min(18, head.length * pxPerTick * 0.5);
          const y1 = pitchToY(head.key_number) + 1;
          const x2 = tickToX(tail.start_pos) + Math.max(10, tail.length * pxPerTick * 0.65);
          const y2 = pitchToY(tail.key_number) + 1;
          ctx.save();
          ctx.strokeStyle = accent;
          ctx.lineWidth = 1.65;
          ctx.globalAlpha = dimmed ? Math.max(0.14, spotlightDim * 0.74) : 0.88;
          ctx.beginPath();
          ctx.moveTo(x1, y1);
          ctx.quadraticCurveTo((x1 + x2) / 2, Math.min(y1, y2) - Math.min(22, 10 + (endIdx - idx) * 4), x2, y2);
          ctx.stroke();
          ctx.restore();
        }
        idx = endIdx + 1;
      } else {
        idx++;
      }
    }

    // Active drag slur preview arc
    if (dragRef.current.kind === "slur") {
      const { sourceIndex, previewSpan } = dragRef.current;
      const head = activeNotes[sourceIndex];
      const targetIdx = Math.min(activeNotes.length - 1, sourceIndex + previewSpan);
      if (head && targetIdx > sourceIndex) {
        const tail = activeNotes[targetIdx];
        const x1 = tickToX(head.start_pos) + 12;
        const y1 = pitchToY(head.key_number);
        const x2 = tickToX(tail.start_pos + tail.length * 0.6);
        const y2 = pitchToY(tail.key_number);
        ctx.save();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.quadraticCurveTo((x1 + x2) / 2, Math.min(y1, y2) - 20, x2, y2);
        ctx.stroke();
        ctx.restore();
      }
    }

    // Render translucent ghost notes from other visible tracks (harmony / multi-track reference)
    if (ghostTracks.length > 0) {
      for (const gt of ghostTracks) {
        const gColor = gt.color || "#94a3b8";
        for (let gi = 0; gi < gt.notes.length; gi++) {
          const gn = gt.notes[gi];
          if (gn.is_skipped) continue;
          const gnx = tickToX(gn.start_pos);
          const gnw = Math.max(8, gn.length * pxPerTick);
          const gny = pitchToY(gn.key_number) + 2;
          const gnh = Math.max(4, rowHeight - 4);
          if (gnx + gnw < KEY_WIDTH || gnx > W || gny + gnh < effectiveHeaderH || gny > rollBottom) continue;

          const isGhostHovered =
            hoveredGhost !== null &&
            hoveredGhost.trackIndex === gt.trackIndex &&
            hoveredGhost.noteId === gn.id;

          ctx.save();
          ctx.beginPath();
          ctx.roundRect(gnx, gny, gnw, gnh, Math.max(2, noteRadius - 1));
          ctx.fillStyle = gColor;
          ctx.globalAlpha = isGhostHovered ? (isLight ? 0.38 : 0.36) : isLight ? 0.2 : 0.18;
          ctx.fill();
          ctx.strokeStyle = gColor;
          ctx.globalAlpha = isGhostHovered ? 0.88 : isLight ? 0.45 : 0.36;
          ctx.lineWidth = isGhostHovered ? 1.4 : 1;
          ctx.stroke();
          if (gn.lyric && gnw >= 24) {
            ctx.fillStyle = isLight ? "#1e293b" : "#e2e8f0";
            ctx.globalAlpha = isGhostHovered ? 0.82 : isLight ? 0.48 : 0.38;
            ctx.font = `500 10px "Yu Gothic UI", sans-serif`;
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.fillText(gn.lyric, gnx + 5, gny + gnh / 2 + 0.5, gnw - 8);
          }
          ctx.restore();
        }
      }
    }

    // Render sculpted glassmorphic notes
    const activeDrawId = dragRef.current.kind === "draw" ? dragRef.current.draftId : null;
    for (let i = 0; i < activeNotes.length; i++) {
      const n = activeNotes[i];
      const nx = tickToX(n.start_pos);
      const nw = Math.max(10, n.length * pxPerTick);
      const ny = pitchToY(n.key_number) + 1.5;
      const nh = rowHeight - 3;

      if (nx + nw < KEY_WIDTH || nx > W || ny + nh < effectiveHeaderH || ny > rollBottom) continue;

      const isSelected = selectedNoteIds.has(n.id);
      const isHovered = hoveredNoteIds.has(n.id);
      const isActiveDrawing = activeDrawId !== null && n.id === activeDrawId;
      const hasLyric = Boolean(n.lyric) && !n.is_skipped;
      const isActivePlay = false;
      const dimmed = Boolean(
        spotlight && activeSlotId && n.slot_id !== activeSlotId && !isSelected && !isActiveDrawing
      );

      ctx.save();
      ctx.globalAlpha = dimmed ? spotlightDim : 1;
      ctx.beginPath();
      ctx.roundRect(nx, ny, nw, nh, noteRadius);

      if (isActiveDrawing) {
        ctx.fillStyle = `${accent}52`;
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.6;
        ctx.stroke();
      } else if (!hasLyric) {
        // Pre-allocated empty note capsule (subtle crystalline ghost outline)
        ctx.fillStyle = isLight
          ? isSelected
            ? "rgba(15,23,42,0.14)"
            : "rgba(15,23,42,0.055)"
          : isSelected
            ? "rgba(255,255,255,0.12)"
            : "rgba(255,255,255,0.035)";
        ctx.fill();
        ctx.strokeStyle = isLight
          ? isSelected
            ? "#0f172a"
            : "rgba(15,23,42,0.32)"
          : isSelected
            ? "#ffffff"
            : "rgba(255,255,255,0.22)";
        ctx.lineWidth = isSelected ? 1.5 : 1;
        ctx.setLineDash(n.is_skipped ? [3, 3] : [4, 2]);
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        const grad = ctx.createLinearGradient(nx, ny, nx, ny + nh);
        if (n.is_slur) {
          grad.addColorStop(0, isActivePlay ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, isLight ? 24 : -24));
          grad.addColorStop(1, isActivePlay ? accent : shadeHex(accent, isLight ? -6 : -52));
        } else {
          grad.addColorStop(0, isActivePlay ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, 14));
          grad.addColorStop(1, isActivePlay ? accent : shadeHex(accent, -18));
        }
        ctx.fillStyle = grad;
        ctx.fill();

        // Top 1px specular sheen & bottom 1px tactile shadow edge
        ctx.strokeStyle = isLight ? "rgba(255,255,255,0.45)" : "rgba(255,255,255,0.38)";
        ctx.lineWidth = 0.85;
        ctx.beginPath();
        ctx.moveTo(nx + 4, ny + 0.8);
        ctx.lineTo(nx + nw - 4, ny + 0.8);
        ctx.stroke();

        ctx.strokeStyle = isLight ? "rgba(15,23,42,0.22)" : "rgba(0,0,0,0.36)";
        ctx.lineWidth = 0.85;
        ctx.beginPath();
        ctx.moveTo(nx + 4, ny + nh - 0.6);
        ctx.lineTo(nx + nw - 4, ny + nh - 0.6);
        ctx.stroke();

        // Outer border
        ctx.beginPath();
        ctx.roundRect(nx, ny, nw, nh, noteRadius);
        if (isSelected || isHovered || isActivePlay) {
          ctx.strokeStyle = isSelected ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, isLight ? -28 : 28);
          ctx.lineWidth = isSelected ? 1.7 : 1.3;
          ctx.stroke();
        } else {
          ctx.strokeStyle = shadeHex(accent, -28);
          ctx.lineWidth = 0.8;
          ctx.stroke();
        }
      }

      // Sokuon staccato notch on trimmed tail
      if (n.is_sokuon_trimmed && nw > 12) {
        ctx.strokeStyle = "#09090b";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(nx + nw - 3.5, ny + 3);
        ctx.lineTo(nx + nw - 3.5, ny + nh - 3);
        ctx.stroke();
      }

      // Custom inline-edited or locked bar indicator on left edge
      if (n.custom_lyric !== null || n.custom_phoneme !== null || n.locked) {
        ctx.fillStyle = n.custom_lyric !== null ? "#fef08a" : "#ffffff";
        ctx.fillRect(nx + 2.5, ny + 3.5, 2, nh - 7);
      }

      // Multi-reading candidate luminous dot
      const hasCandDot = n.reading_candidates.length > 1 && nw > 16;
      if (hasCandDot) {
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(nx + nw - 5.5, ny + 5.5, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }

      const hasLangBadge = Boolean(n.lyric_language && nw >= 26 && nh >= 14);
      const badgeW = 13;

      // Crisp high-contrast kana inside capsule (white on rich light-mode jewel notes, deep charcoal on dark-mode neon notes)
      if (hasLyric && nw >= 14) {
        const rightPad = hasLangBadge ? badgeW + (hasCandDot ? 11 : 5) : 4;
        const textMaxW = Math.max(8, nw - 2 - rightPad);
        ctx.fillStyle = isLight ? "#ffffff" : "#07080a";
        ctx.font = `700 ${nw < 24 ? 10.5 : 12}px "Yu Gothic UI", "Inter", sans-serif`;
        ctx.textBaseline = "middle";
        ctx.save();
        ctx.beginPath();
        ctx.rect(nx + 2, ny, textMaxW, nh);
        ctx.clip();
        if (nw < 38) {
          ctx.textAlign = "center";
          ctx.fillText(n.lyric, nx + 2 + textMaxW / 2, ny + nh / 2 + 0.5);
        } else {
          ctx.textAlign = "left";
          ctx.fillText(n.lyric, nx + 7, ny + nh / 2 + 0.5);
        }
        ctx.restore();
      }

      // Explicit per-note rendering language micro badge (top-right corner)
      if (hasLangBadge && n.lyric_language) {
        const langCode = n.lyric_language;
        const badgeLabel = NOTE_LANG_BADGE_LABELS[langCode];
        const badgeH = Math.min(12, Math.max(10, nh - 3));
        const badgeX = nx + nw - badgeW - (hasCandDot ? 9.5 : 2.5);
        const badgeY = ny + 1.5;
        if (badgeX > nx + 4) {
          ctx.save();
          ctx.beginPath();
          ctx.roundRect(badgeX, badgeY, badgeW, badgeH, 3);
          if (hasLyric) {
            ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.36)" : "rgba(7, 9, 14, 0.56)";
            ctx.fill();
            ctx.strokeStyle = isLight ? "rgba(255, 255, 255, 0.34)" : "rgba(255, 255, 255, 0.2)";
            ctx.lineWidth = 0.7;
            ctx.stroke();
            ctx.fillStyle =
              langCode === "zh"
                ? isLight
                  ? "#fef3c7"
                  : "#fcd34d"
                : langCode === "en"
                  ? isLight
                    ? "#e0f2fe"
                    : "#7dd3fc"
                  : isLight
                    ? "#ccfbf1"
                    : "#5eead4";
          } else {
            ctx.fillStyle =
              langCode === "zh"
                ? isLight
                  ? "rgba(217, 119, 6, 0.16)"
                  : "rgba(245, 158, 11, 0.22)"
                : langCode === "en"
                  ? isLight
                    ? "rgba(2, 132, 199, 0.16)"
                    : "rgba(56, 189, 248, 0.2)"
                  : isLight
                    ? "rgba(13, 148, 136, 0.16)"
                    : "rgba(45, 212, 191, 0.2)";
            ctx.fill();
            ctx.fillStyle =
              langCode === "zh"
                ? isLight
                  ? "#b45309"
                  : "#fbbf24"
                : langCode === "en"
                  ? isLight
                    ? "#0369a1"
                    : "#38bdf8"
                  : isLight
                    ? "#0f766e"
                    : "#2dd4bf";
          }
          ctx.font = `700 8.5px "Yu Gothic UI", "Inter", sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(badgeLabel, badgeX + badgeW / 2, badgeY + badgeH / 2 + 0.5);
          ctx.restore();
        }
      }

      // Phoneme whisper below capsule
      if (showPhonemes && n.phoneme && nw >= 22 && !dimmed) {
        ctx.fillStyle = isLight ? "rgba(30, 41, 59, 0.72)" : "rgba(210, 222, 238, 0.48)";
        ctx.font = `500 9px "JetBrains Mono", Consolas, monospace`;
        ctx.textAlign = "left";
        ctx.textBaseline = "top";
        ctx.fillText(n.phoneme, nx + 3, ny + nh + 1.5);
      }

      // Slur drag handle pill
      if (isSelected && !n.is_slur && n.mora_id && n.slot_id && tool === "select") {
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.arc(nx + nw + 7, ny + nh / 2, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = isLight ? "#ffffff" : "#080a0e";
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }

      ctx.restore();
    }

    // Overflow amber ghost capsules at end of active slot
    if (activeSlotObj && slotReports[activeSlotObj.id]?.overflow_morae.length) {
      const over = slotReports[activeSlotObj.id].overflow_morae;
      const slotNotes = activeNotes.filter((n) => n.slot_id === activeSlotObj.id);
      const lastEnd = slotNotes.reduce((m, n) => Math.max(m, n.start_pos + n.length), activeSlotObj.end_tick);
      const ghostPitch = slotNotes.length > 0 ? slotNotes[slotNotes.length - 1].key_number : 67;
      const gy = pitchToY(ghostPitch) + 1.5;
      const gh = rowHeight - 3;
      const gw = Math.max(24, ticksPerBeat * 0.45 * pxPerTick);
      for (let k = 0; k < Math.min(8, over.length); k++) {
        const gx = tickToX(lastEnd) + 8 + k * (gw + 4);
        if (gx > W) break;
        ctx.save();
        ctx.fillStyle = "rgba(245, 158, 11, 0.14)";
        ctx.strokeStyle = "rgba(245, 158, 11, 0.65)";
        ctx.setLineDash([3, 2.5]);
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        ctx.roundRect(gx, gy, gw, gh, 5);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = isLight ? "#b45309" : "#fbbf24";
        ctx.font = `600 11px "Yu Gothic UI", sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(over[k].display, gx + gw / 2, gy + gh / 2 + 0.5);
        ctx.restore();
      }
    }

    // Draw-mode hover quantization ghost preview box (100% WYSIWYG floor-snapped target cell)
    if (
      tool === "draw" &&
      dragRef.current.kind === "none" &&
      hoverPos &&
      hoverPos.x >= KEY_WIDTH &&
      hoverPos.y >= effectiveHeaderH &&
      hoverPos.y <= rollBottom &&
      !(hasBackingWave && Math.abs(hoverPos.y - effectiveHeaderH) <= 4)
    ) {
      const step = gridTicks > 0 ? gridTicks : 120;
      const snapTick = quantizeFloor(xToTick(hoverPos.x), step);
      const snapPitch = yToPitch(hoverPos.y);
      const gx = tickToX(snapTick);
      const gw = Math.max(10, step * pxPerTick);
      const gy = pitchToY(snapPitch) + 1.5;
      const gh = Math.max(4, rowHeight - 3);
      if (gx + gw >= KEY_WIDTH && gx <= W && gy + gh >= effectiveHeaderH && gy <= rollBottom) {
        ctx.save();
        ctx.fillStyle = isLight ? `${accent}28` : `${accent}22`;
        ctx.strokeStyle = `${accent}b8`;
        ctx.lineWidth = 1.25;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.roundRect(gx, gy, gw, gh, noteRadius);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
        // Crisp left landing edge anchor bar
        ctx.fillStyle = accent;
        ctx.fillRect(gx + 1, gy + 2, 2.5, Math.max(2, gh - 4));
        ctx.restore();
      }
    }

    // Split laser guide
    if (tool === "split" && hoverPos) {
      const hit = hitTestNote(hoverPos.x, hoverPos.y);
      if (hit) {
        const st = quantize(xToTick(hoverPos.x), gridTicks || 60);
        if (st > hit.note.start_pos + 30 && st < hit.note.start_pos + hit.note.length - 30) {
          const sx = Math.round(tickToX(st)) + 0.5;
          const sy = pitchToY(hit.note.key_number);
          ctx.strokeStyle = isLight ? "#0f172a" : "#ffffff";
          ctx.lineWidth = 1.5;
          ctx.setLineDash([3, 2]);
          ctx.beginPath();
          ctx.moveTo(sx, sy);
          ctx.lineTo(sx, sy + rowHeight);
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }
    }

    // Slot-slice vertical laser across full roll height
    if (tool === "slot_slice" && hoverPos && hoverPos.x >= KEY_WIDTH) {
      const st = quantize(xToTick(hoverPos.x), gridTicks || 120);
      const sx = Math.round(tickToX(st)) + 0.5;
      ctx.strokeStyle = accent;
      ctx.lineWidth = 1.4;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(sx, effectiveHeaderH);
      ctx.lineTo(sx, rollBottom);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Marquee selection rectangle
    if (dragRef.current.kind === "marquee") {
      const { x0, y0, x1, y1 } = dragRef.current;
      ctx.fillStyle = `${accent}1c`;
      ctx.strokeStyle = accent;
      ctx.lineWidth = 1;
      ctx.fillRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
      ctx.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
    }

    ctx.restore(); // End main roll clip

    // 3. Optional Bottom Velocity Micro-Lane (Continuous Bar/Beat Grid + Tactile Stems)
    if (showVelocity) {
      ctx.save();
      ctx.fillStyle = themePalette.railBg;
      ctx.fillRect(KEY_WIDTH, rollBottom, W - KEY_WIDTH, VELOCITY_H);
      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.beginPath();
      ctx.moveTo(0, rollBottom + 0.5);
      ctx.lineTo(W, rollBottom + 0.5);
      ctx.stroke();

      ctx.beginPath();
      ctx.rect(KEY_WIDTH, rollBottom, W - KEY_WIDTH, VELOCITY_H);
      ctx.clip();

      // Continuous vertical bar & beat grid lines through velocity lane
      for (let t = Math.floor(startTickVis / ticksPerBeat) * ticksPerBeat; t <= endTickVis; t += ticksPerBeat) {
        const vxLine = Math.round(tickToX(t)) + 0.5;
        if (vxLine < KEY_WIDTH) continue;
        const isBar = t % ticksPerBar === 0;
        ctx.strokeStyle = isBar ? `rgba(${gridRgb},0.11)` : `rgba(${gridRgb},0.04)`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(vxLine, rollBottom);
        ctx.lineTo(vxLine, H);
        ctx.stroke();
      }

      // Subtle mid reference line
      ctx.strokeStyle = `rgba(${gridRgb},0.06)`;
      ctx.beginPath();
      ctx.moveTo(KEY_WIDTH, rollBottom + VELOCITY_H * 0.5);
      ctx.lineTo(W, rollBottom + VELOCITY_H * 0.5);
      ctx.stroke();

      for (const n of activeNotes) {
        const vx = Math.round(tickToX(n.start_pos)) + 5;
        if (vx < KEY_WIDTH - 4 || vx > W + 4) continue;
        const norm = Math.max(0.05, Math.min(1, (n.velocity || 80) / 127));
        const barH = norm * (VELOCITY_H - 16);
        const topY = H - 6 - barH;
        const isSel = selectedNoteIds.has(n.id);
        const dimmed = Boolean(spotlight && activeSlotId && n.slot_id !== activeSlotId && !isSel);

        ctx.globalAlpha = dimmed ? Math.max(0.15, spotlightDim * 0.78) : 0.94;
        ctx.strokeStyle = isSel ? (isLight ? "#0f172a" : "#ffffff") : accent;
        ctx.lineWidth = isSel ? 3 : 2.4;
        ctx.beginPath();
        ctx.moveTo(vx, H - 6);
        ctx.lineTo(vx, topY);
        ctx.stroke();

        if (isSel) {
          ctx.fillStyle = `${accent}44`;
          ctx.beginPath();
          ctx.arc(vx, topY, 6, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.fillStyle = isSel ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, 12);
        ctx.beginPath();
        ctx.arc(vx, topY, isSel ? 3.5 : 3, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      // Left gutter icon for velocity lane (pure 3-bar vector glyph, zero text)
      ctx.fillStyle = themePalette.railBg;
      ctx.fillRect(0, rollBottom, KEY_WIDTH, VELOCITY_H);
      ctx.strokeStyle = "#768091";
      ctx.lineWidth = 1.4;
      const gcx = KEY_WIDTH / 2;
      const gcy = rollBottom + VELOCITY_H / 2 + 5;
      ctx.beginPath();
      ctx.moveTo(gcx - 5, gcy);
      ctx.lineTo(gcx - 5, gcy - 6);
      ctx.moveTo(gcx, gcy);
      ctx.lineTo(gcx, gcy - 11);
      ctx.moveTo(gcx + 5, gcy);
      ctx.lineTo(gcx + 5, gcy - 8);
      ctx.stroke();
    }

    // 4. Unified 3-Lane Header: Measure Ruler + Sticky Section Lane + Sticky Phrase Slot Lane
    ctx.save();
    ctx.beginPath();
    ctx.rect(KEY_WIDTH, 0, W - KEY_WIDTH, HEADER_H);
    ctx.clip();

    // 4a. Measure Ruler (0..22px) + Interactive L/R Playback Range Locators
    ctx.fillStyle = themePalette.headerBg;
    ctx.fillRect(KEY_WIDTH, 0, W - KEY_WIDTH, RULER_H);

    if (effectivePlayRange && effectivePlayRange.end > effectivePlayRange.start) {
      const lx0 = tickToX(effectivePlayRange.start);
      const lx1 = tickToX(effectivePlayRange.end);
      const rw = Math.max(4, lx1 - lx0);
      // Translucent range track + top solid accent bar
      ctx.fillStyle = `${accent}24`;
      ctx.fillRect(lx0, 0, rw, RULER_H);
      ctx.fillStyle = accent;
      ctx.fillRect(lx0, 0, rw, 3);

      // Left Locator flag (L) pointing right
      if (lx0 >= KEY_WIDTH - 8 && lx0 <= W + 8) {
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.moveTo(lx0, 0);
        ctx.lineTo(lx0 + 8, 0);
        ctx.lineTo(lx0, 10);
        ctx.closePath();
        ctx.fill();
        ctx.fillRect(Math.round(lx0), 0, 1.5, RULER_H);
      }

      // Right Locator flag (R) pointing left
      if (lx1 >= KEY_WIDTH - 8 && lx1 <= W + 8) {
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.moveTo(lx1, 0);
        ctx.lineTo(lx1 - 8, 0);
        ctx.lineTo(lx1, 10);
        ctx.closePath();
        ctx.fill();
        ctx.fillRect(Math.round(lx1) - 1.5, 0, 1.5, RULER_H);
      }
    }

    const firstBar = Math.max(0, Math.floor(xToTick(KEY_WIDTH) / ticksPerBar));
    const lastBar = Math.ceil(xToTick(W) / ticksPerBar) + 1;
    for (let b = firstBar; b <= lastBar; b++) {
      const bx = Math.round(tickToX(b * ticksPerBar)) + 0.5;
      ctx.strokeStyle = isLight ? "rgba(15,23,42,0.22)" : "rgba(255,255,255,0.18)";
      ctx.beginPath();
      ctx.moveTo(bx, RULER_H - 7);
      ctx.lineTo(bx, RULER_H);
      ctx.stroke();
      ctx.fillStyle = isLight ? "#475569" : "#858e9e";
      ctx.font = `600 9.5px "JetBrains Mono", monospace`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(String(b + 1), bx + 4, RULER_H / 2 + 0.5);
    }

    // 4b. Sticky Section Lane (22..44px)
    ctx.fillStyle = themePalette.railBg;
    ctx.fillRect(KEY_WIDTH, RULER_H, W - KEY_WIDTH, SECTION_H);
    for (const sec of activeSections) {
      const x0 = tickToX(sec.start_tick);
      const x1 = tickToX(sec.end_tick);
      const sw = Math.max(24, x1 - x0);
      if (x1 < KEY_WIDTH || x0 > W) continue;
      ctx.save();
      ctx.fillStyle = isLight ? "rgba(15,23,42,0.045)" : "rgba(255,255,255,0.032)";
      ctx.strokeStyle = isLight ? "rgba(15,23,42,0.12)" : "rgba(255,255,255,0.09)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(x0 + 1, RULER_H + 2.5, sw - 2, SECTION_H - 5, 4.5);
      ctx.fill();
      ctx.stroke();

      // Sticky label pinned to left viewport edge when section starts offscreen left
      if (x1 > KEY_WIDTH + 24) {
        const stickyX = Math.min(x1 - 24, Math.max(KEY_WIDTH + 6, x0 + 5));
        ctx.fillStyle = sec.color;
        ctx.globalAlpha = 0.85;
        ctx.fillRect(stickyX, RULER_H + 5.5, 2.5, SECTION_H - 11);
        ctx.globalAlpha = 1;
        ctx.fillStyle = isLight ? "#1e293b" : "#cbd5e1";
        ctx.font = `700 10px "JetBrains Mono", monospace`;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(sec.label, stickyX + 7, RULER_H + SECTION_H / 2 + 0.5);
      }
      ctx.restore();
    }

    // 4c. Sticky Phrase Slot Lane (44..72px)
    ctx.fillStyle = themePalette.voidBg;
    ctx.fillRect(KEY_WIDTH, RULER_H + SECTION_H, W - KEY_WIDTH, SLOT_H);
    const slotY = RULER_H + SECTION_H + 3;
    const slotBoxH = SLOT_H - 6;

    for (const sl of activeSlots) {
      const x0 = tickToX(sl.start_tick);
      const x1 = tickToX(sl.end_tick);
      const sw = Math.max(28, x1 - x0);
      if (x1 < KEY_WIDTH || x0 > W) continue;

      const isAct = sl.id === activeSlotId;
      const rep = slotReports[sl.id];
      const isEmpty = !sl.lyric_text.trim();
      const hasOverflow = Boolean(rep && rep.overflow_morae.length > 0);
      const numLabel = String(sl.index + 1).padStart(2, "0");

      ctx.save();
      ctx.beginPath();
      ctx.roundRect(x0 + 1, slotY, sw - 2, slotBoxH, 5.5);
      if (isAct) {
        ctx.fillStyle = `${accent}20`;
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      } else if (isEmpty) {
        ctx.fillStyle = isLight ? "rgba(15,23,42,0.03)" : "rgba(255,255,255,0.025)";
        ctx.fill();
        ctx.strokeStyle = isLight ? "rgba(15,23,42,0.22)" : "rgba(255,255,255,0.18)";
        ctx.setLineDash([4, 3]);
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        ctx.fillStyle = isLight ? "rgba(255,255,255,0.75)" : "rgba(255,255,255,0.045)";
        ctx.fill();
        ctx.strokeStyle = hasOverflow
          ? "rgba(217,119,6,0.65)"
          : isLight
            ? "rgba(15,23,42,0.14)"
            : "rgba(255,255,255,0.12)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }

      const clipLeft = Math.max(KEY_WIDTH + 2, x0 + 4);
      const clipWidth = Math.max(0, x1 - 4 - clipLeft);
      if (clipWidth > 14) {
        ctx.beginPath();
        ctx.rect(clipLeft, slotY, clipWidth, slotBoxH);
        ctx.clip();

        const labelX = Math.max(KEY_WIDTH + 8, x0 + 7);
        ctx.fillStyle = isAct ? accent : isLight ? "#475569" : "#9aa5b8";
        ctx.font = `700 9.5px "JetBrains Mono", monospace`;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(numLabel, labelX, slotY + slotBoxH / 2 + 0.5);

        if (!isEmpty && clipWidth > 48) {
          ctx.fillStyle = isAct ? (isLight ? "#0f172a" : "#f1f4f8") : isLight ? "#334155" : "#a8b1bf";
          ctx.font = `500 10.5px "Yu Gothic UI", sans-serif`;
          ctx.fillText(sl.lyric_text, labelX + 20, slotY + slotBoxH / 2 + 0.5);
        } else if (isEmpty && rep && clipWidth > 42) {
          ctx.fillStyle = isLight ? "rgba(15,23,42,0.45)" : "rgba(255,255,255,0.34)";
          ctx.font = `600 9.5px "JetBrains Mono", monospace`;
          ctx.fillText(`0/${rep.note_count}`, labelX + 20, slotY + slotBoxH / 2 + 0.5);
        }
      }
      ctx.restore();
    }

    // Hairline lane dividers
    ctx.strokeStyle = isLight ? "rgba(15,23,42,0.12)" : "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(KEY_WIDTH, RULER_H - 0.5);
    ctx.lineTo(W, RULER_H - 0.5);
    ctx.moveTo(KEY_WIDTH, RULER_H + SECTION_H - 0.5);
    ctx.lineTo(W, RULER_H + SECTION_H - 0.5);
    ctx.moveTo(KEY_WIDTH, HEADER_H - 0.5);
    ctx.lineTo(W, HEADER_H - 0.5);
    ctx.stroke();
    ctx.restore();

    // 4d. Backing Audio Waveform Lane (HEADER_H .. effectiveHeaderH) when backing audio is loaded
    if (backingMeta && waveLaneH > 0) {
      const waveTop = HEADER_H;
      const waveMid = waveTop + waveLaneH / 2;
      const originSec = effectiveBackingOffsetMs / 1000;
      const blockStartX = tickToX(secToTickSigned(originSec));
      const blockEndX = tickToX(secToTickSigned(originSec + backingMeta.durationSec));
      const isDraggingWave = dragRef.current.kind === "wave_offset";

      ctx.save();
      ctx.beginPath();
      ctx.rect(KEY_WIDTH, waveTop, W - KEY_WIDTH, waveLaneH);
      ctx.clip();

      // Subtle studio recessed track background
      ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.035)" : "rgba(0, 0, 0, 0.24)";
      ctx.fillRect(KEY_WIDTH, waveTop, W - KEY_WIDTH, waveLaneH);

      // Subtle bar/beat reference lines through waveform lane for visual transient alignment
      for (let t = Math.floor(startTickVis / ticksPerBeat) * ticksPerBeat; t <= endTickVis; t += ticksPerBeat) {
        const bx = Math.round(tickToX(t)) + 0.5;
        if (bx < KEY_WIDTH) continue;
        const isBar = t % ticksPerBar === 0;
        ctx.strokeStyle = isBar
          ? `rgba(${gridRgb},${gridAlpha(0.11)})`
          : `rgba(${gridRgb},${gridAlpha(0.04)})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(bx, waveTop);
        ctx.lineTo(bx, effectiveHeaderH);
        ctx.stroke();
      }

      // Center zero-crossing reference hairline
      ctx.strokeStyle = `rgba(${gridRgb},${isLight ? 0.1 : 0.08})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(KEY_WIDTH, Math.round(waveMid) + 0.5);
      ctx.lineTo(W, Math.round(waveMid) + 0.5);
      ctx.stroke();

      const drawLeft = Math.max(KEY_WIDTH, Math.floor(blockStartX));
      const drawRight = Math.min(W, Math.ceil(blockEndX));

      if (drawRight > drawLeft && backingMeta.peaks.length > 0 && backingMeta.peaksPerSec > 0) {
        // Clip region tinted backing plate
        ctx.fillStyle = backingMuted
          ? isLight
            ? "rgba(100, 116, 139, 0.09)"
            : "rgba(148, 163, 184, 0.07)"
          : isDraggingWave
            ? `${accent}1e`
            : `${accent}12`;
        ctx.fillRect(drawLeft, waveTop + 2, drawRight - drawLeft, waveLaneH - 4);

        // Top/bottom clip edge frame
        ctx.strokeStyle = backingMuted
          ? isLight
            ? "rgba(100, 116, 139, 0.28)"
            : "rgba(148, 163, 184, 0.22)"
          : isDraggingWave
            ? `${accent}b0`
            : `${accent}48`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(drawLeft, waveTop + 2.5);
        ctx.lineTo(drawRight, waveTop + 2.5);
        ctx.moveTo(drawLeft, effectiveHeaderH - 2.5);
        ctx.lineTo(drawRight, effectiveHeaderH - 2.5);
        ctx.stroke();

        // Sample symmetric peak envelope column-by-column using TempoTimeline
        const peaks = backingMeta.peaks;
        const pps = backingMeta.peaksPerSec;
        const maxPeakIdx = peaks.length - 1;
        const maxHalfH = Math.max(6, (waveLaneH - 6) * 0.45);
        const colCount = drawRight - drawLeft;
        const amps = new Float32Array(colCount);

        for (let ci = 0; ci < colCount; ci++) {
          const px = drawLeft + ci;
          const s0 = tempoTimeline.tickToSec(xToTick(px)) - originSec;
          const s1 = tempoTimeline.tickToSec(xToTick(px + 1)) - originSec;
          if (s1 < 0 || s0 > backingMeta.durationSec) {
            amps[ci] = 0;
            continue;
          }
          const i0 = Math.max(0, Math.min(maxPeakIdx, Math.floor(Math.max(0, s0) * pps)));
          const i1 = Math.max(i0, Math.min(maxPeakIdx, Math.ceil(Math.max(0, s1) * pps)));
          const span = i1 - i0;
          const stride = span > 24 ? Math.ceil(span / 24) : 1;
          let peak = 0;
          for (let k = i0; k <= i1; k += stride) {
            const v = peaks[k];
            if (v > peak) peak = v;
          }
          if (peaks[i1] > peak) peak = peaks[i1];
          amps[ci] = Math.max(0.7, Math.pow(Math.min(1, peak), 0.85) * maxHalfH);
        }

        // Filled symmetric waveform silhouette
        ctx.beginPath();
        ctx.moveTo(drawLeft + 0.5, waveMid - amps[0]);
        for (let ci = 1; ci < colCount; ci++) {
          ctx.lineTo(drawLeft + ci + 0.5, waveMid - amps[ci]);
        }
        for (let ci = colCount - 1; ci >= 0; ci--) {
          ctx.lineTo(drawLeft + ci + 0.5, waveMid + amps[ci]);
        }
        ctx.closePath();

        const waveGrad = ctx.createLinearGradient(0, waveTop + 2, 0, effectiveHeaderH - 2);
        if (backingMuted) {
          const mutedAlpha = isLight ? 0.3 : 0.25;
          waveGrad.addColorStop(0, `rgba(148, 163, 184, ${mutedAlpha})`);
          waveGrad.addColorStop(0.5, `rgba(148, 163, 184, ${mutedAlpha * 1.35})`);
          waveGrad.addColorStop(1, `rgba(148, 163, 184, ${mutedAlpha})`);
        } else {
          waveGrad.addColorStop(0, `${accent}48`);
          waveGrad.addColorStop(0.5, `${accent}88`);
          waveGrad.addColorStop(1, `${accent}48`);
        }
        ctx.fillStyle = waveGrad;
        ctx.fill();

        // Crisp upper & lower envelope outline
        ctx.strokeStyle = backingMuted
          ? isLight
            ? "rgba(100, 116, 139, 0.55)"
            : "rgba(148, 163, 184, 0.48)"
          : isDraggingWave
            ? accent
            : `${accent}cc`;
        ctx.lineWidth = 0.9;
        ctx.beginPath();
        ctx.moveTo(drawLeft + 0.5, waveMid - amps[0]);
        for (let ci = 1; ci < colCount; ci++) {
          ctx.lineTo(drawLeft + ci + 0.5, waveMid - amps[ci]);
        }
        ctx.moveTo(drawLeft + 0.5, waveMid + amps[0]);
        for (let ci = 1; ci < colCount; ci++) {
          ctx.lineTo(drawLeft + ci + 0.5, waveMid + amps[ci]);
        }
        ctx.stroke();

        // Start & End region boundary vertical markers
        const boundaryColor = backingMuted
          ? isLight
            ? "rgba(100, 116, 139, 0.65)"
            : "rgba(148, 163, 184, 0.55)"
          : accent;
        ctx.strokeStyle = boundaryColor;
        ctx.lineWidth = 1.6;
        if (blockStartX >= KEY_WIDTH && blockStartX <= W) {
          const sx = Math.round(blockStartX) + 0.5;
          ctx.beginPath();
          ctx.moveTo(sx, waveTop + 2);
          ctx.lineTo(sx, effectiveHeaderH - 2);
          ctx.stroke();
        } else if (blockStartX < KEY_WIDTH) {
          // Subtle indicator at left viewport seam when negative offset trims leading audio
          ctx.fillStyle = `${boundaryColor}`;
          ctx.globalAlpha = 0.55;
          ctx.fillRect(KEY_WIDTH, waveTop + 3, 2, waveLaneH - 6);
          ctx.globalAlpha = 1;
        }
        if (blockEndX >= KEY_WIDTH && blockEndX <= W) {
          const ex = Math.round(blockEndX) + 0.5;
          ctx.beginPath();
          ctx.moveTo(ex, waveTop + 2);
          ctx.lineTo(ex, effectiveHeaderH - 2);
          ctx.stroke();
        }
      }

      // Bottom hairline border under waveform lane
      ctx.strokeStyle = isLight ? "rgba(15,23,42,0.14)" : "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(KEY_WIDTH, effectiveHeaderH - 0.5);
      ctx.lineTo(W, effectiveHeaderH - 0.5);
      ctx.stroke();
      ctx.restore();
    }

    // 5. Authentic Real-Piano Keyboard Strip (7 White + 5 Raised Black Keys Aligned to Pitch Lanes)
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, effectiveHeaderH, KEY_WIDTH, rollBottom - effectiveHeaderH);
    ctx.clip();

    ctx.fillStyle = themePalette.laneBlack;
    ctx.fillRect(0, effectiveHeaderH, KEY_WIDTH, rollBottom - effectiveHeaderH);

    // Determine currently hovered pitch for subtle keyboard key feedback (live playback highlight is on overlay canvas)
    let highlightedPitch: number | null = pressedKey;
    if (
      highlightedPitch === null &&
      hoverPos &&
      hoverPos.y >= effectiveHeaderH &&
      hoverPos.y <= rollBottom &&
      !(hasBackingWave && Math.abs(hoverPos.y - effectiveHeaderH) <= 4)
    ) {
      highlightedPitch =
        hoverPos.x < KEY_WIDTH ? hitTestKeyboardPitch(hoverPos.x, hoverPos.y) : yToPitch(hoverPos.y);
    }

    // Pass A: Full real-piano white keys (1.5x height for C/E/F/B, 2.0x height for D/G/A)
    for (let p = MIN_PITCH; p <= MAX_PITCH; p++) {
      const pc = p % 12;
      if (BLACK_KEYS.has(pc)) continue;
      const [topY, botY] = getWhiteKeyBounds(p, pitchToY, rowHeight);
      if (botY < effectiveHeaderH || topY > rollBottom) continue;

      const keyH = botY - topY;
      const isActiveKey = highlightedPitch === p;
      const isPressed = pressedKey === p;

      const keyGrad = ctx.createLinearGradient(0, topY, KEY_WIDTH - 1, topY);
      if (isLight) {
        keyGrad.addColorStop(0, shadeHex(themePalette.keyWhite, -9));
        keyGrad.addColorStop(0.7, themePalette.keyWhite);
        keyGrad.addColorStop(1, shadeHex(themePalette.keyWhite, -4));
      } else {
        keyGrad.addColorStop(0, shadeHex(themePalette.keyWhite, -7));
        keyGrad.addColorStop(0.75, themePalette.keyWhite);
        keyGrad.addColorStop(1, shadeHex(themePalette.keyWhite, 5));
      }
      ctx.fillStyle = keyGrad;
      ctx.fillRect(0, topY, KEY_WIDTH - 1, keyH);

      if (isActiveKey) {
        ctx.fillStyle = `${accent}${isPressed ? "42" : "22"}`;
        ctx.fillRect(0, topY, KEY_WIDTH - 1, keyH);
      }

      // Crisp right shoulder rim
      ctx.fillStyle = isLight ? "rgba(15,23,42,0.08)" : "rgba(255,255,255,0.06)";
      ctx.fillRect(KEY_WIDTH - 2, topY, 1, keyH);

      // Authentic seam between adjacent white keys (firmer at B/C octave boundary)
      const seamY = Math.round(botY) - 0.5;
      ctx.strokeStyle =
        pc === 0
          ? isLight
            ? "rgba(15,23,42,0.28)"
            : "rgba(0,0,0,0.85)"
          : isLight
            ? "rgba(15,23,42,0.16)"
            : "rgba(0,0,0,0.58)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, seamY);
      ctx.lineTo(KEY_WIDTH - 1, seamY);
      ctx.stroke();

      // C-note octave label centered cleanly inside the C pitch lane on the right face
      if (pc === 0) {
        const laneY = pitchToY(p);
        ctx.fillStyle = isActiveKey ? accent : isLight ? "#334155" : "#b8c2d2";
        ctx.font = `700 9.5px "JetBrains Mono", monospace`;
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        ctx.fillText(pitchName(p), KEY_WIDTH - 6, laneY + rowHeight / 2 + 0.5);
        ctx.fillStyle = accent;
        ctx.globalAlpha = isActiveKey ? 1 : 0.72;
        ctx.fillRect(KEY_WIDTH - 3, laneY + 2, 2, rowHeight - 4);
        ctx.globalAlpha = 1;
      }
    }

    // Visual alignment bridge ticks on right 4px shoulder for black-key pitch rows
    for (let p = MIN_PITCH; p <= MAX_PITCH; p++) {
      if (!BLACK_KEYS.has(p % 12)) continue;
      const y = pitchToY(p);
      if (y + rowHeight < effectiveHeaderH || y > rollBottom) continue;
      ctx.fillStyle = isLight ? "rgba(15,23,42,0.12)" : "rgba(0,0,0,0.42)";
      ctx.fillRect(KEY_WIDTH - 4, y, 3, rowHeight);
      // Subtle top/bottom hairline alignment tick right at the roll border
      ctx.fillStyle = isLight ? "rgba(15,23,42,0.16)" : "rgba(255,255,255,0.06)";
      ctx.fillRect(KEY_WIDTH - 6, y, 5, 1);
      ctx.fillRect(KEY_WIDTH - 6, y + rowHeight - 1, 5, 1);
    }

    // Pass B: Sculpted raised black keys overlaid strictly aligned with each black-key pitch lane
    for (let p = MIN_PITCH; p <= MAX_PITCH; p++) {
      if (!BLACK_KEYS.has(p % 12)) continue;
      const y = pitchToY(p);
      if (y + rowHeight < effectiveHeaderH || y > rollBottom) continue;

      const isActiveKey = highlightedPitch === p;
      const isPressed = pressedKey === p;
      const bkTop = y + 0.5;
      const bkH = Math.max(6, rowHeight - 1);

      // Soft cast shadow onto white keys underneath
      ctx.fillStyle = isLight ? "rgba(15,23,42,0.22)" : "rgba(0,0,0,0.52)";
      ctx.beginPath();
      ctx.roundRect(0, bkTop + 1.5, BLACK_KEY_W + 1.5, bkH, [0, 3, 3, 0]);
      ctx.fill();

      // Tactile sculpted ebony black key body
      const bkGrad = ctx.createLinearGradient(0, bkTop, BLACK_KEY_W, bkTop);
      if (isActiveKey) {
        bkGrad.addColorStop(0, shadeHex(accent, -34));
        bkGrad.addColorStop(1, isPressed ? accent : shadeHex(accent, -10));
      } else if (isLight) {
        bkGrad.addColorStop(0, "#1e222b");
        bkGrad.addColorStop(0.82, "#2f3542");
        bkGrad.addColorStop(1, "#1b1f28");
      } else {
        bkGrad.addColorStop(0, "#08090c");
        bkGrad.addColorStop(0.8, "#16181f");
        bkGrad.addColorStop(1, "#0b0c10");
      }
      ctx.fillStyle = bkGrad;
      ctx.beginPath();
      ctx.roundRect(0, bkTop, BLACK_KEY_W, bkH, [0, 2.5, 2.5, 0]);
      ctx.fill();

      // Subtle bevel highlight on black key top & front edge
      ctx.fillStyle = isActiveKey ? "rgba(255,255,255,0.28)" : "rgba(255,255,255,0.12)";
      ctx.fillRect(1, bkTop + 1, BLACK_KEY_W - 4, 1);
      ctx.fillStyle = isActiveKey ? "rgba(255,255,255,0.22)" : "rgba(255,255,255,0.08)";
      ctx.fillRect(BLACK_KEY_W - 4, bkTop + 1.5, 1.5, bkH - 3);
    }

    ctx.restore();

    // Top-left header gutter — pure minimal geometric vector glyphs (zero English text!)
    ctx.fillStyle = themePalette.railBg;
    ctx.fillRect(0, 0, KEY_WIDTH, effectiveHeaderH);
    ctx.strokeStyle = isLight ? "rgba(15,23,42,0.12)" : "rgba(255,255,255,0.06)";
    ctx.beginPath();
    ctx.moveTo(KEY_WIDTH - 0.5, 0);
    ctx.lineTo(KEY_WIDTH - 0.5, H);
    ctx.moveTo(0, RULER_H - 0.5);
    ctx.lineTo(KEY_WIDTH, RULER_H - 0.5);
    ctx.moveTo(0, RULER_H + SECTION_H - 0.5);
    ctx.lineTo(KEY_WIDTH, RULER_H + SECTION_H - 0.5);
    ctx.moveTo(0, HEADER_H - 0.5);
    ctx.lineTo(KEY_WIDTH, HEADER_H - 0.5);
    if (backingMeta) {
      ctx.moveTo(0, effectiveHeaderH - 0.5);
      ctx.lineTo(KEY_WIDTH, effectiveHeaderH - 0.5);
    }
    ctx.stroke();

    ctx.strokeStyle = "#6c7587";
    ctx.lineWidth = 1.25;
    const gx = KEY_WIDTH / 2;
    // Glyph 1 (Bar Ruler ticks)
    ctx.beginPath();
    ctx.moveTo(gx - 6, RULER_H / 2 + 2.5);
    ctx.lineTo(gx + 6, RULER_H / 2 + 2.5);
    ctx.moveTo(gx - 5, RULER_H / 2 - 2.5);
    ctx.lineTo(gx - 5, RULER_H / 2 + 2.5);
    ctx.moveTo(gx, RULER_H / 2 - 0.5);
    ctx.lineTo(gx, RULER_H / 2 + 2.5);
    ctx.moveTo(gx + 5, RULER_H / 2 - 2.5);
    ctx.lineTo(gx + 5, RULER_H / 2 + 2.5);
    ctx.stroke();
    // Glyph 2 (Section marker: bold vertical bar + two horizontal phrase lines, matching | I / | II)
    const syMid = RULER_H + SECTION_H / 2;
    ctx.fillStyle = "#858e9e";
    ctx.fillRect(gx - 6, syMid - 4, 2, 8);
    ctx.beginPath();
    ctx.moveTo(gx - 2, syMid - 2);
    ctx.lineTo(gx + 6, syMid - 2);
    ctx.moveTo(gx - 2, syMid + 2);
    ctx.lineTo(gx + 3.5, syMid + 2);
    ctx.stroke();
    // Glyph 3 (Phrase Slot brackets)
    const lyMid = RULER_H + SECTION_H + SLOT_H / 2;
    ctx.beginPath();
    ctx.moveTo(gx - 4, lyMid - 4);
    ctx.lineTo(gx - 6.5, lyMid - 4);
    ctx.lineTo(gx - 6.5, lyMid + 4);
    ctx.lineTo(gx - 4, lyMid + 4);
    ctx.moveTo(gx + 4, lyMid - 4);
    ctx.lineTo(gx + 6.5, lyMid - 4);
    ctx.lineTo(gx + 6.5, lyMid + 4);
    ctx.lineTo(gx + 4, lyMid + 4);
    ctx.moveTo(gx - 2.5, lyMid);
    ctx.lineTo(gx + 2.5, lyMid);
    ctx.stroke();

    // Glyph 4 (Backing Waveform Lane gutter: pure 5-bar symmetric wave glyph + real-time ±XXXms micro readout)
    if (backingMeta && waveLaneH > 0) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, HEADER_H, KEY_WIDTH - 1, waveLaneH);
      ctx.clip();

      const gutterMidY = HEADER_H + waveLaneH / 2;
      const isCompact = waveLaneH < 34;
      const isTall = waveLaneH >= 72;
      const iconScale = isCompact ? 0.78 : isTall ? 1.2 : 1.0;
      const wy = gutterMidY - (isCompact ? 5.5 : isTall ? 9 : 7);
      const textY = gutterMidY + (isCompact ? 6.5 : isTall ? 10 : 8);
      const bars = [2.2, 4.6, 6.2, 4.2, 2.2];
      ctx.strokeStyle = backingMuted ? "#64748b" : accent;
      ctx.lineWidth = isTall ? 1.55 : 1.4;
      ctx.lineCap = "round";
      ctx.beginPath();
      for (let bi = 0; bi < bars.length; bi++) {
        const bx = gx + (bi - 2) * (isTall ? 4 : 3.6);
        const bh = bars[bi] * iconScale;
        ctx.moveTo(bx, wy - bh);
        ctx.lineTo(bx, wy + bh);
      }
      ctx.stroke();
      ctx.lineCap = "butt";

      const msLabel = formatOffsetMs(effectiveBackingOffsetMs);
      const isOffsetActive =
        Math.round(effectiveBackingOffsetMs) !== 0 || dragRef.current.kind === "wave_offset";
      ctx.fillStyle = backingMuted
        ? "#64748b"
        : isOffsetActive
          ? accent
          : isLight
            ? "#475569"
            : "#8c96a8";
      ctx.font = `700 ${isCompact ? 8 : isTall ? 9.5 : 8.5}px "JetBrains Mono", Consolas, monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(msLabel, gx, textY, KEY_WIDTH - 6);
      ctx.restore();
    }

    // Bottom resize divider for backing waveform lane (ambient grip at rest; accent hairline + 28px pill on hover/drag)
    if (backingMeta && waveLaneH > 0) {
      const isWaveResizeDragging = dragRef.current.kind === "wave_height";
      const isWaveResizeHovered =
        !isWaveResizeDragging &&
        dragRef.current.kind === "none" &&
        hoverPos !== null &&
        Math.abs(hoverPos.y - effectiveHeaderH) <= 4;
      const dividerY = Math.round(effectiveHeaderH) - 0.5;
      const handleCenterX = KEY_WIDTH + (W - KEY_WIDTH) / 2;

      ctx.save();
      if (isWaveResizeDragging || isWaveResizeHovered) {
        ctx.fillStyle = `${accent}${isWaveResizeDragging ? "26" : "16"}`;
        ctx.fillRect(0, dividerY - 1.5, W, 3);

        ctx.strokeStyle = `${accent}${isWaveResizeDragging ? "e8" : "a8"}`;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(0, dividerY);
        ctx.lineTo(W, dividerY);
        ctx.stroke();

        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.roundRect(handleCenterX - 14, dividerY - 1.5, 28, 3, 1.5);
        ctx.fill();
      } else {
        ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.16)" : "rgba(255, 255, 255, 0.14)";
        ctx.beginPath();
        ctx.roundRect(handleCenterX - 10, dividerY - 1, 20, 2, 1);
        ctx.fill();
      }
      ctx.restore();
    }

    // Live vertical alignment guide + offset readout pill across piano roll while dragging backing waveform
    if (backingMeta && dragRef.current.kind === "wave_offset") {
      const isSnapped = dragRef.current.snapped;
      const guideX = Math.round(Math.max(KEY_WIDTH, Math.min(W, dragRef.current.guideX))) + 0.5;
      ctx.save();
      ctx.strokeStyle = isSnapped ? accent : `${accent}cc`;
      ctx.lineWidth = isSnapped ? 1.5 : 1.15;
      ctx.setLineDash(isSnapped ? [] : [4, 3]);
      ctx.beginPath();
      ctx.moveTo(guideX, HEADER_H);
      ctx.lineTo(guideX, rollBottom);
      ctx.stroke();
      ctx.setLineDash([]);

      const offsetLabel = formatOffsetMs(effectiveBackingOffsetMs);
      const badgeText = isSnapped ? offsetLabel : `${offsetLabel} \u00B7 FREE`;
      ctx.font = `700 10.5px "JetBrains Mono", Consolas, monospace`;
      const textW = ctx.measureText(badgeText).width;
      const pillW = Math.ceil(textW + 14);
      const pillH = 20;
      const pillX = Math.max(KEY_WIDTH + 6, Math.min(W - pillW - 6, guideX + 8));
      const pillY = effectiveHeaderH + 6;

      ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.9)" : "rgba(10, 14, 22, 0.92)";
      ctx.strokeStyle = isSnapped ? accent : `${accent}99`;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.roundRect(pillX, pillY, pillW, pillH, 5);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(badgeText, pillX + pillW / 2, pillY + pillH / 2 + 0.5);
      ctx.restore();
    }

    ctx.restore();
  }, [
    viewport,
    activeNotes,
    ghostTracks,
    activeSections,
    activeSlots,
    slotReports,
    activeSlotId,
    ticksPerBeat,
    backingMeta,
    hasBackingWave,
    waveLaneH,
    effectiveBackingOffsetMs,
    backingMuted,
    effectiveHeaderH,
    tempoTimeline,
    secToTickSigned,
    engineMeta,
    themePalette,
    gridOpacity,
    spotlightDim,
    noteRadius,
    tool,
    gridTicks,
    showPhonemes,
    showVelocity,
    spotlight,
    effectivePlayRange,
    pressedKey,
    hoveredGhost,
    hoveredNoteIds,
    selectedNoteIds,
    scrollX,
    scrollY,
    pxPerTick,
    rowHeight,
    rollBottom,
    tickToX,
    xToTick,
    pitchToY,
    yToPitch,
    hoverPos,
    hitTestNote,
    hitTestKeyboardPitch,
  ]);

  // Split note cleanly
  const splitNoteAt = useCallback(
    (note: NoteItem, splitTick: number) => {
      const minLen = 30;
      const clamped = Math.max(note.start_pos + minLen, Math.min(note.start_pos + note.length - minLen, splitTick));
      const lenA = clamped - note.start_pos;
      const lenB = note.start_pos + note.length - clamped;
      if (lenA < minLen || lenB < minLen) return;

      const noteA: NoteItem = { ...note, length: lenA, original_length: lenA };
      const noteB: NoteItem = {
        ...note,
        id: `n_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        start_pos: clamped,
        length: lenB,
        original_length: lenB,
        lyric: "",
        phoneme: null,
        custom_lyric: null,
        custom_phoneme: null,
        is_slur: false,
        source_note_index: null,
      };
      const next = resolveMonophonicOverlap(
        notes.flatMap((item) => (item.id === note.id ? [noteA, noteB] : [item])),
        new Set([noteA.id, noteB.id])
      );
      onCommitNotes(next);
      onSelectNotes(new Set([noteA.id, noteB.id]));
    },
    [notes, onCommitNotes, onSelectNotes]
  );

  const mergeWithNext = useCallback(
    (noteIndex: number) => {
      if (noteIndex < 0 || noteIndex >= notes.length - 1) return;
      const curr = notes[noteIndex];
      const nxt = notes[noteIndex + 1];
      const endTick = Math.max(curr.start_pos + curr.length, nxt.start_pos + nxt.length);
      const merged: NoteItem = {
        ...curr,
        length: endTick - curr.start_pos,
        original_length: endTick - curr.start_pos,
      };
      const next = resolveMonophonicOverlap(
        notes
          .filter((_, idx) => idx !== noteIndex + 1)
          .map((n, idx) => (idx === noteIndex ? merged : n)),
        new Set([merged.id])
      );
      onCommitNotes(next);
      onSelectNotes(new Set([merged.id]));
    },
    [notes, onCommitNotes, onSelectNotes]
  );

  // Paint velocity directly under pointer
  const paintVelocityAt = useCallback(
    (x: number, y: number, baseNotes: NoteItem[]): NoteItem[] => {
      const ratio = Math.max(0.05, Math.min(1, (viewport.height - 5 - y) / (VELOCITY_H - 14)));
      const newVel = Math.max(1, Math.min(127, Math.round(ratio * 127)));
      let changed = false;
      const next = baseNotes.map((n) => {
        const vx = tickToX(n.start_pos) + 4;
        if (Math.abs(x - vx) <= 14) {
          changed = true;
          return { ...n, velocity: newVel };
        }
        return n;
      });
      return changed ? next : baseNotes;
    },
    [viewport.height, tickToX]
  );

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    setBubble(null);
    setSlotMenu(null);
    setInlineEdit(null);

    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    // Middle mouse button: free 2D canvas pan (horizontal + vertical)
    if (e.button === 1) {
      e.preventDefault();
      dragRef.current = {
        kind: "pan",
        startClientX: e.clientX,
        startClientY: e.clientY,
        originScrollX: scrollX,
        originScrollY: scrollY,
      };
      if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      return;
    }

    // Velocity lane painting
    if (showVelocity && y > rollBottom && x >= KEY_WIDTH) {
      dragRef.current = { kind: "velocity" };
      setPreviewNotesSynced(paintVelocityAt(x, y, activeNotes));
      return;
    }

    // Backing Audio Waveform Lane bottom resize handle (takes precedence over wave drag & note roll)
    if (hasBackingWave && e.button === 0 && Math.abs(y - effectiveHeaderH) <= 4) {
      dragRef.current = {
        kind: "wave_height",
        startClientY: e.clientY,
        originH: waveLaneH,
        currentH: waveLaneH,
      };
      setPreviewWaveH(waveLaneH);
      if (canvasRef.current) canvasRef.current.style.cursor = "ns-resize";
      return;
    }

    // Backing Audio Waveform Lane direct drag alignment (left mouse button)
    if (hasBackingWave && y >= HEADER_H && y < effectiveHeaderH && x >= KEY_WIDTH) {
      if (e.button === 0) {
        const rawTick = (x - KEY_WIDTH + scrollX) / pxPerTick;
        const anchorSec = tickToSecSigned(rawTick);
        if (wavePreviewTimerRef.current !== null) {
          window.clearTimeout(wavePreviewTimerRef.current);
          wavePreviewTimerRef.current = null;
        }
        lastWavePreviewTimeRef.current = 0;
        lastWavePreviewMsRef.current = backingOffsetMs;
        dragRef.current = {
          kind: "wave_offset",
          anchorSec,
          originOffsetMs: backingOffsetMs,
          currentOffsetMs: backingOffsetMs,
          guideX: x,
          snapped: !(e.ctrlKey || e.metaKey),
          moved: false,
          startClientX: e.clientX,
          lastClientX: e.clientX,
          lastClientY: e.clientY,
          lastX: x,
          lastY: y,
        };
        setPreviewBackingOffsetMs(backingOffsetMs);
        if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      }
      return;
    }

    // Slot lane interactions
    if (y >= RULER_H + SECTION_H && y < HEADER_H && x >= KEY_WIDTH) {
      const hitSl = hitTestSlot(x, y);
      if (e.button === 2 && hitSl) {
        onSelectSlot(hitSl.slot.id);
        setSlotMenu({
          x: Math.min(window.innerWidth - 150, e.clientX + 4),
          y: Math.min(window.innerHeight - 90, e.clientY + 6),
          slot: hitSl.slot,
          tick: quantize(xToTick(x), gridTicks || 120),
        });
        return;
      }
      if (hitSl) {
        onSelectSlot(hitSl.slot.id);
        if (tool === "slot_slice") {
          onSplitSlotAtTick(hitSl.slot.id, quantize(xToTick(x), gridTicks || 120));
          return;
        }
        if (hitSl.edge === "left" || hitSl.edge === "right") {
          dragRef.current = { kind: "slot_edge", slotId: hitSl.slot.id, edge: hitSl.edge };
        }
      }
      return;
    }

    // Section lane interactions
    if (y >= RULER_H && y < RULER_H + SECTION_H && x >= KEY_WIDTH) {
      const hitSec = hitTestSection(x, y);
      if (hitSec && (hitSec.edge === "left" || hitSec.edge === "right")) {
        dragRef.current = { kind: "section_edge", sectionId: hitSec.section.id, edge: hitSec.edge };
      }
      return;
    }

    // Measure ruler: L/R locator drag, Shift+drag custom range draw, or playhead seek
    if (y < RULER_H && x >= KEY_WIDTH) {
      if (e.shiftKey) {
        const anchor = quantize(xToTick(x), gridTicks || 120);
        dragRef.current = { kind: "range_create", anchorTick: anchor };
        setPreviewRangeSynced({ start: anchor, end: anchor + (gridTicks || 240) });
        return;
      }
      const rangeHit = hitTestPlayRange(x, y);
      if (rangeHit === "left" && effectivePlayRange) {
        dragRef.current = { kind: "range_left", originEnd: effectivePlayRange.end };
        return;
      }
      if (rangeHit === "right" && effectivePlayRange) {
        dragRef.current = { kind: "range_right", originStart: effectivePlayRange.start };
        return;
      }
      if (rangeHit === "body" && effectivePlayRange) {
        dragRef.current = {
          kind: "range_move",
          offsetTick: xToTick(x) - effectivePlayRange.start,
          span: effectivePlayRange.end - effectivePlayRange.start,
        };
        return;
      }
      onSeekPlayhead(quantize(xToTick(x), gridTicks || 120));
      dragRef.current = { kind: "ruler" };
      return;
    }

    // Authentic piano key sustained audition + vertical glissando
    if (x < KEY_WIDTH && y >= effectiveHeaderH && y <= rollBottom) {
      if (e.button === 0) {
        const kp = hitTestKeyboardPitch(x, y);
        if (kp !== null) {
          setPressedKey(kp);
          dragRef.current = { kind: "keyboard", lastPitch: kp };
          if (onStartPitchSustain) {
            sustainActiveRef.current = true;
            onStartPitchSustain(kp);
          } else {
            onPreviewKeyboardKey(kp);
          }
        }
      }
      return;
    }

    // Ignore clicks in top-left gutter or outside active roll bounds
    if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) {
      return;
    }

    // Slot slice tool directly on main canvas
    if (tool === "slot_slice" && x >= KEY_WIDTH) {
      const sliceTick = quantize(xToTick(x), gridTicks || 120);
      const targetSlot = activeSlots.find((s) => sliceTick > s.start_tick + 60 && sliceTick < s.end_tick - 60);
      if (targetSlot) {
        onSplitSlotAtTick(targetSlot.id, sliceTick);
      }
      return;
    }

    const hit = hitTestNote(x, y);

    if (e.button === 2) {
      if (hit) {
        if (!selectedNoteIds.has(hit.note.id)) {
          onSelectNotes(new Set([hit.note.id]));
        }
        setBubble({
          x: Math.min(window.innerWidth - 190, e.clientX + 6),
          y: Math.min(window.innerHeight - 170, e.clientY + 6),
          note: hit.note,
          noteIndex: hit.index,
        });
      }
      return;
    }

    if (tool === "split") {
      if (hit) {
        splitNoteAt(hit.note, quantize(xToTick(x), gridTicks || 60));
        return;
      }
      if (e.button === 0 && onSelectGhostTrack) {
        const ghostHit = hitTestGhostNote(x, y);
        if (ghostHit) {
          setHoveredGhost(null);
          onSelectGhostTrack(ghostHit.trackIndex, ghostHit.note);
        }
      }
      return;
    }

    if (tool === "merge") {
      if (hit) {
        mergeWithNext(hit.index);
        return;
      }
      if (e.button === 0 && onSelectGhostTrack) {
        const ghostHit = hitTestGhostNote(x, y);
        if (ghostHit) {
          setHoveredGhost(null);
          onSelectGhostTrack(ghostHit.trackIndex, ghostHit.note);
        }
      }
      return;
    }

    if (tool === "draw") {
      const pitch = yToPitch(y);
      const step = gridTicks > 0 ? gridTicks : 120;
      const startTick = quantizeFloor(xToTick(x), step);
      const initialEnd = startTick + step;
      const draftId = `n_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      const draftNote = createDraftNote(draftId, startTick, step, pitch, activeSlotId);

      if (onStartPitchSustain) {
        sustainActiveRef.current = true;
        onStartPitchSustain(pitch);
      } else {
        onPreviewKeyboardKey(pitch);
      }

      dragRef.current = {
        kind: "draw",
        draftId,
        anchorTick: startTick,
        startTick,
        pitch,
        currentEndTick: initialEnd,
      };
      setPreviewNotesSynced(resolveMonophonicOverlap([...notes, draftNote], new Set([draftId])));
      return;
    }

    // Select / micro-edit mode
    if (hit) {
      if (hit.note.slot_id) onSelectSlot(hit.note.slot_id);

      if (hit.zone === "candidate") {
        onSelectNotes(new Set([hit.note.id]));
        setBubble({
          x: Math.min(window.innerWidth - 190, e.clientX + 4),
          y: Math.min(window.innerHeight - 170, e.clientY + 8),
          note: hit.note,
          noteIndex: hit.index,
        });
        return;
      }

      if (hit.zone === "slur_handle" && hit.note.mora_id && hit.note.slot_id) {
        const slot = activeSlots.find((s) => s.id === hit.note.slot_id);
        const curSpan = slot?.slur_spans[hit.note.mora_id] ?? 0;
        dragRef.current = {
          kind: "slur",
          slotId: hit.note.slot_id,
          moraId: hit.note.mora_id,
          sourceIndex: hit.index,
          originSpan: curSpan,
          previewSpan: curSpan,
        };
        return;
      }

      if (hit.zone === "resize_right") {
        onSelectNotes(new Set([hit.note.id]));
        let maxEndTick: number | null = null;
        for (const other of notes) {
          if (other.id === hit.note.id) continue;
          if (other.start_pos >= hit.note.start_pos + MIN_NOTE_TICKS) {
            if (maxEndTick === null || other.start_pos < maxEndTick) {
              maxEndTick = other.start_pos;
            }
          }
        }
        dragRef.current = {
          kind: "resize_right",
          noteId: hit.note.id,
          startClientX: e.clientX,
          originStart: hit.note.start_pos,
          originLength: hit.note.length,
          maxEndTick,
        };
        return;
      }

      if (hit.zone === "resize_left") {
        onSelectNotes(new Set([hit.note.id]));
        let prevMaxEnd = 0;
        for (const other of notes) {
          if (other.id === hit.note.id) continue;
          if (other.start_pos < hit.note.start_pos) {
            prevMaxEnd = Math.max(prevMaxEnd, other.start_pos + other.length);
          }
        }
        dragRef.current = {
          kind: "resize_left",
          noteId: hit.note.id,
          startClientX: e.clientX,
          originStart: hit.note.start_pos,
          originEnd: hit.note.start_pos + hit.note.length,
          minStartTick: Math.min(prevMaxEnd, hit.note.start_pos),
        };
        return;
      }

      let nextSel: Set<string>;
      if (e.shiftKey) {
        nextSel = new Set(selectedNoteIds);
        if (nextSel.has(hit.note.id)) nextSel.delete(hit.note.id);
        else nextSel.add(hit.note.id);
      } else if (selectedNoteIds.has(hit.note.id)) {
        nextSel = new Set(selectedNoteIds);
      } else {
        nextSel = new Set([hit.note.id]);
      }
      onSelectNotes(nextSel);
      if (onStartNoteSustain) {
        sustainActiveRef.current = true;
        onStartNoteSustain(hit.note, hit.note.key_number);
      } else {
        onPreviewNote(hit.note, hit.note.key_number, true);
      }

      const origins = new Map<string, { start_pos: number; key_number: number }>();
      for (const n of notes) {
        if (nextSel.has(n.id)) origins.set(n.id, { start_pos: n.start_pos, key_number: n.key_number });
      }
      dragRef.current = {
        kind: "move",
        anchorNoteId: hit.note.id,
        startClientX: e.clientX,
        startClientY: e.clientY,
        originNotes: origins,
        lastPreviewPitch: hit.note.key_number,
      };
      return;
    }

    // Clicking a translucent ghost note from another track switches directly to that track without moving scroll
    if (e.button === 0 && onSelectGhostTrack) {
      const ghostHit = hitTestGhostNote(x, y);
      if (ghostHit) {
        setHoveredGhost(null);
        onSelectGhostTrack(ghostHit.trackIndex, ghostHit.note);
        return;
      }
    }

    onSelectNotes(new Set());
    dragRef.current = { kind: "marquee", x0: x, y0: y, x1: x, y1: y };
  };

  const processPointerMove = (
    clientX: number,
    clientY: number,
    x: number,
    y: number,
    _shiftKey: boolean,
    freeDragKey: boolean
  ) => {
    setHoverPos({ x, y });

    const drag = dragRef.current;
    if (drag.kind === "none") {
      const onWaveResize = hasBackingWave && Math.abs(y - effectiveHeaderH) <= 4;
      if (onWaveResize) {
        onHoverNote(null);
        setHoveredGhost((prev) => (prev ? null : prev));
        if (canvasRef.current) {
          canvasRef.current.style.cursor = "ns-resize";
        }
        return;
      }

      const hit = hitTestNote(x, y);
      onHoverNote(hit ? hit.note : null);
      const ghostHit =
        !hit && tool !== "draw" && tool !== "slot_slice" && onSelectGhostTrack
          ? hitTestGhostNote(x, y)
          : null;
      setHoveredGhost((prev) => {
        if (!ghostHit) return prev ? null : prev;
        if (prev && prev.trackIndex === ghostHit.trackIndex && prev.noteId === ghostHit.note.id) return prev;
        return { trackIndex: ghostHit.trackIndex, noteId: ghostHit.note.id };
      });
      if (canvasRef.current) {
        const hitRange = hitTestPlayRange(x, y);
        const hitSl = hitTestSlot(x, y);
        const hitSec = hitTestSection(x, y);
        const inWaveLane = hasBackingWave && x >= KEY_WIDTH && y >= HEADER_H && y < effectiveHeaderH;
        if (hitRange === "left" || hitRange === "right") {
          canvasRef.current.style.cursor = "ew-resize";
        } else if (hitRange === "body") {
          canvasRef.current.style.cursor = "grab";
        } else if (inWaveLane) {
          canvasRef.current.style.cursor = "ew-resize";
        } else if (x < KEY_WIDTH && y >= effectiveHeaderH && y <= rollBottom) {
          canvasRef.current.style.cursor = "pointer";
        } else if (showVelocity && y > rollBottom && x >= KEY_WIDTH) {
          canvasRef.current.style.cursor = "ns-resize";
        } else if (hitSl && (hitSl.edge === "left" || hitSl.edge === "right")) {
          canvasRef.current.style.cursor = "ew-resize";
        } else if (hitSec && (hitSec.edge === "left" || hitSec.edge === "right")) {
          canvasRef.current.style.cursor = "ew-resize";
        } else if (hitSl) {
          canvasRef.current.style.cursor = tool === "slot_slice" ? "crosshair" : "pointer";
        } else if (tool === "split" || tool === "slot_slice") {
          canvasRef.current.style.cursor = "crosshair";
        } else if (tool === "draw") {
          canvasRef.current.style.cursor = DRAW_PEN_CURSOR;
        } else if (tool === "merge") {
          canvasRef.current.style.cursor = "copy";
        } else if (
          hit?.zone === "resize_right" ||
          hit?.zone === "resize_left" ||
          hit?.zone === "slur_handle"
        ) {
          canvasRef.current.style.cursor = "ew-resize";
        } else if (hit?.zone === "candidate") {
          canvasRef.current.style.cursor = "pointer";
        } else if (hit) {
          canvasRef.current.style.cursor = "grab";
        } else if (ghostHit) {
          canvasRef.current.style.cursor = "pointer";
        } else {
          canvasRef.current.style.cursor = "default";
        }
      }
      return;
    }

    if (drag.kind === "wave_height") {
      const nextH = Math.max(
        MIN_WAVE_LANE_H,
        Math.min(MAX_WAVE_LANE_H, Math.round(drag.originH + (clientY - drag.startClientY)))
      );
      drag.currentH = nextH;
      setPreviewWaveH(nextH);
      if (canvasRef.current) canvasRef.current.style.cursor = "ns-resize";
      return;
    }

    if (drag.kind === "pan") {
      const dx = clientX - drag.startClientX;
      const dy = clientY - drag.startClientY;
      const totalRows = MAX_PITCH - MIN_PITCH + 1;
      const maxScrollY = Math.max(0, totalRows * rowHeight - (rollBottom - effectiveHeaderH));
      const nextX = Math.max(0, drag.originScrollX - dx);
      const nextY = Math.max(0, Math.min(maxScrollY, drag.originScrollY - dy));
      liveScrollXRef.current = nextX;
      liveScrollYRef.current = nextY;
      setScrollX(nextX);
      setScrollY(nextY);
      if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      return;
    }

    if (drag.kind === "wave_offset") {
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;

      const rawTick = (x - KEY_WIDTH + scrollX) / pxPerTick;
      const curSec = tickToSecSigned(rawTick);
      const rawMs = drag.originOffsetMs + (curSec - drag.anchorSec) * 1000;
      let nextMs: number;
      let snapped: boolean;

      if (!freeDragKey) {
        snapped = true;
        const rawOriginTick = secToTickSigned(rawMs / 1000);
        const zeroDistPx = Math.abs(rawOriginTick) * pxPerTick;
        const playheadDistPx = Math.abs(rawOriginTick - playheadTick) * pxPerTick;
        if (zeroDistPx <= 10 || playheadDistPx <= 10) {
          if (zeroDistPx <= playheadDistPx) {
            nextMs = 0;
          } else {
            nextMs = Math.round(tickToSecSigned(playheadTick) * 1000);
          }
        } else {
          const step = gridTicks > 0 ? gridTicks : Math.max(60, Math.round(ticksPerBeat / 4));
          const snappedTick = Math.round(rawOriginTick / step) * step;
          nextMs = Math.round(tickToSecSigned(snappedTick) * 1000);
        }
      } else {
        snapped = false;
        nextMs = Math.round(rawMs);
      }

      nextMs = Math.max(-600000, Math.min(600000, nextMs));
      if (nextMs === 0) nextMs = 0;

      drag.currentOffsetMs = nextMs;
      drag.snapped = snapped;
      const guideTick = secToTickSigned(drag.anchorSec + (nextMs - drag.originOffsetMs) / 1000);
      drag.guideX = Math.max(KEY_WIDTH, Math.min(viewport.width, tickToX(guideTick)));
      if (Math.abs(clientX - drag.startClientX) >= 1 || nextMs !== drag.originOffsetMs) {
        drag.moved = true;
      }

      setPreviewBackingOffsetMs(nextMs);

      if (onPreviewBackingOffsetMs && nextMs !== lastWavePreviewMsRef.current) {
        const now = performance.now();
        const elapsed = now - lastWavePreviewTimeRef.current;
        if (elapsed >= 40) {
          if (wavePreviewTimerRef.current !== null) {
            window.clearTimeout(wavePreviewTimerRef.current);
            wavePreviewTimerRef.current = null;
          }
          lastWavePreviewTimeRef.current = now;
          lastWavePreviewMsRef.current = nextMs;
          onPreviewBackingOffsetMs(nextMs);
        } else {
          if (wavePreviewTimerRef.current !== null) {
            window.clearTimeout(wavePreviewTimerRef.current);
          }
          wavePreviewTimerRef.current = window.setTimeout(() => {
            wavePreviewTimerRef.current = null;
            if (dragRef.current.kind !== "wave_offset") return;
            const latestMs = dragRef.current.currentOffsetMs;
            if (latestMs !== lastWavePreviewMsRef.current) {
              lastWavePreviewTimeRef.current = performance.now();
              lastWavePreviewMsRef.current = latestMs;
              onPreviewBackingOffsetMs(latestMs);
            }
          }, Math.max(1, Math.ceil(40 - elapsed)));
        }
      }

      if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      return;
    }

    if (drag.kind === "keyboard") {
      const clampedX = Math.max(0, Math.min(KEY_WIDTH - 1, x));
      const clampedY = Math.max(effectiveHeaderH, Math.min(rollBottom, y));
      const kp = hitTestKeyboardPitch(clampedX, clampedY);
      if (kp !== null && kp !== drag.lastPitch) {
        drag.lastPitch = kp;
        setPressedKey(kp);
        if (onUpdatePitchSustain) {
          onUpdatePitchSustain(kp);
        } else if (onStartPitchSustain) {
          sustainActiveRef.current = true;
          onStartPitchSustain(kp);
        } else {
          onPreviewKeyboardKey(kp);
        }
      }
      return;
    }

    if (drag.kind === "velocity") {
      setPreviewNotesSynced(paintVelocityAt(x, y, latestPreviewNotesRef.current ?? notes));
      return;
    }

    if (drag.kind === "ruler") {
      onSeekPlayhead(quantize(xToTick(x), gridTicks || 120));
      return;
    }

    if (drag.kind === "range_left") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const tick = quantize(xToTick(x), step);
      const nextStart = Math.max(0, Math.min(drag.originEnd - Math.max(120, step), tick));
      setPreviewRangeSynced({ start: nextStart, end: drag.originEnd });
      return;
    }

    if (drag.kind === "range_right") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const tick = quantize(xToTick(x), step);
      const nextEnd = Math.max(drag.originStart + Math.max(120, step), tick);
      setPreviewRangeSynced({ start: drag.originStart, end: nextEnd });
      return;
    }

    if (drag.kind === "range_move") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const nextStart = Math.max(0, quantize(xToTick(x) - drag.offsetTick, step));
      setPreviewRangeSynced({ start: nextStart, end: nextStart + drag.span });
      return;
    }

    if (drag.kind === "range_create") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const curTick = quantize(xToTick(x), step);
      const s = Math.min(drag.anchorTick, curTick);
      const eTick = Math.max(s + Math.max(120, step), Math.max(drag.anchorTick, curTick));
      setPreviewRangeSynced({ start: s, end: eTick });
      return;
    }

    if (drag.kind === "slot_edge") {
      const tick = quantize(xToTick(x), gridTicks || 120);
      setPreviewSlotsSynced(
        slots.map((sl) => {
          if (sl.id !== drag.slotId) return sl;
          if (drag.edge === "left") return { ...sl, start_tick: Math.min(sl.end_tick - 120, Math.max(0, tick)) };
          return { ...sl, end_tick: Math.max(sl.start_tick + 120, tick) };
        })
      );
      return;
    }

    if (drag.kind === "section_edge") {
      const tick = quantize(xToTick(x), gridTicks || 120);
      setPreviewSectionsSynced(
        sections.map((sec) => {
          if (sec.id !== drag.sectionId) return sec;
          if (drag.edge === "left") return { ...sec, start_tick: Math.min(sec.end_tick - 240, Math.max(0, tick)) };
          return { ...sec, end_tick: Math.max(sec.start_tick + 240, tick) };
        })
      );
      return;
    }

    if (drag.kind === "move") {
      const dtRaw = (clientX - drag.startClientX) / pxPerTick;
      const dt = gridTicks > 0 ? Math.round(dtRaw / gridTicks) * gridTicks : Math.round(dtRaw);
      const dp = -Math.round((clientY - drag.startClientY) / rowHeight);

      const anchorOrigin = drag.originNotes.get(drag.anchorNoteId);
      if (anchorOrigin) {
        const previewPitch = Math.max(MIN_PITCH, Math.min(MAX_PITCH, anchorOrigin.key_number + dp));
        if (previewPitch !== drag.lastPreviewPitch) {
          const anchorNote = notes.find((n) => n.id === drag.anchorNoteId);
          if (anchorNote) {
            if (onUpdateNoteSustainPitch) {
              onUpdateNoteSustainPitch(anchorNote, previewPitch);
            } else {
              onPreviewNote(anchorNote, previewPitch, false);
            }
          } else if (onUpdatePitchSustain) {
            onUpdatePitchSustain(previewPitch);
          } else {
            audioEngine.triggerPreview(previewPitch, 0.18, 0.65, auditionMode, "あ");
          }
          drag.lastPreviewPitch = previewPitch;
        }
      }

      const movedIds = new Set(drag.originNotes.keys());
      const moved = notes.map((n) => {
        const orig = drag.originNotes.get(n.id);
        if (!orig) return n;
        return {
          ...n,
          start_pos: Math.max(0, orig.start_pos + dt),
          key_number: Math.max(MIN_PITCH, Math.min(MAX_PITCH, orig.key_number + dp)),
        };
      });
      setPreviewNotesSynced(resolveMonophonicOverlap(moved, movedIds));
      return;
    }

    if (drag.kind === "resize_right") {
      const dtRaw = (clientX - drag.startClientX) / pxPerTick;
      const minLen = gridTicks > 0 ? Math.min(gridTicks, 60) : MIN_NOTE_TICKS;
      const rawLen =
        gridTicks > 0
          ? Math.max(minLen, Math.round((drag.originLength + dtRaw) / gridTicks) * gridTicks)
          : Math.max(MIN_NOTE_TICKS, Math.round(drag.originLength + dtRaw));
      const maxAllowed =
        drag.maxEndTick !== null ? Math.max(MIN_NOTE_TICKS, drag.maxEndTick - drag.originStart) : Infinity;
      const clampedLen = Math.max(Math.min(minLen, maxAllowed), Math.min(rawLen, maxAllowed));
      const updated = notes.map((n) =>
        n.id === drag.noteId ? { ...n, length: clampedLen, original_length: clampedLen } : n
      );
      setPreviewNotesSynced(resolveMonophonicOverlap(updated, new Set([drag.noteId])));
      return;
    }

    if (drag.kind === "resize_left") {
      const dtRaw = (clientX - drag.startClientX) / pxPerTick;
      const minLen = gridTicks > 0 ? Math.min(gridTicks, 60) : MIN_NOTE_TICKS;
      const effectiveMinLen = Math.max(MIN_NOTE_TICKS, Math.min(minLen, drag.originEnd - drag.originStart));
      const maxStart = drag.originEnd - effectiveMinLen;
      const rawStart = Math.max(drag.minStartTick, drag.originStart + dtRaw);
      const snappedStart = quantize(rawStart, gridTicks);
      const nextStart =
        drag.minStartTick <= maxStart
          ? Math.max(drag.minStartTick, Math.min(maxStart, snappedStart))
          : drag.originStart;
      const nextLen = Math.max(MIN_NOTE_TICKS, drag.originEnd - nextStart);
      const updated = notes.map((n) =>
        n.id === drag.noteId
          ? { ...n, start_pos: nextStart, length: nextLen, original_length: nextLen }
          : n
      );
      setPreviewNotesSynced(resolveMonophonicOverlap(updated, new Set([drag.noteId])));
      return;
    }

    if (drag.kind === "slur") {
      const cursorTick = xToTick(x);
      let span = 0;
      for (let i = drag.sourceIndex + 1; i < notes.length; i++) {
        if (notes[i].slot_id !== drag.slotId) break;
        if (cursorTick >= notes[i].start_pos + notes[i].length * 0.25) {
          span = i - drag.sourceIndex;
        } else {
          break;
        }
      }
      drag.previewSpan = span;
      setHoverPos({ x, y });
      return;
    }

    if (drag.kind === "draw") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const rawTick = xToTick(x);
      let nextStart: number;
      let nextEnd: number;
      if (rawTick >= drag.anchorTick) {
        nextStart = drag.anchorTick;
        nextEnd = Math.max(drag.anchorTick + step, Math.ceil(rawTick / step) * step);
      } else {
        nextStart = quantizeFloor(rawTick, step);
        nextEnd = drag.anchorTick + step;
      }

      const nextPitch = yToPitch(Math.max(effectiveHeaderH, Math.min(rollBottom, y)));
      if (nextPitch !== drag.pitch) {
        drag.pitch = nextPitch;
        if (onUpdatePitchSustain) {
          onUpdatePitchSustain(nextPitch);
        }
      }

      drag.startTick = nextStart;
      drag.currentEndTick = nextEnd;
      const draftNote = createDraftNote(
        drag.draftId,
        nextStart,
        Math.max(step, nextEnd - nextStart),
        drag.pitch,
        activeSlotId
      );
      setPreviewNotesSynced(resolveMonophonicOverlap([...notes, draftNote], new Set([drag.draftId])));
      return;
    }

    if (drag.kind === "marquee") {
      drag.x1 = x;
      drag.y1 = y;
      const minX = Math.min(drag.x0, drag.x1);
      const maxX = Math.max(drag.x0, drag.x1);
      const minY = Math.min(drag.y0, drag.y1);
      const maxY = Math.max(drag.y0, drag.y1);
      const inside = new Set<string>();
      for (const n of notes) {
        const nx = tickToX(n.start_pos);
        const nw = Math.max(10, n.length * pxPerTick);
        const ny = pitchToY(n.key_number);
        if (nx + nw >= minX && nx <= maxX && ny + rowHeight >= minY && ny <= maxY) {
          inside.add(n.id);
        }
      }
      onSelectNotes(inside);
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    processPointerMove(e.clientX, e.clientY, x, y, e.shiftKey, e.ctrlKey || e.metaKey);
  };

  const finishInteraction = () => {
    setPressedKey(null);
    stopSustainSafely();

    const drag = dragRef.current;
    if (drag.kind === "none") return;
    dragRef.current = { kind: "none" };

    if (canvasRef.current) {
      canvasRef.current.style.cursor = defaultCursorForTool(tool);
    }

    if (drag.kind === "pan" || drag.kind === "keyboard") {
      return;
    }

    if (drag.kind === "wave_height") {
      const nextH = drag.currentH;
      setPreviewWaveH(null);
      if (nextH !== drag.originH) {
        onBackingWaveHeightChange?.(nextH);
      }
      return;
    }

    if (drag.kind === "wave_offset") {
      if (wavePreviewTimerRef.current !== null) {
        window.clearTimeout(wavePreviewTimerRef.current);
        wavePreviewTimerRef.current = null;
      }
      setPreviewBackingOffsetMs(null);
      if (drag.moved && drag.currentOffsetMs !== drag.originOffsetMs) {
        onChangeBackingOffsetMs?.(drag.currentOffsetMs);
      } else if (
        drag.moved &&
        lastWavePreviewMsRef.current !== null &&
        lastWavePreviewMsRef.current !== drag.originOffsetMs
      ) {
        onPreviewBackingOffsetMs?.(drag.originOffsetMs);
      }
      lastWavePreviewMsRef.current = null;
      return;
    }

    if (
      drag.kind === "range_left" ||
      drag.kind === "range_right" ||
      drag.kind === "range_move" ||
      drag.kind === "range_create"
    ) {
      const committed = latestPreviewRangeRef.current;
      setPreviewRangeSynced(null);
      if (committed) {
        onChangePlayRange(committed, true);
      }
      return;
    }

    if (
      drag.kind === "move" ||
      drag.kind === "resize_right" ||
      drag.kind === "resize_left" ||
      drag.kind === "velocity"
    ) {
      const pending = latestPreviewNotesRef.current;
      setPreviewNotesSynced(null);
      if (pending) {
        const priorityIds =
          drag.kind === "move"
            ? new Set(drag.originNotes.keys())
            : drag.kind === "resize_right" || drag.kind === "resize_left"
              ? new Set([drag.noteId])
              : undefined;
        onCommitNotes(resolveMonophonicOverlap(pending, priorityIds));
      }
      return;
    }

    if (drag.kind === "slot_edge") {
      const committed = latestPreviewSlotsRef.current;
      setPreviewSlotsSynced(null);
      if (committed) {
        onCommitStructure(sections, committed);
      }
      return;
    }

    if (drag.kind === "section_edge") {
      const committed = latestPreviewSectionsRef.current;
      setPreviewSectionsSynced(null);
      if (committed) {
        onCommitStructure(committed, slots);
      }
      return;
    }

    if (drag.kind === "slur") {
      if (drag.previewSpan !== drag.originSpan) {
        onChangeSlotSlurSpan(drag.slotId, drag.moraId, drag.previewSpan);
      }
      return;
    }

    if (drag.kind === "draw") {
      const step = gridTicks > 0 ? gridTicks : 120;
      const start = Math.min(drag.startTick, drag.currentEndTick);
      const len = Math.max(step, Math.abs(drag.currentEndTick - drag.startTick));
      const created = createDraftNote(drag.draftId, start, len, drag.pitch, activeSlotId);
      setPreviewNotesSynced(null);
      const next = resolveMonophonicOverlap([...notes, created], new Set([created.id]));
      onCommitNotes(next);
      onSelectNotes(new Set([created.id]));
    }
  };

  // Global window pointer/blur guards ensure drags finish and sustained notes NEVER stick when leaving canvas or switching windows
  const pointerMoveHandlerRef = useRef(processPointerMove);
  pointerMoveHandlerRef.current = processPointerMove;
  const finishInteractionRef = useRef(finishInteraction);
  finishInteractionRef.current = finishInteraction;

  useEffect(() => {
    const onWindowMouseMove = (ev: MouseEvent) => {
      if (dragRef.current.kind === "none") return;
      const canvas = canvasRef.current;
      if (!canvas || ev.target === canvas) return;
      const rect = canvas.getBoundingClientRect();
      pointerMoveHandlerRef.current(
        ev.clientX,
        ev.clientY,
        ev.clientX - rect.left,
        ev.clientY - rect.top,
        ev.shiftKey,
        ev.ctrlKey || ev.metaKey
      );
    };
    const onWindowKeyChange = (ev: KeyboardEvent) => {
      if (dragRef.current.kind !== "wave_offset") return;
      if (ev.key === "Control" || ev.key === "Meta") {
        const d = dragRef.current;
        pointerMoveHandlerRef.current(
          d.lastClientX,
          d.lastClientY,
          d.lastX,
          d.lastY,
          ev.shiftKey,
          ev.ctrlKey || ev.metaKey || ev.type === "keydown"
        );
      }
    };
    const onWindowMouseUp = () => {
      if (dragRef.current.kind !== "none" || sustainActiveRef.current) {
        finishInteractionRef.current();
      }
    };
    const onWindowBlur = () => {
      if (dragRef.current.kind !== "none" || sustainActiveRef.current) {
        finishInteractionRef.current();
      }
    };
    window.addEventListener("mousemove", onWindowMouseMove);
    window.addEventListener("keydown", onWindowKeyChange);
    window.addEventListener("keyup", onWindowKeyChange);
    window.addEventListener("mouseup", onWindowMouseUp);
    window.addEventListener("blur", onWindowBlur);
    return () => {
      window.removeEventListener("mousemove", onWindowMouseMove);
      window.removeEventListener("keydown", onWindowKeyChange);
      window.removeEventListener("keyup", onWindowKeyChange);
      window.removeEventListener("mouseup", onWindowMouseUp);
      window.removeEventListener("blur", onWindowBlur);
    };
  }, []);

  const handleDoubleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    // Ignore double-click on backing waveform bottom resize hotzone
    if (hasBackingWave && Math.abs(y - effectiveHeaderH) <= 4) {
      return;
    }

    // Double-click backing waveform lane (or its left offset gutter) resets alignment offset to 0 ms
    if (hasBackingWave && y >= HEADER_H && y < effectiveHeaderH - 4) {
      setPreviewBackingOffsetMs(null);
      onChangeBackingOffsetMs?.(0);
      return;
    }

    // Double-click a phrase slot pill to instantly loop-audition that phrase!
    const hitSl = hitTestSlot(x, y);
    if (hitSl) {
      onPlaySlotLoop(hitSl.slot);
      return;
    }

    if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return;
    const hit = hitTestNote(x, y);
    if (hit) {
      // Double-click note opens inline lyric & phoneme editor (VOCALOID/SynthV style!)
      inlineComposingRef.current = false;
      setInlineEdit({
        x: Math.min(window.innerWidth - 180, Math.max(60, e.clientX - 40)),
        y: Math.min(window.innerHeight - 165, Math.max(52, e.clientY - 36)),
        note: hit.note,
        lyric: hit.note.custom_lyric ?? hit.note.lyric,
        phoneme: hit.note.custom_phoneme ?? hit.note.phoneme ?? "",
        lyricLanguage: hit.note.lyric_language ?? null,
        lyricDirty: false,
        phonemeDirty: false,
      });
      return;
    }

    // Double-click empty grid lane inserts a new floor-quantized, non-overlapping note cleanly
    const pitch = yToPitch(y);
    const step = gridTicks > 0 ? gridTicks : 120;
    const startTick = quantizeFloor(xToTick(x), step);
    const len = gridTicks > 0 ? Math.max(gridTicks, 240) : 240;
    onPreviewKeyboardKey(pitch);
    const created = createDraftNote(
      `n_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      startTick,
      len,
      pitch,
      activeSlotId
    );
    const next = resolveMonophonicOverlap([...notes, created], new Set([created.id]));
    onCommitNotes(next);
    onSelectNotes(new Set([created.id]));
  };

  const commitInlineEdit = () => {
    if (!inlineEdit) return;
    const cleanLyric = inlineEdit.lyric.trim();
    const cleanPhoneme = inlineEdit.phoneme.trim();
    const prevLang = inlineEdit.note.lyric_language ?? null;
    const nextLang = inlineEdit.lyricLanguage ?? null;
    const langChanged = nextLang !== prevLang;

    const next = notes.map((n) => {
      if (n.id !== inlineEdit.note.id) return n;
      const nextCustomLyric = inlineEdit.lyricDirty ? cleanLyric || null : n.custom_lyric;
      const nextLyric = inlineEdit.lyricDirty ? cleanLyric || n.lyric : n.lyric;

      let nextCustomPhoneme = n.custom_phoneme;
      let nextPhoneme = n.phoneme;
      if (inlineEdit.phonemeDirty) {
        nextCustomPhoneme = cleanPhoneme || null;
        nextPhoneme = cleanPhoneme || null;
      } else if (langChanged) {
        nextCustomPhoneme = null;
        nextPhoneme = null;
      } else if (inlineEdit.lyricDirty && !n.custom_phoneme) {
        nextCustomPhoneme = null;
        nextPhoneme = null;
      }

      return {
        ...n,
        custom_lyric: nextCustomLyric,
        custom_phoneme: nextCustomPhoneme,
        lyric: nextLyric,
        phoneme: nextPhoneme,
        lyric_language: nextLang,
      };
    });
    setInlineEdit(null);
    onCommitNotes(next);
  };

  // Non-passive native wheel listener for exact mouse-centered Ctrl+Wheel (H-zoom) and Ctrl+Shift+Wheel / Alt+Wheel (V-zoom)
  const wheelHandlerRef = useRef<(e: WheelEvent) => void>(() => {});
  wheelHandlerRef.current = (e: WheelEvent) => {
    e.preventDefault();
    const canvas = canvasRef.current;
    const rect = canvas?.getBoundingClientRect();
    // On Windows Chromium/WebView2, Shift+Wheel frequently reports wheel delta in deltaX with deltaY === 0
    const rawDelta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;

    // 1. Vertical pitch zoom: Ctrl + Shift + Wheel OR Alt + Wheel (strictly anchored around mouse Y)
    if (((e.ctrlKey || e.metaKey) && e.shiftKey) || e.altKey) {
      if (rawDelta === 0) return;
      const curH = liveRowHeightRef.current;
      const curScrollY = liveScrollYRef.current;
      const step = curH >= 36 ? 4 : curH >= 20 ? 3 : 2;
      const nextH = Math.max(8, Math.min(72, curH + (rawDelta < 0 ? step : -step)));
      if (nextH !== curH) {
        const cursorY = rect ? e.clientY - rect.top : effectiveHeaderH + (rollBottom - effectiveHeaderH) / 2;
        const relY = Math.max(0, Math.min(rollBottom - effectiveHeaderH, cursorY - effectiveHeaderH));
        const pitchRowFloat = (relY + curScrollY) / curH;
        const totalRows = MAX_PITCH - MIN_PITCH + 1;
        const maxScrollY = Math.max(0, totalRows * nextH - (rollBottom - effectiveHeaderH));
        const nextScrollY = Math.max(0, Math.min(maxScrollY, pitchRowFloat * nextH - relY));
        liveRowHeightRef.current = nextH;
        liveScrollYRef.current = nextScrollY;
        setScrollY(nextScrollY);
        onRowHeightChange(nextH);
      }
      return;
    }

    // 2. Horizontal timeline zoom: Ctrl + Wheel (strictly anchored around mouse X)
    if (e.ctrlKey || e.metaKey) {
      if (rawDelta === 0) return;
      const curZoom = liveZoomXRef.current;
      const curScrollX = liveScrollXRef.current;
      const factor = rawDelta < 0 ? 1.2 : 1 / 1.2;
      const nextZoom = Math.max(0.1, Math.min(12.0, curZoom * factor));
      if (nextZoom !== curZoom) {
        const cursorX = rect ? e.clientX - rect.left : KEY_WIDTH + (viewport.width - KEY_WIDTH) / 2;
        const relX = Math.max(0, cursorX - KEY_WIDTH);
        const anchorTick = (relX + curScrollX) / (0.16 * curZoom);
        const nextScrollX = Math.max(0, anchorTick * (0.16 * nextZoom) - relX);
        liveZoomXRef.current = nextZoom;
        liveScrollXRef.current = nextScrollX;
        setScrollX(nextScrollX);
        onZoomXChange(nextZoom);
      }
      return;
    }

    // 3. Horizontal scroll: Shift + Wheel or horizontal trackpad swipe
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      const nextX = Math.max(0, liveScrollXRef.current + delta);
      liveScrollXRef.current = nextX;
      setScrollX(nextX);
      return;
    }

    // 4. Vertical pitch scroll: standard Wheel
    const curH = liveRowHeightRef.current;
    const totalRows = MAX_PITCH - MIN_PITCH + 1;
    const maxScrollY = Math.max(0, totalRows * curH - (rollBottom - effectiveHeaderH));
    const nextY = Math.max(0, Math.min(maxScrollY, liveScrollYRef.current + e.deltaY * 0.65));
    liveScrollYRef.current = nextY;
    setScrollY(nextY);
  };

  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const listener = (ev: WheelEvent) => wheelHandlerRef.current(ev);
    el.addEventListener("wheel", listener, { passive: false });
    return () => el.removeEventListener("wheel", listener);
  }, []);

  return (
    <div
      ref={wrapRef}
      className="piano-roll-wrap"
      data-row-height={rowHeight}
      data-zoom-x={zoomX.toFixed(2)}
      data-scroll-x={Math.round(scrollX)}
      data-scroll-y={Math.round(scrollY)}
      data-header-h={effectiveHeaderH}
      data-wave-height={waveLaneH}
      data-backing-offset-ms={Math.round(effectiveBackingOffsetMs)}
      onContextMenu={(e) => e.preventDefault()}
    >
      <canvas
        ref={canvasRef}
        className="piano-roll-canvas"
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={finishInteraction}
        onAuxClick={(e) => {
          if (e.button === 1) e.preventDefault();
        }}
        onMouseLeave={() => {
          onHoverNote(null);
          setHoveredGhost(null);
          setHoverPos(null);
        }}
        onDoubleClick={handleDoubleClick}
      />
      <canvas ref={overlayCanvasRef} className="piano-roll-overlay-canvas" />

      {/* Inline Double-Click Lyric & Phoneme Micro Editor */}
      {inlineEdit && (() => {
        const slotLang = inlineEdit.note.slot_id
          ? (slots.find((s) => s.id === inlineEdit.note.slot_id)?.lyric_language ?? null)
          : null;
        const effInlineLang: LyricLanguage = inlineEdit.lyricLanguage ?? slotLang ?? lyricLanguage;
        const origPhoneme = inlineEdit.note.custom_phoneme ?? inlineEdit.note.phoneme ?? "";
        return (
          <div
            className="inline-note-editor"
            style={{ left: inlineEdit.x, top: inlineEdit.y }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="note-lang-row">
              {NOTE_LANG_OPTIONS.map((opt) => {
                const isAct = (inlineEdit.lyricLanguage ?? null) === opt.value;
                return (
                  <button
                    key={opt.label}
                    type="button"
                    className={`note-lang-btn ${opt.cls} ${isAct ? "active" : ""}`.trim()}
                    data-tip={
                      opt.value === null
                        ? "恢复跟随乐句/轨道渲染语言"
                        : `单独设为${opt.desc}渲染`
                    }
                    onClick={() =>
                      setInlineEdit((prev) => {
                        if (!prev) return null;
                        const sameAsOrig =
                          (opt.value ?? null) === (prev.note.lyric_language ?? null);
                        return {
                          ...prev,
                          lyricLanguage: opt.value,
                          phoneme: prev.phonemeDirty
                            ? prev.phoneme
                            : sameAsOrig
                              ? origPhoneme
                              : "",
                        };
                      })
                    }
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
            <input
              className="inline-input"
              autoFocus
              value={inlineEdit.lyric}
              placeholder={
                effInlineLang === "zh" ? "字" : effInlineLang === "en" ? "word" : "あ"
              }
              onCompositionStart={() => {
                inlineComposingRef.current = true;
              }}
              onCompositionEnd={() => {
                inlineComposingRef.current = false;
              }}
              onBlur={() => {
                inlineComposingRef.current = false;
              }}
              onChange={(e) =>
                setInlineEdit({ ...inlineEdit, lyric: e.target.value, lyricDirty: true })
              }
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.keyCode === 229 || inlineComposingRef.current) {
                  return;
                }
                if (e.key === "Enter") commitInlineEdit();
                if (e.key === "Escape") {
                  inlineComposingRef.current = false;
                  setInlineEdit(null);
                }
              }}
            />
            <input
              className="inline-input mono"
              value={inlineEdit.phoneme}
              placeholder={
                effInlineLang === "zh" ? "pinyin" : effInlineLang === "en" ? "aa" : "a"
              }
              onCompositionStart={() => {
                inlineComposingRef.current = true;
              }}
              onCompositionEnd={() => {
                inlineComposingRef.current = false;
              }}
              onBlur={() => {
                inlineComposingRef.current = false;
              }}
              onChange={(e) =>
                setInlineEdit({ ...inlineEdit, phoneme: e.target.value, phonemeDirty: true })
              }
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.keyCode === 229 || inlineComposingRef.current) {
                  return;
                }
                if (e.key === "Enter") commitInlineEdit();
                if (e.key === "Escape") {
                  inlineComposingRef.current = false;
                  setInlineEdit(null);
                }
              }}
            />
            <div className="bubble-actions" style={{ justifyContent: "space-between" }}>
              <button
                className="icon-btn"
                aria-label="Reset Override"
                data-tip="清除手动覆写与语种设定，恢复自动填词"
                onClick={() => {
                  onCommitNotes(
                    notes.map((n) =>
                      n.id === inlineEdit.note.id
                        ? {
                            ...n,
                            custom_lyric: null,
                            custom_phoneme: null,
                            phoneme: null,
                            lyric_language: null,
                          }
                        : n
                    )
                  );
                  setInlineEdit(null);
                }}
              >
                <IconTrash size={13} />
              </button>
              <button
                className="icon-btn active"
                aria-label="Apply"
                data-tip="应用音符假名、音素与渲染语言"
                onClick={commitInlineEdit}
              >
                <IconCheck size={13} />
              </button>
            </div>
          </div>
        );
      })()}

      {/* Right-Click Note Candidate & Quick-Action Popover */}
      {bubble && (() => {
        const isMultiTarget =
          selectedNoteIds.has(bubble.note.id) && selectedNoteIds.size > 1;
        const targetIds = isMultiTarget ? Array.from(selectedNoteIds) : [bubble.note.id];
        const targetIdSet = new Set(targetIds);
        const matchedNotes = notes.filter((n) => targetIdSet.has(n.id));
        const targetNotes = matchedNotes.length > 0 ? matchedNotes : [bubble.note];
        const firstLang: LyricLanguage | null = targetNotes[0]?.lyric_language ?? null;
        const isUniformLang = targetNotes.every(
          (n) => (n.lyric_language ?? null) === firstLang
        );

        return (
          <div
            className="candidate-bubble"
            style={{ left: bubble.x, top: bubble.y }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            {bubble.note.reading_candidates.length > 1 &&
              bubble.note.token_id &&
              bubble.note.slot_id && (
                <div className="candidate-row">
                  {bubble.note.reading_candidates.map((cand) => (
                    <button
                      key={cand}
                      className={`candidate-chip ${cand.startsWith(bubble.note.lyric) ? "selected" : ""}`}
                      onClick={() => {
                        if (bubble.note.slot_id && bubble.note.token_id) {
                          onSelectSlotReading(bubble.note.slot_id, bubble.note.token_id, cand);
                        }
                        setBubble(null);
                      }}
                    >
                      {cand}
                    </button>
                  ))}
                </div>
              )}

            <div className="note-lang-row">
              {NOTE_LANG_OPTIONS.map((opt) => {
                const isAct = isUniformLang && firstLang === opt.value;
                const tip = isMultiTarget
                  ? opt.value === null
                    ? `批量设定已选 ${targetIds.length} 个音符的渲染语言：恢复跟随乐句/轨道`
                    : `批量设定已选 ${targetIds.length} 个音符的渲染语言：${opt.desc}`
                  : opt.value === null
                    ? "恢复跟随乐句/轨道渲染语言"
                    : `单独设为${opt.desc}渲染`;
                return (
                  <button
                    key={opt.label}
                    type="button"
                    className={`note-lang-btn ${opt.cls} ${isAct ? "active" : ""}`.trim()}
                    data-tip={tip}
                    onClick={() => {
                      onChangeNotesLanguage(targetIds, opt.value);
                      setBubble(null);
                    }}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <div className="bubble-actions">
              <button
                className={`icon-btn ${bubble.note.locked ? "active" : ""}`}
                aria-label="Lock"
                data-tip={bubble.note.locked ? "解锁音符" : "锁定音符防自动覆盖"}
                onClick={() => {
                  onCommitNotes(
                    notes.map((n) => (n.id === bubble.note.id ? { ...n, locked: !n.locked } : n))
                  );
                  setBubble(null);
                }}
              >
                <IconLock />
              </button>
              <button
                className="icon-btn"
                aria-label="Split"
                data-tip="对半切分音符"
                onClick={() => {
                  splitNoteAt(bubble.note, bubble.note.start_pos + Math.floor(bubble.note.length / 2));
                  setBubble(null);
                }}
              >
                <IconScissors size={14} />
              </button>
              <button
                className="icon-btn"
                aria-label="Merge"
                data-tip="与后一音符合并"
                disabled={bubble.noteIndex >= notes.length - 1}
                onClick={() => {
                  mergeWithNext(bubble.noteIndex);
                  setBubble(null);
                }}
              >
                <IconGlue size={14} />
              </button>
              <button
                className="icon-btn"
                aria-label="Delete"
                data-tip="删除音符"
                onClick={() => {
                  onCommitNotes(notes.filter((n) => n.id !== bubble.note.id));
                  onSelectNotes(new Set());
                  setBubble(null);
                }}
              >
                <IconTrash size={14} />
              </button>
            </div>
          </div>
        );
      })()}

      {/* Right-Click Slot Context Micro Menu */}
      {slotMenu && (
        <div
          className="candidate-bubble"
          style={{ left: slotMenu.x, top: slotMenu.y, minWidth: 108 }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="bubble-actions" style={{ borderTop: "none", paddingTop: 0 }}>
            <button
              className="icon-btn"
              aria-label="Split Slot"
              data-tip="在此处切分乐句槽位"
              onClick={() => {
                onSplitSlotAtTick(slotMenu.slot.id, slotMenu.tick);
                setSlotMenu(null);
              }}
            >
              <IconSlotSlice size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label="Merge Slot"
              data-tip="与下一槽位合并"
              onClick={() => {
                onMergeSlotWithNext(slotMenu.slot.id);
                setSlotMenu(null);
              }}
            >
              <IconGlue size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label="Delete Slot"
              data-tip="删除乐句槽位"
              onClick={() => {
                onDeleteSlot(slotMenu.slot.id);
                setSlotMenu(null);
              }}
            >
              <IconTrash size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
