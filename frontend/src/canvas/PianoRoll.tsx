import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fetchAuthorizedImageBlobUrl, invalidateAuthorizedImageBlobUrl } from "../api";
import { audioEngine, TempoTimeline, type BackingAudioMeta } from "../audio/synth";
import { t, useI18n } from "../i18n";
import {
  IconAutoStructure,
  IconCheck,
  IconClipboard,
  IconDuplicate,
  IconFocusTarget,
  IconGlue,
  IconLegato,
  IconLock,
  IconLoop,
  IconLoopRange,
  IconLyricClear,
  IconMagnet,
  IconPaste,
  IconPen,
  IconPlay,
  IconPlus,
  IconRetakeDice,
  IconScissors,
  IconSelectAll,
  IconSlotAdd,
  IconSlotRegroup,
  IconSlotSlice,
  IconSlurNote,
  IconSnapPlayhead,
  IconTrash,
  IconWinClose,
} from "../components/Icons";
import { formatShortcutLabel, type ResolvedKeymap, type ShortcutActionId } from "../shortcuts";
import {
  SECTION_COLORS,
  type AiRetakeRegion,
  type CurveChannelKey,
  type CurvePoint,
  type EditTool,
  type EngineMeta,
  type ExpressionCurvesResponse,
  type ExpressionLaneKey,
  type LyricLanguage,
  type NoteItem,
  type PhraseSlot,
  type PitchControlPoint,
  type SectionItem,
  type SlotAlignmentDetail,
  type TempoPoint,
  type ThemePalette,
  type TrackParams,
  type VoicePortraitInfo,
} from "../types";
import {
  MIN_NOTE_TICKS,
  quantizeFloor,
  resolveMonophonicOverlap,
} from "../utils/noteOverlap";
import {
  buildActivePitchMask,
  buildFallbackBasePitch,
  CURVE_CHANNEL_META,
  DRAWER_LANE_ORDER,
  eraseCurveRegion,
  evaluateCompositePitchAtTicks,
  evaluateControlPoints,
  evaluateFreehandCurve,
  evaluateFreehandCurveBatch,
  evaluateSampledSeries,
  formatChannelValue,
  getControlPointsBox,
  isCurveChannelKey,
  normalizeTrackParams,
  paintCurveStroke,
  scaleControlPointsInBox,
  smoothCurveRegion,
  type ControlPointBox,
} from "../utils/pitchCurve";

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
  voicePortrait?: VoicePortraitInfo | null;
  lyricLanguage?: LyricLanguage;
  tool: EditTool;
  gridTicks: number;
  showPhonemes: boolean;
  showVelocity: boolean;
  spotlight: boolean;
  playRange: { start: number; end: number } | null;
  loopEnabled?: boolean;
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
  onSeekPlayhead: (tick: number, opts?: { scrub?: boolean; resume?: boolean }) => void;
  onChangePlayRange: (range: { start: number; end: number }, enableRange?: boolean) => void;
  onClearPlayRange?: () => void;
  onToggleLoop?: () => void;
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
  keymap?: ResolvedKeymap;
  hasCopiedNotes?: boolean;
  onCreateSlotFromRange?: (startTick: number, endTick: number) => void;
  onRegroupNotesIntoSlot?: (startTick: number, endTick: number) => void;
  onClearNotesLyrics?: (noteIds: string[]) => void;
  onClearSlotLyrics?: (slotId: string) => void;
  onDuplicateSlot?: (slotId: string) => void;
  onPlaySectionLoop?: (section: SectionItem) => void;
  onRenameSection?: (sectionId: string, label: string) => void;
  onChangeSectionColor?: (sectionId: string, color: string) => void;
  onAddSlotInSection?: (sectionId: string) => void;
  onSplitSectionAtTick?: (sectionId: string, tick: number) => void;
  onMergeSectionWithNext?: (sectionId: string) => void;
  onDeleteSection?: (sectionId: string) => void;
  onCreateSectionAtRange?: (startTick: number, endTick: number) => void;
  onAutoDetectStructure?: () => void;
  onSetNotesSlur?: (noteIds: string[]) => void;
  onTransposeNotes?: (semitones: number, targetIds?: Set<string>) => void;
  onQuantizeNotes?: (targetIds?: Set<string>) => void;
  onLegatoNotes?: (targetIds?: Set<string>) => void;
  onCopyNotes?: (targetIds?: Set<string>) => void;
  onPasteNotesAtTick?: (targetTick?: number) => void;
  onDuplicateNotes?: (targetIds?: Set<string>) => void;
  onSplitNotesHalf?: (targetIds?: Set<string>) => void;
  onMergeSelectedNotes?: (targetIds?: Set<string>) => void;
  onToggleLockNotes?: (targetIds?: Set<string>) => void;
  onDeleteNotes?: (targetIds?: Set<string>) => void;
  onSelectAllNotes?: () => void;
  onPlaySelectionRange?: (startTick: number, endTick: number) => void;
  onZoomXChange: (nextZoom: number) => void;
  onRowHeightChange: (nextH: number) => void;
  trackParams?: TrackParams | null;
  expressionPreview?: ExpressionCurvesResponse | null;
  showPitchOverlay?: boolean;
  activeCurveLanes?: ExpressionLaneKey[];
  expressionDrawerHeight?: number;
  isRetaking?: boolean;
  onCommitTrackParams?: (nextParams: TrackParams) => void;
  onPreviewTrackParams?: (nextParams: TrackParams) => void;
  onActiveCurveLanesChange?: (lanes: ExpressionLaneKey[]) => void;
  onExpressionDrawerHeightChange?: (nextH: number) => void;
  onTogglePitchOverlay?: () => void;
  onTriggerAiRetake?: (
    startTick: number,
    endTick: number,
    target: "pitch" | "variance" | "both"
  ) => void;
  onSelectRetakeTake?: (regionId: string, takeIndex: number) => void;
}

export const MIN_ZOOM_X = 0.02;
export const MAX_ZOOM_X = 48.0;
export const MIN_ROW_HEIGHT = 4;
export const MAX_ROW_HEIGHT = 144;

const KEY_WIDTH = 64;
const BLACK_KEY_W = 39;
const RULER_H = 22;
const SECTION_H = 22;
const SLOT_H = 28;
const HEADER_H = RULER_H + SECTION_H + SLOT_H; // 72px unified multi-lane timeline header
const MIN_WAVE_LANE_H = 28;
const MAX_WAVE_LANE_H = 160;
const DEFAULT_WAVE_LANE_H = 44;
const MIN_DRAWER_H = 120;
const MAX_DRAWER_H = 360;
const DEFAULT_DRAWER_H = 172;
const DRAWER_RESIZE_H = 5;
const DRAWER_TOOLBAR_H = 26;
const MIN_PITCH = 36;
const MAX_PITCH = 96;
const BLACK_KEYS = new Set([1, 3, 6, 8, 10]);

const EDGE_SCROLL_ZONE = 48;
const EDGE_SCROLL_MAX_OUTSIDE = 120;
const EDGE_SCROLL_MIN_SPEED = 120;
const EDGE_SCROLL_MID_SPEED = 480;
const EDGE_SCROLL_MAX_SPEED = 960;

type EdgeScrollAxes = { h: boolean; v: boolean; fullHeader: boolean };

function getEdgeScrollAxes(kind: DragMode["kind"]): EdgeScrollAxes | null {
  switch (kind) {
    case "ruler":
    case "range_left":
    case "range_right":
    case "range_move":
    case "range_create":
    case "slot_edge":
    case "section_edge":
      return { h: true, v: false, fullHeader: true };
    case "resize_left":
    case "resize_right":
    case "draw":
    case "slur":
      return { h: true, v: false, fullHeader: false };
    case "move":
    case "marquee":
      return { h: true, v: true, fullHeader: false };
    default:
      return null;
  }
}

function computeEdgeScrollSpeed(pos: number, minEdge: number, maxEdge: number): number {
  if (maxEdge - minEdge < EDGE_SCROLL_ZONE * 2) return 0;
  if (pos < minEdge + EDGE_SCROLL_ZONE) {
    const depth = minEdge + EDGE_SCROLL_ZONE - pos;
    if (depth <= EDGE_SCROLL_ZONE) {
      return -(
        EDGE_SCROLL_MIN_SPEED +
        (depth / EDGE_SCROLL_ZONE) * (EDGE_SCROLL_MID_SPEED - EDGE_SCROLL_MIN_SPEED)
      );
    }
    const over = Math.min(1, (depth - EDGE_SCROLL_ZONE) / EDGE_SCROLL_MAX_OUTSIDE);
    return -(EDGE_SCROLL_MID_SPEED + over * (EDGE_SCROLL_MAX_SPEED - EDGE_SCROLL_MID_SPEED));
  }
  if (pos > maxEdge - EDGE_SCROLL_ZONE) {
    const depth = pos - (maxEdge - EDGE_SCROLL_ZONE);
    if (depth <= EDGE_SCROLL_ZONE) {
      return (
        EDGE_SCROLL_MIN_SPEED +
        (depth / EDGE_SCROLL_ZONE) * (EDGE_SCROLL_MID_SPEED - EDGE_SCROLL_MIN_SPEED)
      );
    }
    const over = Math.min(1, (depth - EDGE_SCROLL_ZONE) / EDGE_SCROLL_MAX_OUTSIDE);
    return EDGE_SCROLL_MID_SPEED + over * (EDGE_SCROLL_MAX_SPEED - EDGE_SCROLL_MID_SPEED);
  }
  return 0;
}

// Crisp custom studio stylus SVG cursors (hotspot pinned precisely to nib tip)
const DRAW_PEN_CURSOR = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Cpath d='M2 22L4.6 14.4L16.3 2.7C17.2 1.8 18.7 1.8 19.6 2.7L21.3 4.4C22.2 5.3 22.2 6.8 21.3 7.7L9.6 19.4L2 22Z' fill='%23ffffff' stroke='%230f172a' stroke-width='1.6' stroke-linejoin='round'/%3E%3Cpath d='M13.8 5.2L18.8 10.2' stroke='%230f172a' stroke-width='1.5'/%3E%3Cpath d='M4.6 14.4L9.6 19.4' stroke='%230f172a' stroke-width='1.4'/%3E%3Cpath d='M2 22L4.9 15.2L8.8 19.1L2 22Z' fill='%232dd4bf'/%3E%3C/svg%3E") 2 22, crosshair`;
const PITCH_PEN_CURSOR = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Cpath d='M2 22L5.2 13.8L16.8 2.2C17.6 1.4 18.9 1.4 19.7 2.2L21.8 4.3C22.6 5.1 22.6 6.4 21.8 7.2L10.2 18.8L2 22Z' fill='%230f172a' stroke='%232dd4bf' stroke-width='1.5' stroke-linejoin='round'/%3E%3Cpath d='M2 22L5.5 14.5L9.5 18.5L2 22Z' fill='%232dd4bf'/%3E%3Ccircle cx='2.3' cy='21.7' r='1.3' fill='%23ffffff'/%3E%3C/svg%3E") 2 22, crosshair`;
const PITCH_ERASER_CURSOR = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Cpath d='M4.5 17.5L13.5 8.5L18.5 13.5L12 20H7L4.5 17.5Z' fill='%23fb7185' stroke='%230f172a' stroke-width='1.5' stroke-linejoin='round'/%3E%3Cpath d='M13.5 8.5L16.5 5.5L21.5 10.5L18.5 13.5L13.5 8.5Z' fill='%23ffffff' stroke='%230f172a' stroke-width='1.5' stroke-linejoin='round'/%3E%3C/svg%3E") 5 19, crosshair`;
const PITCH_SMOOTH_CURSOR = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='8' fill='none' stroke='%2338bdf8' stroke-width='1.5' stroke-dasharray='3 2'/%3E%3Cpath d='M7 13.5C9 9.5 15 14.5 17 10.5' fill='none' stroke='%23ffffff' stroke-width='1.6' stroke-linecap='round'/%3E%3C/svg%3E") 12 12, crosshair`;

function isPitchTool(t: EditTool): boolean {
  return (
    t === "pitch_pen" ||
    t === "pitch_anchor" ||
    t === "pitch_smooth" ||
    t === "pitch_eraser"
  );
}

const MiniIconVibrato: React.FC<{ size?: number }> = ({ size = 13 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round">
    <path d="M2.5 12c1.8-5.5 3.6-5.5 5.4 0s3.6 5.5 5.4 0 3.6-5.5 5.4 0c.9 2.6 1.8 3.6 2.8 2.4" />
  </svg>
);

const MiniIconRetake: React.FC<{ size?: number }> = ({ size = 12 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round">
    <rect x="4" y="4" width="16" height="16" rx="3.5" />
    <circle cx="9" cy="9" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="15" cy="9" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="9" cy="15" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="15" cy="15" r="1.2" fill="currentColor" stroke="none" />
  </svg>
);

const MiniIconPitchWave: React.FC<{ size?: number }> = ({ size = 12 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round">
    <path d="M3 16c3 0 4-9 8-9s5 10 10 5" />
    <circle cx="11" cy="7" r="1.8" fill="currentColor" stroke="none" />
  </svg>
);

const MiniIconClose: React.FC<{ size?: number }> = ({ size = 10 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round">
    <path d="M6 6l12 12M18 6 6 18" />
  </svg>
);

const MiniIconPlus: React.FC<{ size?: number }> = ({ size = 10 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round">
    <path d="M12 5v14M5 12h14" />
  </svg>
);

const MiniIconConsonant: React.FC<{ size?: number }> = ({ size = 12 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 6v12" />
    <path d="M20 6v12" />
    <path d="M8 12h8" />
    <path d="m10.5 9.5-2.5 2.5 2.5 2.5" />
    <path d="m13.5 9.5 2.5 2.5-2.5 2.5" />
  </svg>
);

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

const NOTE_LANG_OPTIONS: ReadonlyArray<{
  value: LyricLanguage | null;
  key: "inherit" | LyricLanguage;
  cls: string;
}> = [
  { value: null, key: "inherit", cls: "" },
  { value: "zh", key: "zh", cls: "lang-zh" },
  { value: "ja", key: "ja", cls: "lang-ja" },
  { value: "en", key: "en", cls: "lang-en" },
];

interface ContextBubbleState {
  x: number;
  y: number;
  note: NoteItem | null;
  noteIndex: number;
  clickTick: number;
}

interface CanvasContextState {
  x: number;
  y: number;
  tick: number;
  containingSlot: PhraseSlot | null;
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
  slot: PhraseSlot | null;
  tick: number;
}

interface SectionContextState {
  x: number;
  y: number;
  section: SectionItem | null;
  tick: number;
}

interface SectionInlineEditState {
  sectionId: string;
  x: number;
  y: number;
  width: number;
  value: string;
}

interface RangeContextState {
  x: number;
  y: number;
  range: { start: number; end: number };
}

interface AnchorMenuState {
  x: number;
  y: number;
  point: PitchControlPoint;
}

type BoxHandle = "nw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w";

type DrawerDragMode =
  | { kind: "none" }
  | {
      kind: "curve_paint";
      pointerId: number;
      laneIdx: number;
      channel: CurveChannelKey;
      originParams: TrackParams;
      samples: CurvePoint[];
      isRightErase: boolean;
      lastShift: boolean;
      lastErase: boolean;
      startX: number;
      startY: number;
      hudX: number;
      hudY: number;
      hudText: string;
    }
  | {
      kind: "curve_smooth";
      pointerId: number;
      laneIdx: number;
      channel: CurveChannelKey;
      originParams: TrackParams;
      samples: CurvePoint[];
      radiusTicks: number;
      cursorX: number;
      cursorY: number;
    }
  | {
      kind: "curve_eraser";
      pointerId: number;
      laneIdx: number;
      channel: CurveChannelKey;
      originParams: TrackParams;
      minTick: number;
      maxTick: number;
      cursorX: number;
      cursorY: number;
    }
  | {
      kind: "drawer_velocity";
      pointerId: number;
      laneIdx: number;
    }
  | {
      kind: "drawer_resize";
      pointerId: number;
      startClientY: number;
      originH: number;
      currentH: number;
    };

type DragMode =
  | { kind: "none" }
  | {
      kind: "ruler";
      resumeAfterScrub: boolean;
      lastSeekTick: number;
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
    }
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
      originScrollX: number;
      originScrollY: number;
      originNotes: Map<string, { start_pos: number; key_number: number }>;
      lastPreviewPitch: number;
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
    }
  | {
      kind: "resize_right";
      noteId: string;
      startClientX: number;
      originScrollX: number;
      originStart: number;
      originLength: number;
      maxEndTick: number | null;
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
    }
  | {
      kind: "resize_left";
      noteId: string;
      startClientX: number;
      originScrollX: number;
      originStart: number;
      originEnd: number;
      minStartTick: number;
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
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
      lastClientX: number;
      lastClientY: number;
      lastX: number;
      lastY: number;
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
      originScrollX: number;
      originScrollY: number;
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
    }
  | {
      kind: "pitch_pen";
      pointerId: number;
      channel: "pitch_dev" | "pitch_abs";
      originParams: TrackParams;
      samples: CurvePoint[];
      isRightErase: boolean;
      lastShift: boolean;
      lastErase: boolean;
      startX: number;
      startY: number;
      hudX: number;
      hudY: number;
      hudText: string;
    }
  | {
      kind: "pitch_smooth";
      pointerId: number;
      channel: "pitch_dev" | "pitch_abs";
      originParams: TrackParams;
      samples: CurvePoint[];
      radiusTicks: number;
      cursorX: number;
      cursorY: number;
    }
  | {
      kind: "pitch_eraser";
      pointerId: number;
      channel: "pitch_dev" | "pitch_abs";
      originParams: TrackParams;
      minTick: number;
      maxTick: number;
      cursorX: number;
      cursorY: number;
    }
  | {
      kind: "anchor_move";
      pointerId: number;
      originParams: TrackParams;
      originPoints: Map<string, { tick: number; value: number }>;
      startClientX: number;
      startClientY: number;
      mode: "offset" | "absolute";
      hudX: number;
      hudY: number;
      hudText: string;
    }
  | {
      kind: "anchor_box_scale";
      pointerId: number;
      originParams: TrackParams;
      handle: BoxHandle;
      oldBox: ControlPointBox;
      oldScreenBox: { x0: number; y0: number; x1: number; y1: number };
      selectedIds: Set<string>;
      mode: "offset" | "absolute";
    }
  | {
      kind: "anchor_marquee";
      pointerId: number;
      x0: number;
      y0: number;
      x1: number;
      y1: number;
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
  if (tool === "pitch_pen") return PITCH_PEN_CURSOR;
  if (tool === "pitch_smooth") return PITCH_SMOOTH_CURSOR;
  if (tool === "pitch_eraser") return PITCH_ERASER_CURSOR;
  if (tool === "pitch_anchor") return "default";
  if (tool === "split" || tool === "slot_slice") return "crosshair";
  if (tool === "merge") return "copy";
  return "default";
}

function cursorForBoxHandle(handle: BoxHandle): string {
  if (handle === "n" || handle === "s") return "ns-resize";
  if (handle === "e" || handle === "w") return "ew-resize";
  if (handle === "nw" || handle === "se") return "nwse-resize";
  return "nesw-resize";
}

interface BakedVoicePortrait {
  url: string;
  canvas: HTMLCanvasElement;
  width: number;
  height: number;
  kind: "portrait" | "avatar";
  isLight: boolean;
  dpr: number;
}

const PORTRAIT_MAX_BACKING_PX = 1024;

function computeVoicePortraitSize(
  img: HTMLImageElement,
  kind: "portrait" | "avatar",
  customHeight: number | null,
  rollH: number,
  viewportW: number
): { width: number; height: number } | null {
  const maxW = Math.max(0, Math.min(Math.round(viewportW * 0.36), viewportW - KEY_WIDTH - 24));
  if (maxW < 64) return null;

  if (kind === "avatar") {
    if (rollH < 72) return null;
    const size = Math.round(Math.min(120, Math.max(64, rollH * 0.52)));
    return size >= 48 ? { width: size, height: size } : null;
  }

  if (rollH < 80) return null;
  const autoH = Math.min(Math.max(220, rollH * 0.72), 480);
  const targetH = Math.round(
    Math.min(
      rollH * 0.94,
      customHeight && customHeight > 0
        ? Math.max(180, Math.min(customHeight, Math.max(autoH, 520)))
        : autoH
    )
  );
  if (targetH < 64) return null;

  const natW = Math.max(1, img.naturalWidth);
  const natH = Math.max(1, img.naturalHeight);
  const aspect = natW / natH;
  let drawH = targetH;
  let drawW = drawH * aspect;
  if (drawW > maxW) {
    drawW = maxW;
    drawH = drawW / aspect;
  }
  const width = Math.max(1, Math.round(drawW));
  const height = Math.max(1, Math.round(drawH));
  return width >= 24 && height >= 48 ? { width, height } : null;
}

/**
 * Pre-bake the decoded voice portrait once at exact display resolution (<=1024px backing store)
 * with subtle light-theme toning and bottom alpha fade baked into pixels. Eliminates multi-megapixel
 * live texture resampling, CSS filter RenderPasses, and DOM layer sandwiching during 60/120fps scroll.
 */
function bakeVoicePortraitCanvas(
  url: string,
  img: HTMLImageElement,
  kind: "portrait" | "avatar",
  customHeight: number | null,
  rollH: number,
  viewportW: number,
  isLight: boolean,
  dpr: number
): BakedVoicePortrait | null {
  const dims = computeVoicePortraitSize(img, kind, customHeight, rollH, viewportW);
  if (!dims) return null;
  const { width, height } = dims;
  const safeDpr = Math.max(1, Math.min(3, dpr || 1));
  const scale = Math.min(safeDpr, PORTRAIT_MAX_BACKING_PX / Math.max(width, height));
  const physW = Math.max(1, Math.round(width * scale));
  const physH = Math.max(1, Math.round(height * scale));

  const off = document.createElement("canvas");
  off.width = physW;
  off.height = physH;
  const octx = off.getContext("2d");
  if (!octx) return null;

  octx.save();
  octx.setTransform(physW / width, 0, 0, physH / height, 0, 0);
  octx.imageSmoothingEnabled = true;
  octx.imageSmoothingQuality = "high";

  if (kind === "avatar") {
    octx.beginPath();
    octx.roundRect(0.5, 0.5, width - 1, height - 1, 15);
    octx.fillStyle = isLight ? "rgba(255, 255, 255, 0.72)" : "rgba(18, 22, 30, 0.62)";
    octx.fill();

    const inset = 3;
    const innerW = Math.max(1, width - inset * 2);
    const innerH = Math.max(1, height - inset * 2);
    octx.save();
    octx.beginPath();
    octx.roundRect(inset, inset, innerW, innerH, 12);
    octx.clip();
    const natW = Math.max(1, img.naturalWidth);
    const natH = Math.max(1, img.naturalHeight);
    const coverScale = Math.max(innerW / natW, innerH / natH);
    const sw = natW * coverScale;
    const sh = natH * coverScale;
    octx.drawImage(img, inset + (innerW - sw) * 0.5, inset + (innerH - sh) * 0.5, sw, sh);
    octx.restore();

    octx.beginPath();
    octx.roundRect(0.5, 0.5, width - 1, height - 1, 15);
    octx.strokeStyle = isLight ? "rgba(15, 23, 42, 0.16)" : "rgba(255, 255, 255, 0.18)";
    octx.lineWidth = 1;
    octx.stroke();
  } else {
    if (isLight && "filter" in octx) {
      octx.filter = "saturate(0.94) contrast(0.97)";
    }
    octx.drawImage(img, 0, 0, width, height);
    if ("filter" in octx) {
      octx.filter = "none";
    }
    octx.globalCompositeOperation = "destination-in";
    const maskGrad = octx.createLinearGradient(0, 0, 0, height);
    maskGrad.addColorStop(0, "rgba(0,0,0,1)");
    maskGrad.addColorStop(0.84, "rgba(0,0,0,1)");
    maskGrad.addColorStop(1, "rgba(0,0,0,0)");
    octx.fillStyle = maskGrad;
    octx.fillRect(0, 0, width, height);
    octx.globalCompositeOperation = "source-over";
  }

  octx.restore();
  return { url, canvas: off, width, height, kind, isLight, dpr: safeDpr };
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
  voicePortrait = null,
  lyricLanguage = "ja",
  tool,
  gridTicks,
  showPhonemes,
  showVelocity,
  spotlight,
  playRange,
  loopEnabled = false,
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
  onClearPlayRange,
  onToggleLoop,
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
  keymap,
  hasCopiedNotes = false,
  onCreateSlotFromRange,
  onRegroupNotesIntoSlot,
  onClearNotesLyrics,
  onClearSlotLyrics,
  onDuplicateSlot,
  onPlaySectionLoop,
  onRenameSection,
  onChangeSectionColor,
  onAddSlotInSection,
  onSplitSectionAtTick,
  onMergeSectionWithNext,
  onDeleteSection,
  onCreateSectionAtRange,
  onAutoDetectStructure,
  onSetNotesSlur,
  onTransposeNotes,
  onQuantizeNotes,
  onLegatoNotes,
  onCopyNotes,
  onPasteNotesAtTick,
  onDuplicateNotes,
  onSplitNotesHalf,
  onMergeSelectedNotes,
  onToggleLockNotes,
  onDeleteNotes,
  onSelectAllNotes,
  onPlaySelectionRange,
  onZoomXChange,
  onRowHeightChange,
  trackParams = null,
  expressionPreview = null,
  showPitchOverlay = false,
  activeCurveLanes,
  expressionDrawerHeight,
  isRetaking = false,
  onCommitTrackParams,
  onPreviewTrackParams,
  onActiveCurveLanesChange,
  onExpressionDrawerHeightChange,
  onTogglePitchOverlay,
  onTriggerAiRetake,
  onSelectRetakeTake,
}) => {
  const { lang: uiLang } = useI18n();
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pitchCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawerCanvasWrapRef = useRef<HTMLDivElement | null>(null);
  const drawerCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawerPlayheadRef = useRef<HTMLCanvasElement | null>(null);

  const [viewport, setViewport] = useState({ width: 980, height: 640 });
  const [previewNotes, setPreviewNotes] = useState<NoteItem[] | null>(null);
  const [previewSlots, setPreviewSlots] = useState<PhraseSlot[] | null>(null);
  const [previewSections, setPreviewSections] = useState<SectionItem[] | null>(null);
  const [previewRange, setPreviewRange] = useState<{ start: number; end: number } | null>(null);
  const [previewBackingOffsetMs, setPreviewBackingOffsetMs] = useState<number | null>(null);
  const [previewWaveH, setPreviewWaveH] = useState<number | null>(null);
  const [pressedKey, setPressedKey] = useState<number | null>(null);
  const [bubble, setBubble] = useState<ContextBubbleState | null>(null);
  const [canvasMenu, setCanvasMenu] = useState<CanvasContextState | null>(null);
  const [inlineEdit, setInlineEdit] = useState<InlineEditState | null>(null);
  const inlineComposingRef = useRef<boolean>(false);
  const [slotMenu, setSlotMenu] = useState<SlotContextState | null>(null);
  const [sectionMenu, setSectionMenu] = useState<SectionContextState | null>(null);
  const [sectionInlineEdit, setSectionInlineEdit] = useState<SectionInlineEditState | null>(null);
  const sectionInlineComposingRef = useRef<boolean>(false);
  const [rangeMenu, setRangeMenu] = useState<RangeContextState | null>(null);
  const contextMenuRef = useRef<HTMLDivElement | null>(null);
  const [hoveredGhost, setHoveredGhost] = useState<{ trackIndex: number; noteId: string } | null>(null);
  const hoverPosRef = useRef<{ x: number; y: number } | null>(null);
  const lastHoveredNoteIdRef = useRef<string | null>(null);
  const lastOverlayHoverKeyRef = useRef<string>("");

  // L0 Pre-baked offscreen voice portrait state (zero React state / zero DOM compositor layer)
  const voicePortraitRef = useRef<VoicePortraitInfo | null>(voicePortrait);
  voicePortraitRef.current = voicePortrait;
  const portraitSourceRef = useRef<{
    url: string;
    img: HTMLImageElement;
    kind: "portrait" | "avatar";
    customHeight: number | null;
  } | null>(null);
  const portraitBakedRef = useRef<BakedVoicePortrait | null>(null);
  const portraitFadeRef = useRef<{
    alpha: number;
    startAlpha: number;
    target: number;
    startTime: number;
    durationMs: number;
    animating: boolean;
    clearOnZero: boolean;
  }>({
    alpha: 0,
    startAlpha: 0,
    target: 0,
    startTime: 0,
    durationMs: 180,
    animating: false,
    clearOnZero: false,
  });
  const voicePortraitUrl = voicePortrait?.url ?? "";

  // Unified L1 dirty-flag rAF scheduler (coalesces camera pan/wheel, curve paint, hover overlay & portrait fade)
  const dirtyRef = useRef({ base: false, curve: false, drawer: false, overlay: false });
  const renderRafRef = useRef<number | null>(null);
  const viewportNotifyTimerRef = useRef<number | null>(null);
  const onViewportChangeRef = useRef(onViewportChange);
  onViewportChangeRef.current = onViewportChange;
  const onPreviewTrackParamsRef = useRef(onPreviewTrackParams);
  onPreviewTrackParamsRef.current = onPreviewTrackParams;
  const isPlayingRef = useRef(isPlaying);
  isPlayingRef.current = isPlaying;
  const playheadTickRef = useRef(playheadTick);
  playheadTickRef.current = playheadTick;
  const drawBaseCanvasRef = useRef<() => void>(() => {});
  const drawPitchOverlayRef = useRef<() => void>(() => {});
  const drawDrawerRef = useRef<() => void>(() => {});
  const drawPlayheadOverlayRef = useRef<(tick: number, playing: boolean) => void>(() => {});
  const hitTestNoteRef = useRef<(x: number, y: number) => { note: NoteItem; index: number; zone: string } | null>(
    () => null
  );
  const hitTestKeyboardPitchRef = useRef<(x: number, y: number) => number | null>(() => null);
  const [selectedPointIds, setSelectedPointIds] = useState<Set<string>>(() => new Set());
  const [anchorMenu, setAnchorMenu] = useState<AnchorMenuState | null>(null);
  const [bubbleConsonantDraft, setBubbleConsonantDraft] = useState<number | null>(null);
  useEffect(() => {
    setBubbleConsonantDraft(null);
  }, [bubble?.note?.id]);

  const getShortcutBadge = useCallback(
    (id: ShortcutActionId): string | undefined => {
      const combo = keymap?.[id];
      return combo ? formatShortcutLabel(combo) : undefined;
    },
    [keymap]
  );

  // Dismiss any open right-click context menu on Escape, outside pointerdown, or window blur
  useEffect(() => {
    if (!bubble && !canvasMenu && !slotMenu && !sectionMenu && !anchorMenu && !rangeMenu) return;
    const closeAllMenus = () => {
      setBubble(null);
      setCanvasMenu(null);
      setSlotMenu(null);
      setSectionMenu(null);
      setAnchorMenu(null);
      setRangeMenu(null);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeAllMenus();
      }
    };
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest(".candidate-bubble, .expr-popover")) return;
      closeAllMenus();
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("blur", closeAllMenus);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("blur", closeAllMenus);
    };
  }, [bubble, canvasMenu, slotMenu, sectionMenu, anchorMenu, rangeMenu]);

  // Clamp active context menu strictly within the window viewport after layout
  useLayoutEffect(() => {
    const el = contextMenuRef.current;
    if (
      !el ||
      (!bubble && !canvasMenu && !slotMenu && !sectionMenu && !rangeMenu && !anchorMenu)
    ) {
      return;
    }
    const anchor = bubble ?? canvasMenu ?? slotMenu ?? sectionMenu ?? rangeMenu ?? anchorMenu;
    if (!anchor) return;
    const pad = 8;
    const rect = el.getBoundingClientRect();
    const clampedLeft = Math.max(pad, Math.min(window.innerWidth - rect.width - pad, anchor.x));
    const clampedTop = Math.max(pad, Math.min(window.innerHeight - rect.height - pad, anchor.y));
    el.style.left = `${clampedLeft}px`;
    el.style.top = `${clampedTop}px`;
  }, [bubble, canvasMenu, slotMenu, sectionMenu, rangeMenu, anchorMenu]);
  const [internalActiveLanes, setInternalActiveLanes] = useState<ExpressionLaneKey[]>(["pitch_dev"]);
  const [internalDrawerH, setInternalDrawerH] = useState<number>(DEFAULT_DRAWER_H);
  const [previewDrawerH, setPreviewDrawerH] = useState<number | null>(null);

  const dragRef = useRef<DragMode>({ kind: "none" });
  const dragPointerIdRef = useRef<number | null>(null);
  const edgeScrollRafRef = useRef<number | null>(null);
  const edgeScrollLastTimeRef = useRef<number>(0);
  const edgeScrollPointerRef = useRef<{
    clientX: number;
    clientY: number;
    x: number;
    y: number;
    shiftKey: boolean;
    freeDragKey: boolean;
  } | null>(null);
  const edgeScrollStateRef = useRef<{ vx: number; vy: number; fullHeader: boolean }>({
    vx: 0,
    vy: 0,
    fullHeader: false,
  });
  const drawerDragRef = useRef<DrawerDragMode>({ kind: "none" });
  const drawerHoverRef = useRef<{ x: number; y: number; laneIdx: number } | null>(null);
  const normalizedTrackParams = useMemo(() => normalizeTrackParams(trackParams), [trackParams]);
  const liveTrackParamsRef = useRef<TrackParams>(normalizedTrackParams);
  const pendingPreviewParamsRef = useRef<TrackParams | null>(null);
  const sustainActiveRef = useRef<boolean>(false);
  const latestPreviewNotesRef = useRef<NoteItem[] | null>(null);
  const latestPreviewRangeRef = useRef<{ start: number; end: number } | null>(null);
  const latestPreviewSlotsRef = useRef<PhraseSlot[] | null>(null);
  const latestPreviewSectionsRef = useRef<SectionItem[] | null>(null);
  const liveZoomXRef = useRef<number>(zoomX);
  const liveRowHeightRef = useRef<number>(rowHeight);
  const liveScrollXRef = useRef<number>(0);
  const liveScrollYRef = useRef<number>((MAX_PITCH - 76) * rowHeight);
  const lastFocusSeqRef = useRef<number>(-1);
  const lastWavePreviewTimeRef = useRef<number>(0);
  const lastWavePreviewMsRef = useRef<number | null>(null);
  const wavePreviewTimerRef = useRef<number | null>(null);

  const releaseBakedPortrait = useCallback(() => {
    const cur = portraitBakedRef.current;
    if (cur) {
      cur.canvas.width = 0;
      cur.canvas.height = 0;
      portraitBakedRef.current = null;
    }
  }, []);

  const onStopSustainRef = useRef(onStopSustain);
  onStopSustainRef.current = onStopSustain;

  const scheduleRender = useCallback(
    (flags: { base?: boolean; curve?: boolean; drawer?: boolean; overlay?: boolean }) => {
      const d = dirtyRef.current;
      if (flags.base) d.base = true;
      if (flags.curve) d.curve = true;
      if (flags.drawer) d.drawer = true;
      if (flags.overlay) d.overlay = true;
      if (renderRafRef.current !== null) return;

      const flushFrame = (now: number) => {
        renderRafRef.current = null;
        const pf = portraitFadeRef.current;
        if (pf.animating) {
          const t = pf.durationMs > 0 ? Math.min(1, Math.max(0, (now - pf.startTime) / pf.durationMs)) : 1;
          const ease = 1 - Math.pow(1 - t, 3);
          pf.alpha = pf.startAlpha + (pf.target - pf.startAlpha) * ease;
          dirtyRef.current.base = true;
          if (t >= 1) {
            pf.alpha = pf.target;
            pf.animating = false;
            if (pf.clearOnZero && pf.target <= 0) {
              releaseBakedPortrait();
              portraitSourceRef.current = null;
              wrapRef.current?.setAttribute("data-portrait-ready", "0");
            }
          }
        }

        const cur = dirtyRef.current;
        const runBase = cur.base;
        const runCurve = cur.curve;
        const runDrawer = cur.drawer;
        const runOverlay = cur.overlay;
        cur.base = false;
        cur.curve = false;
        cur.drawer = false;
        cur.overlay = false;

        if (runBase) {
          const wrap = wrapRef.current;
          if (wrap) {
            wrap.setAttribute("data-scroll-x", String(Math.round(liveScrollXRef.current)));
            wrap.setAttribute("data-scroll-y", String(Math.round(liveScrollYRef.current)));
          }
          drawBaseCanvasRef.current();
        }
        if (runCurve) {
          drawPitchOverlayRef.current();
        }
        if (runDrawer) {
          drawDrawerRef.current();
        }
        if (runOverlay) {
          const d = dragRef.current;
          const t =
            d.kind === "ruler"
              ? d.lastSeekTick
              : isPlayingRef.current
                ? audioEngine.getCurrentTick()
                : playheadTickRef.current;
          drawPlayheadOverlayRef.current(t, d.kind === "ruler" ? false : isPlayingRef.current);
        }
        if (pendingPreviewParamsRef.current) {
          const next = pendingPreviewParamsRef.current;
          pendingPreviewParamsRef.current = null;
          onPreviewTrackParamsRef.current?.(next);
        }
        if (
          portraitFadeRef.current.animating ||
          cur.base ||
          cur.curve ||
          cur.drawer ||
          cur.overlay
        ) {
          renderRafRef.current = window.requestAnimationFrame(flushFrame);
        }
      };

      renderRafRef.current = window.requestAnimationFrame(flushFrame);
    },
    [releaseBakedPortrait]
  );

  const startPortraitFade = useCallback(
    (target: number, clearOnZero = false) => {
      const pf = portraitFadeRef.current;
      pf.startAlpha = pf.alpha;
      pf.target = target;
      pf.startTime = performance.now();
      pf.durationMs = 180;
      pf.animating = Math.abs(pf.target - pf.alpha) > 0.002;
      pf.clearOnZero = clearOnZero;
      if (!pf.animating) {
        pf.alpha = target;
        if (clearOnZero && target <= 0) {
          releaseBakedPortrait();
          portraitSourceRef.current = null;
          wrapRef.current?.setAttribute("data-portrait-ready", "0");
        }
      }
      scheduleRender({ base: true });
    },
    [scheduleRender, releaseBakedPortrait]
  );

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
      onStopSustainRef.current?.();
    }
  }, []);

  useEffect(() => {
    return () => {
      if (wavePreviewTimerRef.current !== null) {
        window.clearTimeout(wavePreviewTimerRef.current);
        wavePreviewTimerRef.current = null;
      }
      if (viewportNotifyTimerRef.current !== null) {
        window.clearTimeout(viewportNotifyTimerRef.current);
        viewportNotifyTimerRef.current = null;
      }
      if (renderRafRef.current !== null) {
        window.cancelAnimationFrame(renderRafRef.current);
        renderRafRef.current = null;
      }
      if (edgeScrollRafRef.current !== null) {
        window.cancelAnimationFrame(edgeScrollRafRef.current);
        edgeScrollRafRef.current = null;
      }
      edgeScrollPointerRef.current = null;
      edgeScrollStateRef.current = { vx: 0, vy: 0, fullHeader: false };
      releaseBakedPortrait();
      portraitSourceRef.current = null;
      if (sustainActiveRef.current) {
        sustainActiveRef.current = false;
        onStopSustainRef.current?.();
      }
    };
  }, [releaseBakedPortrait]);

  useEffect(() => {
    liveZoomXRef.current = zoomX;
  }, [zoomX]);
  useEffect(() => {
    liveRowHeightRef.current = rowHeight;
  }, [rowHeight]);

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

  useEffect(() => {
    if (!effectivePlayRange) {
      setRangeMenu(null);
    }
  }, [effectivePlayRange]);

  const effectiveActiveLanes = useMemo<ExpressionLaneKey[]>(() => {
    const raw =
      activeCurveLanes && activeCurveLanes.length > 0 ? activeCurveLanes : internalActiveLanes;
    const seen = new Set<ExpressionLaneKey>();
    const out: ExpressionLaneKey[] = [];
    for (const k of raw) {
      if (CURVE_CHANNEL_META[k] && !seen.has(k)) {
        seen.add(k);
        out.push(k);
        if (out.length >= 3) break;
      }
    }
    return out.length > 0 ? out : ["pitch_dev"];
  }, [activeCurveLanes, internalActiveLanes]);

  const drawerH = Math.max(
    MIN_DRAWER_H,
    Math.min(MAX_DRAWER_H, Math.round(previewDrawerH ?? expressionDrawerHeight ?? internalDrawerH))
  );
  const drawerPaneH = showVelocity ? Math.min(drawerH, Math.max(MIN_DRAWER_H, viewport.height - effectiveHeaderH - 80)) : 0;
  const drawerLanesAreaH = Math.max(48, drawerPaneH - DRAWER_RESIZE_H - DRAWER_TOOLBAR_H);
  const drawerCanvasW = Math.max(120, viewport.width - KEY_WIDTH);
  const pitchOverlayVisible = Boolean(showPitchOverlay || isPitchTool(tool));

  const pxPerTick = 0.16 * zoomX;
  const rollBottom = Math.max(effectiveHeaderH + 40, viewport.height - drawerPaneH);

  const latestLayoutRef = useRef({
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    viewportW: viewport.width,
    isLight: themePalette.isLight,
  });
  latestLayoutRef.current = {
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    viewportW: viewport.width,
    isLight: themePalette.isLight,
  };

  // Re-bake portrait offscreen bitmap ONLY when source image, display dimensions, theme mode, or DPR changes
  const rebakeCurrentPortrait = useCallback(() => {
    const src = portraitSourceRef.current;
    if (!src) {
      releaseBakedPortrait();
      wrapRef.current?.setAttribute("data-portrait-ready", "0");
      return false;
    }
    const lay = latestLayoutRef.current;
    const rollH = Math.max(0, lay.rollBottom - lay.effectiveHeaderH);
    const dpr = Math.max(1, Math.min(3, window.devicePixelRatio || 1));
    const dims = computeVoicePortraitSize(src.img, src.kind, src.customHeight, rollH, lay.viewportW);
    if (!dims) {
      releaseBakedPortrait();
      wrapRef.current?.setAttribute("data-portrait-ready", "0");
      return false;
    }
    const cur = portraitBakedRef.current;
    if (
      cur &&
      cur.url === src.url &&
      cur.width === dims.width &&
      cur.height === dims.height &&
      cur.kind === src.kind &&
      cur.isLight === lay.isLight &&
      cur.dpr === dpr
    ) {
      return true;
    }
    const baked = bakeVoicePortraitCanvas(
      src.url,
      src.img,
      src.kind,
      src.customHeight,
      rollH,
      lay.viewportW,
      lay.isLight,
      dpr
    );
    releaseBakedPortrait();
    portraitBakedRef.current = baked;
    wrapRef.current?.setAttribute("data-portrait-ready", baked ? "1" : "0");
    return Boolean(baked);
  }, [releaseBakedPortrait]);

  // Load & pre-bake voice portrait asynchronously when voicePortraitUrl changes (zero React re-renders)
  useEffect(() => {
    if (!voicePortraitUrl) {
      startPortraitFade(0, true);
      return;
    }

    let cancelled = false;
    let activeProbe: HTMLImageElement | null = null;
    const controller = new AbortController();
    startPortraitFade(0, false);

    void (async () => {
      const blobUrl = await fetchAuthorizedImageBlobUrl(voicePortraitUrl, controller.signal);
      if (cancelled) return;
      if (!blobUrl) {
        startPortraitFade(0, true);
        return;
      }

      const loadedImg = await new Promise<HTMLImageElement | null>((resolve) => {
        let done = false;
        const finish = (val: HTMLImageElement | null) => {
          if (done) return;
          done = true;
          resolve(val);
        };
        const probe = new Image();
        activeProbe = probe;
        probe.onload = () =>
          finish(probe.naturalWidth > 0 && probe.naturalHeight > 0 ? probe : null);
        probe.onerror = () => finish(null);
        probe.src = blobUrl;
        if (probe.complete) {
          finish(probe.naturalWidth > 0 && probe.naturalHeight > 0 ? probe : null);
        }
      });
      activeProbe = null;
      if (cancelled) return;
      if (!loadedImg) {
        invalidateAuthorizedImageBlobUrl(voicePortraitUrl);
        startPortraitFade(0, true);
        return;
      }

      const latest = voicePortraitRef.current;
      portraitSourceRef.current = {
        url: voicePortraitUrl,
        img: loadedImg,
        kind: latest?.kind === "avatar" ? "avatar" : "portrait",
        customHeight: latest?.height ?? null,
      };
      const ok = rebakeCurrentPortrait();
      if (ok) {
        startPortraitFade(1, false);
      } else {
        startPortraitFade(0, false);
      }
    })();

    return () => {
      cancelled = true;
      controller.abort();
      if (activeProbe) {
        activeProbe.onload = null;
        activeProbe.onerror = null;
        activeProbe = null;
      }
    };
  }, [voicePortraitUrl, rebakeCurrentPortrait, startPortraitFade]);

  // Re-bake portrait bitmap when viewport/drawer height/theme light-mode/kind/custom height changes
  // (skip re-baking during live drawer/wave resize preview drags; reuse existing baked bitmap until release)
  useEffect(() => {
    const src = portraitSourceRef.current;
    if (!src) return;
    if (voicePortrait && src.url === voicePortrait.url) {
      src.kind = voicePortrait.kind === "avatar" ? "avatar" : "portrait";
      src.customHeight = voicePortrait.height ?? null;
    }
    if (previewDrawerH !== null || previewWaveH !== null) {
      scheduleRender({ base: true });
      return;
    }
    const ok = rebakeCurrentPortrait();
    if (ok && voicePortrait && src.url === voicePortrait.url && portraitFadeRef.current.target < 1) {
      startPortraitFade(1, false);
    } else {
      scheduleRender({ base: true });
    }
  }, [
    viewport.width,
    rollBottom,
    effectiveHeaderH,
    themePalette.isLight,
    previewDrawerH,
    previewWaveH,
    voicePortrait?.kind,
    voicePortrait?.height,
    voicePortrait?.url,
    rebakeCurrentPortrait,
    startPortraitFade,
    scheduleRender,
  ]);

  // Repaint base canvas immediately when user adjusts portrait opacity slider (zero re-bake!)
  useEffect(() => {
    if (portraitBakedRef.current) {
      scheduleRender({ base: true });
    }
  }, [voicePortrait?.opacity, scheduleRender]);

  // Imperative L1 camera setter: zero React re-renders during middle-mouse pan, Shift+Wheel, or playback page-turn
  const setCameraScroll = useCallback(
    (nextX: number, nextY: number, notify = true) => {
      const lay = latestLayoutRef.current;
      const totalRows = MAX_PITCH - MIN_PITCH + 1;
      const maxScrollY = Math.max(0, totalRows * liveRowHeightRef.current - (lay.rollBottom - lay.effectiveHeaderH));
      const clampedX = Math.max(0, Number.isFinite(nextX) ? nextX : 0);
      const clampedY = Math.max(0, Math.min(maxScrollY, Number.isFinite(nextY) ? nextY : 0));
      if (clampedX === liveScrollXRef.current && clampedY === liveScrollYRef.current) return;
      liveScrollXRef.current = clampedX;
      liveScrollYRef.current = clampedY;
      scheduleRender({ base: true, curve: true, drawer: true, overlay: true });
      if (notify && onViewportChangeRef.current) {
        if (viewportNotifyTimerRef.current !== null) {
          window.clearTimeout(viewportNotifyTimerRef.current);
        }
        viewportNotifyTimerRef.current = window.setTimeout(() => {
          viewportNotifyTimerRef.current = null;
          onViewportChangeRef.current?.({
            scrollX: liveScrollXRef.current,
            scrollY: liveScrollYRef.current,
          });
        }, 250);
      }
    },
    [scheduleRender]
  );

  const tickToX = useCallback(
    (tick: number) => KEY_WIDTH + tick * pxPerTick - liveScrollXRef.current,
    [pxPerTick]
  );

  const xToTick = useCallback(
    (x: number) => Math.max(0, (x - KEY_WIDTH + liveScrollXRef.current) / pxPerTick),
    [pxPerTick]
  );

  const pitchToY = useCallback(
    (pitch: number) => effectiveHeaderH + (MAX_PITCH - pitch) * rowHeight - liveScrollYRef.current,
    [effectiveHeaderH, rowHeight]
  );

  const yToPitch = useCallback(
    (y: number) => {
      const row = Math.floor((y - effectiveHeaderH + liveScrollYRef.current) / rowHeight);
      return Math.max(MIN_PITCH, Math.min(MAX_PITCH, MAX_PITCH - row));
    },
    [effectiveHeaderH, rowHeight]
  );

  const centsToY = useCallback(
    (cents: number) => effectiveHeaderH + (MAX_PITCH - cents / 100 + 0.5) * rowHeight - liveScrollYRef.current,
    [effectiveHeaderH, rowHeight]
  );

  const yToCents = useCallback(
    (y: number) => {
      const raw = (MAX_PITCH + 0.5 - (y - effectiveHeaderH + liveScrollYRef.current) / rowHeight) * 100;
      return Math.max(2400, Math.min(10800, raw));
    },
    [effectiveHeaderH, rowHeight]
  );

  const getBasePitchAtTick = useCallback(
    (tick: number) => {
      const fromAi = evaluateSampledSeries(expressionPreview?.base_pitch_cents, tick);
      if (fromAi !== null) return fromAi;
      return buildFallbackBasePitch(activeNotes, tick);
    },
    [expressionPreview?.base_pitch_cents, activeNotes]
  );

  const getControlPointScreenPos = useCallback(
    (pt: PitchControlPoint, mode: "offset" | "absolute") => {
      const px = tickToX(pt.tick);
      const cents = mode === "absolute" ? pt.value : getBasePitchAtTick(pt.tick) + pt.value;
      const py = centsToY(cents);
      return { x: px, y: py };
    },
    [tickToX, centsToY, getBasePitchAtTick]
  );

  const getSelectedControlPointsScreenBox = useCallback(
    (points: PitchControlPoint[], selIds: Set<string>, mode: "offset" | "absolute") => {
      if (selIds.size < 2) return null;
      let x0 = Infinity;
      let y0 = Infinity;
      let x1 = -Infinity;
      let y1 = -Infinity;
      let count = 0;
      for (const pt of points) {
        if (!selIds.has(pt.id)) continue;
        const pos = getControlPointScreenPos(pt, mode);
        if (pos.x < x0) x0 = pos.x;
        if (pos.x > x1) x1 = pos.x;
        if (pos.y < y0) y0 = pos.y;
        if (pos.y > y1) y1 = pos.y;
        count++;
      }
      if (count < 2) return null;
      return { x0, y0, x1, y1 };
    },
    [getControlPointScreenPos]
  );

  const hitTestAnchorBoxHandle = useCallback(
    (
      x: number,
      y: number,
      points: PitchControlPoint[],
      selIds: Set<string>,
      mode: "offset" | "absolute"
    ): BoxHandle | null => {
      const sb = getSelectedControlPointsScreenBox(points, selIds, mode);
      if (!sb) return null;
      const pad = 10;
      const bx0 = sb.x0 - pad;
      const by0 = sb.y0 - pad;
      const bx1 = sb.x1 + pad;
      const by1 = sb.y1 + pad;
      const mx = (bx0 + bx1) * 0.5;
      const my = (by0 + by1) * 0.5;
      const handles: Array<{ id: BoxHandle; hx: number; hy: number }> = [
        { id: "nw", hx: bx0, hy: by0 },
        { id: "n", hx: mx, hy: by0 },
        { id: "ne", hx: bx1, hy: by0 },
        { id: "e", hx: bx1, hy: my },
        { id: "se", hx: bx1, hy: by1 },
        { id: "s", hx: mx, hy: by1 },
        { id: "sw", hx: bx0, hy: by1 },
        { id: "w", hx: bx0, hy: my },
      ];
      for (const h of handles) {
        if (Math.hypot(x - h.hx, y - h.hy) <= 8) return h.id;
      }
      return null;
    },
    [getSelectedControlPointsScreenBox]
  );

  const hitTestControlPoint = useCallback(
    (x: number, y: number, points: PitchControlPoint[], mode: "offset" | "absolute") => {
      if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return null;
      let best: PitchControlPoint | null = null;
      let bestDist = 10;
      for (let i = points.length - 1; i >= 0; i--) {
        const pt = points[i];
        const pos = getControlPointScreenPos(pt, mode);
        const d = Math.hypot(x - pos.x, y - pos.y);
        if (d <= bestDist) {
          bestDist = d;
          best = pt;
        }
      }
      return best;
    },
    [effectiveHeaderH, rollBottom, getControlPointScreenPos]
  );

  const updateActiveLanes = useCallback(
    (next: ExpressionLaneKey[]) => {
      const clamped = next.slice(0, 3);
      const safe: ExpressionLaneKey[] = clamped.length > 0 ? clamped : ["pitch_dev"];
      if (!activeCurveLanes) {
        setInternalActiveLanes(safe);
      }
      onActiveCurveLanesChange?.(safe);
    },
    [activeCurveLanes, onActiveCurveLanesChange]
  );

  const isAnyCurveDragActive = () => {
    const dk = dragRef.current.kind;
    const ddk = drawerDragRef.current.kind;
    return (
      dk === "pitch_pen" ||
      dk === "pitch_smooth" ||
      dk === "pitch_eraser" ||
      dk === "anchor_move" ||
      dk === "anchor_box_scale" ||
      ddk === "curve_paint" ||
      ddk === "curve_smooth" ||
      ddk === "curve_eraser"
    );
  };

  // Sync liveTrackParamsRef with incoming props when not actively mid-stroke
  useEffect(() => {
    if (!isAnyCurveDragActive()) {
      liveTrackParamsRef.current = normalizedTrackParams;
    }
    setSelectedPointIds((prev) => {
      if (prev.size === 0) return prev;
      const validIds = new Set(normalizedTrackParams.pitch_points.map((p) => p.id));
      let changed = false;
      const next = new Set<string>();
      for (const id of prev) {
        if (validIds.has(id)) next.add(id);
        else changed = true;
      }
      return changed ? next : prev;
    });
  }, [normalizedTrackParams]);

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
    let nextX = liveScrollXRef.current;
    let nextY = liveScrollYRef.current;
    if (typeof focusTickTrigger.scrollX === "number") {
      nextX = Math.max(0, focusTickTrigger.scrollX);
    } else if (typeof focusTickTrigger.tick === "number") {
      const targetX = focusTickTrigger.tick * curPxPerTick;
      nextX = Math.max(0, targetX - 96);
    }
    if (typeof focusTickTrigger.scrollY === "number") {
      nextY = Math.max(0, Math.min(maxScrollY, focusTickTrigger.scrollY));
    } else if (typeof focusTickTrigger.pitch === "number") {
      const centerPitch = Math.min(MAX_PITCH - 4, Math.max(MIN_PITCH + 6, Math.round(focusTickTrigger.pitch + 3)));
      nextY = Math.max(
        0,
        Math.min(maxScrollY, (MAX_PITCH - centerPitch) * curRowH - (curRollBottom - curHeaderH) * 0.28)
      );
    }
    setCameraScroll(nextX, nextY);
  }, [focusTickTrigger, setCameraScroll]);

  // Clamp scrollY gently when viewport height, backing lane, or velocity lane visibility shrinks scrollable bounds
  useEffect(() => {
    const totalRows = MAX_PITCH - MIN_PITCH + 1;
    const maxScrollY = Math.max(0, totalRows * rowHeight - (rollBottom - effectiveHeaderH));
    const curY = liveScrollYRef.current;
    const clamped = Math.max(0, Math.min(maxScrollY, curY));
    if (clamped !== curY) {
      liveScrollYRef.current = clamped;
      scheduleRender({ base: true, curve: true, drawer: true, overlay: true });
    }
  }, [rollBottom, rowHeight, effectiveHeaderH, scheduleRender]);

  // Keep latest layout/theme/note refs for zero-re-render 60fps overlay canvas (playhead + transient hover/drag guides)
  const overlayStateRef = useRef({
    viewport,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    showVelocity,
    drawerCanvasW,
    drawerLanesAreaH,
    accent: engineMeta.accent,
    engineId: engineMeta.id,
    isLight: themePalette.isLight,
    noteRadius,
    activeNotes,
    tool,
    gridTicks,
    hasBackingWave,
    pressedKey,
  });
  overlayStateRef.current = {
    viewport,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    showVelocity,
    drawerCanvasW,
    drawerLanesAreaH,
    accent: engineMeta.accent,
    engineId: engineMeta.id,
    isLight: themePalette.isLight,
    noteRadius,
    activeNotes,
    tool,
    gridTicks,
    hasBackingWave,
    pressedKey,
  };

  const drawPlayheadOverlay = useCallback((tick: number, playing: boolean) => {
    const ov = overlayCanvasRef.current;
    const st = overlayStateRef.current;
    const dpr = window.devicePixelRatio || 1;
    const curScrollX = liveScrollXRef.current;
    const curScrollY = liveScrollYRef.current;
    const hover = hoverPosRef.current;
    const drag = dragRef.current;

    if (ov) {
      const targetW = Math.floor(st.viewport.width * dpr);
      const targetH = Math.floor(st.viewport.height * dpr);
      if (ov.width !== targetW || ov.height !== targetH) {
        ov.width = targetW;
        ov.height = targetH;
      }
      const ctx = ov.getContext("2d");
      if (ctx) {
        ctx.save();
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const W = st.viewport.width;
        const H = st.viewport.height;
        ctx.clearRect(0, 0, W, H);

        const ovTickToX = (tk: number) => KEY_WIDTH + tk * st.pxPerTick - curScrollX;
        const ovXToTick = (px: number) => Math.max(0, (px - KEY_WIDTH + curScrollX) / st.pxPerTick);
        const ovPitchToY = (p: number) => st.effectiveHeaderH + (MAX_PITCH - p) * st.rowHeight - curScrollY;
        const ovYToPitch = (py: number) => {
          const row = Math.floor((py - st.effectiveHeaderH + curScrollY) / st.rowHeight);
          return Math.max(MIN_PITCH, Math.min(MAX_PITCH, MAX_PITCH - row));
        };

        const phX = Math.round(ovTickToX(tick)) + 0.5;
        let soundingPitch: number | null = null;

        // 1. Highlight active sounding notes & piano key lightly during playback
        if (playing) {
          ctx.save();
          ctx.beginPath();
          ctx.rect(KEY_WIDTH, st.effectiveHeaderH, W - KEY_WIDTH, st.rollBottom - st.effectiveHeaderH);
          ctx.clip();
          for (let i = 0; i < st.activeNotes.length; i++) {
            const n = st.activeNotes[i];
            if (n.is_skipped) continue;
            if (tick < n.start_pos || tick > n.start_pos + n.length) continue;
            if (soundingPitch === null) soundingPitch = n.key_number;
            const nx = ovTickToX(n.start_pos);
            const nw = Math.max(10, n.length * st.pxPerTick);
            const ny = ovPitchToY(n.key_number) + 1.5;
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
            const ky = ovPitchToY(soundingPitch);
            const clampedTop = Math.max(st.effectiveHeaderH, ky);
            const clampedBot = Math.min(st.rollBottom, ky + st.rowHeight);
            if (clampedBot > clampedTop) {
              ctx.fillStyle = `${st.accent}48`;
              ctx.fillRect(0, clampedTop, KEY_WIDTH - 1, clampedBot - clampedTop);
            }
          }
        }

        // 2. Subtle hovered piano key feedback (decoupled from base canvas; strictly clamped to canvas bounds)
        const hoverInBounds =
          hover !== null && hover.x >= 0 && hover.x <= W && hover.y >= 0 && hover.y <= H;
        const onWaveDivider =
          st.hasBackingWave && hoverInBounds && Math.abs(hover!.y - st.effectiveHeaderH) <= 4;
        if (
          !playing &&
          st.pressedKey === null &&
          drag.kind === "none" &&
          hoverInBounds &&
          hover!.y >= st.effectiveHeaderH &&
          hover!.y <= st.rollBottom &&
          !onWaveDivider
        ) {
          const hovPitch =
            hover!.x < KEY_WIDTH ? hitTestKeyboardPitchRef.current(hover!.x, hover!.y) : ovYToPitch(hover!.y);
          if (hovPitch !== null) {
            ctx.save();
            ctx.beginPath();
            ctx.rect(0, st.effectiveHeaderH, KEY_WIDTH - 1, st.rollBottom - st.effectiveHeaderH);
            ctx.clip();
            const isBlack = BLACK_KEYS.has(((hovPitch % 12) + 12) % 12);
            if (isBlack) {
              const bkY = ovPitchToY(hovPitch) + 0.5;
              const bkH = Math.max(3, st.rowHeight - 1);
              ctx.fillStyle = `${st.accent}34`;
              ctx.beginPath();
              ctx.roundRect(0, bkY, BLACK_KEY_W, bkH, [0, 3, 3, 0]);
              ctx.fill();
            } else {
              const [topY, botY] = getWhiteKeyBounds(hovPitch, ovPitchToY, st.rowHeight);
              ctx.fillStyle = `${st.accent}22`;
              ctx.fillRect(0, topY, KEY_WIDTH - 1, botY - topY);
            }
            ctx.restore();
          }
        }

        // 3. Transient hover tool guides, marquee box & slur drag arc (zero base/curve canvas redraws!)
        const needRollOverlay =
          drag.kind === "marquee" ||
          drag.kind === "slur" ||
          (drag.kind === "none" &&
            hoverInBounds &&
            hover!.x >= KEY_WIDTH &&
            hover!.y >= st.effectiveHeaderH &&
            hover!.y <= st.rollBottom &&
            !onWaveDivider &&
            (st.tool === "draw" ||
              st.tool === "split" ||
              st.tool === "slot_slice" ||
              st.tool === "pitch_smooth" ||
              st.tool === "pitch_eraser"));

        if (needRollOverlay) {
          ctx.save();
          ctx.beginPath();
          ctx.rect(KEY_WIDTH, st.effectiveHeaderH, W - KEY_WIDTH, st.rollBottom - st.effectiveHeaderH);
          ctx.clip();

          // Draw-mode hover quantization ghost preview box
          if (st.tool === "draw" && drag.kind === "none" && hover) {
            const step = st.gridTicks > 0 ? st.gridTicks : 120;
            const snapTick = quantizeFloor(ovXToTick(hover.x), step);
            const snapPitch = ovYToPitch(hover.y);
            const gx = ovTickToX(snapTick);
            const gw = Math.max(10, step * st.pxPerTick);
            const gy = ovPitchToY(snapPitch) + (st.rowHeight >= 10 ? 1.5 : 0.5);
            const gh = Math.max(2, st.rowHeight - (st.rowHeight >= 10 ? 3 : 1));
            if (gx + gw >= KEY_WIDTH && gx <= W && gy + gh >= st.effectiveHeaderH && gy <= st.rollBottom) {
              ctx.fillStyle = st.isLight ? `${st.accent}28` : `${st.accent}22`;
              ctx.strokeStyle = `${st.accent}b8`;
              ctx.lineWidth = 1.25;
              ctx.setLineDash([4, 3]);
              ctx.beginPath();
              ctx.roundRect(gx, gy, gw, gh, st.noteRadius);
              ctx.fill();
              ctx.stroke();
              ctx.setLineDash([]);
              ctx.fillStyle = st.accent;
              ctx.fillRect(gx + 1, gy + 2, 2.5, Math.max(2, gh - 4));
            }
          }

          // Split laser guide
          if (st.tool === "split" && drag.kind === "none" && hover) {
            const hit = hitTestNoteRef.current(hover.x, hover.y);
            if (hit) {
              const splitTk = quantize(ovXToTick(hover.x), st.gridTicks || 60);
              if (splitTk > hit.note.start_pos + 30 && splitTk < hit.note.start_pos + hit.note.length - 30) {
                const sx = Math.round(ovTickToX(splitTk)) + 0.5;
                const sy = ovPitchToY(hit.note.key_number);
                ctx.strokeStyle = st.isLight ? "#0f172a" : "#ffffff";
                ctx.lineWidth = 1.5;
                ctx.setLineDash([3, 2]);
                ctx.beginPath();
                ctx.moveTo(sx, sy);
                ctx.lineTo(sx, sy + st.rowHeight);
                ctx.stroke();
                ctx.setLineDash([]);
              }
            }
          }

          // Slot-slice vertical laser across full roll height
          if (st.tool === "slot_slice" && drag.kind === "none" && hover) {
            const sliceTk = quantize(ovXToTick(hover.x), st.gridTicks || 120);
            const sx = Math.round(ovTickToX(sliceTk)) + 0.5;
            ctx.strokeStyle = st.accent;
            ctx.lineWidth = 1.4;
            ctx.setLineDash([4, 4]);
            ctx.beginPath();
            ctx.moveTo(sx, st.effectiveHeaderH);
            ctx.lineTo(sx, st.rollBottom);
            ctx.stroke();
            ctx.setLineDash([]);
          }

          // Pitch smooth / pitch eraser hover brush halo
          if (drag.kind === "none" && hover && (st.tool === "pitch_smooth" || st.tool === "pitch_eraser")) {
            const r = st.tool === "pitch_smooth" ? 30 : 22;
            const col = st.tool === "pitch_smooth" ? "#38bdf8" : "#fb7185";
            ctx.fillStyle = `${col}18`;
            ctx.strokeStyle = `${col}b8`;
            ctx.lineWidth = 1.25;
            ctx.setLineDash([4, 3]);
            ctx.beginPath();
            ctx.arc(hover.x, hover.y, r, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
            ctx.setLineDash([]);
          }

          // Active drag slur preview arc
          if (drag.kind === "slur") {
            const head = st.activeNotes[drag.sourceIndex];
            const targetIdx = Math.min(st.activeNotes.length - 1, drag.sourceIndex + drag.previewSpan);
            if (head && targetIdx > drag.sourceIndex) {
              const tail = st.activeNotes[targetIdx];
              const x1 = ovTickToX(head.start_pos) + 12;
              const y1 = ovPitchToY(head.key_number);
              const x2 = ovTickToX(tail.start_pos + tail.length * 0.6);
              const y2 = ovPitchToY(tail.key_number);
              ctx.strokeStyle = st.isLight ? "#0f172a" : "#ffffff";
              ctx.lineWidth = 1.8;
              ctx.setLineDash([4, 3]);
              ctx.beginPath();
              ctx.moveTo(x1, y1);
              ctx.quadraticCurveTo((x1 + x2) / 2, Math.min(y1, y2) - 20, x2, y2);
              ctx.stroke();
              ctx.setLineDash([]);
            }
          }

          // Marquee selection rectangle (anchored to drag origin scroll so edge auto-scroll sweeps accurately)
          if (drag.kind === "marquee") {
            const sx0 = drag.x0 - (curScrollX - drag.originScrollX);
            const sy0 = drag.y0 - (curScrollY - drag.originScrollY);
            const { x1, y1 } = drag;
            ctx.fillStyle = `${st.accent}1c`;
            ctx.strokeStyle = st.accent;
            ctx.lineWidth = 1;
            ctx.fillRect(Math.min(sx0, x1), Math.min(sy0, y1), Math.abs(x1 - sx0), Math.abs(y1 - sy0));
            ctx.strokeRect(Math.min(sx0, x1), Math.min(sy0, y1), Math.abs(x1 - sx0), Math.abs(y1 - sy0));
          }

          ctx.restore();
        }

        // 4. Backing waveform resize divider hover highlight (decoupled from base canvas!)
        if (onWaveDivider && drag.kind === "none") {
          const dividerY = Math.round(st.effectiveHeaderH) - 0.5;
          const handleCenterX = KEY_WIDTH + (W - KEY_WIDTH) / 2;
          ctx.fillStyle = `${st.accent}16`;
          ctx.fillRect(0, dividerY - 1.5, W, 3);
          ctx.strokeStyle = `${st.accent}a8`;
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.moveTo(0, dividerY);
          ctx.lineTo(W, dividerY);
          ctx.stroke();
          ctx.fillStyle = st.accent;
          ctx.beginPath();
          ctx.roundRect(handleCenterX - 14, dividerY - 1.5, 28, 3, 1.5);
          ctx.fill();
        }

        // 5. Playhead color clearly distinguishes live playback vs parked/paused state
        const useAltLive = st.engineId === "ace" || st.engineId === "diffsinger";
        const playheadLineColor = playing
          ? useAltLive
            ? st.isLight
              ? "#059669"
              : "#34d399"
            : st.isLight
              ? "#e11d48"
              : "#fb7185"
          : st.isLight
            ? "#64748b"
            : "#94a3b8";
        const playheadCapColor = playing
          ? playheadLineColor
          : st.isLight
            ? "#475569"
            : "#cbd5e1";
        const playheadAuraColor = useAltLive
          ? "rgba(16, 185, 129, 0.24)"
          : "rgba(244, 63, 94, 0.24)";

        // Playhead vertical laser line (sweeps through waveform lane & roll) + ruler cap
        if (phX >= KEY_WIDTH && phX <= W) {
          if (playing) {
            ctx.strokeStyle = playheadAuraColor;
            ctx.lineWidth = 5;
            ctx.beginPath();
            ctx.moveTo(phX, HEADER_H);
            ctx.lineTo(phX, st.rollBottom);
            ctx.stroke();
          }
          ctx.strokeStyle = playheadLineColor;
          ctx.lineWidth = playing ? 1.9 : 1.4;
          ctx.beginPath();
          ctx.moveTo(phX, HEADER_H);
          ctx.lineTo(phX, st.rollBottom);
          ctx.stroke();

          ctx.fillStyle = playheadCapColor;
          const capHalf = playing ? 5.5 : 4.8;
          ctx.beginPath();
          ctx.moveTo(phX - capHalf, RULER_H - 9);
          ctx.lineTo(phX + capHalf, RULER_H - 9);
          ctx.lineTo(phX, RULER_H);
          ctx.closePath();
          ctx.fill();
        }

        // 6. Subtle translucent edge-scroll direction indicator (zero text, zero DOM)
        const es = edgeScrollStateRef.current;
        if (drag.kind !== "none" && (es.vx !== 0 || es.vy !== 0)) {
          const glowSpan = 20;
          const intensity = (speed: number) =>
            Math.min(1, Math.max(0, Math.abs(speed) / EDGE_SCROLL_MAX_SPEED));
          const hexAlpha = (a: number) =>
            Math.round(Math.max(0, Math.min(1, a)) * 255)
              .toString(16)
              .padStart(2, "0");
          const col = st.accent;
          const topY = es.fullHeader ? 0 : st.effectiveHeaderH;

          if (es.vx < 0) {
            const a = 0.08 + intensity(es.vx) * 0.22;
            const g = ctx.createLinearGradient(KEY_WIDTH, 0, KEY_WIDTH + glowSpan, 0);
            g.addColorStop(0, `${col}${hexAlpha(a)}`);
            g.addColorStop(1, `${col}00`);
            ctx.fillStyle = g;
            ctx.fillRect(KEY_WIDTH, topY, glowSpan, st.rollBottom - topY);
          } else if (es.vx > 0) {
            const a = 0.08 + intensity(es.vx) * 0.22;
            const g = ctx.createLinearGradient(W, 0, W - glowSpan, 0);
            g.addColorStop(0, `${col}${hexAlpha(a)}`);
            g.addColorStop(1, `${col}00`);
            ctx.fillStyle = g;
            ctx.fillRect(W - glowSpan, topY, glowSpan, st.rollBottom - topY);
          }

          if (es.vy < 0) {
            const a = 0.08 + intensity(es.vy) * 0.22;
            const g = ctx.createLinearGradient(
              0,
              st.effectiveHeaderH,
              0,
              st.effectiveHeaderH + glowSpan
            );
            g.addColorStop(0, `${col}${hexAlpha(a)}`);
            g.addColorStop(1, `${col}00`);
            ctx.fillStyle = g;
            ctx.fillRect(KEY_WIDTH, st.effectiveHeaderH, W - KEY_WIDTH, glowSpan);
          } else if (es.vy > 0) {
            const a = 0.08 + intensity(es.vy) * 0.22;
            const g = ctx.createLinearGradient(0, st.rollBottom, 0, st.rollBottom - glowSpan);
            g.addColorStop(0, `${col}${hexAlpha(a)}`);
            g.addColorStop(1, `${col}00`);
            ctx.fillStyle = g;
            ctx.fillRect(KEY_WIDTH, st.rollBottom - glowSpan, W - KEY_WIDTH, glowSpan);
          }
        }
        ctx.restore();
      }
    }

    // Synced 60fps playhead vertical laser inside expression drawer canvas
    const dp = drawerPlayheadRef.current;
    if (dp && st.showVelocity) {
      const dw = Math.max(120, Math.floor(st.drawerCanvasW));
      const dh = Math.max(40, Math.floor(st.drawerLanesAreaH));
      const targetDW = Math.floor(dw * dpr);
      const targetDH = Math.floor(dh * dpr);
      if (dp.width !== targetDW || dp.height !== targetDH) {
        dp.width = targetDW;
        dp.height = targetDH;
      }
      const dctx = dp.getContext("2d");
      if (dctx) {
        dctx.save();
        dctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        dctx.clearRect(0, 0, dw, dh);
        const lx = Math.round(tick * st.pxPerTick - curScrollX) + 0.5;
        if (lx >= 0 && lx <= dw) {
          const useAltLive = st.engineId === "ace" || st.engineId === "diffsinger";
          const drawerPlayheadColor = playing
            ? useAltLive
              ? st.isLight
                ? "#059669"
                : "#34d399"
              : st.isLight
                ? "#e11d48"
                : "#fb7185"
            : st.isLight
              ? "#64748b"
              : "#94a3b8";
          if (playing) {
            dctx.strokeStyle = useAltLive
              ? "rgba(16, 185, 129, 0.22)"
              : "rgba(244, 63, 94, 0.22)";
            dctx.lineWidth = 4.5;
            dctx.beginPath();
            dctx.moveTo(lx, 0);
            dctx.lineTo(lx, dh);
            dctx.stroke();
          }
          dctx.strokeStyle = drawerPlayheadColor;
          dctx.lineWidth = playing ? 1.7 : 1.3;
          dctx.globalAlpha = playing ? 0.96 : 0.72;
          dctx.beginPath();
          dctx.moveTo(lx, 0);
          dctx.lineTo(lx, dh);
          dctx.stroke();
        }
        dctx.restore();
      }
    }
  }, []);
  drawPlayheadOverlayRef.current = drawPlayheadOverlay;

  // Subscribe directly to audioEngine 60fps playhead pub/sub (zero React state updates during playback!)
  useEffect(() => {
    const unsub = audioEngine.subscribePlayhead((tick, playing) => {
      if (dragRef.current.kind === "ruler") return;
      drawPlayheadOverlay(tick, playing);
      if (playing && dragRef.current.kind === "none") {
        const st = overlayStateRef.current;
        const availW = Math.max(120, st.viewport.width - KEY_WIDTH);
        const x = KEY_WIDTH + tick * st.pxPerTick - liveScrollXRef.current;
        if (x > st.viewport.width - 72) {
          const leadInPx = Math.min(availW * 0.14, 140);
          setCameraScroll(Math.max(0, tick * st.pxPerTick - leadInPx), liveScrollYRef.current);
        } else if (x < KEY_WIDTH) {
          setCameraScroll(Math.max(0, tick * st.pxPerTick - 64), liveScrollYRef.current);
        }
      }
    });
    return unsub;
  }, [drawPlayheadOverlay, setCameraScroll]);

  // Redraw playhead overlay whenever static playheadTick, zoom, tool, or viewport changes
  useEffect(() => {
    scheduleRender({ overlay: true });
  }, [
    playheadTick,
    isPlaying,
    viewport,
    pxPerTick,
    rowHeight,
    rollBottom,
    effectiveHeaderH,
    showVelocity,
    drawerCanvasW,
    drawerLanesAreaH,
    engineMeta.accent,
    engineMeta.id,
    themePalette.isLight,
    tool,
    gridTicks,
    hasBackingWave,
    pressedKey,
    activeNotes,
    scheduleRender,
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
  hitTestNoteRef.current = hitTestNote;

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
          const gny = pitchToY(gn.key_number) + (rowHeight >= 10 ? 2 : 0.5);
          const gnh = Math.max(2, rowHeight - (rowHeight >= 10 ? 4 : 1));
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
  hitTestKeyboardPitchRef.current = hitTestKeyboardPitch;

  // Static High-DPI Studio Base Layer (rAF-scheduled; NEVER re-runs on playhead ticks or mouse hover!)
  const drawBaseCanvas = useCallback(() => {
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

    // Active Playback Range Boundary Shading (distinct warm cycle palette when Loop is ON)
    const isRangeLoop = Boolean(loopEnabled && effectivePlayRange && effectivePlayRange.end > effectivePlayRange.start);
    const loopAccent =
      engineMeta.id === "midi"
        ? isLight
          ? "#7c3aed"
          : "#a78bfa"
        : isLight
          ? "#d97706"
          : "#f59e0b";
    const rangeColor = isRangeLoop ? loopAccent : accent;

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
      if (isRangeLoop && rx1 > KEY_WIDTH && rx0 < W) {
        const innerL = Math.max(KEY_WIDTH, rx0);
        const innerR = Math.min(W, rx1);
        ctx.fillStyle =
          engineMeta.id === "midi"
            ? isLight
              ? "rgba(124,58,237,0.075)"
              : "rgba(167,139,250,0.085)"
            : isLight
              ? "rgba(245,158,11,0.085)"
              : "rgba(245,158,11,0.095)";
        ctx.fillRect(innerL, effectiveHeaderH, innerR - innerL, rollBottom - effectiveHeaderH);
      }
      ctx.save();
      ctx.strokeStyle = isRangeLoop ? `${rangeColor}c4` : `${rangeColor}70`;
      ctx.lineWidth = isRangeLoop ? 1.6 : 1.2;
      if (!isRangeLoop) {
        ctx.setLineDash([4, 4]);
      }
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

    // Bar, beat, and quantization vertical lines (adaptive step prevents subpixel clutter at extreme zoom-out)
    const startTickVis = Math.max(0, Math.floor(xToTick(KEY_WIDTH) / ticksPerBar) * ticksPerBar);
    const endTickVis = xToTick(W) + ticksPerBar * 2;
    const stepGrid = gridTicks > 0 ? Math.min(gridTicks, ticksPerBeat) : ticksPerBeat / 2;
    let drawStep = Math.max(1, stepGrid);
    if (drawStep * pxPerTick < 8) drawStep = Math.max(1, ticksPerBeat);
    if (drawStep * pxPerTick < 8) drawStep = Math.max(1, ticksPerBar);
    if (Number.isFinite(pxPerTick) && pxPerTick > 0 && Number.isFinite(drawStep)) {
      while (drawStep * pxPerTick < 10) {
        drawStep *= 2;
      }
    }

    for (let t = Math.floor(startTickVis / drawStep) * drawStep; t <= endTickVis; t += drawStep) {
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

    // L0 Pre-baked Voice Character Portrait (sits cleanly ABOVE grid, BELOW notes & lyrics — zero DOM/filter overhead)
    const bakedPortrait = portraitBakedRef.current;
    const fadeAlpha = portraitFadeRef.current.alpha;
    if (bakedPortrait && fadeAlpha > 0.005) {
      const targetOp =
        voicePortraitRef.current && voicePortraitRef.current.url === bakedPortrait.url
          ? voicePortraitRef.current.opacity
          : 0.55;
      const finalAlpha = Math.max(0, Math.min(1, targetOp * fadeAlpha));
      const src = portraitSourceRef.current;
      const liveDims =
        src && src.url === bakedPortrait.url
          ? computeVoicePortraitSize(
              src.img,
              bakedPortrait.kind,
              src.customHeight,
              Math.max(0, rollBottom - effectiveHeaderH),
              W
            )
          : { width: bakedPortrait.width, height: bakedPortrait.height };
      if (finalAlpha > 0.005 && liveDims) {
        const destX = Math.round(W - 12 - liveDims.width);
        const destY = Math.round(
          rollBottom - liveDims.height - (bakedPortrait.kind === "avatar" ? 12 : 0)
        );
        ctx.save();
        ctx.globalAlpha = finalAlpha;
        ctx.drawImage(bakedPortrait.canvas, destX, destY, liveDims.width, liveDims.height);
        ctx.restore();
      }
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

    // Render translucent ghost notes from other visible tracks (harmony / multi-track reference)
    if (ghostTracks.length > 0) {
      for (const gt of ghostTracks) {
        const gColor = gt.color || "#94a3b8";
        for (let gi = 0; gi < gt.notes.length; gi++) {
          const gn = gt.notes[gi];
          if (gn.is_skipped) continue;
          const gnx = tickToX(gn.start_pos);
          const gnw = Math.max(8, gn.length * pxPerTick);
          const gny = pitchToY(gn.key_number) + (rowHeight >= 10 ? 2 : 0.5);
          const gnh = Math.max(2, rowHeight - (rowHeight >= 10 ? 4 : 1));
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
          if (gn.lyric && gnw >= 24 && rowHeight >= 12) {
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

    // Subtle vertical locator beams & off-screen edge beacons for hovered pronunciation notes (SlotDeck <-> PianoRoll)
    if (hoveredNoteIds.size > 0) {
      const hoverStroke = isLight ? "#d97706" : "#fbbf24";
      const beamFill = isLight ? "rgba(245, 158, 11, 0.13)" : "rgba(251, 191, 36, 0.14)";
      const beamEdge = isLight ? "rgba(217, 119, 6, 0.34)" : "rgba(251, 191, 36, 0.36)";
      ctx.save();
      for (let i = 0; i < activeNotes.length; i++) {
        const hn = activeNotes[i];
        if (!hoveredNoteIds.has(hn.id)) continue;
        const hnx = tickToX(hn.start_pos);
        const hnw = Math.max(10, hn.length * pxPerTick);
        const hny = pitchToY(hn.key_number) + (rowHeight >= 10 ? 1.5 : 0.5);
        const hnh = Math.max(2, rowHeight - (rowHeight >= 10 ? 3 : 1));
        if (hnx + hnw >= KEY_WIDTH && hnx <= W) {
          const cx0 = Math.max(KEY_WIDTH, hnx);
          const cx1 = Math.min(W, hnx + hnw);
          if (cx1 > cx0) {
            ctx.fillStyle = beamFill;
            ctx.fillRect(cx0, effectiveHeaderH, cx1 - cx0, Math.max(0, rollBottom - effectiveHeaderH));
            ctx.strokeStyle = beamEdge;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(Math.round(cx0) + 0.5, effectiveHeaderH);
            ctx.lineTo(Math.round(cx0) + 0.5, rollBottom);
            ctx.stroke();
          }
        } else if (hny + hnh >= effectiveHeaderH && hny <= rollBottom) {
          // Off-screen hovered note directional beacon on left/right edge
          const isLeftOff = hnx + hnw < KEY_WIDTH;
          const by = Math.max(effectiveHeaderH + 8, Math.min(rollBottom - 8, hny + hnh * 0.5));
          const bx = isLeftOff ? KEY_WIDTH + 8 : W - 8;
          ctx.fillStyle = hoverStroke;
          ctx.beginPath();
          if (isLeftOff) {
            ctx.moveTo(bx - 5, by);
            ctx.lineTo(bx + 3, by - 5);
            ctx.lineTo(bx + 3, by + 5);
          } else {
            ctx.moveTo(bx + 5, by);
            ctx.lineTo(bx - 3, by - 5);
            ctx.lineTo(bx - 3, by + 5);
          }
          ctx.closePath();
          ctx.fill();
        }
      }
      ctx.restore();
    }

    // Render sculpted glassmorphic notes
    const activeDrawId = dragRef.current.kind === "draw" ? dragRef.current.draftId : null;
    for (let i = 0; i < activeNotes.length; i++) {
      const n = activeNotes[i];
      const nx = tickToX(n.start_pos);
      const nw = Math.max(10, n.length * pxPerTick);
      const ny = pitchToY(n.key_number) + (rowHeight >= 10 ? 1.5 : 0.5);
      const nh = Math.max(2, rowHeight - (rowHeight >= 10 ? 3 : 1));

      if (nx + nw < KEY_WIDTH || nx > W || ny + nh < effectiveHeaderH || ny > rollBottom) continue;

      const isSelected = selectedNoteIds.has(n.id);
      const isHovered = hoveredNoteIds.has(n.id);
      const isActiveDrawing = activeDrawId !== null && n.id === activeDrawId;
      const hasLyric = Boolean(n.lyric) && !n.is_skipped;
      const isActivePlay = false;
      const dimmed = Boolean(
        spotlight &&
          activeSlotId &&
          n.slot_id !== activeSlotId &&
          !isSelected &&
          !isHovered &&
          !isActiveDrawing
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
        if (isSelected || isActivePlay) {
          ctx.strokeStyle = isSelected ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, isLight ? -28 : 28);
          ctx.lineWidth = isSelected ? 1.7 : 1.3;
          ctx.stroke();
        } else {
          ctx.strokeStyle = shadeHex(accent, -28);
          ctx.lineWidth = 0.8;
          ctx.stroke();
        }
      }

      // Vivid spotlight halo when hovered from SlotDeck pronunciation chips or rhythm dots
      if (isHovered) {
        ctx.save();
        ctx.beginPath();
        ctx.roundRect(nx, ny, nw, nh, noteRadius);
        ctx.fillStyle = isLight ? "rgba(255, 251, 235, 0.34)" : "rgba(254, 243, 199, 0.24)";
        ctx.fill();

        const haloColor = isLight ? "#d97706" : "#fbbf24";
        ctx.shadowColor = isLight ? "rgba(245, 158, 11, 0.55)" : "rgba(251, 191, 36, 0.72)";
        ctx.shadowBlur = 10;
        ctx.strokeStyle = haloColor;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.roundRect(nx - 1.5, ny - 1.5, nw + 3, nh + 3, noteRadius + 1.5);
        ctx.stroke();
        ctx.restore();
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

      const badgeW = uiLang === "en" ? 17 : 13;
      const hasLangBadge = Boolean(n.lyric_language && nw >= badgeW + 13 && nh >= 14);

      // Crisp high-contrast kana inside capsule (white on rich light-mode jewel notes, deep charcoal on dark-mode neon notes)
      if (hasLyric && nw >= 14 && rowHeight >= 12) {
        const rightPad = hasLangBadge ? badgeW + (hasCandDot ? 11 : 5) : 4;
        const textMaxW = Math.max(8, nw - 2 - rightPad);
        const fontSize = Math.min(14, Math.max(9.5, nw < 24 ? 10.5 : Math.min(12.5, rowHeight * 0.52)));
        ctx.fillStyle = isLight ? "#ffffff" : "#07080a";
        ctx.font = `700 ${fontSize.toFixed(1)}px "Yu Gothic UI", "Inter", sans-serif`;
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
        const badgeLabel = t(`roll.langOpt.${langCode}.short`);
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
      if (showPhonemes && n.phoneme && nw >= 22 && rowHeight >= 14 && !dimmed) {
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
      const gy = pitchToY(ghostPitch) + (rowHeight >= 10 ? 1.5 : 0.5);
      const gh = Math.max(2, rowHeight - (rowHeight >= 10 ? 3 : 1));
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

    ctx.restore(); // End main roll clip

    // 3. Bottom region reserved cleanly for Multi-Channel Expression Drawer (.expr-drawer)
    if (showVelocity && drawerPaneH > 0) {
      ctx.fillStyle = themePalette.railBg;
      ctx.fillRect(0, rollBottom, W, H - rollBottom);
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
      // Translucent range track + top solid bar (shifts to distinct vivid cycle color when Loop is ON)
      ctx.fillStyle = isRangeLoop
        ? engineMeta.id === "midi"
          ? isLight
            ? "rgba(124,58,237,0.22)"
            : "rgba(167,139,250,0.26)"
          : isLight
            ? "rgba(245,158,11,0.26)"
            : "rgba(245,158,11,0.28)"
        : `${rangeColor}24`;
      ctx.fillRect(lx0, 0, rw, RULER_H);
      ctx.fillStyle = rangeColor;
      ctx.fillRect(lx0, 0, rw, isRangeLoop ? 3.5 : 3);
      if (isRangeLoop) {
        // Subtle bottom hairline & crisp diagonal cycle sheen to unmistakably distinguish Loop ON
        ctx.save();
        ctx.beginPath();
        ctx.rect(Math.max(KEY_WIDTH, lx0), 3.5, Math.max(0, Math.min(W, lx1) - Math.max(KEY_WIDTH, lx0)), RULER_H - 3.5);
        ctx.clip();
        ctx.strokeStyle = isLight ? `${rangeColor}28` : `${rangeColor}2e`;
        ctx.lineWidth = 1.25;
        const stripeStart = Math.floor((Math.max(KEY_WIDTH, lx0) - RULER_H) / 10) * 10;
        const stripeEnd = Math.min(W, lx1) + RULER_H;
        for (let sx = stripeStart; sx < stripeEnd; sx += 10) {
          ctx.beginPath();
          ctx.moveTo(sx, RULER_H);
          ctx.lineTo(sx + RULER_H * 0.72, 3.5);
          ctx.stroke();
        }
        ctx.restore();
        ctx.fillStyle = `${rangeColor}b8`;
        ctx.fillRect(lx0, RULER_H - 1.5, rw, 1.5);
      }

      // Left Locator flag (L) pointing right
      if (lx0 >= KEY_WIDTH - 8 && lx0 <= W + 8) {
        ctx.fillStyle = rangeColor;
        ctx.beginPath();
        ctx.moveTo(lx0, 0);
        ctx.lineTo(lx0 + 8, 0);
        ctx.lineTo(lx0, 10);
        ctx.closePath();
        ctx.fill();
        ctx.fillRect(Math.round(lx0), 0, isRangeLoop ? 2 : 1.5, RULER_H);
      }

      // Right Locator flag (R) pointing left
      if (lx1 >= KEY_WIDTH - 8 && lx1 <= W + 8) {
        ctx.fillStyle = rangeColor;
        ctx.beginPath();
        ctx.moveTo(lx1, 0);
        ctx.lineTo(lx1 - 8, 0);
        ctx.lineTo(lx1, 10);
        ctx.closePath();
        ctx.fill();
        ctx.fillRect(Math.round(lx1) - (isRangeLoop ? 2 : 1.5), 0, isRangeLoop ? 2 : 1.5, RULER_H);
      }
    }

    const firstBar = Math.max(0, Math.floor(xToTick(KEY_WIDTH) / ticksPerBar));
    const lastBar = Math.ceil(xToTick(W) / ticksPerBar) + 1;
    const pxPerBar = ticksPerBar * pxPerTick;
    let barStride = 1;
    for (const candidate of [1, 2, 4, 8, 16, 32, 64]) {
      if (pxPerBar * candidate >= 30) {
        barStride = candidate;
        break;
      }
      barStride = candidate;
    }
    for (let b = Math.floor(firstBar / barStride) * barStride; b <= lastBar; b += barStride) {
      if (b < 0) continue;
      const bx = Math.round(tickToX(b * ticksPerBar)) + 0.5;
      if (bx < KEY_WIDTH - 24) continue;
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

      // Subtle bar/beat reference lines through waveform lane (adaptive stride at extreme zoom-out)
      let waveStep = Math.max(1, ticksPerBeat);
      if (waveStep * pxPerTick < 8) waveStep = Math.max(1, ticksPerBar);
      if (Number.isFinite(pxPerTick) && pxPerTick > 0 && Number.isFinite(waveStep)) {
        while (waveStep * pxPerTick < 10) waveStep *= 2;
      }
      for (let t = Math.floor(startTickVis / waveStep) * waveStep; t <= endTickVis; t += waveStep) {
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

    // Pressed piano key highlight (ambient hover & live playback highlights live on overlay canvas)
    const highlightedPitch: number | null = pressedKey;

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
        const showLabel = rowHeight >= 6 || p % 24 === 0;
        if (showLabel) {
          ctx.fillStyle = isActiveKey ? accent : isLight ? "#334155" : "#b8c2d2";
          ctx.font = `700 ${rowHeight < 10 ? 8 : 9.5}px "JetBrains Mono", monospace`;
          ctx.textAlign = "right";
          ctx.textBaseline = "middle";
          ctx.fillText(pitchName(p), KEY_WIDTH - 6, laneY + rowHeight / 2 + 0.5);
        }
        ctx.fillStyle = accent;
        ctx.globalAlpha = isActiveKey ? 1 : 0.72;
        ctx.fillRect(KEY_WIDTH - 3, laneY + (rowHeight >= 8 ? 2 : 0.5), 2, Math.max(1, rowHeight - (rowHeight >= 8 ? 4 : 1)));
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
      const bkH = Math.max(3, rowHeight - 1);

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

    // Bottom resize divider for backing waveform lane (hover state drawn on overlay canvas)
    if (backingMeta && waveLaneH > 0) {
      const isWaveResizeDragging = dragRef.current.kind === "wave_height";
      const dividerY = Math.round(effectiveHeaderH) - 0.5;
      const handleCenterX = KEY_WIDTH + (W - KEY_WIDTH) / 2;

      ctx.save();
      if (isWaveResizeDragging) {
        ctx.fillStyle = `${accent}26`;
        ctx.fillRect(0, dividerY - 1.5, W, 3);

        ctx.strokeStyle = `${accent}e8`;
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
      const badgeText = isSnapped ? offsetLabel : `${offsetLabel} \u00B7 ${t("roll.hud.free")}`;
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
    drawerPaneH,
    spotlight,
    effectivePlayRange,
    loopEnabled,
    pressedKey,
    hoveredGhost,
    hoveredNoteIds,
    selectedNoteIds,
    pxPerTick,
    rowHeight,
    rollBottom,
    tickToX,
    xToTick,
    pitchToY,
    uiLang,
  ]);
  drawBaseCanvasRef.current = drawBaseCanvas;

  useEffect(() => {
    scheduleRender({ base: true });
  }, [drawBaseCanvas, scheduleRender]);

  // Helper: map value <-> Y inside a specific stacked lane in the expression drawer
  const getDrawerLaneRect = useCallback(
    (laneIdx: number) => {
      const count = Math.max(1, effectiveActiveLanes.length);
      const laneH = drawerLanesAreaH / count;
      const yTop = laneIdx * laneH;
      const yBot = yTop + laneH;
      const padTop = Math.min(8, Math.max(4, laneH * 0.1));
      const padBot = Math.min(8, Math.max(4, laneH * 0.1));
      return { yTop, yBot, laneH, padTop, padBot, usableH: Math.max(12, laneH - padTop - padBot) };
    },
    [effectiveActiveLanes.length, drawerLanesAreaH]
  );

  const valToDrawerLaneY = useCallback(
    (laneIdx: number, laneKey: ExpressionLaneKey, val: number) => {
      const { yBot, padBot, usableH } = getDrawerLaneRect(laneIdx);
      const meta = CURVE_CHANNEL_META[laneKey];
      const norm = Math.max(0, Math.min(1, (val - meta.min) / Math.max(1e-6, meta.max - meta.min)));
      return yBot - padBot - norm * usableH;
    },
    [getDrawerLaneRect]
  );

  const drawerLaneYToVal = useCallback(
    (laneIdx: number, laneKey: ExpressionLaneKey, y: number) => {
      const { yBot, padBot, usableH } = getDrawerLaneRect(laneIdx);
      const meta = CURVE_CHANNEL_META[laneKey];
      const norm = Math.max(0, Math.min(1, (yBot - padBot - y) / usableH));
      return meta.min + norm * (meta.max - meta.min);
    },
    [getDrawerLaneRect]
  );

  // Resolve active or hovered vertical alignment ruler position from the expression drawer
  const resolveDrawerGuide = useCallback((): {
    x: number;
    laneIdx: number;
    color: string;
    active: boolean;
  } | null => {
    if (!showVelocity) return null;
    const dDrag = drawerDragRef.current;
    if (dDrag.kind === "curve_paint") {
      return {
        x: dDrag.hudX,
        laneIdx: dDrag.laneIdx,
        color: dDrag.lastErase ? "#fb7185" : CURVE_CHANNEL_META[dDrag.channel].color,
        active: true,
      };
    }
    if (dDrag.kind === "curve_smooth") {
      return {
        x: dDrag.cursorX,
        laneIdx: dDrag.laneIdx,
        color: "#38bdf8",
        active: true,
      };
    }
    if (dDrag.kind === "curve_eraser") {
      return {
        x: dDrag.cursorX,
        laneIdx: dDrag.laneIdx,
        color: "#fb7185",
        active: true,
      };
    }
    const dHover = drawerHoverRef.current;
    if (dHover) {
      const laneKey =
        effectiveActiveLanes[dHover.laneIdx] ?? effectiveActiveLanes[0] ?? "pitch_dev";
      return {
        x: dHover.x,
        laneIdx: dHover.laneIdx,
        color: CURVE_CHANNEL_META[laneKey].color,
        active: dDrag.kind === "drawer_velocity",
      };
    }
    return null;
  }, [showVelocity, effectiveActiveLanes]);

  // Dedicated 60fps Pitch Curve Overlay Renderer (separate transparent layer above notes, below playhead)
  const drawPitchOverlayCanvas = useCallback(() => {
    const cv = pitchCanvasRef.current;
    if (!cv) return;
    const dpr = window.devicePixelRatio || 1;
    const W = viewport.width;
    const H = viewport.height;
    const targetW = Math.floor(W * dpr);
    const targetH = Math.floor(H * dpr);
    if (cv.width !== targetW || cv.height !== targetH) {
      cv.width = targetW;
      cv.height = targetH;
    }
    const ctx = cv.getContext("2d");
    if (!ctx) return;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const drawUpwardDrawerGuide = () => {
      if (!showVelocity || rollBottom <= effectiveHeaderH) return;
      const guide = resolveDrawerGuide();
      if (!guide) return;
      const rollX = Math.round(KEY_WIDTH + guide.x) + 0.5;
      if (rollX < KEY_WIDTH || rollX > W) return;

      ctx.save();
      // Vertical ruler line spanning from measure ruler down to drawer seam
      ctx.strokeStyle = guide.color;
      ctx.lineWidth = guide.active ? 1.25 : 1;
      ctx.globalAlpha = guide.active ? 0.85 : 0.52;
      if (!guide.active) ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(rollX, RULER_H);
      ctx.lineTo(rollX, rollBottom);
      ctx.stroke();
      ctx.setLineDash([]);

      // Subtle ruler top cap triangle & bottom seam dot
      ctx.fillStyle = guide.color;
      ctx.globalAlpha = guide.active ? 0.95 : 0.72;
      ctx.beginPath();
      ctx.moveTo(rollX - 3.5, RULER_H - 5);
      ctx.lineTo(rollX + 3.5, RULER_H - 5);
      ctx.lineTo(rollX, RULER_H + 1);
      ctx.closePath();
      ctx.fill();

      ctx.beginPath();
      ctx.arc(rollX, rollBottom - 1.5, guide.active ? 2.6 : 2, 0, Math.PI * 2);
      ctx.fill();

      // Highlight note intersections at the exact cursor tick inside the piano roll
      const guideTick = (guide.x + liveScrollXRef.current) / pxPerTick;
      ctx.beginPath();
      ctx.rect(KEY_WIDTH, effectiveHeaderH, W - KEY_WIDTH, rollBottom - effectiveHeaderH);
      ctx.clip();

      ctx.strokeStyle = guide.color;
      ctx.lineWidth = 2.4;
      ctx.globalAlpha = 0.95;
      for (let i = 0; i < activeNotes.length; i++) {
        const n = activeNotes[i];
        if (n.is_skipped) continue;
        if (guideTick < n.start_pos || guideTick > n.start_pos + n.length) continue;
        const ny = pitchToY(n.key_number) + 1.5;
        const nh = rowHeight - 3;
        if (ny + nh < effectiveHeaderH || ny > rollBottom) continue;
        ctx.beginPath();
        ctx.moveTo(rollX, ny);
        ctx.lineTo(rollX, ny + nh);
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(rollX, ny, 2.2, 0, Math.PI * 2);
        ctx.arc(rollX, ny + nh, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    };

    if (!pitchOverlayVisible || rollBottom <= effectiveHeaderH) {
      drawUpwardDrawerGuide();
      ctx.restore();
      return;
    }

    const params = liveTrackParamsRef.current;
    const isLight = themePalette.isLight;
    const editingPitch = isPitchTool(tool);
    const pitchColor =
      params.pitch_mode === "absolute"
        ? isLight
          ? "#a21caf"
          : "#e879f9"
        : isLight
          ? "#ea580c"
          : "#fb923c";

    ctx.save();
    ctx.beginPath();
    ctx.rect(KEY_WIDTH, effectiveHeaderH, W - KEY_WIDTH, rollBottom - effectiveHeaderH);
    ctx.clip();

    // 1. AI Retake Regions translucent highlight bands
    if (params.retake_regions.length > 0) {
      for (const reg of params.retake_regions) {
        const rx0 = tickToX(reg.start_tick);
        const rx1 = tickToX(reg.end_tick);
        if (rx1 < KEY_WIDTH || rx0 > W) continue;
        const cx0 = Math.max(KEY_WIDTH, rx0);
        const cx1 = Math.min(W, rx1);
        const rw = Math.max(2, cx1 - cx0);
        ctx.fillStyle = isLight ? "rgba(139, 92, 246, 0.08)" : "rgba(167, 139, 250, 0.11)";
        ctx.fillRect(cx0, effectiveHeaderH, rw, rollBottom - effectiveHeaderH);
        ctx.fillStyle = isLight ? "rgba(124, 58, 237, 0.68)" : "rgba(192, 132, 252, 0.78)";
        ctx.fillRect(cx0, effectiveHeaderH, rw, 2);
        if (rw >= 28) {
          const tag = `T${reg.take_index + 1}`;
          ctx.font = `700 9px "JetBrains Mono", Consolas, monospace`;
          ctx.fillStyle = isLight ? "#6d28d9" : "#d8b4fe";
          ctx.textAlign = "left";
          ctx.textBaseline = "top";
          ctx.fillText(tag, cx0 + 4, effectiveHeaderH + 4);
        }
      }
    }

    // Determine visible horizontal span with pitch content
    const hasNotes = activeNotes.length > 0;
    const hasUserPitchEdits =
      params.pitch_points.length > 0 ||
      Boolean(params.curves.pitch_dev && params.curves.pitch_dev.length > 0) ||
      Boolean(params.curves.pitch_abs && params.curves.pitch_abs.length > 0);
    // Ignore stale AI preview series when track has no notes at all (prevents phantom curve on empty canvas)
    const activeBasePitchSeries = hasNotes ? expressionPreview?.base_pitch_cents : undefined;

    if (hasNotes || hasUserPitchEdits) {
      let songMinTick = Infinity;
      let songMaxTick = -Infinity;
      if (hasNotes) {
        songMinTick = Math.min(songMinTick, activeNotes[0].start_pos - 120);
        for (let i = 0; i < activeNotes.length; i++) {
          const n = activeNotes[i];
          if (n.start_pos < songMinTick) songMinTick = n.start_pos - 120;
          const endT = n.start_pos + n.length;
          if (endT > songMaxTick) songMaxTick = endT + 180;
        }
      }
      if (params.pitch_points.length > 0) {
        songMinTick = Math.min(songMinTick, params.pitch_points[0].tick - 120);
        songMaxTick = Math.max(
          songMaxTick,
          params.pitch_points[params.pitch_points.length - 1].tick + 120
        );
      }
      const devPts = params.curves.pitch_dev;
      if (devPts && devPts.length > 0) {
        songMinTick = Math.min(songMinTick, devPts[0].tick - 60);
        songMaxTick = Math.max(songMaxTick, devPts[devPts.length - 1].tick + 60);
      }
      const absPts = params.curves.pitch_abs;
      if (absPts && absPts.length > 0) {
        songMinTick = Math.min(songMinTick, absPts[0].tick - 60);
        songMaxTick = Math.max(songMaxTick, absPts[absPts.length - 1].tick + 60);
      }
      songMinTick = Math.max(0, songMinTick);

      const visStartTick = Math.max(songMinTick, Math.floor(xToTick(KEY_WIDTH)));
      const visEndTick = Math.min(songMaxTick, Math.ceil(xToTick(W)));

      if (visEndTick > visStartTick) {
        const pxSpan = Math.max(1, (visEndTick - visStartTick) * pxPerTick);
        const sampleCount = Math.max(2, Math.min(960, Math.ceil(pxSpan / 1.5)));
        const sampleTicks = new Float64Array(sampleCount);
        const tickStep = (visEndTick - visStartTick) / (sampleCount - 1);
        for (let i = 0; i < sampleCount; i++) {
          sampleTicks[i] = visStartTick + i * tickStep;
        }

        const { base, final } = evaluateCompositePitchAtTicks(
          sampleTicks,
          activeNotes,
          params,
          activeBasePitchSeries,
          tempoTimeline,
          ticksPerBeat
        );
        const activeMask = buildActivePitchMask(sampleTicks, activeNotes, params);

        const traceMaskedCurve = (values: Float64Array) => {
          ctx.beginPath();
          let penDown = false;
          for (let i = 0; i < sampleCount; i++) {
            if (activeMask[i] === 0 || !Number.isFinite(values[i])) {
              penDown = false;
              continue;
            }
            const sx = tickToX(sampleTicks[i]);
            const sy = centsToY(values[i]);
            if (!penDown) {
              ctx.moveTo(sx, sy);
              penDown = true;
            } else {
              ctx.lineTo(sx, sy);
            }
          }
        };

        // 2. AI Baseline Pitch subtle fine dashed curve (cleanly broken across silent rests)
        ctx.save();
        ctx.strokeStyle = isLight ? "rgba(15, 23, 42, 0.24)" : "rgba(226, 232, 240, 0.26)";
        ctx.lineWidth = 0.95;
        ctx.setLineDash([3.5, 3.5]);
        traceMaskedCurve(base);
        ctx.stroke();
        ctx.restore();

        // 3. Final Effective Pitch slender high-contrast curve (never visually heavy over notes)
        ctx.save();
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.globalAlpha = editingPitch ? 0.96 : 0.80;
        // Subtle tight halo for legibility without bloating width
        ctx.strokeStyle = `${pitchColor}24`;
        ctx.lineWidth = editingPitch ? 2.6 : 2.1;
        traceMaskedCurve(final);
        ctx.stroke();

        // Razor-crisp core thread
        ctx.strokeStyle = pitchColor;
        ctx.lineWidth = editingPitch ? 1.45 : 1.2;
        ctx.stroke();
        ctx.restore();
      }
    }

    // 3.5. Foreground Lyric & Phoneme Text Protection Pass
    // Re-draw visible note lyrics and phoneme whispers ABOVE the pitch line with a matching
    // halo so pitch trajectories always glide cleanly behind letters without obscuring text.
    if (activeNotes.length > 0) {
      const accent = engineMeta.accent;
      const activeDrawId = dragRef.current.kind === "draw" ? dragRef.current.draftId : null;
      const nh = rowHeight - 3;
      const badgeW = uiLang === "en" ? 17 : 13;
      for (let i = 0; i < activeNotes.length; i++) {
        const n = activeNotes[i];
        const nx = tickToX(n.start_pos);
        const nw = Math.max(10, n.length * pxPerTick);
        const ny = pitchToY(n.key_number) + 1.5;
        if (nx + nw < KEY_WIDTH || nx > W || ny + nh + 14 < effectiveHeaderH || ny > rollBottom) {
          continue;
        }

        const isSelected = selectedNoteIds.has(n.id);
        const isActiveDrawing = activeDrawId !== null && n.id === activeDrawId;
        const hasLyric = Boolean(n.lyric) && !n.is_skipped;
        const dimmed = Boolean(
          spotlight && activeSlotId && n.slot_id !== activeSlotId && !isSelected && !isActiveDrawing
        );

        const drawLyricText = hasLyric && nw >= 14 && !isActiveDrawing;
        const drawPhonemeText = Boolean(showPhonemes && n.phoneme && nw >= 22 && !dimmed);
        if (!drawLyricText && !drawPhonemeText) continue;

        ctx.save();
        ctx.globalAlpha = dimmed ? spotlightDim : 1;

        if (drawLyricText) {
          const hasCandDot = n.reading_candidates.length > 1 && nw > 16;
          const hasLangBadge = Boolean(n.lyric_language && nw >= badgeW + 13 && nh >= 14);
          const rightPad = hasLangBadge ? badgeW + (hasCandDot ? 11 : 5) : 4;
          const textMaxW = Math.max(8, nw - 2 - rightPad);
          const capsuleMid = n.is_slur
            ? shadeHex(accent, isLight ? 8 : -38)
            : accent;

          ctx.save();
          ctx.beginPath();
          ctx.rect(nx + 2, ny, textMaxW, nh);
          ctx.clip();
          ctx.font = `700 ${nw < 24 ? 10.5 : 12}px "Yu Gothic UI", "Inter", sans-serif`;
          ctx.textBaseline = "middle";
          ctx.lineJoin = "round";
          ctx.lineWidth = 2.6;
          ctx.strokeStyle = capsuleMid;
          ctx.fillStyle = isLight ? "#ffffff" : "#07080a";
          const tx = nw < 38 ? nx + 2 + textMaxW / 2 : nx + 7;
          const ty = ny + nh / 2 + 0.5;
          ctx.textAlign = nw < 38 ? "center" : "left";
          ctx.strokeText(n.lyric, tx, ty);
          ctx.fillText(n.lyric, tx, ty);
          ctx.restore();
        }

        if (drawPhonemeText && n.phoneme) {
          const belowPc = (((n.key_number - 1) % 12) + 12) % 12;
          const haloBg = BLACK_KEYS.has(belowPc) ? themePalette.laneBlack : themePalette.laneWhite;
          ctx.font = `500 9px "JetBrains Mono", Consolas, monospace`;
          ctx.textAlign = "left";
          ctx.textBaseline = "top";
          ctx.lineJoin = "round";
          ctx.lineWidth = 2.8;
          ctx.strokeStyle = haloBg;
          ctx.strokeText(n.phoneme, nx + 3, ny + nh + 1.5);
          ctx.fillStyle = isLight ? "rgba(30, 41, 59, 0.78)" : "rgba(210, 222, 238, 0.56)";
          ctx.fillText(n.phoneme, nx + 3, ny + nh + 1.5);
        }

        ctx.restore();
      }
    }

    // 4. Shift straight-line preview guide while painting with pitch_pen
    const drag = dragRef.current;
    if (drag.kind === "pitch_pen" && drag.lastShift && !drag.lastErase) {
      ctx.save();
      ctx.strokeStyle = isLight ? "#0f172a" : "#ffffff";
      ctx.lineWidth = 1.3;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(drag.startX, drag.startY);
      ctx.lineTo(drag.hudX, drag.hudY);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = pitchColor;
      ctx.beginPath();
      ctx.arc(drag.startX, drag.startY, 3.2, 0, Math.PI * 2);
      ctx.arc(drag.hudX, drag.hudY, 3.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 5. Smart Pitch Control Points (PCHIP circle / Linear diamond / Ease rounded square)
    if (params.pitch_points.length > 0) {
      for (const pt of params.pitch_points) {
        const pos = getControlPointScreenPos(pt, params.pitch_mode);
        if (pos.x < KEY_WIDTH - 10 || pos.x > W + 10 || pos.y < effectiveHeaderH - 10 || pos.y > rollBottom + 10) {
          continue;
        }
        const isSel = selectedPointIds.has(pt.id);
        const r = isSel ? 5.2 : 4.2;

        ctx.save();
        if (isSel) {
          ctx.fillStyle = `${pitchColor}45`;
          ctx.beginPath();
          ctx.arc(pos.x, pos.y, r + 4, 0, Math.PI * 2);
          ctx.fill();
        }

        ctx.fillStyle = isSel ? "#ffffff" : pitchColor;
        ctx.strokeStyle = isSel ? pitchColor : isLight ? "#0f172a" : "#09090b";
        ctx.lineWidth = isSel ? 2.0 : 1.5;

        ctx.beginPath();
        if (pt.interp === "linear") {
          ctx.moveTo(pos.x, pos.y - r - 0.8);
          ctx.lineTo(pos.x + r + 0.8, pos.y);
          ctx.lineTo(pos.x, pos.y + r + 0.8);
          ctx.lineTo(pos.x - r - 0.8, pos.y);
          ctx.closePath();
        } else if (pt.interp === "ease") {
          ctx.roundRect(pos.x - r, pos.y - r, r * 2, r * 2, 2);
        } else {
          ctx.arc(pos.x, pos.y, r, 0, Math.PI * 2);
        }
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      }
    }

    // 6. Multi-Select Control Point Bounding Box & 8 Interactive Scale Handles
    if (selectedPointIds.size >= 2) {
      const sb = getSelectedControlPointsScreenBox(
        params.pitch_points,
        selectedPointIds,
        params.pitch_mode
      );
      if (sb) {
        const pad = 10;
        const bx0 = sb.x0 - pad;
        const by0 = sb.y0 - pad;
        const bx1 = sb.x1 + pad;
        const by1 = sb.y1 + pad;
        const mx = (bx0 + bx1) * 0.5;
        const my = (by0 + by1) * 0.5;

        ctx.save();
        ctx.fillStyle = `${pitchColor}12`;
        ctx.strokeStyle = pitchColor;
        ctx.lineWidth = 1.15;
        ctx.setLineDash([4, 3]);
        ctx.fillRect(bx0, by0, bx1 - bx0, by1 - by0);
        ctx.strokeRect(bx0, by0, bx1 - bx0, by1 - by0);
        ctx.setLineDash([]);

        const handleCoords: Array<[number, number]> = [
          [bx0, by0],
          [mx, by0],
          [bx1, by0],
          [bx1, my],
          [bx1, by1],
          [mx, by1],
          [bx0, by1],
          [bx0, my],
        ];
        for (const [hx, hy] of handleCoords) {
          ctx.fillStyle = isLight ? "#ffffff" : "#0b0e14";
          ctx.strokeStyle = pitchColor;
          ctx.lineWidth = 1.5;
          ctx.fillRect(hx - 3.5, hy - 3.5, 7, 7);
          ctx.strokeRect(hx - 3.5, hy - 3.5, 7, 7);
        }
        ctx.restore();
      }
    }

    // 7. Anchor Marquee Box
    if (drag.kind === "anchor_marquee") {
      ctx.save();
      ctx.fillStyle = `${pitchColor}1c`;
      ctx.strokeStyle = pitchColor;
      ctx.lineWidth = 1;
      ctx.fillRect(
        Math.min(drag.x0, drag.x1),
        Math.min(drag.y0, drag.y1),
        Math.abs(drag.x1 - drag.x0),
        Math.abs(drag.y1 - drag.y0)
      );
      ctx.strokeRect(
        Math.min(drag.x0, drag.x1),
        Math.min(drag.y0, drag.y1),
        Math.abs(drag.x1 - drag.x0),
        Math.abs(drag.y1 - drag.y0)
      );
      ctx.restore();
    }

    // 8. Soft Brush Halo for Smooth / Eraser / Alt-Erase
    let brushHalo: { x: number; y: number; r: number; color: string } | null = null;
    if (drag.kind === "pitch_smooth") {
      brushHalo = {
        x: drag.cursorX,
        y: drag.cursorY,
        r: Math.max(16, Math.min(60, drag.radiusTicks * pxPerTick)),
        color: "#38bdf8",
      };
    } else if (drag.kind === "pitch_eraser") {
      brushHalo = { x: drag.cursorX, y: drag.cursorY, r: 22, color: "#fb7185" };
    } else if (drag.kind === "pitch_pen" && drag.lastErase) {
      brushHalo = { x: drag.hudX, y: drag.hudY, r: 20, color: "#fb7185" };
    }
    if (brushHalo) {
      ctx.save();
      ctx.fillStyle = `${brushHalo.color}18`;
      ctx.strokeStyle = `${brushHalo.color}b8`;
      ctx.lineWidth = 1.25;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.arc(brushHalo.x, brushHalo.y, brushHalo.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }

    // 9. Live Floating Value Pill while painting or moving anchors
    let liveHud: { x: number; y: number; text: string; color: string } | null = null;
    if (drag.kind === "pitch_pen") {
      liveHud = {
        x: drag.hudX,
        y: drag.hudY,
        text: drag.hudText,
        color: drag.lastErase ? "#fb7185" : pitchColor,
      };
    } else if (drag.kind === "anchor_move") {
      liveHud = {
        x: drag.hudX,
        y: drag.hudY,
        text: drag.hudText,
        color: pitchColor,
      };
    }
    if (liveHud && liveHud.text) {
      ctx.save();
      ctx.font = `700 10px "JetBrains Mono", Consolas, monospace`;
      const tw = ctx.measureText(liveHud.text).width;
      const pw = Math.ceil(tw + 12);
      const ph = 18;
      const px = Math.max(KEY_WIDTH + 6, Math.min(W - pw - 6, liveHud.x + 12));
      const py = Math.max(effectiveHeaderH + 4, Math.min(rollBottom - ph - 4, liveHud.y - 24));
      ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.9)" : "rgba(10, 14, 22, 0.92)";
      ctx.strokeStyle = liveHud.color;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.roundRect(px, py, pw, ph, 4.5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(liveHud.text, px + pw / 2, py + ph / 2 + 0.5);
      ctx.restore();
    }

    ctx.restore();
    drawUpwardDrawerGuide();
    ctx.restore();
  }, [
    viewport,
    pitchOverlayVisible,
    showVelocity,
    rollBottom,
    effectiveHeaderH,
    themePalette.isLight,
    themePalette.laneWhite,
    themePalette.laneBlack,
    engineMeta.accent,
    activeNotes,
    selectedNoteIds,
    spotlight,
    spotlightDim,
    activeSlotId,
    showPhonemes,
    rowHeight,
    pitchToY,
    expressionPreview?.base_pitch_cents,
    tempoTimeline,
    ticksPerBeat,
    pxPerTick,
    tickToX,
    xToTick,
    centsToY,
    getControlPointScreenPos,
    getSelectedControlPointsScreenBox,
    selectedPointIds,
    tool,
    resolveDrawerGuide,
    uiLang,
  ]);

  // Dedicated 60fps Multi-Channel Expression Drawer Renderer (1..3 parallel stacked lanes)
  const drawExpressionDrawerCanvas = useCallback(() => {
    const cv = drawerCanvasRef.current;
    if (!cv || !showVelocity) return;
    const dpr = window.devicePixelRatio || 1;
    const W = Math.max(120, Math.floor(drawerCanvasW));
    const H = Math.max(40, Math.floor(drawerLanesAreaH));
    const targetW = Math.floor(W * dpr);
    const targetH = Math.floor(H * dpr);
    if (cv.width !== targetW || cv.height !== targetH) {
      cv.width = targetW;
      cv.height = targetH;
    }
    const ctx = cv.getContext("2d");
    if (!ctx) return;

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const isLight = themePalette.isLight;
    const gridRgb = isLight ? "15,23,42" : "255,255,255";
    const ticksPerBar = ticksPerBeat * 4;
    const params = liveTrackParamsRef.current;
    const accent = engineMeta.accent;

    ctx.fillStyle = themePalette.railBg;
    ctx.fillRect(0, 0, W, H);

    // Continuous vertical bar & beat grid lines strictly aligned to Piano Roll above (adaptive stride at extreme zoom-out)
    const curScrollX = liveScrollXRef.current;
    let drawerGridStep = Math.max(1, ticksPerBeat);
    if (drawerGridStep * pxPerTick < 8) drawerGridStep = Math.max(1, ticksPerBar);
    if (Number.isFinite(pxPerTick) && pxPerTick > 0 && Number.isFinite(drawerGridStep)) {
      while (drawerGridStep * pxPerTick < 10) drawerGridStep *= 2;
    }
    const visStartTick = Math.max(0, Math.floor(curScrollX / pxPerTick / drawerGridStep) * drawerGridStep);
    const visEndTick = (curScrollX + W) / pxPerTick + drawerGridStep;
    for (let t = visStartTick; t <= visEndTick; t += drawerGridStep) {
      const lx = Math.round(t * pxPerTick - curScrollX) + 0.5;
      if (lx < 0 || lx > W) continue;
      const isBar = t % ticksPerBar === 0;
      ctx.strokeStyle = isBar
        ? `rgba(${gridRgb},${isLight ? 0.14 : 0.11})`
        : `rgba(${gridRgb},${isLight ? 0.055 : 0.04})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(lx, 0);
      ctx.lineTo(lx, H);
      ctx.stroke();
    }

    // Build shared viewport sample ticks once for all curve lanes
    const laneStartTick = Math.max(0, curScrollX / pxPerTick);
    const laneEndTick = (curScrollX + W) / pxPerTick;
    const sampleCount = Math.max(2, Math.min(520, Math.ceil(W / 2)));
    const sampleTicks = new Float64Array(sampleCount);
    const dtTick = (laneEndTick - laneStartTick) / (sampleCount - 1);
    for (let i = 0; i < sampleCount; i++) {
      sampleTicks[i] = laneStartTick + i * dtTick;
    }

    const dDrag = drawerDragRef.current;
    const dHover = drawerHoverRef.current;

    for (let laneIdx = 0; laneIdx < effectiveActiveLanes.length; laneIdx++) {
      const laneKey = effectiveActiveLanes[laneIdx];
      const meta = CURVE_CHANNEL_META[laneKey];
      const rect = getDrawerLaneRect(laneIdx);
      const { yTop, yBot, laneH } = rect;

      ctx.save();
      ctx.beginPath();
      ctx.rect(0, yTop, W, laneH);
      ctx.clip();

      // Subtle alternating lane background tint for multi-lane legibility
      if (laneIdx % 2 === 1) {
        ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.025)" : "rgba(255, 255, 255, 0.018)";
        ctx.fillRect(0, yTop, W, laneH);
      }

      // Lane top separator hairline
      if (laneIdx > 0) {
        ctx.strokeStyle = isLight ? "rgba(15, 23, 42, 0.14)" : "rgba(255, 255, 255, 0.09)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(0, Math.round(yTop) + 0.5);
        ctx.lineTo(W, Math.round(yTop) + 0.5);
        ctx.stroke();
      }

      // Default reference centerline
      const refY = Math.round(valToDrawerLaneY(laneIdx, laneKey, meta.defaultVal)) + 0.5;
      ctx.strokeStyle = isLight ? "rgba(15, 23, 42, 0.14)" : "rgba(255, 255, 255, 0.1)";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(0, refY);
      ctx.lineTo(W, refY);
      ctx.stroke();
      ctx.setLineDash([]);

      // Render lane content
      if (laneKey === "note_velocity") {
        // Upgraded note velocity stems aligned pixel-for-pixel with notes
        for (const n of activeNotes) {
          const vx = Math.round(n.start_pos * pxPerTick - curScrollX) + 5;
          if (vx < -6 || vx > W + 6) continue;
          const topY = valToDrawerLaneY(laneIdx, "note_velocity", n.velocity || 88);
          const baseY = yBot - rect.padBot;
          const isSel = selectedNoteIds.has(n.id);
          const dimmed = Boolean(spotlight && activeSlotId && n.slot_id !== activeSlotId && !isSel);

          ctx.globalAlpha = dimmed ? Math.max(0.18, spotlightDim * 0.8) : 0.94;
          ctx.strokeStyle = isSel ? (isLight ? "#0f172a" : "#ffffff") : accent;
          ctx.lineWidth = isSel ? 2.8 : 2.2;
          ctx.beginPath();
          ctx.moveTo(vx, baseY);
          ctx.lineTo(vx, topY);
          ctx.stroke();

          if (isSel) {
            ctx.fillStyle = `${accent}44`;
            ctx.beginPath();
            ctx.arc(vx, topY, 5.5, 0, Math.PI * 2);
            ctx.fill();
          }
          ctx.fillStyle = isSel ? (isLight ? "#0f172a" : "#ffffff") : shadeHex(accent, 12);
          ctx.beginPath();
          ctx.arc(vx, topY, isSel ? 3.2 : 2.7, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      } else {
        // Continuous curve channel
        const ch = laneKey;
        // 1) Optional AI predicted variance baseline (dashed subtle hint; suppressed when track has no notes)
        const baseVarSeries =
          activeNotes.length > 0
            ? (expressionPreview?.base_variance?.[ch] ??
              (ch === "dynamics" ? expressionPreview?.base_variance?.energy : undefined))
            : undefined;
        if (baseVarSeries && baseVarSeries.length > 1) {
          ctx.save();
          ctx.strokeStyle = isLight ? "rgba(15, 23, 42, 0.25)" : "rgba(255, 255, 255, 0.22)";
          ctx.lineWidth = 1;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          let started = false;
          for (let i = 0; i < sampleCount; i++) {
            const v = evaluateSampledSeries(baseVarSeries, sampleTicks[i]);
            if (v === null) continue;
            const sx = sampleTicks[i] * pxPerTick - curScrollX;
            const sy = valToDrawerLaneY(laneIdx, ch, v);
            if (!started) {
              ctx.moveTo(sx, sy);
              started = true;
            } else {
              ctx.lineTo(sx, sy);
            }
          }
          if (started) ctx.stroke();
          ctx.restore();
        }

        // 2) Active user curve points
        const curvePts = params.curves[ch];
        const vals = evaluateFreehandCurveBatch(
          curvePts,
          sampleTicks,
          meta.defaultVal,
          meta.min,
          meta.max
        );

        // Filled translucent ribbon between curve and defaultVal baseline
        if (curvePts && curvePts.length > 0) {
          ctx.save();
          const fillGrad = ctx.createLinearGradient(0, yTop, 0, yBot);
          fillGrad.addColorStop(0, `${meta.color}42`);
          fillGrad.addColorStop(0.5, `${meta.color}20`);
          fillGrad.addColorStop(1, `${meta.color}42`);
          ctx.fillStyle = fillGrad;
          ctx.beginPath();
          ctx.moveTo(sampleTicks[0] * pxPerTick - curScrollX, refY);
          for (let i = 0; i < sampleCount; i++) {
            ctx.lineTo(sampleTicks[i] * pxPerTick - curScrollX, valToDrawerLaneY(laneIdx, ch, vals[i]));
          }
          ctx.lineTo(sampleTicks[sampleCount - 1] * pxPerTick - curScrollX, refY);
          ctx.closePath();
          ctx.fill();

          // Crisp colored curve stroke
          ctx.strokeStyle = meta.color;
          ctx.lineWidth = 1.85;
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.beginPath();
          for (let i = 0; i < sampleCount; i++) {
            const sx = sampleTicks[i] * pxPerTick - curScrollX;
            const sy = valToDrawerLaneY(laneIdx, ch, vals[i]);
            if (i === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          }
          ctx.stroke();
          ctx.restore();
        }

        // Control point dots mirrored softly on pitch lanes
        if ((ch === "pitch_dev" || ch === "pitch_abs") && params.pitch_points.length > 0) {
          const matchMode =
            (ch === "pitch_dev" && params.pitch_mode === "offset") ||
            (ch === "pitch_abs" && params.pitch_mode === "absolute");
          if (matchMode) {
            ctx.save();
            for (const pt of params.pitch_points) {
              const px = pt.tick * pxPerTick - curScrollX;
              if (px < -6 || px > W + 6) continue;
              const py = valToDrawerLaneY(laneIdx, ch, pt.value);
              ctx.fillStyle = selectedPointIds.has(pt.id) ? "#ffffff" : meta.color;
              ctx.strokeStyle = isLight ? "#0f172a" : "#09090b";
              ctx.lineWidth = 1.2;
              ctx.beginPath();
              ctx.arc(px, py, 3, 0, Math.PI * 2);
              ctx.fill();
              ctx.stroke();
            }
            ctx.restore();
          }
        }
      }

      // Shift straight-line preview inside active lane
      if (
        dDrag.kind === "curve_paint" &&
        dDrag.laneIdx === laneIdx &&
        dDrag.lastShift &&
        !dDrag.lastErase
      ) {
        ctx.save();
        ctx.strokeStyle = isLight ? "#0f172a" : "#ffffff";
        ctx.lineWidth = 1.2;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(dDrag.startX, dDrag.startY);
        ctx.lineTo(dDrag.hudX, dDrag.hudY);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
      }

      // Brush halo inside this lane (smooth / eraser / Alt-erase)
      let laneHalo: { x: number; y: number; r: number; color: string } | null = null;
      if (dDrag.kind === "curve_smooth" && dDrag.laneIdx === laneIdx) {
        laneHalo = {
          x: dDrag.cursorX,
          y: dDrag.cursorY,
          r: Math.max(14, Math.min(48, dDrag.radiusTicks * pxPerTick)),
          color: "#38bdf8",
        };
      } else if (dDrag.kind === "curve_eraser" && dDrag.laneIdx === laneIdx) {
        laneHalo = { x: dDrag.cursorX, y: dDrag.cursorY, r: 18, color: "#fb7185" };
      } else if (dDrag.kind === "curve_paint" && dDrag.laneIdx === laneIdx && dDrag.lastErase) {
        laneHalo = { x: dDrag.hudX, y: dDrag.hudY, r: 18, color: "#fb7185" };
      } else if (
        dDrag.kind === "none" &&
        dHover &&
        dHover.laneIdx === laneIdx &&
        (tool === "pitch_smooth" || tool === "pitch_eraser")
      ) {
        laneHalo = {
          x: dHover.x,
          y: dHover.y,
          r: tool === "pitch_smooth" ? 24 : 18,
          color: tool === "pitch_smooth" ? "#38bdf8" : "#fb7185",
        };
      }
      if (laneHalo) {
        ctx.save();
        ctx.fillStyle = `${laneHalo.color}18`;
        ctx.strokeStyle = `${laneHalo.color}b8`;
        ctx.lineWidth = 1.15;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.arc(laneHalo.x, laneHalo.y, laneHalo.r, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      }

      // Ultra-minimal top-left channel micro pill inside lane (colored dot + compact short label)
      const laneShortLabel = t(`roll.curve.${laneKey}.short`);
      ctx.save();
      ctx.font = `700 9.5px "Yu Gothic UI", "Inter", sans-serif`;
      const pillTextW = ctx.measureText(laneShortLabel).width;
      const lanePillW = Math.max(28, Math.ceil(pillTextW + 18));
      ctx.fillStyle = isLight ? "rgba(255, 255, 255, 0.78)" : "rgba(9, 11, 16, 0.72)";
      ctx.beginPath();
      ctx.roundRect(5, yTop + 4, lanePillW, 15, 4);
      ctx.fill();
      ctx.fillStyle = meta.color;
      ctx.beginPath();
      ctx.arc(12, yTop + 11.5, 2.6, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = isLight ? "#1e293b" : "#e2e8f0";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(laneShortLabel, 17.5, yTop + 12);

      // Quiet scale limit readout on far right edge
      if (laneH >= 48) {
        ctx.fillStyle = isLight ? "rgba(51, 65, 85, 0.45)" : "rgba(148, 163, 184, 0.42)";
        ctx.font = `600 8px "JetBrains Mono", Consolas, monospace`;
        ctx.textAlign = "right";
        ctx.textBaseline = "top";
        ctx.fillText(formatChannelValue(laneKey, meta.max), W - 5, yTop + 3);
        ctx.textBaseline = "bottom";
        ctx.fillText(formatChannelValue(laneKey, meta.min), W - 5, yBot - 2);
      }
      ctx.restore();

      // Live floating numeric value pill right next to pen tip ONLY while drawing
      if (dDrag.kind === "curve_paint" && dDrag.laneIdx === laneIdx && dDrag.hudText) {
        ctx.save();
        ctx.font = `700 9.5px "JetBrains Mono", Consolas, monospace`;
        const tw = ctx.measureText(dDrag.hudText).width;
        const pw = Math.ceil(tw + 10);
        const ph = 16;
        const px = Math.max(38, Math.min(W - pw - 6, dDrag.hudX + 10));
        const py = Math.max(yTop + 3, Math.min(yBot - ph - 3, dDrag.hudY - 20));
        ctx.fillStyle = isLight ? "rgba(15, 23, 42, 0.9)" : "rgba(10, 14, 22, 0.92)";
        ctx.strokeStyle = dDrag.lastErase ? "#fb7185" : meta.color;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(px, py, pw, ph, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#f8fafc";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(dDrag.hudText, px + pw / 2, py + ph / 2 + 0.5);
        ctx.restore();
      }

      ctx.restore();
    }

    // Matching full-height vertical alignment guide line across all expression lanes
    const guide = resolveDrawerGuide();
    if (guide && guide.x >= 0 && guide.x <= W) {
      const gx = Math.round(guide.x) + 0.5;
      ctx.save();
      ctx.strokeStyle = guide.color;
      ctx.lineWidth = guide.active ? 1.25 : 1;
      ctx.globalAlpha = guide.active ? 0.85 : 0.52;
      if (!guide.active) ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, H);
      ctx.stroke();
      ctx.restore();
    }

    ctx.restore();
  }, [
    showVelocity,
    drawerCanvasW,
    drawerLanesAreaH,
    themePalette,
    ticksPerBeat,
    engineMeta.accent,
    pxPerTick,
    effectiveActiveLanes,
    getDrawerLaneRect,
    valToDrawerLaneY,
    activeNotes,
    selectedNoteIds,
    spotlight,
    activeSlotId,
    spotlightDim,
    expressionPreview?.base_variance,
    selectedPointIds,
    tool,
    resolveDrawerGuide,
    uiLang,
  ]);

  drawPitchOverlayRef.current = drawPitchOverlayCanvas;
  drawDrawerRef.current = drawExpressionDrawerCanvas;

  // Coalesce 120Hz-500Hz stylus samples into the unified rAF frame scheduler
  const scheduleCurveRedraw = useCallback(
    (previewParams?: TrackParams) => {
      if (previewParams) {
        pendingPreviewParamsRef.current = previewParams;
      }
      scheduleRender({ curve: true, drawer: true });
    },
    [scheduleRender]
  );

  // Redraw pitch overlay & drawer canvases whenever relevant props/view state change
  useEffect(() => {
    scheduleRender({ curve: true });
  }, [drawPitchOverlayCanvas, normalizedTrackParams, scheduleRender]);

  useEffect(() => {
    scheduleRender({ drawer: true });
  }, [drawExpressionDrawerCanvas, normalizedTrackParams, scheduleRender]);

  // Delete / Backspace removes selected PCHIP control points; Escape clears selection
  useEffect(() => {
    if (selectedPointIds.size === 0 && !anchorMenu) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (document.activeElement as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Escape") {
        e.preventDefault();
        setSelectedPointIds(new Set());
        setAnchorMenu(null);
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedPointIds.size > 0) {
        e.preventDefault();
        e.stopPropagation();
        const cur = normalizeTrackParams(liveTrackParamsRef.current);
        const nextPts = cur.pitch_points.filter((p) => !selectedPointIds.has(p.id));
        const nextParams: TrackParams = { ...cur, pitch_points: nextPts };
        liveTrackParamsRef.current = nextParams;
        setSelectedPointIds(new Set());
        setAnchorMenu(null);
        onCommitTrackParams?.(nextParams);
        scheduleCurveRedraw();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [selectedPointIds, anchorMenu, onCommitTrackParams, scheduleCurveRedraw]);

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

  // Paint note velocity directly inside a drawer velocity lane
  const paintDrawerVelocityAt = useCallback(
    (laneX: number, laneY: number, laneIdx: number, baseNotes: NoteItem[]): NoteItem[] => {
      const newVel = Math.max(
        1,
        Math.min(127, Math.round(drawerLaneYToVal(laneIdx, "note_velocity", laneY)))
      );
      let changed = false;
      const next = baseNotes.map((n) => {
        const vx = n.start_pos * pxPerTick - liveScrollXRef.current + 5;
        if (Math.abs(laneX - vx) <= 14) {
          changed = true;
          return { ...n, velocity: newVel };
        }
        return n;
      });
      return changed ? next : baseNotes;
    },
    [drawerLaneYToVal, pxPerTick]
  );

  const samplePitchPenAt = useCallback(
    (x: number, y: number, originParams: TrackParams): CurvePoint => {
      const tick = Math.max(0, Math.round(xToTick(x)));
      const cursorCents = yToCents(y);
      if (originParams.pitch_mode === "absolute") {
        return { tick, value: Math.round(cursorCents * 10) / 10 };
      }
      const baseCents = getBasePitchAtTick(tick);
      const ctrlOffset =
        originParams.pitch_points.length > 0
          ? evaluateControlPoints(originParams.pitch_points, tick, 0, "fade")
          : 0;
      const dev = Math.max(-1200, Math.min(1200, cursorCents - baseCents - ctrlOffset));
      return { tick, value: Math.round(dev * 10) / 10 };
    },
    [xToTick, yToCents, getBasePitchAtTick]
  );

  const applyPitchSmoothToParams = useCallback(
    (
      originParams: TrackParams,
      samples: CurvePoint[],
      channel: "pitch_dev" | "pitch_abs",
      radiusTicks: number,
      simplify: boolean
    ): TrackParams => {
      const existingCurve = originParams.curves[channel] ?? [];
      const nextCurves = { ...originParams.curves };
      if (existingCurve.length >= 3) {
        const smoothed = smoothCurveRegion(
          existingCurve,
          samples,
          channel,
          radiusTicks,
          0.55,
          simplify
        );
        if (smoothed.length > 0) nextCurves[channel] = smoothed;
        else delete nextCurves[channel];
      }

      // Also gently relax control points under the smooth brush
      let nextPoints = originParams.pitch_points;
      if (originParams.pitch_points.length >= 2 && samples.length > 0) {
        let bMin = samples[0].tick;
        let bMax = samples[0].tick;
        for (const s of samples) {
          if (s.tick < bMin) bMin = s.tick;
          if (s.tick > bMax) bMax = s.tick;
        }
        const pts = originParams.pitch_points;
        nextPoints = pts.map((pt, idx) => {
          if (pt.tick < bMin - radiusTicks || pt.tick > bMax + radiusTicks) return pt;
          const prevVal = idx > 0 ? pts[idx - 1].value : pt.value;
          const nextVal = idx < pts.length - 1 ? pts[idx + 1].value : pt.value;
          const target = (prevVal + pt.value * 2 + nextVal) * 0.25;
          const dist = pt.tick < bMin ? bMin - pt.tick : pt.tick > bMax ? pt.tick - bMax : 0;
          const weight = Math.max(0, 1 - dist / Math.max(1, radiusTicks)) * 0.45;
          return {
            ...pt,
            value: Math.round((pt.value + (target - pt.value) * weight) * 10) / 10,
          };
        });
      }

      return { ...originParams, curves: nextCurves, pitch_points: nextPoints };
    },
    []
  );

  const applyPitchEraseToParams = useCallback(
    (
      originParams: TrackParams,
      minTick: number,
      maxTick: number,
      channel: "pitch_dev" | "pitch_abs"
    ): TrackParams => {
      const meta = CURVE_CHANNEL_META[channel];
      const existingCurve = originParams.curves[channel] ?? [];
      const nextCurves = { ...originParams.curves };
      if (existingCurve.length > 0) {
        const erased = eraseCurveRegion(existingCurve, minTick, maxTick, meta.defaultVal, 18);
        if (erased.length > 0) nextCurves[channel] = erased;
        else delete nextCurves[channel];
      }
      const nextPoints = originParams.pitch_points.filter(
        (pt) => pt.tick < minTick - 12 || pt.tick > maxTick + 12
      );
      return { ...originParams, curves: nextCurves, pitch_points: nextPoints };
    },
    []
  );

  const commitTrackParamsDirect = useCallback(
    (nextParams: TrackParams) => {
      const norm = normalizeTrackParams(nextParams);
      liveTrackParamsRef.current = norm;
      pendingPreviewParamsRef.current = null;
      scheduleCurveRedraw();
      onCommitTrackParams?.(norm);
    },
    [onCommitTrackParams, scheduleCurveRedraw]
  );

  const handleCanvasPointerDownInner = (e: React.PointerEvent<HTMLCanvasElement>) => {
    setBubble(null);
    setCanvasMenu(null);
    setSlotMenu(null);
    setSectionMenu(null);
    setSectionInlineEdit(null);
    setRangeMenu(null);
    setInlineEdit(null);
    setAnchorMenu(null);

    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    // Middle mouse button: free 2D canvas pan (horizontal + vertical)
    if (e.button === 1) {
      e.preventDefault();
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore synthetic capture failures
      }
      dragRef.current = {
        kind: "pan",
        startClientX: e.clientX,
        startClientY: e.clientY,
        originScrollX: liveScrollXRef.current,
        originScrollY: liveScrollYRef.current,
      };
      if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      return;
    }

    // Ignore clicks below rollBottom (handled by .expr-drawer)
    if (showVelocity && y > rollBottom) {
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
        const rawTick = (x - KEY_WIDTH + liveScrollXRef.current) / pxPerTick;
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
      if (e.button !== 0) return;
      const hitSl = hitTestSlot(x, y);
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
      if (e.button !== 0) return;
      const hitSec = hitTestSection(x, y);
      if (hitSec && (hitSec.edge === "left" || hitSec.edge === "right")) {
        dragRef.current = { kind: "section_edge", sectionId: hitSec.section.id, edge: hitSec.edge };
      }
      return;
    }

    // Measure ruler: Ctrl+Click set Left locator, Alt+Click set Right locator, Shift/Ctrl+Alt+drag draw range, L/R drag, or seek
    if (y < RULER_H && x >= KEY_WIDTH) {
      if (e.button === 2) {
        // Right-click on ruler is handled by onContextMenu without moving playhead
        return;
      }
      if (e.button !== 0) {
        return;
      }
      const modCtrl = e.ctrlKey || e.metaKey;
      const modAlt = e.altKey;
      const minStep = gridTicks || 120;
      const defaultSpan = Math.max((gridTicks || 240) * 4, 1920);

      if (e.shiftKey || (modCtrl && modAlt)) {
        e.preventDefault();
        const anchor = Math.max(0, quantize(xToTick(x), minStep));
        dragRef.current = { kind: "range_create", anchorTick: anchor };
        setPreviewRangeSynced({ start: anchor, end: anchor + Math.max(minStep, 240) });
        return;
      }
      if (modCtrl) {
        e.preventDefault();
        const leftTick = Math.max(0, quantize(xToTick(x), minStep));
        let nextRange: { start: number; end: number };
        if (effectivePlayRange && leftTick < effectivePlayRange.end) {
          nextRange = { start: leftTick, end: effectivePlayRange.end };
        } else if (effectivePlayRange) {
          const span = Math.max(minStep, effectivePlayRange.end - effectivePlayRange.start);
          nextRange = { start: leftTick, end: leftTick + span };
        } else {
          nextRange = { start: leftTick, end: leftTick + defaultSpan };
        }
        setPreviewRangeSynced(nextRange);
        onChangePlayRange(nextRange, true);
        dragRef.current = { kind: "range_left", originEnd: nextRange.end };
        return;
      }
      if (modAlt) {
        e.preventDefault();
        const rightTick = Math.max(minStep, quantize(xToTick(x), minStep));
        let nextRange: { start: number; end: number };
        if (effectivePlayRange && rightTick > effectivePlayRange.start) {
          nextRange = { start: effectivePlayRange.start, end: rightTick };
        } else if (effectivePlayRange) {
          const span = Math.max(minStep, effectivePlayRange.end - effectivePlayRange.start);
          const nextStart = Math.max(0, rightTick - span);
          nextRange = { start: nextStart, end: Math.max(nextStart + minStep, rightTick) };
        } else {
          const seedStart =
            playheadTick >= 0 && playheadTick < rightTick
              ? quantize(playheadTick, minStep)
              : Math.max(0, rightTick - defaultSpan);
          nextRange = { start: seedStart, end: Math.max(seedStart + minStep, rightTick) };
        }
        setPreviewRangeSynced(nextRange);
        onChangePlayRange(nextRange, true);
        dragRef.current = { kind: "range_right", originStart: nextRange.start };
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
      const step = gridTicks || 120;
      const initTick = Math.max(0, quantize(xToTick(x), step));
      const wasPlaying = isPlayingRef.current || audioEngine.isCurrentlyPlaying();
      dragRef.current = {
        kind: "ruler",
        resumeAfterScrub: wasPlaying,
        lastSeekTick: initTick,
        lastClientX: e.clientX,
        lastClientY: e.clientY,
        lastX: x,
        lastY: y,
      };
      onSeekPlayhead(initTick, { scrub: true });
      drawPlayheadOverlayRef.current(initTick, false);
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

    // =========================================================================
    // Pitch Curve Tools inside Piano Roll (Silky 60fps Pointer Capture Engine)
    // =========================================================================
    if (tool === "pitch_pen") {
      if (e.button !== 0 && e.button !== 2) return;
      e.preventDefault();
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const channel: "pitch_dev" | "pitch_abs" =
        originParams.pitch_mode === "absolute" ? "pitch_abs" : "pitch_dev";
      const isRightErase = e.button === 2;
      const isErase = isRightErase || e.altKey;
      const firstSample = samplePitchPenAt(x, y, originParams);
      const samples: CurvePoint[] = [firstSample];
      const nextCurve = paintCurveStroke(originParams.curves[channel] ?? [], samples, channel, {
        straightLine: e.shiftKey,
        erase: isErase,
        simplify: false,
      });
      const nextCurves = { ...originParams.curves };
      if (nextCurve.length > 0) nextCurves[channel] = nextCurve;
      else delete nextCurves[channel];
      const nextParams: TrackParams = { ...originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;

      dragRef.current = {
        kind: "pitch_pen",
        pointerId: e.pointerId,
        channel,
        originParams,
        samples,
        isRightErase,
        lastShift: e.shiftKey,
        lastErase: isErase,
        startX: x,
        startY: y,
        hudX: x,
        hudY: y,
        hudText: isErase ? t("roll.hud.erase") : formatChannelValue(channel, firstSample.value),
      };
      if (canvasRef.current) {
        canvasRef.current.style.cursor = isErase ? PITCH_ERASER_CURSOR : PITCH_PEN_CURSOR;
      }
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (tool === "pitch_smooth") {
      if (e.button !== 0) return;
      e.preventDefault();
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const channel: "pitch_dev" | "pitch_abs" =
        originParams.pitch_mode === "absolute" ? "pitch_abs" : "pitch_dev";
      const radiusTicks = Math.max(45, Math.min(360, Math.round(30 / pxPerTick)));
      const samples: CurvePoint[] = [{ tick: Math.max(0, Math.round(xToTick(x))), value: 0 }];
      const nextParams = applyPitchSmoothToParams(originParams, samples, channel, radiusTicks, false);
      liveTrackParamsRef.current = nextParams;
      dragRef.current = {
        kind: "pitch_smooth",
        pointerId: e.pointerId,
        channel,
        originParams,
        samples,
        radiusTicks,
        cursorX: x,
        cursorY: y,
      };
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (tool === "pitch_eraser") {
      if (e.button !== 0) return;
      e.preventDefault();
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const channel: "pitch_dev" | "pitch_abs" =
        originParams.pitch_mode === "absolute" ? "pitch_abs" : "pitch_dev";
      const tk = Math.max(0, Math.round(xToTick(x)));
      const padTick = Math.max(18, Math.round(14 / pxPerTick));
      const minTick = Math.max(0, tk - padTick);
      const maxTick = tk + padTick;
      const nextParams = applyPitchEraseToParams(originParams, minTick, maxTick, channel);
      liveTrackParamsRef.current = nextParams;
      dragRef.current = {
        kind: "pitch_eraser",
        pointerId: e.pointerId,
        channel,
        originParams,
        minTick,
        maxTick,
        cursorX: x,
        cursorY: y,
      };
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (tool === "pitch_anchor") {
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const pts = originParams.pitch_points;
      const mode = originParams.pitch_mode;

      if (e.button !== 0) return;

      // 1. Check multi-select bounding box scale handle
      if (selectedPointIds.size >= 2) {
        const handle = hitTestAnchorBoxHandle(x, y, pts, selectedPointIds, mode);
        if (handle) {
          const oldBox = getControlPointsBox(pts, selectedPointIds);
          const oldScreenBox = getSelectedControlPointsScreenBox(pts, selectedPointIds, mode);
          if (oldBox && oldScreenBox) {
            try {
              e.currentTarget.setPointerCapture(e.pointerId);
            } catch {
              // ignore
            }
            dragRef.current = {
              kind: "anchor_box_scale",
              pointerId: e.pointerId,
              originParams,
              handle,
              oldBox,
              oldScreenBox,
              selectedIds: new Set(selectedPointIds),
              mode,
            };
            if (canvasRef.current) canvasRef.current.style.cursor = cursorForBoxHandle(handle);
            return;
          }
        }
      }

      // 2. Check clicking an individual control point
      const hitPt = hitTestControlPoint(x, y, pts, mode);
      if (hitPt) {
        // Alt+Click quick deletes control point
        if (e.altKey) {
          const nextPts = pts.filter((p) => p.id !== hitPt.id);
          const nextSel = new Set(selectedPointIds);
          nextSel.delete(hitPt.id);
          setSelectedPointIds(nextSel);
          commitTrackParamsDirect({ ...originParams, pitch_points: nextPts });
          return;
        }

        let nextSel: Set<string>;
        if (e.shiftKey) {
          nextSel = new Set(selectedPointIds);
          if (nextSel.has(hitPt.id)) nextSel.delete(hitPt.id);
          else nextSel.add(hitPt.id);
        } else if (selectedPointIds.has(hitPt.id)) {
          nextSel = new Set(selectedPointIds);
        } else {
          nextSel = new Set([hitPt.id]);
        }
        setSelectedPointIds(nextSel);

        const originPoints = new Map<string, { tick: number; value: number }>();
        for (const p of pts) {
          if (nextSel.has(p.id)) originPoints.set(p.id, { tick: p.tick, value: p.value });
        }
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          // ignore
        }
        dragRef.current = {
          kind: "anchor_move",
          pointerId: e.pointerId,
          originParams,
          originPoints,
          startClientX: e.clientX,
          startClientY: e.clientY,
          mode,
          hudX: x,
          hudY: y,
          hudText: formatChannelValue(mode === "absolute" ? "pitch_abs" : "pitch_dev", hitPt.value),
        };
        if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
        scheduleCurveRedraw();
        return;
      }

      // 3. Clicking inside multi-select box moves all selected anchors together
      if (selectedPointIds.size >= 2) {
        const sb = getSelectedControlPointsScreenBox(pts, selectedPointIds, mode);
        if (sb && x >= sb.x0 - 10 && x <= sb.x1 + 10 && y >= sb.y0 - 10 && y <= sb.y1 + 10) {
          const originPoints = new Map<string, { tick: number; value: number }>();
          for (const p of pts) {
            if (selectedPointIds.has(p.id)) originPoints.set(p.id, { tick: p.tick, value: p.value });
          }
          try {
            e.currentTarget.setPointerCapture(e.pointerId);
          } catch {
            // ignore
          }
          dragRef.current = {
            kind: "anchor_move",
            pointerId: e.pointerId,
            originParams,
            originPoints,
            startClientX: e.clientX,
            startClientY: e.clientY,
            mode,
            hudX: x,
            hudY: y,
            hudText: t("roll.hud.points", { count: originPoints.size }),
          };
          if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
          return;
        }
      }

      // 4. Empty space: start anchor marquee selection
      setSelectedPointIds(new Set());
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      dragRef.current = {
        kind: "anchor_marquee",
        pointerId: e.pointerId,
        x0: x,
        y0: y,
        x1: x,
        y1: y,
      };
      scheduleCurveRedraw();
      return;
    }

    if (e.button !== 0) return;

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
      const freeStart = e.ctrlKey || e.metaKey || gridTicks <= 0;
      const startTick = freeStart
        ? Math.max(0, Math.round(xToTick(x)))
        : quantizeFloor(xToTick(x), step);
      const initialLen = freeStart ? Math.max(MIN_NOTE_TICKS, Math.min(step, 120)) : step;
      const initialEnd = startTick + initialLen;
      const draftId = `n_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      const draftNote = createDraftNote(draftId, startTick, initialLen, pitch, activeSlotId);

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
        lastClientX: e.clientX,
        lastClientY: e.clientY,
        lastX: x,
        lastY: y,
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
          x: e.clientX + 4,
          y: e.clientY + 8,
          note: hit.note,
          noteIndex: hit.index,
          clickTick: hit.note.start_pos,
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
          originScrollX: liveScrollXRef.current,
          originStart: hit.note.start_pos,
          originLength: hit.note.length,
          maxEndTick,
          lastClientX: e.clientX,
          lastClientY: e.clientY,
          lastX: x,
          lastY: y,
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
          originScrollX: liveScrollXRef.current,
          originStart: hit.note.start_pos,
          originEnd: hit.note.start_pos + hit.note.length,
          minStartTick: Math.min(prevMaxEnd, hit.note.start_pos),
          lastClientX: e.clientX,
          lastClientY: e.clientY,
          lastX: x,
          lastY: y,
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
        originScrollX: liveScrollXRef.current,
        originScrollY: liveScrollYRef.current,
        originNotes: origins,
        lastPreviewPitch: hit.note.key_number,
        lastClientX: e.clientX,
        lastClientY: e.clientY,
        lastX: x,
        lastY: y,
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
    dragRef.current = {
      kind: "marquee",
      x0: x,
      y0: y,
      x1: x,
      y1: y,
      originScrollX: liveScrollXRef.current,
      originScrollY: liveScrollYRef.current,
    };
  };

  const handleCanvasPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const prevKind = dragRef.current.kind;
    handleCanvasPointerDownInner(e);
    if (dragRef.current.kind !== prevKind) {
      if (prevKind === "none" && dragRef.current.kind !== "none") {
        try {
          if (!e.currentTarget.hasPointerCapture(e.pointerId)) {
            e.currentTarget.setPointerCapture(e.pointerId);
          }
          dragPointerIdRef.current = e.pointerId;
        } catch {
          // ignore synthetic pointer capture failures
        }
      }
      lastOverlayHoverKeyRef.current = "";
      scheduleRender({ overlay: true });
    }
  };

  const stopEdgeAutoScroll = useCallback(() => {
    if (edgeScrollRafRef.current !== null) {
      window.cancelAnimationFrame(edgeScrollRafRef.current);
      edgeScrollRafRef.current = null;
    }
    const prev = edgeScrollStateRef.current;
    edgeScrollStateRef.current = { vx: 0, vy: 0, fullHeader: false };
    if (prev.vx !== 0 || prev.vy !== 0) {
      scheduleRender({ overlay: true });
    }
  }, [scheduleRender]);

  const computeEffectiveEdgeVelocity = useCallback((x: number, y: number, kind: DragMode["kind"]) => {
    const axes = getEdgeScrollAxes(kind);
    if (!axes) return { vx: 0, vy: 0, fullHeader: false };
    const lay = latestLayoutRef.current;
    let vx = axes.h ? computeEdgeScrollSpeed(x, KEY_WIDTH, lay.viewportW) : 0;
    let vy = axes.v ? computeEdgeScrollSpeed(y, lay.effectiveHeaderH, lay.rollBottom) : 0;
    if (vx < 0 && liveScrollXRef.current <= 0) vx = 0;
    const totalRows = MAX_PITCH - MIN_PITCH + 1;
    const maxScrollY = Math.max(
      0,
      totalRows * liveRowHeightRef.current - (lay.rollBottom - lay.effectiveHeaderH)
    );
    if (vy < 0 && liveScrollYRef.current <= 0) vy = 0;
    if (vy > 0 && liveScrollYRef.current >= maxScrollY) vy = 0;
    return { vx, vy, fullHeader: axes.fullHeader };
  }, []);

  const syncEdgeAutoScroll = useCallback(() => {
    const drag = dragRef.current;
    const ptr = edgeScrollPointerRef.current;
    if (drag.kind === "none" || !ptr) {
      stopEdgeAutoScroll();
      return;
    }
    const vel = computeEffectiveEdgeVelocity(ptr.x, ptr.y, drag.kind);
    if (vel.vx === 0 && vel.vy === 0) {
      stopEdgeAutoScroll();
      return;
    }
    edgeScrollStateRef.current = vel;
    if (edgeScrollRafRef.current !== null) return;
    edgeScrollLastTimeRef.current = performance.now();
    const stepEdgeScroll = (now: number) => {
      edgeScrollRafRef.current = null;
      const curDrag = dragRef.current;
      const curPtr = edgeScrollPointerRef.current;
      if (curDrag.kind === "none" || !curPtr) {
        stopEdgeAutoScroll();
        return;
      }
      const nextVel = computeEffectiveEdgeVelocity(curPtr.x, curPtr.y, curDrag.kind);
      if (nextVel.vx === 0 && nextVel.vy === 0) {
        stopEdgeAutoScroll();
        return;
      }
      const dt = Math.min(0.05, Math.max(0, (now - edgeScrollLastTimeRef.current) / 1000));
      edgeScrollLastTimeRef.current = now;
      edgeScrollStateRef.current = nextVel;
      const prevX = liveScrollXRef.current;
      const prevY = liveScrollYRef.current;
      if (dt > 0) {
        setCameraScroll(prevX + nextVel.vx * dt, prevY + nextVel.vy * dt);
        if (liveScrollXRef.current === prevX && liveScrollYRef.current === prevY) {
          stopEdgeAutoScroll();
          return;
        }
        pointerMoveHandlerRef.current(
          curPtr.clientX,
          curPtr.clientY,
          curPtr.x,
          curPtr.y,
          curPtr.shiftKey,
          curPtr.freeDragKey,
          true
        );
      }
      edgeScrollRafRef.current = window.requestAnimationFrame(stepEdgeScroll);
    };
    edgeScrollRafRef.current = window.requestAnimationFrame(stepEdgeScroll);
  }, [computeEffectiveEdgeVelocity, setCameraScroll, stopEdgeAutoScroll]);

  const processPointerMove = (
    clientX: number,
    clientY: number,
    x: number,
    y: number,
    shiftKey: boolean,
    freeDragKey: boolean,
    fromAutoScroll = false
  ) => {
    hoverPosRef.current = { x, y };
    if (dragRef.current.kind !== "none") {
      edgeScrollPointerRef.current = {
        clientX,
        clientY,
        x,
        y,
        shiftKey,
        freeDragKey,
      };
      if (!fromAutoScroll) {
        syncEdgeAutoScroll();
      }
    }
    applyPointerMove(clientX, clientY, x, y, shiftKey, freeDragKey);
  };

  const applyPointerMove = (
    clientX: number,
    clientY: number,
    x: number,
    y: number,
    _shiftKey: boolean,
    freeDragKey: boolean
  ) => {

    const drag = dragRef.current;
    if (drag.kind === "none") {
      const hitRange = hitTestPlayRange(x, y);
      const onWaveResize = hasBackingWave && Math.abs(y - effectiveHeaderH) <= 4;

      // Only schedule a lightweight overlay repaint when transient hover visuals actually change
      const inRollY = y >= effectiveHeaderH && y <= rollBottom;
      let nextOverlayKey = "";
      if (onWaveResize) {
        nextOverlayKey = "wave";
      } else if (
        x >= KEY_WIDTH &&
        inRollY &&
        (tool === "draw" ||
          tool === "split" ||
          tool === "slot_slice" ||
          tool === "pitch_smooth" ||
          tool === "pitch_eraser")
      ) {
        nextOverlayKey = `${tool}:${Math.round(x)}:${Math.round(y)}`;
      } else if (inRollY && !isPlayingRef.current && pressedKey === null) {
        const hp = x < KEY_WIDTH ? hitTestKeyboardPitch(x, y) : yToPitch(y);
        nextOverlayKey = hp !== null ? `k:${hp}` : "";
      }
      if (nextOverlayKey !== lastOverlayHoverKeyRef.current) {
        lastOverlayHoverKeyRef.current = nextOverlayKey;
        scheduleRender({ overlay: true });
      }

      if (onWaveResize) {
        if (lastHoveredNoteIdRef.current !== null) {
          lastHoveredNoteIdRef.current = null;
          onHoverNote(null);
        }
        setHoveredGhost((prev) => (prev ? null : prev));
        if (canvasRef.current) {
          canvasRef.current.style.cursor = "ns-resize";
        }
        return;
      }

      if (isPitchTool(tool) && x >= KEY_WIDTH && inRollY) {
        if (lastHoveredNoteIdRef.current !== null) {
          lastHoveredNoteIdRef.current = null;
          onHoverNote(null);
        }
        setHoveredGhost((prev) => (prev ? null : prev));
        if (canvasRef.current) {
          if (tool === "pitch_anchor") {
            const p = liveTrackParamsRef.current;
            const handleHit =
              selectedPointIds.size >= 2
                ? hitTestAnchorBoxHandle(x, y, p.pitch_points, selectedPointIds, p.pitch_mode)
                : null;
            if (handleHit) {
              canvasRef.current.style.cursor = cursorForBoxHandle(handleHit);
            } else if (hitTestControlPoint(x, y, p.pitch_points, p.pitch_mode)) {
              canvasRef.current.style.cursor = "grab";
            } else {
              canvasRef.current.style.cursor = "default";
            }
          } else {
            canvasRef.current.style.cursor = defaultCursorForTool(tool);
          }
        }
        return;
      }

      const hit = hitTestNote(x, y);
      const nextHovId = hit ? hit.note.id : null;
      if (nextHovId !== lastHoveredNoteIdRef.current) {
        lastHoveredNoteIdRef.current = nextHovId;
        onHoverNote(hit ? hit.note : null);
      }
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

    if (drag.kind === "pitch_pen") {
      const clampedX = Math.max(KEY_WIDTH, Math.min(viewport.width, x));
      const clampedY = Math.max(effectiveHeaderH, Math.min(rollBottom, y));
      const sample = samplePitchPenAt(clampedX, clampedY, drag.originParams);
      drag.samples.push(sample);
      drag.lastShift = _shiftKey;
      const nextCurve = paintCurveStroke(
        drag.originParams.curves[drag.channel] ?? [],
        drag.samples,
        drag.channel,
        {
          straightLine: drag.lastShift,
          erase: drag.lastErase,
          simplify: false,
        }
      );
      const nextCurves = { ...drag.originParams.curves };
      if (nextCurve.length > 0) nextCurves[drag.channel] = nextCurve;
      else delete nextCurves[drag.channel];
      const nextParams: TrackParams = { ...drag.originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      drag.hudX = clampedX;
      drag.hudY = clampedY;
      drag.hudText = drag.lastErase ? t("roll.hud.erase") : formatChannelValue(drag.channel, sample.value);
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (drag.kind === "pitch_smooth") {
      const clampedX = Math.max(KEY_WIDTH, Math.min(viewport.width, x));
      const clampedY = Math.max(effectiveHeaderH, Math.min(rollBottom, y));
      drag.samples.push({ tick: Math.max(0, Math.round(xToTick(clampedX))), value: 0 });
      drag.cursorX = clampedX;
      drag.cursorY = clampedY;
      const nextParams = applyPitchSmoothToParams(
        drag.originParams,
        drag.samples,
        drag.channel,
        drag.radiusTicks,
        false
      );
      liveTrackParamsRef.current = nextParams;
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (drag.kind === "pitch_eraser") {
      const clampedX = Math.max(KEY_WIDTH, Math.min(viewport.width, x));
      const clampedY = Math.max(effectiveHeaderH, Math.min(rollBottom, y));
      const tk = Math.max(0, Math.round(xToTick(clampedX)));
      const padTick = Math.max(18, Math.round(14 / pxPerTick));
      drag.minTick = Math.min(drag.minTick, Math.max(0, tk - padTick));
      drag.maxTick = Math.max(drag.maxTick, tk + padTick);
      drag.cursorX = clampedX;
      drag.cursorY = clampedY;
      const nextParams = applyPitchEraseToParams(
        drag.originParams,
        drag.minTick,
        drag.maxTick,
        drag.channel
      );
      liveTrackParamsRef.current = nextParams;
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (drag.kind === "anchor_move") {
      const dtRaw = (clientX - drag.startClientX) / pxPerTick;
      const dt = Math.round(dtRaw);
      const dCents = -((clientY - drag.startClientY) / rowHeight) * 100;
      const loVal = drag.mode === "absolute" ? 2400 : -1200;
      const hiVal = drag.mode === "absolute" ? 10800 : 1200;
      let sampleVal: number | null = null;
      const nextPts = drag.originParams.pitch_points
        .map((pt) => {
          const orig = drag.originPoints.get(pt.id);
          if (!orig) return pt;
          const nextTick = Math.max(0, Math.round(orig.tick + dt));
          const nextVal = Math.max(loVal, Math.min(hiVal, Math.round((orig.value + dCents) * 10) / 10));
          if (sampleVal === null) sampleVal = nextVal;
          return { ...pt, tick: nextTick, value: nextVal };
        })
        .sort((a, b) => a.tick - b.tick);
      const nextParams: TrackParams = { ...drag.originParams, pitch_points: nextPts };
      liveTrackParamsRef.current = nextParams;
      drag.hudX = x;
      drag.hudY = y;
      if (sampleVal !== null && drag.originPoints.size === 1) {
        drag.hudText = formatChannelValue(drag.mode === "absolute" ? "pitch_abs" : "pitch_dev", sampleVal);
      }
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (drag.kind === "anchor_box_scale") {
      const loVal = drag.mode === "absolute" ? 2400 : -1200;
      const hiVal = drag.mode === "absolute" ? 10800 : 1200;
      const newBox: ControlPointBox = { ...drag.oldBox };
      const h = drag.handle;
      const curTick = Math.max(0, Math.round(xToTick(x)));

      if (h === "w" || h === "nw" || h === "sw") {
        newBox.minTick = Math.min(drag.oldBox.maxTick, curTick);
      }
      if (h === "e" || h === "ne" || h === "se") {
        newBox.maxTick = Math.max(drag.oldBox.minTick, curTick);
      }
      if (h === "n" || h === "nw" || h === "ne") {
        const dyCents = -((y - (drag.oldScreenBox.y0 - 10)) / rowHeight) * 100;
        newBox.maxVal = Math.max(loVal, Math.min(hiVal, drag.oldBox.maxVal + dyCents));
      }
      if (h === "s" || h === "sw" || h === "se") {
        const dyCents = -((y - (drag.oldScreenBox.y1 + 10)) / rowHeight) * 100;
        newBox.minVal = Math.max(loVal, Math.min(hiVal, drag.oldBox.minVal + dyCents));
      }

      const scaledPts = scaleControlPointsInBox(
        drag.originParams.pitch_points,
        drag.selectedIds,
        drag.oldBox,
        newBox,
        loVal,
        hiVal
      );
      const nextParams: TrackParams = { ...drag.originParams, pitch_points: scaledPts };
      liveTrackParamsRef.current = nextParams;
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (drag.kind === "anchor_marquee") {
      drag.x1 = x;
      drag.y1 = y;
      const minX = Math.min(drag.x0, drag.x1);
      const maxX = Math.max(drag.x0, drag.x1);
      const minY = Math.min(drag.y0, drag.y1);
      const maxY = Math.max(drag.y0, drag.y1);
      const p = liveTrackParamsRef.current;
      const inside = new Set<string>();
      for (const pt of p.pitch_points) {
        const pos = getControlPointScreenPos(pt, p.pitch_mode);
        if (pos.x >= minX && pos.x <= maxX && pos.y >= minY && pos.y <= maxY) {
          inside.add(pt.id);
        }
      }
      setSelectedPointIds(inside);
      scheduleCurveRedraw();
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
      setCameraScroll(drag.originScrollX - dx, drag.originScrollY - dy);
      if (canvasRef.current) canvasRef.current.style.cursor = "grabbing";
      return;
    }

    if (drag.kind === "wave_offset") {
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;

      const rawTick = (x - KEY_WIDTH + liveScrollXRef.current) / pxPerTick;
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
      return;
    }

    if (drag.kind === "ruler") {
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;
      const step = gridTicks || 120;
      const nextTick = freeDragKey
        ? Math.max(0, Math.round(xToTick(x)))
        : Math.max(0, quantize(xToTick(x), step));
      drawPlayheadOverlayRef.current(nextTick, false);
      if (nextTick !== drag.lastSeekTick) {
        drag.lastSeekTick = nextTick;
        onSeekPlayhead(nextTick, { scrub: true });
      }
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
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;
      const dtRaw =
        (clientX - drag.startClientX + (liveScrollXRef.current - drag.originScrollX)) / pxPerTick;
      const dt = !freeDragKey && gridTicks > 0 ? Math.round(dtRaw / gridTicks) * gridTicks : Math.round(dtRaw);
      const dp = -Math.round(
        (clientY - drag.startClientY + (liveScrollYRef.current - drag.originScrollY)) / rowHeight
      );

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
            onPreviewKeyboardKey(previewPitch);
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
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;
      const dtRaw =
        (clientX - drag.startClientX + (liveScrollXRef.current - drag.originScrollX)) / pxPerTick;
      const useGrid = !freeDragKey && gridTicks > 0;
      const minLen = useGrid ? Math.min(gridTicks, 60) : MIN_NOTE_TICKS;
      const rawLen = useGrid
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
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;
      const dtRaw =
        (clientX - drag.startClientX + (liveScrollXRef.current - drag.originScrollX)) / pxPerTick;
      const useGrid = !freeDragKey && gridTicks > 0;
      const minLen = useGrid ? Math.min(gridTicks, 60) : MIN_NOTE_TICKS;
      const effectiveMinLen = Math.max(MIN_NOTE_TICKS, Math.min(minLen, drag.originEnd - drag.originStart));
      const maxStart = drag.originEnd - effectiveMinLen;
      const rawStart = Math.max(drag.minStartTick, drag.originStart + dtRaw);
      const snappedStart = useGrid ? quantize(rawStart, gridTicks) : Math.max(0, Math.round(rawStart));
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
      scheduleRender({ overlay: true });
      return;
    }

    if (drag.kind === "draw") {
      drag.lastClientX = clientX;
      drag.lastClientY = clientY;
      drag.lastX = x;
      drag.lastY = y;
      const useGrid = !freeDragKey && gridTicks > 0;
      const step = gridTicks > 0 ? gridTicks : 120;
      const rawTick = xToTick(x);
      let nextStart: number;
      let nextEnd: number;
      if (!useGrid) {
        const clampedRaw = Math.max(0, Math.round(rawTick));
        if (clampedRaw >= drag.anchorTick) {
          nextStart = drag.anchorTick;
          nextEnd = Math.max(drag.anchorTick + MIN_NOTE_TICKS, clampedRaw);
        } else {
          nextStart = clampedRaw;
          nextEnd = Math.max(nextStart + MIN_NOTE_TICKS, drag.anchorTick);
        }
      } else if (rawTick >= drag.anchorTick) {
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
        Math.max(useGrid ? step : MIN_NOTE_TICKS, nextEnd - nextStart),
        drag.pitch,
        activeSlotId
      );
      setPreviewNotesSynced(resolveMonophonicOverlap([...notes, draftNote], new Set([drag.draftId])));
      return;
    }

    if (drag.kind === "marquee") {
      drag.x1 = x;
      drag.y1 = y;
      scheduleRender({ overlay: true });
      const sx0 = drag.x0 - (liveScrollXRef.current - drag.originScrollX);
      const sy0 = drag.y0 - (liveScrollYRef.current - drag.originScrollY);
      const minX = Math.min(sx0, drag.x1);
      const maxX = Math.max(sx0, drag.x1);
      const minY = Math.min(sy0, drag.y1);
      const maxY = Math.max(sy0, drag.y1);
      const inside = new Set<string>();
      for (const n of notes) {
        const nx = tickToX(n.start_pos);
        const nw = Math.max(10, n.length * pxPerTick);
        const ny = pitchToY(n.key_number);
        if (nx + nw >= minX && nx <= maxX && ny + rowHeight >= minY && ny <= maxY) {
          inside.add(n.id);
        }
      }
      let selChanged = inside.size !== selectedNoteIds.size;
      if (!selChanged) {
        for (const id of inside) {
          if (!selectedNoteIds.has(id)) {
            selChanged = true;
            break;
          }
        }
      }
      if (selChanged) {
        onSelectNotes(inside);
      }
    }
  };

  const handleCanvasPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const drag = dragRef.current;

    // High-frequency stylus/mouse coalesced event capture for silky freehand pitch curves
    if (drag.kind === "pitch_pen" || drag.kind === "pitch_smooth" || drag.kind === "pitch_eraser") {
      const coalesced =
        typeof e.nativeEvent.getCoalescedEvents === "function"
          ? e.nativeEvent.getCoalescedEvents()
          : [];
      const evList = coalesced.length > 0 ? coalesced : [e.nativeEvent];

      if (drag.kind === "pitch_pen") {
        const isErase = drag.isRightErase || e.altKey;
        drag.lastErase = isErase;
        drag.lastShift = e.shiftKey;
        let lastX = Math.max(KEY_WIDTH, Math.min(viewport.width, e.clientX - rect.left));
        let lastY = Math.max(effectiveHeaderH, Math.min(rollBottom, e.clientY - rect.top));
        let lastVal = 0;
        for (let i = 0; i < evList.length; i++) {
          const ce = evList[i];
          const cx = Math.max(KEY_WIDTH, Math.min(viewport.width, ce.clientX - rect.left));
          const cy = Math.max(effectiveHeaderH, Math.min(rollBottom, ce.clientY - rect.top));
          const sample = samplePitchPenAt(cx, cy, drag.originParams);
          drag.samples.push(sample);
          lastX = cx;
          lastY = cy;
          lastVal = sample.value;
        }
        const nextCurve = paintCurveStroke(
          drag.originParams.curves[drag.channel] ?? [],
          drag.samples,
          drag.channel,
          {
            straightLine: drag.lastShift,
            erase: drag.lastErase,
            simplify: false,
          }
        );
        const nextCurves = { ...drag.originParams.curves };
        if (nextCurve.length > 0) nextCurves[drag.channel] = nextCurve;
        else delete nextCurves[drag.channel];
        const nextParams: TrackParams = { ...drag.originParams, curves: nextCurves };
        liveTrackParamsRef.current = nextParams;
        drag.hudX = lastX;
        drag.hudY = lastY;
        drag.hudText = isErase ? t("roll.hud.erase") : formatChannelValue(drag.channel, lastVal);
        hoverPosRef.current = { x: lastX, y: lastY };
        if (canvasRef.current) {
          canvasRef.current.style.cursor = isErase ? PITCH_ERASER_CURSOR : PITCH_PEN_CURSOR;
        }
        scheduleCurveRedraw(nextParams);
        return;
      }

      if (drag.kind === "pitch_smooth") {
        let lastX = Math.max(KEY_WIDTH, Math.min(viewport.width, e.clientX - rect.left));
        let lastY = Math.max(effectiveHeaderH, Math.min(rollBottom, e.clientY - rect.top));
        for (let i = 0; i < evList.length; i++) {
          const ce = evList[i];
          const cx = Math.max(KEY_WIDTH, Math.min(viewport.width, ce.clientX - rect.left));
          const cy = Math.max(effectiveHeaderH, Math.min(rollBottom, ce.clientY - rect.top));
          drag.samples.push({ tick: Math.max(0, Math.round(xToTick(cx))), value: 0 });
          lastX = cx;
          lastY = cy;
        }
        drag.cursorX = lastX;
        drag.cursorY = lastY;
        hoverPosRef.current = { x: lastX, y: lastY };
        const nextParams = applyPitchSmoothToParams(
          drag.originParams,
          drag.samples,
          drag.channel,
          drag.radiusTicks,
          false
        );
        liveTrackParamsRef.current = nextParams;
        scheduleCurveRedraw(nextParams);
        return;
      }

      if (drag.kind === "pitch_eraser") {
        const padTick = Math.max(18, Math.round(14 / pxPerTick));
        let lastX = Math.max(KEY_WIDTH, Math.min(viewport.width, e.clientX - rect.left));
        let lastY = Math.max(effectiveHeaderH, Math.min(rollBottom, e.clientY - rect.top));
        for (let i = 0; i < evList.length; i++) {
          const ce = evList[i];
          const cx = Math.max(KEY_WIDTH, Math.min(viewport.width, ce.clientX - rect.left));
          const cy = Math.max(effectiveHeaderH, Math.min(rollBottom, ce.clientY - rect.top));
          const tk = Math.max(0, Math.round(xToTick(cx)));
          drag.minTick = Math.min(drag.minTick, Math.max(0, tk - padTick));
          drag.maxTick = Math.max(drag.maxTick, tk + padTick);
          lastX = cx;
          lastY = cy;
        }
        drag.cursorX = lastX;
        drag.cursorY = lastY;
        hoverPosRef.current = { x: lastX, y: lastY };
        const nextParams = applyPitchEraseToParams(
          drag.originParams,
          drag.minTick,
          drag.maxTick,
          drag.channel
        );
        liveTrackParamsRef.current = nextParams;
        scheduleCurveRedraw(nextParams);
        return;
      }
    }

    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    processPointerMove(e.clientX, e.clientY, x, y, e.shiftKey, e.ctrlKey || e.metaKey);
  };

  const finishInteraction = (aborted = false) => {
    setPressedKey(null);
    stopSustainSafely();
    stopEdgeAutoScroll();
    edgeScrollPointerRef.current = null;

    const drag = dragRef.current;
    if (drag.kind === "none") return;
    dragRef.current = { kind: "none" };
    lastOverlayHoverKeyRef.current = "";
    scheduleRender({ overlay: true });

    const capturedId =
      dragPointerIdRef.current !== null
        ? dragPointerIdRef.current
        : "pointerId" in drag && typeof drag.pointerId === "number"
          ? drag.pointerId
          : null;
    dragPointerIdRef.current = null;

    if (canvasRef.current) {
      canvasRef.current.style.cursor = defaultCursorForTool(tool);
      if (capturedId !== null) {
        try {
          if (canvasRef.current.hasPointerCapture(capturedId)) {
            canvasRef.current.releasePointerCapture(capturedId);
          }
        } catch {
          // ignore
        }
      }
    }

    if (drag.kind === "ruler") {
      if (!aborted && drag.resumeAfterScrub) {
        onSeekPlayhead(drag.lastSeekTick, { resume: true });
      }
      return;
    }

    if (drag.kind === "pitch_pen") {
      const nextCurve = paintCurveStroke(
        drag.originParams.curves[drag.channel] ?? [],
        drag.samples,
        drag.channel,
        {
          straightLine: drag.lastShift,
          erase: drag.lastErase,
          simplify: true,
        }
      );
      const nextCurves = { ...drag.originParams.curves };
      if (nextCurve.length > 0) nextCurves[drag.channel] = nextCurve;
      else delete nextCurves[drag.channel];
      const finalParams: TrackParams = { ...drag.originParams, curves: nextCurves };
      commitTrackParamsDirect(finalParams);
      return;
    }

    if (drag.kind === "pitch_smooth") {
      const finalParams = applyPitchSmoothToParams(
        drag.originParams,
        drag.samples,
        drag.channel,
        drag.radiusTicks,
        true
      );
      commitTrackParamsDirect(finalParams);
      return;
    }

    if (drag.kind === "pitch_eraser") {
      const finalParams = applyPitchEraseToParams(
        drag.originParams,
        drag.minTick,
        drag.maxTick,
        drag.channel
      );
      commitTrackParamsDirect(finalParams);
      return;
    }

    if (drag.kind === "anchor_move" || drag.kind === "anchor_box_scale") {
      commitTrackParamsDirect(liveTrackParamsRef.current);
      return;
    }

    if (drag.kind === "anchor_marquee") {
      scheduleCurveRedraw();
      return;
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
      scheduleRender({ overlay: true });
      if (drag.previewSpan !== drag.originSpan) {
        onChangeSlotSlurSpan(drag.slotId, drag.moraId, drag.previewSpan);
      }
      return;
    }

    if (drag.kind === "marquee") {
      scheduleRender({ overlay: true });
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
  const finishDrawerRef = useRef<() => void>(() => {});

  useEffect(() => {
    const onWindowMouseMove = (ev: MouseEvent) => {
      const k = dragRef.current.kind;
      if (
        k === "none" ||
        k === "pitch_pen" ||
        k === "pitch_smooth" ||
        k === "pitch_eraser" ||
        k === "anchor_move" ||
        k === "anchor_box_scale" ||
        k === "anchor_marquee"
      ) {
        return;
      }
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
      const d = dragRef.current;
      if (
        d.kind !== "ruler" &&
        d.kind !== "wave_offset" &&
        d.kind !== "move" &&
        d.kind !== "resize_right" &&
        d.kind !== "resize_left" &&
        d.kind !== "draw"
      ) {
        return;
      }
      if (ev.key === "Control" || ev.key === "Meta") {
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
    const onWindowPointerUp = () => {
      if (dragRef.current.kind !== "none" || sustainActiveRef.current) {
        finishInteractionRef.current(false);
      }
      if (drawerDragRef.current.kind !== "none") {
        finishDrawerRef.current();
      }
    };
    const onWindowBlur = () => {
      if (dragRef.current.kind !== "none" || sustainActiveRef.current) {
        finishInteractionRef.current(true);
      }
      if (drawerDragRef.current.kind !== "none") {
        finishDrawerRef.current();
      }
    };
    window.addEventListener("mousemove", onWindowMouseMove);
    window.addEventListener("keydown", onWindowKeyChange);
    window.addEventListener("keyup", onWindowKeyChange);
    window.addEventListener("pointerup", onWindowPointerUp);
    window.addEventListener("mouseup", onWindowPointerUp);
    window.addEventListener("blur", onWindowBlur);
    return () => {
      window.removeEventListener("mousemove", onWindowMouseMove);
      window.removeEventListener("keydown", onWindowKeyChange);
      window.removeEventListener("keyup", onWindowKeyChange);
      window.removeEventListener("pointerup", onWindowPointerUp);
      window.removeEventListener("mouseup", onWindowPointerUp);
      window.removeEventListener("blur", onWindowBlur);
    };
  }, []);

  const fitViewportToRange = useCallback(
    (range: { start: number; end: number }) => {
      const spanTicks = Math.max(240, range.end - range.start);
      const availW = Math.max(200, viewport.width - KEY_WIDTH);
      const targetPxPerTick = (availW * 0.78) / spanTicks;
      const nextZoom = Math.max(
        MIN_ZOOM_X,
        Math.min(MAX_ZOOM_X, Number((targetPxPerTick / 0.16).toFixed(3)))
      );
      const nextPxPerTick = 0.16 * nextZoom;
      const centerTick = (range.start + range.end) * 0.5;
      const nextScrollX = Math.max(0, centerTick * nextPxPerTick - availW * 0.5);

      liveZoomXRef.current = nextZoom;
      onZoomXChange(nextZoom);

      const inRangeNotes = activeNotes.filter(
        (n) => n.start_pos + n.length > range.start && n.start_pos < range.end
      );
      let nextScrollY = liveScrollYRef.current;
      if (inRangeNotes.length > 0) {
        const avgPitch =
          inRangeNotes.reduce((sum, n) => sum + n.key_number, 0) / inRangeNotes.length;
        const totalRows = MAX_PITCH - MIN_PITCH + 1;
        const rollH = Math.max(80, rollBottom - effectiveHeaderH);
        const maxScrollY = Math.max(0, totalRows * rowHeight - rollH);
        nextScrollY = Math.max(
          0,
          Math.min(maxScrollY, (MAX_PITCH - avgPitch) * rowHeight - rollH * 0.45)
        );
      }
      setCameraScroll(nextScrollX, nextScrollY);
    },
    [viewport.width, onZoomXChange, activeNotes, rollBottom, effectiveHeaderH, rowHeight, setCameraScroll]
  );

  const handleCanvasContextMenu = (e: React.MouseEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    if (showVelocity && y > rollBottom) return;

    const resetMenus = () => {
      setBubble(null);
      setCanvasMenu(null);
      setSlotMenu(null);
      setSectionMenu(null);
      setSectionInlineEdit(null);
      setAnchorMenu(null);
      setRangeMenu(null);
      setInlineEdit(null);
    };

    // 1. Top measure ruler playback range context menu
    if (y >= 0 && y < RULER_H && x >= KEY_WIDTH) {
      if (!effectivePlayRange || effectivePlayRange.end <= effectivePlayRange.start) return;
      const hitRange = hitTestPlayRange(x, y);
      const clickTick = xToTick(x);
      const inRangeTick =
        clickTick >= effectivePlayRange.start && clickTick <= effectivePlayRange.end;
      if (!hitRange && !inRangeTick) return;
      resetMenus();
      setRangeMenu({
        x: e.clientX + 4,
        y: e.clientY + 6,
        range: { start: effectivePlayRange.start, end: effectivePlayRange.end },
      });
      return;
    }

    // 1b. Section lane context menu
    if (y >= RULER_H && y < RULER_H + SECTION_H && x >= KEY_WIDTH) {
      const hitSec = hitTestSection(x, y);
      resetMenus();
      setSectionMenu({
        x: e.clientX + 4,
        y: e.clientY + 6,
        section: hitSec ? hitSec.section : null,
        tick: quantizeFloor(xToTick(x), gridTicks || 120),
      });
      return;
    }

    // 2. Slot lane context menu
    if (y >= RULER_H + SECTION_H && y < HEADER_H && x >= KEY_WIDTH) {
      const hitSl = hitTestSlot(x, y);
      resetMenus();
      if (hitSl) {
        onSelectSlot(hitSl.slot.id);
        setSlotMenu({
          x: e.clientX + 4,
          y: e.clientY + 6,
          slot: hitSl.slot,
          tick: quantize(xToTick(x), gridTicks || 120),
        });
      } else {
        setSlotMenu({
          x: e.clientX + 4,
          y: e.clientY + 6,
          slot: null,
          tick: quantizeFloor(xToTick(x), gridTicks || 120),
        });
      }
      return;
    }

    // 3. Main piano roll canvas context menu
    if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return;

    if (tool === "pitch_pen" || tool === "pitch_smooth" || tool === "pitch_eraser") {
      return;
    }

    if (tool === "pitch_anchor") {
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const hitPt = hitTestControlPoint(x, y, originParams.pitch_points, originParams.pitch_mode);
      if (hitPt) {
        resetMenus();
        setSelectedPointIds(new Set([hitPt.id]));
        setAnchorMenu({
          x: e.clientX + 6,
          y: e.clientY + 6,
          point: hitPt,
        });
      }
      return;
    }

    const hit = hitTestNote(x, y);
    const clickTick = quantizeFloor(xToTick(x), gridTicks || 120);
    if (hit) {
      resetMenus();
      if (!selectedNoteIds.has(hit.note.id)) {
        onSelectNotes(new Set([hit.note.id]));
      }
      setBubble({
        x: e.clientX + 6,
        y: e.clientY + 6,
        note: hit.note,
        noteIndex: hit.index,
        clickTick,
      });
      return;
    }

    if (selectedNoteIds.size > 0) {
      let firstIdx = -1;
      let firstNote: NoteItem | null = null;
      for (let i = 0; i < notes.length; i++) {
        if (selectedNoteIds.has(notes[i].id)) {
          if (!firstNote || notes[i].start_pos < firstNote.start_pos) {
            firstNote = notes[i];
            firstIdx = i;
          }
        }
      }
      if (firstNote) {
        resetMenus();
        setBubble({
          x: e.clientX + 6,
          y: e.clientY + 6,
          note: firstNote,
          noteIndex: firstIdx,
          clickTick,
        });
        return;
      }
    }

    const containingSlot =
      activeSlots.find((s) => clickTick >= s.start_tick && clickTick < s.end_tick) ?? null;
    resetMenus();
    setCanvasMenu({
      x: e.clientX + 6,
      y: e.clientY + 6,
      tick: clickTick,
      containingSlot,
    });
  };

  const handleDoubleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    // Double-click inside active playback range on ruler immediately clears range lock
    if (
      y >= 0 &&
      y < RULER_H &&
      x >= KEY_WIDTH &&
      effectivePlayRange &&
      effectivePlayRange.end > effectivePlayRange.start
    ) {
      const clickTick = xToTick(x);
      if (clickTick >= effectivePlayRange.start && clickTick <= effectivePlayRange.end) {
        setPreviewRangeSynced(null);
        setRangeMenu(null);
        onClearPlayRange?.();
        return;
      }
    }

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

    // Double-click a section pill to inline-rename directly on the section lane
    if (y >= RULER_H && y < RULER_H + SECTION_H && x >= KEY_WIDTH) {
      const hitSec = hitTestSection(x, y);
      if (hitSec && onRenameSection) {
        sectionInlineComposingRef.current = false;
        const secX0 = Math.max(KEY_WIDTH + 4, tickToX(hitSec.section.start_tick));
        const secX1 = Math.min(viewport.width - 12, tickToX(hitSec.section.end_tick));
        setSectionMenu(null);
        setSectionInlineEdit({
          sectionId: hitSec.section.id,
          x: Math.max(8, Math.min(viewport.width - 136, secX0)),
          y: RULER_H + 1,
          width: Math.max(92, Math.min(180, secX1 - secX0)),
          value: hitSec.section.label,
        });
      }
      return;
    }

    // Double-click a phrase slot pill to instantly loop-audition that phrase!
    const hitSl = hitTestSlot(x, y);
    if (hitSl) {
      onPlaySlotLoop(hitSl.slot);
      return;
    }

    if (x < KEY_WIDTH || y < effectiveHeaderH || y > rollBottom) return;

    // Double-click in pitch_anchor mode inserts a new PCHIP smart control point right on the cursor
    if (tool === "pitch_anchor") {
      const originParams = normalizeTrackParams(liveTrackParamsRef.current);
      const tick = Math.max(0, Math.round(xToTick(x)));
      const cursorCents = yToCents(y);
      let val: number;
      if (originParams.pitch_mode === "absolute") {
        val = Math.round(cursorCents * 10) / 10;
      } else {
        const baseCents = getBasePitchAtTick(tick);
        const devMeta = CURVE_CHANNEL_META.pitch_dev;
        const devCents = evaluateFreehandCurve(
          originParams.curves.pitch_dev,
          tick,
          devMeta.defaultVal,
          devMeta.min,
          devMeta.max
        );
        val = Math.max(-1200, Math.min(1200, Math.round((cursorCents - baseCents - devCents) * 10) / 10));
      }
      const newPt: PitchControlPoint = {
        id: `pt_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        tick,
        value: val,
        interp: "pchip",
      };
      const nextPts = [...originParams.pitch_points, newPt].sort((a, b) => a.tick - b.tick);
      setSelectedPointIds(new Set([newPt.id]));
      commitTrackParamsDirect({ ...originParams, pitch_points: nextPts });
      return;
    }

    // Ignore double-click note creation when using pen/smooth/eraser pitch tools
    if (isPitchTool(tool)) return;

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
      const step =
        curH >= 96 ? 8 : curH >= 56 ? 6 : curH >= 32 ? 4 : curH >= 16 ? 2 : 1;
      const nextH = Math.max(
        MIN_ROW_HEIGHT,
        Math.min(MAX_ROW_HEIGHT, curH + (rawDelta < 0 ? step : -step))
      );
      if (nextH !== curH) {
        const cursorY = rect ? e.clientY - rect.top : effectiveHeaderH + (rollBottom - effectiveHeaderH) / 2;
        const relY = Math.max(0, Math.min(rollBottom - effectiveHeaderH, cursorY - effectiveHeaderH));
        const pitchRowFloat = (relY + curScrollY) / curH;
        const totalRows = MAX_PITCH - MIN_PITCH + 1;
        const maxScrollY = Math.max(0, totalRows * nextH - (rollBottom - effectiveHeaderH));
        const nextScrollY = Math.max(0, Math.min(maxScrollY, pitchRowFloat * nextH - relY));
        liveRowHeightRef.current = nextH;
        setCameraScroll(liveScrollXRef.current, nextScrollY);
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
      const nextZoom = Math.max(MIN_ZOOM_X, Math.min(MAX_ZOOM_X, curZoom * factor));
      if (nextZoom !== curZoom) {
        const cursorX = rect ? e.clientX - rect.left : KEY_WIDTH + (viewport.width - KEY_WIDTH) / 2;
        const relX = Math.max(0, cursorX - KEY_WIDTH);
        const anchorTick = (relX + curScrollX) / (0.16 * curZoom);
        const nextScrollX = Math.max(0, anchorTick * (0.16 * nextZoom) - relX);
        liveZoomXRef.current = nextZoom;
        setCameraScroll(nextScrollX, liveScrollYRef.current);
        onZoomXChange(nextZoom);
      }
      return;
    }

    // 3. Horizontal scroll: Shift + Wheel or horizontal trackpad swipe (zero React re-renders!)
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      setCameraScroll(liveScrollXRef.current + delta, liveScrollYRef.current);
      return;
    }

    // 4. Vertical pitch scroll: standard Wheel (zero React re-renders!)
    setCameraScroll(liveScrollXRef.current, liveScrollYRef.current + e.deltaY * 0.65);
  };

  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const listener = (ev: WheelEvent) => wheelHandlerRef.current(ev);
    el.addEventListener("wheel", listener, { passive: false });
    return () => el.removeEventListener("wheel", listener);
  }, []);

  // Forward horizontal scroll & Ctrl+Wheel horizontal zoom on expression drawer canvas
  useEffect(() => {
    const el = drawerCanvasRef.current;
    if (!el || !showVelocity) return;
    const listener = (ev: WheelEvent) => {
      ev.preventDefault();
      const rawDelta = Math.abs(ev.deltaY) >= Math.abs(ev.deltaX) ? ev.deltaY : ev.deltaX;
      if (ev.ctrlKey || ev.metaKey) {
        if (rawDelta === 0) return;
        const curZoom = liveZoomXRef.current;
        const curScrollX = liveScrollXRef.current;
        const factor = rawDelta < 0 ? 1.2 : 1 / 1.2;
        const nextZoom = Math.max(MIN_ZOOM_X, Math.min(MAX_ZOOM_X, curZoom * factor));
        if (nextZoom !== curZoom) {
          const rect = el.getBoundingClientRect();
          const relX = Math.max(0, ev.clientX - rect.left);
          const anchorTick = (relX + curScrollX) / (0.16 * curZoom);
          const nextScrollX = Math.max(0, anchorTick * (0.16 * nextZoom) - relX);
          liveZoomXRef.current = nextZoom;
          setCameraScroll(nextScrollX, liveScrollYRef.current);
          onZoomXChange(nextZoom);
        }
        return;
      }
      const delta = Math.abs(ev.deltaX) > Math.abs(ev.deltaY) ? ev.deltaX : ev.deltaY;
      setCameraScroll(liveScrollXRef.current + delta, liveScrollYRef.current);
    };
    el.addEventListener("wheel", listener, { passive: false });
    return () => el.removeEventListener("wheel", listener);
  }, [showVelocity, onZoomXChange, setCameraScroll]);

  // =========================================================================
  // Multi-Channel Expression Drawer Interactions (Silky Stylus + Mouse Paint)
  // =========================================================================
  const finishDrawerInteraction = useCallback(() => {
    const dDrag = drawerDragRef.current;
    if (dDrag.kind === "none") return;
    drawerDragRef.current = { kind: "none" };

    if (drawerCanvasRef.current && "pointerId" in dDrag && typeof dDrag.pointerId === "number") {
      try {
        if (drawerCanvasRef.current.hasPointerCapture(dDrag.pointerId)) {
          drawerCanvasRef.current.releasePointerCapture(dDrag.pointerId);
        }
      } catch {
        // ignore
      }
    }

    if (dDrag.kind === "drawer_resize") {
      const nextH = dDrag.currentH;
      setPreviewDrawerH(null);
      if (!expressionDrawerHeight) {
        setInternalDrawerH(nextH);
      }
      if (nextH !== dDrag.originH) {
        onExpressionDrawerHeightChange?.(nextH);
      }
      return;
    }

    if (dDrag.kind === "drawer_velocity") {
      const pending = latestPreviewNotesRef.current;
      setPreviewNotesSynced(null);
      if (pending) {
        onCommitNotes(resolveMonophonicOverlap(pending));
      }
      scheduleCurveRedraw();
      return;
    }

    if (dDrag.kind === "curve_paint") {
      const nextCurve = paintCurveStroke(
        dDrag.originParams.curves[dDrag.channel] ?? [],
        dDrag.samples,
        dDrag.channel,
        {
          straightLine: dDrag.lastShift,
          erase: dDrag.lastErase,
          simplify: true,
        }
      );
      const nextCurves = { ...dDrag.originParams.curves };
      if (nextCurve.length > 0) nextCurves[dDrag.channel] = nextCurve;
      else delete nextCurves[dDrag.channel];
      commitTrackParamsDirect({ ...dDrag.originParams, curves: nextCurves });
      scheduleCurveRedraw();
      return;
    }

    if (dDrag.kind === "curve_smooth") {
      const existing = dDrag.originParams.curves[dDrag.channel] ?? [];
      const smoothed = smoothCurveRegion(
        existing,
        dDrag.samples,
        dDrag.channel,
        dDrag.radiusTicks,
        0.55,
        true
      );
      const nextCurves = { ...dDrag.originParams.curves };
      if (smoothed.length > 0) nextCurves[dDrag.channel] = smoothed;
      else delete nextCurves[dDrag.channel];
      commitTrackParamsDirect({ ...dDrag.originParams, curves: nextCurves });
      scheduleCurveRedraw();
      return;
    }

    if (dDrag.kind === "curve_eraser") {
      const meta = CURVE_CHANNEL_META[dDrag.channel];
      const existing = dDrag.originParams.curves[dDrag.channel] ?? [];
      const erased = eraseCurveRegion(existing, dDrag.minTick, dDrag.maxTick, meta.defaultVal, 18);
      const nextCurves = { ...dDrag.originParams.curves };
      if (erased.length > 0) nextCurves[dDrag.channel] = erased;
      else delete nextCurves[dDrag.channel];
      commitTrackParamsDirect({ ...dDrag.originParams, curves: nextCurves });
      scheduleCurveRedraw();
    }
  }, [
    expressionDrawerHeight,
    onExpressionDrawerHeightChange,
    onCommitNotes,
    setPreviewNotesSynced,
    commitTrackParamsDirect,
    scheduleCurveRedraw,
  ]);

  const handleDrawerPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    setBubble(null);
    setCanvasMenu(null);
    setSlotMenu(null);
    setSectionMenu(null);
    setSectionInlineEdit(null);
    setRangeMenu(null);
    setInlineEdit(null);
    setAnchorMenu(null);
    if (e.button !== 0 && e.button !== 2) return;

    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
    const y = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
    const laneCount = Math.max(1, effectiveActiveLanes.length);
    const laneIdx = Math.max(0, Math.min(laneCount - 1, Math.floor((y / Math.max(1, rect.height)) * laneCount)));
    const laneKey = effectiveActiveLanes[laneIdx];

    e.preventDefault();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }

    if (laneKey === "note_velocity") {
      if (e.button !== 0) return;
      drawerDragRef.current = { kind: "drawer_velocity", pointerId: e.pointerId, laneIdx };
      setPreviewNotesSynced(paintDrawerVelocityAt(x, y, laneIdx, activeNotes));
      return;
    }

    const channel: CurveChannelKey = laneKey;
    const originParams = normalizeTrackParams(liveTrackParamsRef.current);
    const tick = Math.max(0, Math.round((x + liveScrollXRef.current) / pxPerTick));

    if (tool === "pitch_smooth" && e.button === 0 && !e.altKey) {
      const radiusTicks = Math.max(45, Math.min(360, Math.round(24 / pxPerTick)));
      const samples: CurvePoint[] = [{ tick, value: 0 }];
      const smoothed = smoothCurveRegion(
        originParams.curves[channel] ?? [],
        samples,
        channel,
        radiusTicks,
        0.55,
        false
      );
      const nextCurves = { ...originParams.curves };
      if (smoothed.length > 0) nextCurves[channel] = smoothed;
      else delete nextCurves[channel];
      const nextParams: TrackParams = { ...originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      drawerDragRef.current = {
        kind: "curve_smooth",
        pointerId: e.pointerId,
        laneIdx,
        channel,
        originParams,
        samples,
        radiusTicks,
        cursorX: x,
        cursorY: y,
      };
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (tool === "pitch_eraser" && e.button === 0) {
      const padTick = Math.max(18, Math.round(14 / pxPerTick));
      const minTick = Math.max(0, tick - padTick);
      const maxTick = tick + padTick;
      const meta = CURVE_CHANNEL_META[channel];
      const erased = eraseCurveRegion(
        originParams.curves[channel] ?? [],
        minTick,
        maxTick,
        meta.defaultVal,
        18
      );
      const nextCurves = { ...originParams.curves };
      if (erased.length > 0) nextCurves[channel] = erased;
      else delete nextCurves[channel];
      const nextParams: TrackParams = { ...originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      drawerDragRef.current = {
        kind: "curve_eraser",
        pointerId: e.pointerId,
        laneIdx,
        channel,
        originParams,
        minTick,
        maxTick,
        cursorX: x,
        cursorY: y,
      };
      scheduleCurveRedraw(nextParams);
      return;
    }

    // Default in EVERY expression lane: immediate silky freehand pen paint!
    const isRightErase = e.button === 2;
    const isErase = isRightErase || e.altKey;
    const val = drawerLaneYToVal(laneIdx, channel, y);
    const samples: CurvePoint[] = [{ tick, value: val }];
    const nextCurve = paintCurveStroke(originParams.curves[channel] ?? [], samples, channel, {
      straightLine: e.shiftKey,
      erase: isErase,
      simplify: false,
    });
    const nextCurves = { ...originParams.curves };
    if (nextCurve.length > 0) nextCurves[channel] = nextCurve;
    else delete nextCurves[channel];
    const nextParams: TrackParams = { ...originParams, curves: nextCurves };
    liveTrackParamsRef.current = nextParams;

    drawerDragRef.current = {
      kind: "curve_paint",
      pointerId: e.pointerId,
      laneIdx,
      channel,
      originParams,
      samples,
      isRightErase,
      lastShift: e.shiftKey,
      lastErase: isErase,
      startX: x,
      startY: y,
      hudX: x,
      hudY: y,
      hudText: isErase ? t("roll.hud.erase") : formatChannelValue(channel, val),
    };
    scheduleCurveRedraw(nextParams);
  };

  const handleDrawerPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
    const y = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
    const laneCount = Math.max(1, effectiveActiveLanes.length);
    const hoverLaneIdx = Math.max(
      0,
      Math.min(laneCount - 1, Math.floor((y / Math.max(1, rect.height)) * laneCount))
    );
    drawerHoverRef.current = { x, y, laneIdx: hoverLaneIdx };

    const dDrag = drawerDragRef.current;
    if (dDrag.kind === "none") {
      scheduleCurveRedraw();
      return;
    }

    if (dDrag.kind === "drawer_velocity") {
      setPreviewNotesSynced(
        paintDrawerVelocityAt(x, y, dDrag.laneIdx, latestPreviewNotesRef.current ?? notes)
      );
      scheduleCurveRedraw();
      return;
    }

    const coalesced =
      typeof e.nativeEvent.getCoalescedEvents === "function"
        ? e.nativeEvent.getCoalescedEvents()
        : [];
    const evList = coalesced.length > 0 ? coalesced : [e.nativeEvent];

    if (dDrag.kind === "curve_paint") {
      const isErase = dDrag.isRightErase || e.altKey;
      dDrag.lastErase = isErase;
      dDrag.lastShift = e.shiftKey;
      let lastX = x;
      let lastY = y;
      let lastVal = drawerLaneYToVal(dDrag.laneIdx, dDrag.channel, y);
      for (let i = 0; i < evList.length; i++) {
        const ce = evList[i];
        const cx = Math.max(0, Math.min(rect.width, ce.clientX - rect.left));
        const cy = Math.max(0, Math.min(rect.height, ce.clientY - rect.top));
        const tk = Math.max(0, Math.round((cx + liveScrollXRef.current) / pxPerTick));
        const v = drawerLaneYToVal(dDrag.laneIdx, dDrag.channel, cy);
        dDrag.samples.push({ tick: tk, value: v });
        lastX = cx;
        lastY = cy;
        lastVal = v;
      }
      const nextCurve = paintCurveStroke(
        dDrag.originParams.curves[dDrag.channel] ?? [],
        dDrag.samples,
        dDrag.channel,
        {
          straightLine: dDrag.lastShift,
          erase: dDrag.lastErase,
          simplify: false,
        }
      );
      const nextCurves = { ...dDrag.originParams.curves };
      if (nextCurve.length > 0) nextCurves[dDrag.channel] = nextCurve;
      else delete nextCurves[dDrag.channel];
      const nextParams: TrackParams = { ...dDrag.originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      dDrag.hudX = lastX;
      dDrag.hudY = lastY;
      dDrag.hudText = isErase ? t("roll.hud.erase") : formatChannelValue(dDrag.channel, lastVal);
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (dDrag.kind === "curve_smooth") {
      let lastX = x;
      let lastY = y;
      for (let i = 0; i < evList.length; i++) {
        const ce = evList[i];
        const cx = Math.max(0, Math.min(rect.width, ce.clientX - rect.left));
        const cy = Math.max(0, Math.min(rect.height, ce.clientY - rect.top));
        const tk = Math.max(0, Math.round((cx + liveScrollXRef.current) / pxPerTick));
        dDrag.samples.push({ tick: tk, value: 0 });
        lastX = cx;
        lastY = cy;
      }
      dDrag.cursorX = lastX;
      dDrag.cursorY = lastY;
      const smoothed = smoothCurveRegion(
        dDrag.originParams.curves[dDrag.channel] ?? [],
        dDrag.samples,
        dDrag.channel,
        dDrag.radiusTicks,
        0.55,
        false
      );
      const nextCurves = { ...dDrag.originParams.curves };
      if (smoothed.length > 0) nextCurves[dDrag.channel] = smoothed;
      else delete nextCurves[dDrag.channel];
      const nextParams: TrackParams = { ...dDrag.originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      scheduleCurveRedraw(nextParams);
      return;
    }

    if (dDrag.kind === "curve_eraser") {
      const padTick = Math.max(18, Math.round(14 / pxPerTick));
      let lastX = x;
      let lastY = y;
      for (let i = 0; i < evList.length; i++) {
        const ce = evList[i];
        const cx = Math.max(0, Math.min(rect.width, ce.clientX - rect.left));
        const cy = Math.max(0, Math.min(rect.height, ce.clientY - rect.top));
        const tk = Math.max(0, Math.round((cx + liveScrollXRef.current) / pxPerTick));
        dDrag.minTick = Math.min(dDrag.minTick, Math.max(0, tk - padTick));
        dDrag.maxTick = Math.max(dDrag.maxTick, tk + padTick);
        lastX = cx;
        lastY = cy;
      }
      dDrag.cursorX = lastX;
      dDrag.cursorY = lastY;
      const meta = CURVE_CHANNEL_META[dDrag.channel];
      const erased = eraseCurveRegion(
        dDrag.originParams.curves[dDrag.channel] ?? [],
        dDrag.minTick,
        dDrag.maxTick,
        meta.defaultVal,
        18
      );
      const nextCurves = { ...dDrag.originParams.curves };
      if (erased.length > 0) nextCurves[dDrag.channel] = erased;
      else delete nextCurves[dDrag.channel];
      const nextParams: TrackParams = { ...dDrag.originParams, curves: nextCurves };
      liveTrackParamsRef.current = nextParams;
      scheduleCurveRedraw(nextParams);
    }
  };

  const handleDrawerResizePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }
    drawerDragRef.current = {
      kind: "drawer_resize",
      pointerId: e.pointerId,
      startClientY: e.clientY,
      originH: drawerH,
      currentH: drawerH,
    };
    setPreviewDrawerH(drawerH);
  };

  const handleDrawerResizePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const dDrag = drawerDragRef.current;
    if (dDrag.kind !== "drawer_resize") return;
    const nextH = Math.max(
      MIN_DRAWER_H,
      Math.min(MAX_DRAWER_H, Math.round(dDrag.originH - (e.clientY - dDrag.startClientY)))
    );
    dDrag.currentH = nextH;
    setPreviewDrawerH(nextH);
  };

  const handleDrawerResizePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const dDrag = drawerDragRef.current;
    if (dDrag.kind !== "drawer_resize") return;
    try {
      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
        e.currentTarget.releasePointerCapture(e.pointerId);
      }
    } catch {
      // ignore
    }
    finishDrawerInteraction();
  };

  // Compute best target tick range for one-click AI Retake
  const resolveRetakeRange = useCallback((): { start: number; end: number } | null => {
    if (selectedNoteIds.size > 0) {
      let s = Infinity;
      let e = -Infinity;
      for (const n of notes) {
        if (!selectedNoteIds.has(n.id)) continue;
        if (n.start_pos < s) s = n.start_pos;
        if (n.start_pos + n.length > e) e = n.start_pos + n.length;
      }
      if (Number.isFinite(s) && e > s) return { start: s, end: e };
    }
    if (effectivePlayRange && effectivePlayRange.end > effectivePlayRange.start) {
      return { start: effectivePlayRange.start, end: effectivePlayRange.end };
    }
    if (activeSlotId) {
      const sl = slots.find((item) => item.id === activeSlotId);
      if (sl && sl.end_tick > sl.start_tick) {
        return { start: sl.start_tick, end: sl.end_tick };
      }
    }
    if (notes.length > 0) {
      let s = Infinity;
      let e = -Infinity;
      for (const n of notes) {
        if (n.start_pos < s) s = n.start_pos;
        if (n.start_pos + n.length > e) e = n.start_pos + n.length;
      }
      if (Number.isFinite(s) && e > s) return { start: s, end: e };
    }
    return null;
  }, [selectedNoteIds, notes, effectivePlayRange, activeSlotId, slots]);

  // Quick batch fade-in vibrato toggle (from right-click note/selection context palette)
  const toggleNotesQuickVibrato = useCallback(
    (targetNotes: NoteItem[]) => {
      if (targetNotes.length === 0) return;
      const cur = normalizeTrackParams(liveTrackParamsRef.current);
      let nextDepth = cur.curves.vibrato_depth ?? [];
      let nextRate = cur.curves.vibrato_rate ?? [];

      let vibCount = 0;
      for (const note of targetNotes) {
        const midTick = Math.round(note.start_pos + note.length * 0.6);
        if (evaluateFreehandCurve(nextDepth, midTick, 0, 0, 300) > 8) {
          vibCount++;
        }
      }
      const shouldClear = vibCount * 2 > targetNotes.length;

      for (const note of targetNotes) {
        const startTick = note.start_pos;
        const endTick = note.start_pos + note.length;
        if (shouldClear) {
          nextDepth = eraseCurveRegion(nextDepth, startTick, endTick, 0, 12);
        } else {
          const fadeIn = Math.round(startTick + note.length * 0.22);
          const peakStart = Math.round(startTick + note.length * 0.48);
          const peakEnd = Math.round(startTick + note.length * 0.88);
          const stroke: CurvePoint[] = [
            { tick: startTick, value: 0 },
            { tick: fadeIn, value: 0 },
            { tick: peakStart, value: 58 },
            { tick: peakEnd, value: 52 },
            { tick: endTick, value: 0 },
          ];
          nextDepth = paintCurveStroke(nextDepth, stroke, "vibrato_depth", {
            simplify: true,
            transitionTicks: 12,
          });
          const rateStroke: CurvePoint[] = [
            { tick: startTick, value: 5.5 },
            { tick: endTick, value: 6.2 },
          ];
          nextRate = paintCurveStroke(nextRate, rateStroke, "vibrato_rate", {
            simplify: true,
            transitionTicks: 12,
          });
        }
      }

      const nextCurves = { ...cur.curves };
      if (nextDepth.length > 0) nextCurves.vibrato_depth = nextDepth;
      else delete nextCurves.vibrato_depth;
      if (!shouldClear) {
        if (nextRate.length > 0) nextCurves.vibrato_rate = nextRate;
        else delete nextCurves.vibrato_rate;
      }
      commitTrackParamsDirect({ ...cur, curves: nextCurves });
    },
    [commitTrackParamsDirect]
  );

  // Per-note consonant duration scale update (0.3x ~ 2.5x)
  const updateNoteConsonantScale = useCallback(
    (noteId: string, nextScale: number, commit: boolean) => {
      const clamped = Math.round(Math.max(0.3, Math.min(2.5, nextScale)) * 100) / 100;
      const cur = normalizeTrackParams(liveTrackParamsRef.current);
      const nextOverrides = { ...cur.phoneme_overrides };
      const existing = nextOverrides[noteId];
      const vowelOff = existing?.vowel_offset_ms ?? 0;
      if (Math.abs(clamped - 1.0) < 0.01 && Math.abs(vowelOff) < 0.1) {
        delete nextOverrides[noteId];
      } else {
        nextOverrides[noteId] = {
          note_id: noteId,
          consonant_scale: clamped,
          vowel_offset_ms: vowelOff,
        };
      }
      const nextParams: TrackParams = { ...cur, phoneme_overrides: nextOverrides };
      if (commit) {
        commitTrackParamsDirect(nextParams);
      } else {
        liveTrackParamsRef.current = nextParams;
        scheduleCurveRedraw(nextParams);
      }
    },
    [commitTrackParamsDirect, scheduleCurveRedraw]
  );

  finishDrawerRef.current = finishDrawerInteraction;

  const sidebarLaneList = useMemo<ExpressionLaneKey[]>(() => {
    if (normalizedTrackParams.pitch_mode === "absolute") {
      return ["pitch_abs", ...DRAWER_LANE_ORDER];
    }
    return DRAWER_LANE_ORDER;
  }, [normalizedTrackParams.pitch_mode]);

  const nativeChannelSet = useMemo(
    () => new Set<CurveChannelKey>(expressionPreview?.capabilities?.native_channels ?? []),
    [expressionPreview?.capabilities?.native_channels]
  );

  const dspChannelSet = useMemo(
    () => new Set<CurveChannelKey>(expressionPreview?.capabilities?.dsp_channels ?? []),
    [expressionPreview?.capabilities?.dsp_channels]
  );

  const availableSpeakers = expressionPreview?.capabilities?.speakers ?? [];
  const retakeRange = useMemo(() => resolveRetakeRange(), [resolveRetakeRange]);
  const primaryLane = effectiveActiveLanes[0] ?? "pitch_dev";
  const drawerCursor =
    tool === "pitch_smooth"
      ? PITCH_SMOOTH_CURSOR
      : tool === "pitch_eraser"
        ? PITCH_ERASER_CURSOR
        : PITCH_PEN_CURSOR;

  const handleTogglePitchMode = () => {
    const cur = normalizeTrackParams(liveTrackParamsRef.current);
    const nextMode = cur.pitch_mode === "absolute" ? "offset" : "absolute";
    const nextParams: TrackParams = { ...cur, pitch_mode: nextMode };
    commitTrackParamsDirect(nextParams);
    // Keep primary pitch lane aligned with mode if user is currently viewing pitch
    if (nextMode === "absolute" && effectiveActiveLanes[0] === "pitch_dev") {
      updateActiveLanes(["pitch_abs", ...effectiveActiveLanes.slice(1)]);
    } else if (nextMode === "offset" && effectiveActiveLanes[0] === "pitch_abs") {
      updateActiveLanes(["pitch_dev", ...effectiveActiveLanes.slice(1)]);
    }
  };

  const handleClearPrimaryLane = () => {
    if (primaryLane === "note_velocity") {
      const targetIds = selectedNoteIds.size > 0 ? selectedNoteIds : null;
      onCommitNotes(
        notes.map((n) => (!targetIds || targetIds.has(n.id) ? { ...n, velocity: 88 } : n))
      );
      return;
    }
    const cur = normalizeTrackParams(liveTrackParamsRef.current);
    const nextCurves = { ...cur.curves };
    delete nextCurves[primaryLane];
    let nextPoints = cur.pitch_points;
    if (
      (primaryLane === "pitch_dev" && cur.pitch_mode === "offset") ||
      (primaryLane === "pitch_abs" && cur.pitch_mode === "absolute")
    ) {
      nextPoints = [];
      setSelectedPointIds(new Set());
    }
    commitTrackParamsDirect({ ...cur, curves: nextCurves, pitch_points: nextPoints });
  };

  const handleSidebarChannelClick = (laneKey: ExpressionLaneKey, multiToggle: boolean) => {
    const existsIdx = effectiveActiveLanes.indexOf(laneKey);
    if (multiToggle) {
      if (existsIdx >= 0) {
        if (effectiveActiveLanes.length > 1) {
          updateActiveLanes(effectiveActiveLanes.filter((k) => k !== laneKey));
        }
      } else if (effectiveActiveLanes.length < 3) {
        updateActiveLanes([...effectiveActiveLanes, laneKey]);
      } else {
        updateActiveLanes([effectiveActiveLanes[0], effectiveActiveLanes[1], laneKey]);
      }
      return;
    }
    if (existsIdx === 0) return;
    const rest = effectiveActiveLanes.filter((k) => k !== laneKey);
    updateActiveLanes([laneKey, ...rest].slice(0, Math.max(1, effectiveActiveLanes.length)));
  };

  const activeRetakeRegion: AiRetakeRegion | null = useMemo(() => {
    const list = normalizedTrackParams.retake_regions;
    if (!list || list.length === 0) return null;
    if (retakeRange) {
      const match = list.find(
        (r) => r.start_tick <= retakeRange.end && r.end_tick >= retakeRange.start
      );
      if (match) return match;
    }
    return list[list.length - 1];
  }, [normalizedTrackParams.retake_regions, retakeRange]);

  return (
    <div
      ref={wrapRef}
      className="piano-roll-wrap"
      data-row-height={rowHeight}
      data-zoom-x={zoomX.toFixed(2)}
      data-scroll-x={Math.round(liveScrollXRef.current)}
      data-scroll-y={Math.round(liveScrollYRef.current)}
      data-header-h={effectiveHeaderH}
      data-wave-height={waveLaneH}
      data-backing-offset-ms={Math.round(effectiveBackingOffsetMs)}
      data-drawer-height={showVelocity ? drawerPaneH : 0}
      data-portrait-ready={portraitBakedRef.current ? "1" : "0"}
      onContextMenu={(e) => e.preventDefault()}
    >
      <canvas
        ref={canvasRef}
        className="piano-roll-canvas"
        style={{ touchAction: "none" }}
        onPointerDown={handleCanvasPointerDown}
        onPointerMove={handleCanvasPointerMove}
        onPointerUp={() => finishInteraction(false)}
        onPointerCancel={() => finishInteraction(true)}
        onLostPointerCapture={() => finishInteraction(true)}
        onAuxClick={(e) => {
          if (e.button === 1) e.preventDefault();
        }}
        onPointerLeave={() => {
          if (dragRef.current.kind === "none") {
            if (lastHoveredNoteIdRef.current !== null) {
              lastHoveredNoteIdRef.current = null;
              onHoverNote(null);
            }
            setHoveredGhost(null);
            hoverPosRef.current = null;
            if (lastOverlayHoverKeyRef.current !== "") {
              lastOverlayHoverKeyRef.current = "";
              scheduleRender({ overlay: true });
            }
          }
        }}
        onContextMenu={handleCanvasContextMenu}
        onDoubleClick={handleDoubleClick}
      />
      <canvas
        ref={pitchCanvasRef}
        className="piano-roll-pitch-canvas"
        style={{
          position: "absolute",
          inset: 0,
          width: "100%",
          height: "100%",
          pointerEvents: "none",
          zIndex: 3,
        }}
      />
      <canvas ref={overlayCanvasRef} className="piano-roll-overlay-canvas" />

      {/* Multi-Channel Expression Curve Drawer (Draggable 120px~360px, Up to 3 Parallel Lanes) */}
      {showVelocity && drawerPaneH > 0 && (
        <div
          className="expr-drawer"
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 0,
            height: drawerPaneH,
            zIndex: 6,
            display: "flex",
            flexDirection: "column",
            background: themePalette.railBg,
            borderTop: themePalette.isLight
              ? "1px solid rgba(15, 23, 42, 0.14)"
              : "1px solid rgba(255, 255, 255, 0.08)",
          }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          {/* Top Resize Divider */}
          <div
            className="expr-resize-handle"
            style={{
              height: DRAWER_RESIZE_H,
              minHeight: DRAWER_RESIZE_H,
              cursor: "ns-resize",
              touchAction: "none",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
            data-tip={t("roll.drawer.resizeTip")}
            onPointerDown={handleDrawerResizePointerDown}
            onPointerMove={handleDrawerResizePointerMove}
            onPointerUp={handleDrawerResizePointerUp}
            onPointerCancel={handleDrawerResizePointerUp}
          />

          {/* Compact Micro Toolbar (Pure Icons & 1-2 Char Badges) */}
          <div
            className="expr-toolbar"
            style={{
              height: DRAWER_TOOLBAR_H,
              minHeight: DRAWER_TOOLBAR_H,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 6,
              padding: "0 8px 0 6px",
              borderBottom: themePalette.isLight
                ? "1px solid rgba(15, 23, 42, 0.09)"
                : "1px solid rgba(255, 255, 255, 0.06)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 4, minWidth: 0 }}>
              {/* Pitch Mode Toggle (Offset / Absolute) */}
              <button
                type="button"
                className={`expr-chip ${normalizedTrackParams.pitch_mode === "absolute" ? "active" : ""}`}
                data-tip={
                  normalizedTrackParams.pitch_mode === "absolute"
                    ? t("roll.drawer.pitchModeAbsTip")
                    : t("roll.drawer.pitchModeOffsetTip")
                }
                onClick={handleTogglePitchMode}
              >
                {normalizedTrackParams.pitch_mode === "absolute"
                  ? t("roll.drawer.pitchAbsShort")
                  : t("roll.drawer.pitchOffsetShort")}
              </button>

              {/* Active Parallel Lanes Chips (Up to 3) */}
              {effectiveActiveLanes.map((lk) => {
                const m = CURVE_CHANNEL_META[lk];
                const canClose = effectiveActiveLanes.length > 1;
                const laneName = t(`roll.curve.${lk}.name`);
                const laneShort = t(`roll.curve.${lk}.short`);
                const laneTipName =
                  uiLang === "en" || laneName === m.enName
                    ? laneName
                    : `${laneName} (${m.enName})`;
                return (
                  <span
                    key={lk}
                    className="expr-chip active"
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 3,
                      borderColor: `${m.color}66`,
                    }}
                    data-tip={t("roll.drawer.laneChipTip", { name: laneTipName })}
                  >
                    <span
                      style={{
                        width: 5,
                        height: 5,
                        borderRadius: "999px",
                        background: m.color,
                        display: "inline-block",
                      }}
                    />
                    <span>{laneShort}</span>
                    {canClose && (
                      <button
                        type="button"
                        aria-label={t("roll.drawer.closeLaneAria")}
                        data-tip={t("roll.drawer.closeLaneTip")}
                        style={{
                          border: "none",
                          background: "transparent",
                          color: "inherit",
                          padding: 0,
                          cursor: "pointer",
                          display: "inline-flex",
                          alignItems: "center",
                          opacity: 0.72,
                        }}
                        onClick={() =>
                          updateActiveLanes(effectiveActiveLanes.filter((k) => k !== lk))
                        }
                      >
                        <MiniIconClose size={9} />
                      </button>
                    )}
                  </span>
                );
              })}

              {/* Timbre Morph Target Speaker Selector (multi-speaker DiffSinger banks) */}
              {availableSpeakers.length >= 2 && (
                <select
                  className="expr-chip"
                  aria-label={t("roll.drawer.morphAria")}
                  data-tip={t("roll.drawer.morphTip")}
                  value={normalizedTrackParams.morph_target_speaker ?? ""}
                  onChange={(e) => {
                    const cur = normalizeTrackParams(liveTrackParamsRef.current);
                    commitTrackParamsDirect({
                      ...cur,
                      morph_target_speaker: e.target.value || null,
                    });
                  }}
                >
                  <option value="">{t("roll.drawer.morphDefault")}</option>
                  {availableSpeakers.map((spk) => (
                    <option key={spk} value={spk}>
                      {spk}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 4, flexShrink: 0 }}>
              {/* AI Retake Trigger & Take Switcher */}
              {onTriggerAiRetake && (expressionPreview?.capabilities?.supports_retake ?? true) && (
                <>
                  <button
                    type="button"
                    className={`expr-chip ${isRetaking ? "active" : ""}`}
                    disabled={isRetaking || !retakeRange}
                    data-tip={t("roll.drawer.retakePitchTip")}
                    onClick={() => {
                      if (retakeRange) onTriggerAiRetake(retakeRange.start, retakeRange.end, "pitch");
                    }}
                  >
                    <MiniIconRetake size={11} />
                    <span>{t("roll.drawer.retakePitchShort")}</span>
                  </button>
                  <button
                    type="button"
                    className={`expr-chip ${isRetaking ? "active" : ""}`}
                    disabled={isRetaking || !retakeRange}
                    data-tip={t("roll.drawer.retakeVarTip")}
                    onClick={() => {
                      if (retakeRange) onTriggerAiRetake(retakeRange.start, retakeRange.end, "variance");
                    }}
                  >
                    <MiniIconRetake size={11} />
                    <span>{t("roll.drawer.retakeVarShort")}</span>
                  </button>
                  {activeRetakeRegion && (
                    <button
                      type="button"
                      className="expr-chip active"
                      data-tip={t("roll.drawer.switchTakeTip")}
                      onClick={() => {
                        const nextTake = (activeRetakeRegion.take_index + 1) % 6;
                        if (onSelectRetakeTake) {
                          onSelectRetakeTake(activeRetakeRegion.id, nextTake);
                        } else if (onTriggerAiRetake) {
                          onTriggerAiRetake(
                            activeRetakeRegion.start_tick,
                            activeRetakeRegion.end_tick,
                            activeRetakeRegion.target
                          );
                        }
                      }}
                    >
                      T{activeRetakeRegion.take_index + 1}
                    </button>
                  )}
                </>
              )}

              {/* Toggle Pitch Overlay on Piano Roll */}
              {onTogglePitchOverlay && (
                <button
                  type="button"
                  className={`expr-chip ${showPitchOverlay ? "active" : ""}`}
                  aria-label={t("roll.drawer.toggleOverlayAria")}
                  data-tip={
                    showPitchOverlay
                      ? t("roll.drawer.hideOverlayTip")
                      : t("roll.drawer.showOverlayTip")
                  }
                  onClick={onTogglePitchOverlay}
                >
                  <MiniIconPitchWave size={12} />
                </button>
              )}

              {/* Clear Primary Channel */}
              <button
                type="button"
                className="expr-chip"
                aria-label={t("roll.drawer.clearChannelAria")}
                data-tip={t("roll.drawer.clearChannelTip", {
                  name: t(`roll.curve.${primaryLane}.name`),
                })}
                onClick={handleClearPrimaryLane}
              >
                <IconTrash size={11} />
              </button>
            </div>
          </div>

          {/* Drawer Body: Left 64px Channel Rail + Right Pixel-Aligned Multi-Lane Canvas */}
          <div style={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden" }}>
            <div
              className="expr-sidebar"
              style={{
                width: KEY_WIDTH,
                minWidth: KEY_WIDTH,
                maxWidth: KEY_WIDTH,
                overflowY: "auto",
                overflowX: "hidden",
                display: "flex",
                flexDirection: "column",
                gap: 2,
                padding: "3px 3px 4px",
                borderRight: themePalette.isLight
                  ? "1px solid rgba(15, 23, 42, 0.12)"
                  : "1px solid rgba(255, 255, 255, 0.06)",
              }}
            >
              {sidebarLaneList.map((laneKey) => {
                const meta = CURVE_CHANNEL_META[laneKey];
                const isOpen = effectiveActiveLanes.includes(laneKey);
                const isPrimary = effectiveActiveLanes[0] === laneKey;
                const isCurveCh = isCurveChannelKey(laneKey);
                const isNative = !isCurveCh || nativeChannelSet.has(laneKey);
                const isDsp = isCurveCh && !isNative && dspChannelSet.has(laneKey);
                const hasData = isCurveCh
                  ? Boolean(
                      (normalizedTrackParams.curves[laneKey] &&
                        normalizedTrackParams.curves[laneKey]!.length > 0) ||
                        ((laneKey === "pitch_dev" || laneKey === "pitch_abs") &&
                          normalizedTrackParams.pitch_points.length > 0)
                    )
                  : false;

                const capTag = !isCurveCh
                  ? t("roll.drawer.capNoteAttr")
                  : isNative
                    ? t("roll.drawer.capNative")
                    : isDsp
                      ? t("roll.drawer.capDsp")
                      : t("roll.drawer.capGeneric");
                const rangeStr = `${formatChannelValue(laneKey, meta.min)} ~ ${formatChannelValue(laneKey, meta.max)}`;
                const laneName = t(`roll.curve.${laneKey}.name`);
                const laneShort = t(`roll.curve.${laneKey}.short`);
                const laneTipName =
                  uiLang === "en" || laneName === meta.enName
                    ? laneName
                    : `${laneName} (${meta.enName})`;
                const fullTitle = t("roll.drawer.sidebarLaneTip", {
                  name: laneTipName,
                  range: rangeStr,
                  cap: capTag,
                });

                return (
                  <div
                    key={laneKey}
                    className={`expr-lane-btn ${isPrimary ? "primary active" : isOpen ? "active" : ""} ${hasData ? "has-data" : ""}`}
                    data-tip={fullTitle}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      height: 20,
                      minHeight: 20,
                      padding: "0 3px 0 4px",
                      borderRadius: 4,
                      cursor: "pointer",
                      borderLeft: hasData ? `2px solid ${meta.color}` : "2px solid transparent",
                    }}
                    onClick={(ev) => handleSidebarChannelClick(laneKey, ev.ctrlKey || ev.metaKey)}
                  >
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                      <span
                        style={{
                          width: 6,
                          height: 6,
                          borderRadius: "999px",
                          display: "inline-block",
                          flexShrink: 0,
                          background: isDsp ? "transparent" : meta.color,
                          border: isDsp ? `1.5px solid ${meta.color}` : `1px solid ${meta.color}`,
                          opacity: isNative || isDsp || !expressionPreview ? 1 : 0.45,
                        }}
                      />
                      <span style={{ fontSize: 10.5, fontWeight: 700, lineHeight: 1 }}>
                        {laneShort}
                      </span>
                    </span>
                    <button
                      type="button"
                      aria-label={
                        isOpen
                          ? t("roll.drawer.removeParallelAria")
                          : t("roll.drawer.addParallelAria")
                      }
                      data-tip={
                        isOpen ? t("roll.drawer.closeLaneTip") : t("roll.drawer.addParallelTip")
                      }
                      style={{
                        border: "none",
                        background: "transparent",
                        color: "inherit",
                        padding: 0,
                        width: 13,
                        height: 13,
                        cursor: "pointer",
                        display: "inline-flex",
                        alignItems: "center",
                        justifyContent: "center",
                        opacity: isOpen ? 0.85 : 0.4,
                      }}
                      onClick={(ev) => {
                        ev.stopPropagation();
                        handleSidebarChannelClick(laneKey, true);
                      }}
                    >
                      {isOpen && effectiveActiveLanes.length > 1 ? (
                        <MiniIconClose size={8} />
                      ) : (
                        <MiniIconPlus size={9} />
                      )}
                    </button>
                  </div>
                );
              })}
            </div>

            <div
              ref={drawerCanvasWrapRef}
              className="expr-canvas-wrap"
              style={{
                flex: 1,
                minWidth: 0,
                position: "relative",
                overflow: "hidden",
              }}
            >
              <canvas
                ref={drawerCanvasRef}
                className="expr-canvas"
                style={{
                  display: "block",
                  width: "100%",
                  height: "100%",
                  touchAction: "none",
                  cursor: drawerCursor,
                }}
                onPointerDown={handleDrawerPointerDown}
                onPointerMove={handleDrawerPointerMove}
                onPointerUp={finishDrawerInteraction}
                onPointerCancel={finishDrawerInteraction}
                onLostPointerCapture={finishDrawerInteraction}
                onPointerLeave={() => {
                  drawerHoverRef.current = null;
                  scheduleCurveRedraw();
                }}
              />
              <canvas
                ref={drawerPlayheadRef}
                className="expr-playhead-canvas"
                style={{
                  position: "absolute",
                  inset: 0,
                  width: "100%",
                  height: "100%",
                  pointerEvents: "none",
                }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Right-Click Smart Pitch Control Point Micro Popover */}
      {anchorMenu && (
        <div
          ref={contextMenuRef}
          className="candidate-bubble expr-popover"
          style={{ left: anchorMenu.x, top: anchorMenu.y, minWidth: 122 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="bubble-actions" style={{ borderTop: "none", paddingTop: 0 }}>
            {(
              [
                { id: "pchip", label: "P", tip: t("roll.anchor.pchipTip") },
                { id: "linear", label: "L", tip: t("roll.anchor.linearTip") },
                { id: "ease", label: "E", tip: t("roll.anchor.easeTip") },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                className={`icon-btn ${anchorMenu.point.interp === opt.id ? "active" : ""}`}
                data-tip={opt.tip}
                onClick={() => {
                  const cur = normalizeTrackParams(liveTrackParamsRef.current);
                  const nextPts = cur.pitch_points.map((p) =>
                    p.id === anchorMenu.point.id ? { ...p, interp: opt.id } : p
                  );
                  commitTrackParamsDirect({ ...cur, pitch_points: nextPts });
                  setAnchorMenu(null);
                }}
              >
                {opt.label}
              </button>
            ))}
            <button
              type="button"
              className="icon-btn"
              aria-label={t("roll.anchor.deleteAria")}
              data-tip={t("roll.anchor.deleteTip")}
              onClick={() => {
                const cur = normalizeTrackParams(liveTrackParamsRef.current);
                const nextPts = cur.pitch_points.filter((p) => p.id !== anchorMenu.point.id);
                setSelectedPointIds((prev) => {
                  const next = new Set(prev);
                  next.delete(anchorMenu.point.id);
                  return next;
                });
                commitTrackParamsDirect({ ...cur, pitch_points: nextPts });
                setAnchorMenu(null);
              }}
            >
              <IconTrash size={13} />
            </button>
          </div>
        </div>
      )}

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
            onPointerDown={(e) => e.stopPropagation()}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="note-lang-row">
              {NOTE_LANG_OPTIONS.map((opt) => {
                const isAct = (inlineEdit.lyricLanguage ?? null) === opt.value;
                const optShort = t(`roll.langOpt.${opt.key}.short`);
                const optDesc = t(`roll.langOpt.${opt.key}.desc`);
                return (
                  <button
                    key={opt.key}
                    type="button"
                    className={`note-lang-btn ${opt.cls} ${isAct ? "active" : ""}`.trim()}
                    data-tip={
                      opt.value === null
                        ? t("roll.inline.langInheritTip")
                        : t("roll.inline.langSetTip", { lang: optDesc })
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
                    {optShort}
                  </button>
                );
              })}
            </div>
            <input
              className="inline-input"
              autoFocus
              value={inlineEdit.lyric}
              placeholder={
                effInlineLang === "zh"
                  ? t("roll.inline.placeholderZh")
                  : effInlineLang === "en"
                    ? t("roll.inline.placeholderEn")
                    : t("roll.inline.placeholderJa")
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
                aria-label={t("roll.inline.resetAria")}
                data-tip={t("roll.inline.resetTip")}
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
                aria-label={t("roll.inline.applyAria")}
                data-tip={t("roll.inline.applyTip")}
                onClick={commitInlineEdit}
              >
                <IconCheck size={13} />
              </button>
            </div>
          </div>
        );
      })()}

      {/* Right-Click Unified Note / Selection Context Palette */}
      {bubble && (() => {
        const useSelectionSet =
          selectedNoteIds.size > 1 &&
          (!bubble.note || selectedNoteIds.has(bubble.note.id));
        const targetIdSet = useSelectionSet
          ? new Set(selectedNoteIds)
          : bubble.note
            ? new Set([bubble.note.id])
            : new Set(selectedNoteIds);
        const targetNotes = notes
          .filter((n) => targetIdSet.has(n.id))
          .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
        const targetIds = targetNotes.map((n) => n.id);
        const isMultiTarget = targetNotes.length > 1;
        const singleNote = !isMultiTarget ? (targetNotes[0] ?? bubble.note) : null;
        const singleNoteIndex = singleNote
          ? notes.findIndex((n) => n.id === singleNote.id)
          : bubble.noteIndex;

        const selStart =
          targetNotes.length > 0
            ? Math.min(...targetNotes.map((n) => n.start_pos))
            : bubble.clickTick;
        const selEnd =
          targetNotes.length > 0
            ? Math.max(...targetNotes.map((n) => n.start_pos + n.length))
            : bubble.clickTick + Math.max(gridTicks * 4, 480);

        const firstLang: LyricLanguage | null = targetNotes[0]?.lyric_language ?? null;
        const isUniformLang =
          targetNotes.length > 0 &&
          targetNotes.every((n) => (n.lyric_language ?? null) === firstLang);
        const allLocked = targetNotes.length > 0 && targetNotes.every((n) => n.locked);
        const hasAnyLyric = targetNotes.some(
          (n) =>
            Boolean((n.lyric || "").trim()) ||
            n.custom_lyric !== null ||
            n.custom_phoneme !== null ||
            n.is_slur ||
            n.is_skipped
        );

        let vibCount = 0;
        for (const tn of targetNotes) {
          const midTick = Math.round(tn.start_pos + tn.length * 0.6);
          if (
            evaluateFreehandCurve(
              normalizedTrackParams.curves.vibrato_depth,
              midTick,
              0,
              0,
              300
            ) > 8
          ) {
            vibCount++;
          }
        }
        const batchHasVib = targetNotes.length > 0 && vibCount * 2 > targetNotes.length;

        return (
          <div
            ref={contextMenuRef}
            className="candidate-bubble ctx-menu-palette"
            style={{ left: bubble.x, top: bubble.y }}
            onPointerDown={(e) => e.stopPropagation()}
            onMouseDown={(e) => e.stopPropagation()}
          >
            {isMultiTarget && (
              <div className="ctx-header-strip">
                <span className="ctx-count-pill">×{targetNotes.length}</span>
              </div>
            )}

            {singleNote &&
              singleNote.reading_candidates.length > 1 &&
              singleNote.token_id &&
              singleNote.slot_id && (
                <div className="candidate-row">
                  {singleNote.reading_candidates.map((cand) => (
                    <button
                      key={cand}
                      className={`candidate-chip ${cand.startsWith(singleNote.lyric) ? "selected" : ""}`}
                      onClick={() => {
                        if (singleNote.slot_id && singleNote.token_id) {
                          onSelectSlotReading(singleNote.slot_id, singleNote.token_id, cand);
                        }
                        setBubble(null);
                      }}
                    >
                      {cand}
                    </button>
                  ))}
                </div>
              )}

            {/* Render Language Row */}
            <div className="note-lang-row">
              {NOTE_LANG_OPTIONS.map((opt) => {
                const isAct = isUniformLang && firstLang === opt.value;
                const optShort = t(`roll.langOpt.${opt.key}.short`);
                const optDesc = t(`roll.langOpt.${opt.key}.desc`);
                const tip = isMultiTarget
                  ? opt.value === null
                    ? t("roll.ctx.batchLangInheritTip", { count: targetIds.length })
                    : t("roll.ctx.batchLangSetTip", { count: targetIds.length, lang: optDesc })
                  : opt.value === null
                    ? t("roll.inline.langInheritTip")
                    : t("roll.inline.langSetTip", { lang: optDesc });
                return (
                  <button
                    key={opt.key}
                    type="button"
                    className={`note-lang-btn ${opt.cls} ${isAct ? "active" : ""}`.trim()}
                    data-tip={tip}
                    onClick={() => {
                      if (targetIds.length > 0) onChangeNotesLanguage(targetIds, opt.value);
                      setBubble(null);
                    }}
                  >
                    {optShort}
                  </button>
                );
              })}
            </div>

            {/* Lyrics & Slot Row */}
            <div className="ctx-row">
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.newSlotAria")}
                data-tip={
                  isMultiTarget ? t("roll.ctx.newSlotMultiTip") : t("roll.ctx.newSlotSingleTip")
                }
                onClick={() => {
                  onCreateSlotFromRange?.(selStart, selEnd);
                  setBubble(null);
                }}
              >
                <IconSlotAdd size={14} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.regroupAria")}
                disabled={!hasAnyLyric}
                data-tip={
                  isMultiTarget ? t("roll.ctx.regroupMultiTip") : t("roll.ctx.regroupSingleTip")
                }
                onClick={() => {
                  onRegroupNotesIntoSlot?.(selStart, selEnd);
                  setBubble(null);
                }}
              >
                <IconSlotRegroup size={14} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.clearLyricsAria")}
                disabled={!hasAnyLyric}
                data-tip={
                  isMultiTarget
                    ? t("roll.ctx.clearLyricsMultiTip")
                    : t("roll.ctx.clearLyricsSingleTip")
                }
                onClick={() => {
                  if (targetIds.length > 0) onClearNotesLyrics?.(targetIds);
                  setBubble(null);
                }}
              >
                <IconLyricClear size={14} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.setSlurAria")}
                data-tip={t("roll.ctx.setSlurTip")}
                onClick={() => {
                  if (targetIds.length > 0) onSetNotesSlur?.(targetIds);
                  setBubble(null);
                }}
              >
                <IconSlurNote size={14} />
              </button>
            </div>

            {/* Pitch & Rhythm Row */}
            <div className="ctx-row">
              <button
                type="button"
                className="icon-btn ctx-sym-btn"
                aria-label={t("roll.ctx.octaveUpAria")}
                data-tip={t("roll.ctx.octaveUpTip")}
                data-kbd={getShortcutBadge("note.octaveUp")}
                onClick={() => {
                  onTransposeNotes?.(12, targetIdSet);
                  setBubble(null);
                }}
              >
                +8va
              </button>
              <button
                type="button"
                className="icon-btn ctx-sym-btn"
                aria-label={t("roll.ctx.octaveDownAria")}
                data-tip={t("roll.ctx.octaveDownTip")}
                data-kbd={getShortcutBadge("note.octaveDown")}
                onClick={() => {
                  onTransposeNotes?.(-12, targetIdSet);
                  setBubble(null);
                }}
              >
                -8va
              </button>
              <button
                type="button"
                className="icon-btn ctx-sym-btn"
                aria-label={t("roll.ctx.semitoneUpAria")}
                data-tip={t("roll.ctx.semitoneUpTip")}
                data-kbd={getShortcutBadge("note.transposeUp")}
                onClick={() => {
                  onTransposeNotes?.(1, targetIdSet);
                  setBubble(null);
                }}
              >
                +1
              </button>
              <button
                type="button"
                className="icon-btn ctx-sym-btn"
                aria-label={t("roll.ctx.semitoneDownAria")}
                data-tip={t("roll.ctx.semitoneDownTip")}
                data-kbd={getShortcutBadge("note.transposeDown")}
                onClick={() => {
                  onTransposeNotes?.(-1, targetIdSet);
                  setBubble(null);
                }}
              >
                -1
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.quantizeAria")}
                data-tip={t("roll.ctx.quantizeTip")}
                data-kbd={getShortcutBadge("note.quantize")}
                onClick={() => {
                  onQuantizeNotes?.(targetIdSet);
                  setBubble(null);
                }}
              >
                <IconMagnet size={13} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.legatoAria")}
                data-tip={t("roll.ctx.legatoTip")}
                onClick={() => {
                  onLegatoNotes?.(targetIdSet);
                  setBubble(null);
                }}
              >
                <IconLegato size={14} />
              </button>
            </div>

            {/* Structure & Edit Row */}
            <div className="ctx-row">
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.copyAria")}
                data-tip={t("roll.ctx.copyTip")}
                data-kbd={getShortcutBadge("note.copy")}
                onClick={() => {
                  onCopyNotes?.(targetIdSet);
                  setBubble(null);
                }}
              >
                <IconClipboard size={13} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.duplicateAria")}
                data-tip={t("roll.ctx.duplicateTip")}
                data-kbd={getShortcutBadge("note.duplicate")}
                onClick={() => {
                  onDuplicateNotes?.(targetIdSet);
                  setBubble(null);
                }}
              >
                <IconDuplicate size={13} />
              </button>
              <button
                type="button"
                className={`icon-btn ${allLocked ? "active" : ""}`}
                aria-label={t("roll.ctx.lockAria")}
                data-tip={allLocked ? t("roll.ctx.unlockTip") : t("roll.ctx.lockTip")}
                data-kbd={getShortcutBadge("note.toggleLock")}
                onClick={() => {
                  if (onToggleLockNotes) {
                    onToggleLockNotes(targetIdSet);
                  } else {
                    onCommitNotes(
                      notes.map((n) =>
                        targetIdSet.has(n.id) ? { ...n, locked: !allLocked } : n
                      )
                    );
                  }
                  setBubble(null);
                }}
              >
                <IconLock size={13} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.splitAria")}
                data-tip={t("roll.ctx.splitTip")}
                data-kbd={getShortcutBadge("note.splitHalf")}
                onClick={() => {
                  if (onSplitNotesHalf) {
                    onSplitNotesHalf(targetIdSet);
                  } else if (singleNote) {
                    splitNoteAt(
                      singleNote,
                      singleNote.start_pos + Math.floor(singleNote.length / 2)
                    );
                  }
                  setBubble(null);
                }}
              >
                <IconScissors size={13} />
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.mergeAria")}
                data-tip={
                  isMultiTarget ? t("roll.ctx.mergeMultiTip") : t("roll.ctx.mergeSingleTip")
                }
                data-kbd={isMultiTarget ? getShortcutBadge("note.mergeSelected") : undefined}
                disabled={!isMultiTarget && (singleNoteIndex < 0 || singleNoteIndex >= notes.length - 1)}
                onClick={() => {
                  if (isMultiTarget && onMergeSelectedNotes) {
                    onMergeSelectedNotes(targetIdSet);
                  } else if (singleNoteIndex >= 0) {
                    mergeWithNext(singleNoteIndex);
                  }
                  setBubble(null);
                }}
              >
                <IconGlue size={13} />
              </button>
              <button
                type="button"
                className="icon-btn danger"
                aria-label={t("roll.ctx.deleteAria")}
                data-tip={
                  isMultiTarget ? t("roll.ctx.deleteMultiTip") : t("roll.ctx.deleteSingleTip")
                }
                data-kbd={getShortcutBadge("note.delete")}
                onClick={() => {
                  if (onDeleteNotes) {
                    onDeleteNotes(targetIdSet);
                  } else {
                    onCommitNotes(notes.filter((n) => !targetIdSet.has(n.id)));
                    onSelectNotes(new Set());
                  }
                  setBubble(null);
                }}
              >
                <IconTrash size={13} />
              </button>
            </div>

            {/* Audition & Expression Row */}
            <div className="ctx-row">
              <button
                type="button"
                className="icon-btn"
                aria-label={t("roll.ctx.loopSelAria")}
                data-tip={t("roll.ctx.loopSelTip")}
                onClick={() => {
                  onPlaySelectionRange?.(selStart, selEnd);
                  setBubble(null);
                }}
              >
                <IconLoopRange size={14} />
              </button>
              {onTriggerAiRetake && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.ctx.retakeSelAria")}
                  disabled={isRetaking}
                  data-tip={t("roll.ctx.retakeSelTip")}
                  data-kbd={getShortcutBadge("curve.aiRetake")}
                  onClick={() => {
                    onTriggerAiRetake(selStart, selEnd, "both");
                    setBubble(null);
                  }}
                >
                  <IconRetakeDice size={14} />
                </button>
              )}
              {isMultiTarget && (
                <button
                  type="button"
                  className={`icon-btn ${batchHasVib ? "active" : ""}`}
                  aria-label={t("roll.ctx.batchVibAria")}
                  data-tip={
                    batchHasVib ? t("roll.ctx.batchVibClearTip") : t("roll.ctx.batchVibAddTip")
                  }
                  onClick={() => {
                    toggleNotesQuickVibrato(targetNotes);
                    setBubble(null);
                  }}
                >
                  <MiniIconVibrato size={13} />
                </button>
              )}
            </div>

            {/* Single-Note Compact Consonant Timing Slider + Quick Vibrato */}
            {singleNote && (() => {
              const ov = normalizedTrackParams.phoneme_overrides[singleNote.id];
              const cScale = bubbleConsonantDraft ?? ov?.consonant_scale ?? 1.0;
              const midTick = Math.round(singleNote.start_pos + singleNote.length * 0.6);
              const hasVib =
                evaluateFreehandCurve(
                  normalizedTrackParams.curves.vibrato_depth,
                  midTick,
                  0,
                  0,
                  300
                ) > 8;
              return (
                <div className="note-expr-micro-row ctx-expr-row">
                  <span
                    style={{
                      color: "var(--text-muted)",
                      display: "inline-flex",
                      alignItems: "center",
                      flexShrink: 0,
                    }}
                    data-tip={t("roll.ctx.consonantTip")}
                  >
                    <MiniIconConsonant size={12} />
                  </span>
                  <input
                    type="range"
                    min={0.3}
                    max={2.5}
                    step={0.05}
                    value={cScale}
                    aria-label={t("roll.ctx.consonantAria")}
                    style={{ flex: 1, minWidth: 64, margin: 0, accentColor: engineMeta.accent }}
                    onChange={(ev) => {
                      const nextV = parseFloat(ev.target.value);
                      setBubbleConsonantDraft(nextV);
                      updateNoteConsonantScale(singleNote.id, nextV, false);
                    }}
                    onPointerUp={(ev) => {
                      const nextV = parseFloat((ev.currentTarget as HTMLInputElement).value);
                      setBubbleConsonantDraft(null);
                      updateNoteConsonantScale(singleNote.id, nextV, true);
                    }}
                    onKeyUp={(ev) => {
                      if (
                        ev.key === "ArrowLeft" ||
                        ev.key === "ArrowRight" ||
                        ev.key === "ArrowUp" ||
                        ev.key === "ArrowDown" ||
                        ev.key === "Home" ||
                        ev.key === "End" ||
                        ev.key === "PageUp" ||
                        ev.key === "PageDown"
                      ) {
                        const nextV = parseFloat((ev.currentTarget as HTMLInputElement).value);
                        setBubbleConsonantDraft(null);
                        updateNoteConsonantScale(singleNote.id, nextV, true);
                      }
                    }}
                    onBlur={(ev) => {
                      if (bubbleConsonantDraft !== null) {
                        const nextV = parseFloat((ev.currentTarget as HTMLInputElement).value);
                        setBubbleConsonantDraft(null);
                        updateNoteConsonantScale(singleNote.id, nextV, true);
                      }
                    }}
                    onDoubleClick={() => {
                      setBubbleConsonantDraft(null);
                      updateNoteConsonantScale(singleNote.id, 1.0, true);
                    }}
                  />
                  <button
                    type="button"
                    className={`expr-chip ${Math.abs(cScale - 1.0) > 0.01 ? "active" : ""}`}
                    data-tip={t("roll.ctx.consonantResetTip")}
                    style={{ minWidth: 30, fontSize: 9.5, padding: "0 3px" }}
                    onClick={() => {
                      setBubbleConsonantDraft(null);
                      updateNoteConsonantScale(singleNote.id, 1.0, true);
                    }}
                  >
                    {cScale.toFixed(1)}x
                  </button>
                  <button
                    type="button"
                    className={`icon-btn ${hasVib ? "active" : ""}`}
                    aria-label={t("roll.ctx.quickVibAria")}
                    data-tip={
                      hasVib ? t("roll.ctx.quickVibClearTip") : t("roll.ctx.quickVibAddTip")
                    }
                    onClick={() => {
                      toggleNotesQuickVibrato([singleNote]);
                      setBubble(null);
                    }}
                  >
                    <MiniIconVibrato size={13} />
                  </button>
                </div>
              );
            })()}
          </div>
        );
      })()}

      {/* Right-Click Empty Canvas Micro Menu */}
      {canvasMenu && (
        <div
          ref={contextMenuRef}
          className="candidate-bubble ctx-menu-palette"
          style={{ left: canvasMenu.x, top: canvasMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("roll.canvasCtx.pasteAria")}
              disabled={!hasCopiedNotes}
              data-tip={t("roll.canvasCtx.pasteTip")}
              data-kbd={getShortcutBadge("note.paste")}
              onClick={() => {
                onPasteNotesAtTick?.(canvasMenu.tick);
                setCanvasMenu(null);
              }}
            >
              <IconPaste size={14} />
            </button>
            {canvasMenu.containingSlot &&
              canvasMenu.tick > canvasMenu.containingSlot.start_tick + 60 &&
              canvasMenu.tick < canvasMenu.containingSlot.end_tick - 60 && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.canvasCtx.splitSlotAria")}
                  data-tip={t("roll.canvasCtx.splitSlotTip")}
                  onClick={() => {
                    if (canvasMenu.containingSlot) {
                      onSplitSlotAtTick(canvasMenu.containingSlot.id, canvasMenu.tick);
                    }
                    setCanvasMenu(null);
                  }}
                >
                  <IconSlotSlice size={14} />
                </button>
              )}
            <button
              type="button"
              className="icon-btn"
              aria-label={t("roll.canvasCtx.selectAllAria")}
              data-tip={t("roll.canvasCtx.selectAllTip")}
              data-kbd={getShortcutBadge("note.selectAll")}
              onClick={() => {
                onSelectAllNotes?.();
                setCanvasMenu(null);
              }}
            >
              <IconSelectAll size={14} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("roll.canvasCtx.seekAria")}
              data-tip={t("roll.canvasCtx.seekTip")}
              onClick={() => {
                onSeekPlayhead(canvasMenu.tick);
                setCanvasMenu(null);
              }}
            >
              <IconSnapPlayhead size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Right-Click Slot Lane Context Micro Menu */}
      {slotMenu && (
        <div
          ref={contextMenuRef}
          className="candidate-bubble ctx-menu-palette"
          style={{ left: slotMenu.x, top: slotMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
            {slotMenu.slot ? (
              <>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.slotCtx.playAria")}
                  data-tip={t("roll.slotCtx.playTip")}
                  onClick={() => {
                    if (slotMenu.slot) onPlaySlotLoop(slotMenu.slot);
                    setSlotMenu(null);
                  }}
                >
                  <IconPlay size={13} />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.slotCtx.clearAria")}
                  disabled={!slotMenu.slot.lyric_text.trim()}
                  data-tip={t("roll.slotCtx.clearTip")}
                  onClick={() => {
                    if (slotMenu.slot) onClearSlotLyrics?.(slotMenu.slot.id);
                    setSlotMenu(null);
                  }}
                >
                  <IconLyricClear size={14} />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.slotCtx.splitAria")}
                  data-tip={t("roll.slotCtx.splitTip")}
                  onClick={() => {
                    if (slotMenu.slot) onSplitSlotAtTick(slotMenu.slot.id, slotMenu.tick);
                    setSlotMenu(null);
                  }}
                >
                  <IconSlotSlice size={14} />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.slotCtx.duplicateAria")}
                  data-tip={t("roll.slotCtx.duplicateTip")}
                  onClick={() => {
                    if (slotMenu.slot) onDuplicateSlot?.(slotMenu.slot.id);
                    setSlotMenu(null);
                  }}
                >
                  <IconDuplicate size={13} />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.slotCtx.mergeAria")}
                  data-tip={t("roll.slotCtx.mergeTip")}
                  onClick={() => {
                    if (slotMenu.slot) onMergeSlotWithNext(slotMenu.slot.id);
                    setSlotMenu(null);
                  }}
                >
                  <IconGlue size={14} />
                </button>
                <button
                  type="button"
                  className="icon-btn danger"
                  aria-label={t("roll.slotCtx.deleteAria")}
                  disabled={slots.length <= 1}
                  data-tip={t("roll.slotCtx.deleteTip")}
                  onClick={() => {
                    if (slotMenu.slot) onDeleteSlot(slotMenu.slot.id);
                    setSlotMenu(null);
                  }}
                >
                  <IconTrash size={14} />
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.ctx.newSlotAria")}
                  data-tip={t("roll.slotCtx.newEmptyTip")}
                  onClick={() => {
                    const span = Math.max(gridTicks * 4, 960);
                    onCreateSlotFromRange?.(slotMenu.tick, slotMenu.tick + span);
                    setSlotMenu(null);
                  }}
                >
                  <IconSlotAdd size={14} />
                </button>
                {onRegroupNotesIntoSlot &&
                  (() => {
                    const span = Math.max(gridTicks * 4, 960);
                    const hasLyricsBelow = activeNotes.some(
                      (n) =>
                        n.start_pos >= slotMenu.tick &&
                        n.start_pos < slotMenu.tick + span &&
                        !n.is_skipped &&
                        (Boolean((n.lyric || "").trim()) || n.is_slur)
                    );
                    if (!hasLyricsBelow) return null;
                    return (
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={t("roll.ctx.regroupAria")}
                        data-tip={t("roll.slotCtx.regroupBelowTip")}
                        onClick={() => {
                          onRegroupNotesIntoSlot(slotMenu.tick, slotMenu.tick + span);
                          setSlotMenu(null);
                        }}
                      >
                        <IconSlotRegroup size={14} />
                      </button>
                    );
                  })()}
              </>
            )}
          </div>
        </div>
      )}

      {/* Right-Click Section Lane Context Micro Menu */}
      {sectionMenu && (
        <div
          ref={contextMenuRef}
          className="candidate-bubble ctx-menu-palette"
          style={{ left: sectionMenu.x, top: sectionMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          {sectionMenu.section ? (
            <>
              <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
                {onPlaySectionLoop && (
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("roll.secCtx.playAria")}
                    data-tip={t("roll.secCtx.playTip")}
                    onClick={() => {
                      if (sectionMenu.section) onPlaySectionLoop(sectionMenu.section);
                      setSectionMenu(null);
                    }}
                  >
                    <IconPlay size={13} />
                  </button>
                )}
                {onRenameSection && (
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("roll.secCtx.renameAria")}
                    data-tip={t("roll.secCtx.renameTip")}
                    onClick={() => {
                      const sec = sectionMenu.section;
                      if (sec) {
                        sectionInlineComposingRef.current = false;
                        const sx0 = Math.max(KEY_WIDTH + 4, tickToX(sec.start_tick));
                        const sx1 = Math.min(viewport.width - 12, tickToX(sec.end_tick));
                        setSectionInlineEdit({
                          sectionId: sec.id,
                          x: Math.max(8, Math.min(viewport.width - 136, sx0)),
                          y: RULER_H + 1,
                          width: Math.max(92, Math.min(180, sx1 - sx0)),
                          value: sec.label,
                        });
                      }
                      setSectionMenu(null);
                    }}
                  >
                    <IconPen size={13} />
                  </button>
                )}
                {onAddSlotInSection && (
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("roll.secCtx.addSlotAria")}
                    data-tip={t("roll.secCtx.addSlotTip")}
                    onClick={() => {
                      if (sectionMenu.section) onAddSlotInSection(sectionMenu.section.id);
                      setSectionMenu(null);
                    }}
                  >
                    <IconSlotAdd size={14} />
                  </button>
                )}
                {onSplitSectionAtTick && (
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("roll.secCtx.splitAria")}
                    disabled={
                      sectionMenu.tick <= sectionMenu.section.start_tick + 120 ||
                      sectionMenu.tick >= sectionMenu.section.end_tick - 120
                    }
                    data-tip={t("roll.secCtx.splitTip")}
                    onClick={() => {
                      if (sectionMenu.section) {
                        onSplitSectionAtTick(sectionMenu.section.id, sectionMenu.tick);
                      }
                      setSectionMenu(null);
                    }}
                  >
                    <IconSlotSlice size={14} />
                  </button>
                )}
                {onMergeSectionWithNext &&
                  (() => {
                    const orderedSecs = [...activeSections].sort(
                      (a, b) => a.start_tick - b.start_tick || a.index - b.index
                    );
                    const secIdx = orderedSecs.findIndex((s) => s.id === sectionMenu.section?.id);
                    const canMerge = secIdx >= 0 && secIdx < orderedSecs.length - 1;
                    return (
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={t("roll.secCtx.mergeAria")}
                        disabled={!canMerge}
                        data-tip={t("roll.secCtx.mergeTip")}
                        onClick={() => {
                          if (sectionMenu.section) {
                            onMergeSectionWithNext(sectionMenu.section.id);
                          }
                          setSectionMenu(null);
                        }}
                      >
                        <IconGlue size={14} />
                      </button>
                    );
                  })()}
                {onDeleteSection && (
                  <button
                    type="button"
                    className="icon-btn danger"
                    aria-label={t("roll.secCtx.deleteAria")}
                    disabled={activeSections.length <= 1}
                    data-tip={t("roll.secCtx.deleteTip")}
                    onClick={() => {
                      if (sectionMenu.section) onDeleteSection(sectionMenu.section.id);
                      setSectionMenu(null);
                    }}
                  >
                    <IconTrash size={14} />
                  </button>
                )}
              </div>
              {onChangeSectionColor && (
                <div className="ctx-color-row">
                  {SECTION_COLORS.map((color) => {
                    const active =
                      sectionMenu.section?.color?.toLowerCase() === color.toLowerCase();
                    return (
                      <button
                        key={color}
                        type="button"
                        className={`ctx-color-dot ${active ? "active" : ""}`}
                        style={{ backgroundColor: color }}
                        aria-label={t("roll.secCtx.colorAria", { color })}
                        data-tip={t("roll.secCtx.colorTip")}
                        onClick={() => {
                          if (sectionMenu.section) {
                            onChangeSectionColor(sectionMenu.section.id, color);
                          }
                          setSectionMenu(null);
                        }}
                      />
                    );
                  })}
                </div>
              )}
            </>
          ) : (
            <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
              {onCreateSectionAtRange && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.secCtx.newAria")}
                  data-tip={t("roll.secCtx.newTip")}
                  onClick={() => {
                    const orderedSecs = [...activeSections].sort(
                      (a, b) => a.start_tick - b.start_tick || a.index - b.index
                    );
                    const nextSec = orderedSecs.find((s) => s.start_tick > sectionMenu.tick);
                    const defaultSpan = Math.max(gridTicks * 8, 1920);
                    const endTick = nextSec
                      ? Math.max(sectionMenu.tick + 960, nextSec.start_tick)
                      : sectionMenu.tick + defaultSpan;
                    onCreateSectionAtRange(sectionMenu.tick, endTick);
                    setSectionMenu(null);
                  }}
                >
                  <IconPlus size={14} />
                </button>
              )}
              {onAutoDetectStructure && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t("roll.secCtx.autoStructureAria")}
                  data-tip={t("roll.secCtx.autoStructureTip")}
                  onClick={() => {
                    onAutoDetectStructure();
                    setSectionMenu(null);
                  }}
                >
                  <IconAutoStructure size={14} />
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {/* Section Lane Double-Click Inline Rename Editor */}
      {sectionInlineEdit && (
        <input
          className="section-rename-input"
          autoFocus
          style={{
            position: "absolute",
            left: sectionInlineEdit.x,
            top: sectionInlineEdit.y,
            width: sectionInlineEdit.width,
            height: SECTION_H - 2,
            zIndex: 35,
          }}
          value={sectionInlineEdit.value}
          onChange={(e) =>
            setSectionInlineEdit((prev) => (prev ? { ...prev, value: e.target.value } : null))
          }
          onCompositionStart={() => {
            sectionInlineComposingRef.current = true;
          }}
          onCompositionEnd={() => {
            sectionInlineComposingRef.current = false;
          }}
          onBlur={() => {
            const trimmed = sectionInlineEdit.value.trim();
            if (trimmed && onRenameSection) {
              onRenameSection(sectionInlineEdit.sectionId, trimmed);
            }
            setSectionInlineEdit(null);
          }}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.nativeEvent.isComposing || e.keyCode === 229 || sectionInlineComposingRef.current) {
              return;
            }
            if (e.key === "Enter") {
              const trimmed = sectionInlineEdit.value.trim();
              if (trimmed && onRenameSection) {
                onRenameSection(sectionInlineEdit.sectionId, trimmed);
              }
              setSectionInlineEdit(null);
            } else if (e.key === "Escape") {
              setSectionInlineEdit(null);
            }
          }}
        />
      )}

      {/* Right-Click Ruler Playback Range Micro Menu */}
      {rangeMenu && effectivePlayRange && (
        <div
          ref={contextMenuRef}
          className="candidate-bubble ctx-menu-palette"
          style={{ left: rangeMenu.x, top: rangeMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
            <button
              type="button"
              className="icon-btn danger"
              aria-label={t("roll.rangeCtx.clearAria")}
              data-tip={t("roll.rangeCtx.clearTip")}
              data-kbd={getShortcutBadge("transport.toggleRange")}
              onClick={() => {
                setRangeMenu(null);
                setPreviewRangeSynced(null);
                onClearPlayRange?.();
              }}
            >
              <IconWinClose size={13} />
            </button>
            {onToggleLoop && (
              <button
                type="button"
                className={`icon-btn ${loopEnabled ? "active" : ""}`}
                aria-label={t("roll.rangeCtx.loopAria")}
                data-tip={
                  loopEnabled ? t("roll.rangeCtx.loopOffTip") : t("roll.rangeCtx.loopOnTip")
                }
                data-kbd={getShortcutBadge("transport.toggleLoop")}
                onClick={() => {
                  onToggleLoop();
                  setRangeMenu(null);
                }}
              >
                <IconLoop size={14} />
              </button>
            )}
            <button
              type="button"
              className="icon-btn"
              aria-label={t("roll.rangeCtx.fitAria")}
              data-tip={t("roll.rangeCtx.fitTip")}
              onClick={() => {
                fitViewportToRange(rangeMenu.range);
                setRangeMenu(null);
              }}
            >
              <IconFocusTarget size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
