import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  alignSlotsApi,
  buildClipboardApi,
  bulkFillSlotsApi,
  cancelUpdateApi,
  cancelVoicebankDownloadApi,
  checkUpdatesApi,
  clearAutosaveApi,
  createNewProjectApi,
  detectStructureApi,
  downloadUpdateApi,
  downloadVoicebanksApi,
  exportProjectApi,
  fetchExpressionCurvesApi,
  fetchFormatsApi,
  getAudioComputeStatusApi,
  getAutosaveApi,
  getBuiltinSingerStatusApi,
  getPreferencesApi,
  getUpdateStatusApi,
  getVoicebankCatalogApi,
  hasNativeAiWindow,
  hasNativeNotepadWindow,
  importLocalDiffSingerApi,
  importProjectFile,
  isDesktopShell,
  loadUtauVoicebankApi,
  openProjectByPath,
  openUpdateReleaseApi,
  refreshVoicebankCatalogApi,
  renderBuiltinSingerWavApi,
  renderDiffSingerWavApi,
  renderDiffSingerWavWithMetaApi,
  renderUtauWavApi,
  saveAutosaveApi,
  saveNotepadSyncStateApi,
  savePreferencesApi,
  saveProjectCompanionNotepadApi,
  saveUtatanApi,
  triggerAiRetakeApi,
  triggerDownload,
  uninstallVoicebankApi,
  updateAudioComputeApi,
  type ImportLocalDiffSingerResponse,
  type NotepadSyncState,
} from "./api";
import { openNotepadSyncChannel, type NotepadSyncMessage } from "./notepadSync";
import { buildAiWsUrl, redoAiTransactionApi, revertAiTransactionApi } from "./aiApi";
import {
  openAiSyncChannel,
  type AiThemeState,
  type AiWindowSyncMessage,
  type AiWorkspaceContextHint,
} from "./aiSync";
import type {
  AiUiCommand,
  AiWsApplyTransactionMsg,
  AiWsRevertTransactionMsg,
  AiWsServerMessage,
  WorkspaceSelection,
} from "./aiTypes";
import {
  TempoTimeline,
  audioEngine,
  extractNotePreviewParams,
  hasActiveTrackParams,
  type BackingAudioMeta,
  type PreviewPrewarmItem,
  type SustainedPreviewParams,
} from "./audio/synth";
import {
  MAX_ROW_HEIGHT,
  MAX_ZOOM_X,
  MIN_ROW_HEIGHT,
  MIN_ZOOM_X,
  PianoRoll,
} from "./canvas/PianoRoll";
import { MIN_NOTE_TICKS, resolveMonophonicOverlap } from "./utils/noteOverlap";
import {
  applyLegatoToSelectedNotes,
  clearLyricsForSelectedNotes,
  clearSingleSlotLyrics,
  createSlotForRange,
  regroupNotesIntoSlot,
  setNotesAsSlur,
} from "./utils/slotRangeOps";
import {
  IconEraser,
  IconExpressionLanes,
  IconGlue,
  IconImport,
  IconPen,
  IconPitchAnchor,
  IconPitchPen,
  IconPitchWave,
  IconPointer,
  IconScissors,
  IconSlotSlice,
  IconSmoothBrush,
  IconSpotlight,
  IconTracks,
  IconWinClose,
} from "./components/Icons";
import { MicroHeader, type FlashKey } from "./components/MicroHeader";
import { NotepadDeck } from "./components/NotepadDeck";
import { StandaloneAiApp } from "./components/StandaloneAiApp";
import { SettingsModal } from "./components/SettingsModal";
import { SlotDeck } from "./components/SlotDeck";
import { StudioTooltip } from "./components/StudioTooltip";
import { TrackDock, type TrackVoiceSelection } from "./components/TrackDock";
import { isUpdateBusy, UpdateDialog } from "./components/UpdateDialog";
import {
  VoicebankHubModal,
  bankSupportsLanguage,
  hasActiveVoicebankDownloads,
  isDownloadActiveStatus,
  normalizeDownloadMap,
  type HubLangFilter,
} from "./components/VoicebankHubModal";
import {
  loadInitialUiLanguage,
  normalizeUiLanguage,
  setUiLanguage,
  t,
  useI18n,
  type UiLanguage,
} from "./i18n";
import {
  SHORTCUT_ACTIONS,
  eventToShortcutCombo,
  formatShortcutLabel,
  resolveKeymap,
  type ShortcutActionId,
  type ShortcutOverrides,
} from "./shortcuts";
import {
  DEFAULT_STUDIO_SETTINGS,
  ENGINE_META,
  SECTION_COLORS,
  THEME_PALETTES,
  TRACK_COLORS,
  getSupportedLyricLanguages,
  normalizeLanguageCode,
  resolveEffectiveNoteLanguage,
  type AiRetakeRegion,
  type AiWindowPrefs,
  type AudioComputeStatus,
  type AuditionMode,
  type BuiltinSingerStatus,
  type CurveChannelKey,
  type CurvePoint,
  type EditTool,
  type EditorState,
  type EngineType,
  type ExpressionCurvesResponse,
  type ExpressionLaneKey,
  type ExtendedFormatInfo,
  type InstalledDiffSingerBank,
  type KanaProject,
  type LoadedVoicebankInfo,
  type LyricLanguage,
  type MetronomeTimbre,
  type MoraUnit,
  type NoteItem,
  type NotepadPage,
  type PhonemeTimingOverride,
  type PhraseSlot,
  type RenderDeviceMode,
  type SectionItem,
  type StickyNotePrefs,
  type TempoPoint,
  type StructuredAlignmentReport,
  type StudioSettings,
  type ThemePresetId,
  type TrackItem,
  type TrackParams,
  type UpdateState,
  type VocalRulesConfig,
  type VoicebankCatalogState,
  type VoicePortraitInfo,
} from "./types";

const GRID_STEPS = [480, 240, 120, 60, 0];
const MAX_HISTORY = 60;
const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
const SETTINGS_STORAGE_KEY = "utatan_settings_v1";
const STICKY_STORAGE_KEY = "utatan_sticky_note_v1";
const CURVE_LANES_STORAGE_KEY = "utatan_curve_lanes_v1";
const EXPR_DRAWER_HEIGHT_STORAGE_KEY = "utatan_expr_drawer_h_v1";
const MAX_EXPR_CURVE_NOTES = 180;
const EXPR_PREVIEW_WINDOW_NOTES = 32;
const EXPR_PREVIEW_MAX_EXPANDED_NOTES = 44;
const CURVE_TOOLS = new Set<EditTool>([
  "pitch_pen",
  "pitch_anchor",
  "pitch_smooth",
  "pitch_eraser",
]);
const VALID_EXPRESSION_LANES = new Set<ExpressionLaneKey>([
  "pitch_dev",
  "pitch_abs",
  "vibrato_depth",
  "vibrato_rate",
  "expr",
  "dynamics",
  "tension",
  "breathiness",
  "voicing",
  "gender",
  "velocity",
  "growl",
  "timbre_morph",
  "note_velocity",
]);
const BACKING_AUDIO_EXTS = new Set([".wav", ".mp3", ".ogg", ".flac", ".m4a"]);
const WINDOW_RESIZE_EDGES = [
  "top",
  "bottom",
  "left",
  "right",
  "top-left",
  "top-right",
  "bottom-left",
  "bottom-right",
] as const;

type HistoryEntry =
  | { kind: "track"; trackId: string; snapshot: TrackItem; paramsOnly?: boolean }
  | { kind: "backing_offset"; prevMs: number; nextMs: number }
  | {
      kind: "ai_transaction";
      txId: string;
      title: string;
      beforeProject: KanaProject;
      afterProject: KanaProject;
    };

function sanitizeCurveLanes(raw: unknown): ExpressionLaneKey[] {
  if (!Array.isArray(raw)) return ["pitch_dev"];
  const out: ExpressionLaneKey[] = [];
  for (const item of raw) {
    if (
      typeof item === "string" &&
      VALID_EXPRESSION_LANES.has(item as ExpressionLaneKey) &&
      !out.includes(item as ExpressionLaneKey)
    ) {
      out.push(item as ExpressionLaneKey);
      if (out.length >= 3) break;
    }
  }
  return out.length > 0 ? out : ["pitch_dev"];
}

function loadPersistedCurveLanes(): ExpressionLaneKey[] {
  try {
    const raw = window.localStorage.getItem(CURVE_LANES_STORAGE_KEY);
    if (!raw) return ["pitch_dev"];
    return sanitizeCurveLanes(JSON.parse(raw));
  } catch {
    return ["pitch_dev"];
  }
}

function loadPersistedExprDrawerHeight(): number {
  try {
    const raw = window.localStorage.getItem(EXPR_DRAWER_HEIGHT_STORAGE_KEY);
    if (!raw) return 172;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.max(120, Math.min(360, Math.round(n))) : 172;
  } catch {
    return 172;
  }
}

function ensureTrackParams(raw?: TrackParams | null): TrackParams {
  return {
    pitch_mode: raw?.pitch_mode === "absolute" ? "absolute" : "offset",
    pitch_points: Array.isArray(raw?.pitch_points)
      ? raw.pitch_points.map((p) => ({ ...p }))
      : [],
    curves:
      raw?.curves && typeof raw.curves === "object"
        ? Object.fromEntries(
            Object.entries(raw.curves).map(([k, v]) => [
              k,
              Array.isArray(v) ? v.map((pt) => ({ ...pt })) : [],
            ])
          )
        : {},
    morph_target_speaker: raw?.morph_target_speaker ?? null,
    phoneme_overrides:
      raw?.phoneme_overrides && typeof raw.phoneme_overrides === "object"
        ? Object.fromEntries(
            Object.entries(raw.phoneme_overrides).map(([k, v]) => [k, { ...v }])
          )
        : {},
    retake_regions: Array.isArray(raw?.retake_regions)
      ? raw.retake_regions.map((r) => ({ ...r }))
      : [],
    active_seed:
      typeof raw?.active_seed === "number" && Number.isFinite(raw.active_seed)
        ? Math.max(0, Math.round(raw.active_seed))
        : 0,
  };
}

/**
 * Select a fast local viewport window (<= 32 notes and <= 14s span, < 1.5s inference)
 * around focusTick, snapping cleanly to natural rest boundaries (>= 80ms) and stopping
 * before huge instrumental breaks (> 4s) so AI pitch curves stay responsive across
 * multi-minute songs without starving infer_lock.
 */
function selectPhraseBoundedNotesAroundTick(
  notes: NoteItem[],
  focusTick: number,
  tempos: TempoPoint[],
  ticksPerBeat: number,
  targetCount = EXPR_PREVIEW_WINDOW_NOTES,
  maxExpanded = EXPR_PREVIEW_MAX_EXPANDED_NOTES
): NoteItem[] {
  const active = notes
    .filter((n) => !n.is_skipped && n.length > 0)
    .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
  if (active.length === 0) return [];

  const timeline = new TempoTimeline(tempos, ticksPerBeat);
  const totalStartSec = timeline.tickToSec(active[0].start_pos);
  const totalEndSec = timeline.tickToSec(
    active[active.length - 1].start_pos + active[active.length - 1].length
  );
  if (active.length <= targetCount && totalEndSec - totalStartSec <= 16.0) {
    return active;
  }

  let pivot = 0;
  let bestDist = Infinity;
  for (let i = 0; i < active.length; i++) {
    const mid = active[i].start_pos + active[i].length * 0.5;
    const dist = Math.abs(mid - focusTick);
    if (dist < bestDist) {
      bestDist = dist;
      pivot = i;
    }
  }

  const MIN_REST_SEC = 0.08;
  const MAX_BRIDGE_REST_SEC = 4.0;
  const MAX_SPAN_SEC = 14.0;
  const MAX_SNAP_SPAN_SEC = 16.0;

  let start = pivot;
  let end = pivot + 1;

  // Expand symmetrically from pivot while respecting note budget, 14s span, and huge silent breaks
  while (end - start < targetCount) {
    const curStartSec = timeline.tickToSec(active[start].start_pos);
    const curEndSec = timeline.tickToSec(
      active[end - 1].start_pos + active[end - 1].length
    );

    let canLeft = start > 0;
    let leftDist = Infinity;
    if (canLeft) {
      const prev = active[start - 1];
      const prevStartSec = timeline.tickToSec(prev.start_pos);
      const prevEndSec = timeline.tickToSec(prev.start_pos + prev.length);
      const gap = Math.max(0, curStartSec - prevEndSec);
      if (
        curEndSec - prevStartSec > MAX_SPAN_SEC ||
        (gap > MAX_BRIDGE_REST_SEC && end - start >= 4)
      ) {
        canLeft = false;
      } else {
        leftDist = Math.abs(prev.start_pos + prev.length * 0.5 - focusTick);
      }
    }

    let canRight = end < active.length;
    let rightDist = Infinity;
    if (canRight) {
      const next = active[end];
      const nextStartSec = timeline.tickToSec(next.start_pos);
      const nextEndSec = timeline.tickToSec(next.start_pos + next.length);
      const gap = Math.max(0, nextStartSec - curEndSec);
      if (
        nextEndSec - curStartSec > MAX_SPAN_SEC ||
        (gap > MAX_BRIDGE_REST_SEC && end - start >= 4)
      ) {
        canRight = false;
      } else {
        rightDist = Math.abs(next.start_pos + next.length * 0.5 - focusTick);
      }
    }

    if (!canLeft && !canRight) break;
    if (canLeft && (!canRight || leftDist <= rightDist)) {
      start--;
    } else {
      end++;
    }
  }

  // Snap boundaries outward to nearest natural rest (>= 80ms) without exceeding hard caps
  while (start > 0 && end - start < maxExpanded) {
    const prevEnd = timeline.tickToSec(active[start - 1].start_pos + active[start - 1].length);
    const curStart = timeline.tickToSec(active[start].start_pos);
    if (curStart - prevEnd >= MIN_REST_SEC) break;
    const candSpan =
      timeline.tickToSec(active[end - 1].start_pos + active[end - 1].length) -
      timeline.tickToSec(active[start - 1].start_pos);
    if (candSpan > MAX_SNAP_SPAN_SEC) break;
    start--;
  }
  while (end < active.length && end - start < maxExpanded) {
    const curEnd = timeline.tickToSec(active[end - 1].start_pos + active[end - 1].length);
    const nextStart = timeline.tickToSec(active[end].start_pos);
    if (nextStart - curEnd >= MIN_REST_SEC) break;
    const candSpan =
      timeline.tickToSec(active[end].start_pos + active[end].length) -
      timeline.tickToSec(active[start].start_pos);
    if (candSpan > MAX_SNAP_SPAN_SEC) break;
    end++;
  }

  return active.slice(start, end);
}

/**
 * Extract ONLY the Stage 1-2 AI baseline-affecting subset of TrackParams (phoneme timing,
 * expr, timbre_morph, retake_regions, active_seed) and return a stable signature.
 * Pure post-stage edits (pitch_dev, pitch_abs, pitch_points, vibrato, dynamics, growl,
 * tension, breathiness, voicing, gender, velocity) are rendered live at 60fps in the
 * frontend and must NOT re-trigger backend /api/audio/expression-curves inference.
 */
function extractBaselineStageParams(raw: TrackParams | null | undefined): {
  params: TrackParams | null;
  sig: string;
} {
  if (!raw) return { params: null, sig: "" };
  const curves: Partial<Record<CurveChannelKey, CurvePoint[]>> = {};
  const exprPts = raw.curves?.expr;
  if (Array.isArray(exprPts) && exprPts.some((p) => Math.abs(p.value - 1.0) > 1e-4)) {
    curves.expr = exprPts;
  }
  const morphPts = raw.curves?.timbre_morph;
  const hasMorph =
    Boolean(raw.morph_target_speaker) &&
    Array.isArray(morphPts) &&
    morphPts.some((p) => p.value > 1e-4);
  if (hasMorph && morphPts) {
    curves.timbre_morph = morphPts;
  }

  const ovKeys = Object.keys(raw.phoneme_overrides || {}).sort();
  const phoneme_overrides: Record<string, PhonemeTimingOverride> = {};
  for (const k of ovKeys) {
    const ov = raw.phoneme_overrides[k];
    if (ov && (Math.abs(ov.consonant_scale - 1.0) > 1e-4 || Math.abs(ov.vowel_offset_ms) > 1e-3)) {
      phoneme_overrides[k] = ov;
    }
  }
  const retake_regions = Array.isArray(raw.retake_regions) ? raw.retake_regions : [];
  const active_seed = typeof raw.active_seed === "number" && raw.active_seed > 0 ? Math.round(raw.active_seed) : 0;

  if (
    !curves.expr &&
    !curves.timbre_morph &&
    Object.keys(phoneme_overrides).length === 0 &&
    retake_regions.length === 0 &&
    active_seed === 0
  ) {
    return { params: null, sig: "" };
  }

  const baselineParams: TrackParams = {
    pitch_mode: "offset",
    pitch_points: [],
    curves,
    morph_target_speaker: hasMorph ? (raw.morph_target_speaker ?? null) : null,
    phoneme_overrides,
    retake_regions,
    active_seed,
  };
  const sig = JSON.stringify({
    s: active_seed,
    m: baselineParams.morph_target_speaker || "",
    e: curves.expr?.map((p) => [p.tick, Math.round(p.value * 1000)]) ?? [],
    tm: curves.timbre_morph?.map((p) => [p.tick, Math.round(p.value * 1000)]) ?? [],
    ov: Object.keys(phoneme_overrides).map((k) => {
      const o = phoneme_overrides[k];
      return [k, Math.round(o.consonant_scale * 1000), Math.round(o.vowel_offset_ms * 10)];
    }),
    rt: retake_regions.map((r) => [r.start_tick, r.end_tick, r.target, r.seed, r.take_index]),
  });
  return { params: baselineParams, sig };
}

function selectNotesWithinBudget(
  notes: NoteItem[],
  maxCount: number,
  focusStartTick?: number,
  focusEndTick?: number
): NoteItem[] {
  const active = notes
    .filter((n) => !n.is_skipped && n.length > 0)
    .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
  if (active.length <= maxCount) return active;

  const targetMid =
    typeof focusStartTick === "number" && typeof focusEndTick === "number"
      ? (focusStartTick + focusEndTick) * 0.5
      : typeof focusStartTick === "number"
        ? focusStartTick
        : 0;
  let pivot = 0;
  let bestDist = Infinity;
  for (let i = 0; i < active.length; i++) {
    const mid = active[i].start_pos + active[i].length * 0.5;
    const dist = Math.abs(mid - targetMid);
    if (dist < bestDist) {
      bestDist = dist;
      pivot = i;
    }
  }
  const half = Math.floor(maxCount / 2);
  let start = Math.max(0, pivot - half);
  if (start + maxCount > active.length) {
    start = Math.max(0, active.length - maxCount);
  }
  return active.slice(start, start + maxCount);
}

function isBackingAudioFile(filename: string): boolean {
  const dot = filename.lastIndexOf(".");
  if (dot < 0) return false;
  return BACKING_AUDIO_EXTS.has(filename.slice(dot).toLowerCase());
}

function normalizeLyricLanguage(raw: unknown): LyricLanguage {
  if (raw === "zh" || raw === "en" || raw === "ja") return raw;
  const norm = typeof raw === "string" ? normalizeLanguageCode(raw) : "ja";
  if (norm === "zh" || norm === "en") return norm;
  return "ja";
}

function defaultPreviewVowel(lang: LyricLanguage): string {
  if (lang === "zh") return "啊";
  if (lang === "en") return "ah";
  return "あ";
}

function makePitchTemplateNote(
  pitch: number,
  lang: LyricLanguage | null = null,
  lyric = ""
): NoteItem {
  return {
    id: "__sustain_pitch__",
    start_pos: 0,
    length: 960,
    key_number: pitch,
    velocity: 96,
    lyric,
    phoneme: null,
    custom_lyric: null,
    custom_phoneme: null,
    lyric_language: lang,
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
    original_length: 960,
  };
}

function materializeTrackNotesWithEffectiveLang(
  track: TrackItem,
  projectLang: LyricLanguage
): NoteItem[] {
  const slotLangById = new Map<string, LyricLanguage | null | undefined>();
  for (const sl of track.slots) {
    if (sl.lyric_language) {
      slotLangById.set(sl.id, sl.lyric_language);
    }
  }
  return track.notes.map((n) => {
    const effLang = resolveEffectiveNoteLanguage(
      n,
      slotLangById,
      track.lyric_language,
      projectLang
    );
    return n.lyric_language === effLang ? n : { ...n, lyric_language: effLang };
  });
}

function resolveNoteEffectiveLanguageInTrack(
  note: NoteItem,
  track: TrackItem | null | undefined,
  projectLang: LyricLanguage
): LyricLanguage {
  let slotLang: LyricLanguage | null | undefined = null;
  if (note.slot_id && track) {
    const sl = track.slots.find((s) => s.id === note.slot_id);
    slotLang = sl?.lyric_language ?? null;
  }
  return resolveEffectiveNoteLanguage(
    note,
    note.slot_id ? { [note.slot_id]: slotLang } : null,
    track?.lyric_language,
    projectLang
  );
}

/** Deterministic negative virtual singer ID for DiffSinger tracks so chunkCache keys never collide with VOICEVOX IDs. */
function diffsingerVirtualId(bankId: string, speaker: string | null, lang: LyricLanguage): number {
  const sig = `ds:${bankId}:${speaker ?? ""}:${lang}`;
  let h = 2166136261;
  for (let i = 0; i < sig.length; i++) {
    h ^= sig.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return -100000 - ((h >>> 0) % 800000000);
}

function extractCatalogState(
  res: (ImportLocalDiffSingerResponse & Partial<VoicebankCatalogState>) | null | undefined
): VoicebankCatalogState | null {
  if (!res || typeof res !== "object") return null;
  if (res.catalog && typeof res.catalog === "object" && !Array.isArray(res.catalog)) {
    return res.catalog as VoicebankCatalogState;
  }
  if (res.state && typeof res.state === "object") {
    return res.state;
  }
  if (Array.isArray(res.installed_banks) && Array.isArray(res.catalog)) {
    return res as VoicebankCatalogState;
  }
  return null;
}

type ResolvedTrackVoice =
  | {
      kind: "diffsinger";
      bankId: string;
      speaker: string | null;
      language: LyricLanguage;
    }
  | { kind: "voicevox"; singerId: number }
  | { kind: "utau"; voicebankId: string }
  | { kind: "fallback" };

function normalizeStickyNotePrefs(raw: unknown): StickyNotePrefs | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  if (
    typeof r.x !== "number" ||
    !Number.isFinite(r.x) ||
    typeof r.y !== "number" ||
    !Number.isFinite(r.y) ||
    typeof r.width !== "number" ||
    !Number.isFinite(r.width) ||
    typeof r.height !== "number" ||
    !Number.isFinite(r.height)
  ) {
    return null;
  }
  const out: StickyNotePrefs = {
    x: Math.round(r.x),
    y: Math.round(r.y),
    width: Math.round(r.width),
    height: Math.round(r.height),
    collapsed: typeof r.collapsed === "boolean" ? r.collapsed : false,
    translucent: typeof r.translucent === "boolean" ? r.translucent : false,
    onTop: typeof r.onTop === "boolean" ? r.onTop : true,
  };
  if (typeof r.fontSize === "number" && Number.isFinite(r.fontSize)) {
    out.fontSize = Math.max(10, Math.min(28, Math.round(r.fontSize)));
  }
  return out;
}

function normalizeStudioSettings(raw: unknown): StudioSettings {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return {
      ...DEFAULT_STUDIO_SETTINGS,
      uiLanguage: loadInitialUiLanguage(),
      shortcutOverrides: {},
    };
  }
  const parsed = raw as Record<string, unknown>;
  const uiLanguage: UiLanguage =
    normalizeUiLanguage(parsed.uiLanguage) ?? loadInitialUiLanguage();
  const rawMode = typeof parsed.auditionMode === "string" ? parsed.auditionMode : "";
  // Smoothly migrate legacy synth modes ("hybrid" | "vocal" | "piano" | "voicevox") to "ai"
  const migratedMode: AuditionMode =
    rawMode === "diffsinger"
      ? "diffsinger"
      : rawMode === "utau"
        ? "utau"
        : "ai";

  const diffsingerBankId =
    typeof parsed.diffsingerBankId === "string" && parsed.diffsingerBankId.trim()
      ? parsed.diffsingerBankId.trim()
      : null;
  const diffsingerSpeaker =
    typeof parsed.diffsingerSpeaker === "string" && parsed.diffsingerSpeaker.trim()
      ? parsed.diffsingerSpeaker.trim()
      : null;

  const theme: ThemePresetId =
    typeof parsed.theme === "string" && parsed.theme in THEME_PALETTES
      ? (parsed.theme as ThemePresetId)
      : DEFAULT_STUDIO_SETTINGS.theme;

  const accentMode: "engine" | "custom" =
    parsed.accentMode === "custom" || parsed.accentMode === "engine"
      ? parsed.accentMode
      : DEFAULT_STUDIO_SETTINGS.accentMode;

  const customAccent =
    typeof parsed.customAccent === "string" && /^#[0-9a-fA-F]{6}$/.test(parsed.customAccent.trim())
      ? parsed.customAccent.trim()
      : DEFAULT_STUDIO_SETTINGS.customAccent;

  const numInRange = (val: unknown, min: number, max: number, fallback: number): number =>
    typeof val === "number" && Number.isFinite(val) ? Math.max(min, Math.min(max, val)) : fallback;

  const rawShortcuts = parsed.shortcutOverrides;
  const shortcutOverrides: ShortcutOverrides = {};
  if (rawShortcuts && typeof rawShortcuts === "object" && !Array.isArray(rawShortcuts)) {
    for (const [k, v] of Object.entries(rawShortcuts as Record<string, unknown>)) {
      if (typeof v === "string") {
        (shortcutOverrides as Record<string, string>)[k] = v;
      }
    }
  }

  return {
    uiLanguage,
    theme,
    accentMode,
    customAccent,
    gridOpacity: numInRange(parsed.gridOpacity, 0.5, 1.8, DEFAULT_STUDIO_SETTINGS.gridOpacity),
    spotlightDim: numInRange(parsed.spotlightDim, 0.18, 0.78, DEFAULT_STUDIO_SETTINGS.spotlightDim),
    noteRadius: numInRange(parsed.noteRadius, 2, 8, DEFAULT_STUDIO_SETTINGS.noteRadius),
    showTooltips:
      typeof parsed.showTooltips === "boolean"
        ? parsed.showTooltips
        : DEFAULT_STUDIO_SETTINGS.showTooltips,
    showVoicePortrait:
      typeof parsed.showVoicePortrait === "boolean"
        ? parsed.showVoicePortrait
        : DEFAULT_STUDIO_SETTINGS.showVoicePortrait,
    voicePortraitOpacity: numInRange(
      parsed.voicePortraitOpacity,
      0.15,
      1.0,
      DEFAULT_STUDIO_SETTINGS.voicePortraitOpacity
    ),
    auditionMode: migratedMode,
    backingVolume: numInRange(parsed.backingVolume, 0, 1, DEFAULT_STUDIO_SETTINGS.backingVolume),
    backingWaveHeight: Math.round(
      numInRange(parsed.backingWaveHeight, 28, 160, DEFAULT_STUDIO_SETTINGS.backingWaveHeight)
    ),
    metronomeVolume: numInRange(
      parsed.metronomeVolume,
      0,
      1.5,
      DEFAULT_STUDIO_SETTINGS.metronomeVolume
    ),
    metronomeTimbre: (
      parsed.metronomeTimbre === "woodblock" ||
      parsed.metronomeTimbre === "click" ||
      parsed.metronomeTimbre === "stick" ||
      parsed.metronomeTimbre === "sine"
        ? parsed.metronomeTimbre
        : DEFAULT_STUDIO_SETTINGS.metronomeTimbre
    ) as MetronomeTimbre,
    metronomeAccent:
      typeof parsed.metronomeAccent === "boolean"
        ? parsed.metronomeAccent
        : DEFAULT_STUDIO_SETTINGS.metronomeAccent,
    aiSingerId:
      typeof parsed.aiSingerId === "number" && Number.isFinite(parsed.aiSingerId)
        ? Math.round(parsed.aiSingerId)
        : DEFAULT_STUDIO_SETTINGS.aiSingerId,
    diffsingerBankId,
    diffsingerSpeaker,
    renderDevice:
      parsed.renderDevice === "auto" ||
      parsed.renderDevice === "gpu" ||
      parsed.renderDevice === "cpu"
        ? parsed.renderDevice
        : DEFAULT_STUDIO_SETTINGS.renderDevice,
    renderCpuThreads: Math.round(
      numInRange(parsed.renderCpuThreads, 0, 32, DEFAULT_STUDIO_SETTINGS.renderCpuThreads)
    ),
    autoCheckUpdates:
      typeof parsed.autoCheckUpdates === "boolean"
        ? parsed.autoCheckUpdates
        : DEFAULT_STUDIO_SETTINGS.autoCheckUpdates,
    useUpdateMirrors:
      typeof parsed.useUpdateMirrors === "boolean"
        ? parsed.useUpdateMirrors
        : DEFAULT_STUDIO_SETTINGS.useUpdateMirrors,
    ignoredUpdateVersion:
      typeof parsed.ignoredUpdateVersion === "string" && parsed.ignoredUpdateVersion.trim()
        ? parsed.ignoredUpdateVersion.trim()
        : null,
    shortcutOverrides,
    stickyNote: normalizeStickyNotePrefs(parsed.stickyNote),
    aiWindow: normalizeStickyNotePrefs(parsed.aiWindow),
  };
}

function loadPersistedSettings(): StudioSettings {
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    const parsedObj: Record<string, unknown> = raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
    if (
      parsedObj &&
      typeof parsedObj === "object" &&
      !Array.isArray(parsedObj) &&
      !parsedObj.stickyNote
    ) {
      const legacyStickyRaw = window.localStorage.getItem(STICKY_STORAGE_KEY);
      if (legacyStickyRaw) {
        try {
          parsedObj.stickyNote = JSON.parse(legacyStickyRaw);
        } catch {
          // Ignore malformed legacy sticky note payload
        }
      }
    }
    return normalizeStudioSettings(parsedObj);
  } catch {
    return {
      ...DEFAULT_STUDIO_SETTINGS,
      uiLanguage: loadInitialUiLanguage(),
      shortcutOverrides: {},
    };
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

function cloneProject(p: KanaProject): KanaProject {
  return JSON.parse(JSON.stringify(p)) as KanaProject;
}

function isExternalLocalProject(proj: KanaProject | null): boolean {
  if (!proj?.source_path) return false;
  const lower = proj.source_path.toLowerCase();
  return !lower.endsWith(".utatan") && !lower.endsWith(".kroll");
}

function makeCompanionNotepadKey(
  sourcePath: string,
  pages: NotepadPage[],
  activePageId: string
): string {
  return JSON.stringify({ source_path: sourcePath, pages, active_page_id: activePageId });
}

export const App: React.FC = () => {
  useI18n();
  const [project, setProject] = useState<KanaProject | null>(null);
  const [report, setReport] = useState<StructuredAlignmentReport | null>(null);
  const [activeSlotId, setActiveSlotId] = useState<string | null>(null);
  const [tool, setTool] = useState<EditTool>("select");
  const [gridTicks, setGridTicks] = useState<number>(240);
  const [zoomX, setZoomX] = useState<number>(1.0);
  const [rowHeight, setRowHeight] = useState<number>(23);
  const [metronome, setMetronome] = useState<boolean>(false);
  const [rangeEnabled, setRangeEnabled] = useState<boolean>(false);
  const rangeEnabledRef = useRef<boolean>(rangeEnabled);
  rangeEnabledRef.current = rangeEnabled;
  const [customRange, setCustomRange] = useState<{ start: number; end: number } | null>(null);
  const [loopEnabled, setLoopEnabled] = useState<boolean>(false);
  const [showPhonemes, setShowPhonemes] = useState<boolean>(true);
  const [showVelocity, setShowVelocity] = useState<boolean>(false);
  const [showPitchOverlay, setShowPitchOverlay] = useState<boolean>(false);
  const [activeCurveLanes, setActiveCurveLanes] = useState<ExpressionLaneKey[]>(() =>
    loadPersistedCurveLanes()
  );
  const [expressionDrawerHeight, setExpressionDrawerHeight] = useState<number>(() =>
    loadPersistedExprDrawerHeight()
  );
  const [expressionPreview, setExpressionPreview] = useState<ExpressionCurvesResponse | null>(null);
  const [exprFocusTick, setExprFocusTick] = useState<number>(0);
  const expressionPreviewRef = useRef<ExpressionCurvesResponse | null>(null);
  expressionPreviewRef.current = expressionPreview;
  const [isRetaking, setIsRetaking] = useState<boolean>(false);
  const [livePreviewParams, setLivePreviewParams] = useState<{
    trackId: string;
    params: TrackParams;
  } | null>(null);
  const [spotlight, setSpotlight] = useState<boolean>(false);
  const [deckOpen, setDeckOpen] = useState<boolean>(true);
  const [notepadOpen, setNotepadOpen] = useState<boolean>(false);
  const [aiChatOpen, setAiChatOpen] = useState<boolean>(false);
  const [activeNotepadPageId, setActiveNotepadPageId] = useState<string>("np_1");
  const [notepadLoadEpoch, setNotepadLoadEpoch] = useState<number>(0);
  const [trackDockOpen, setTrackDockOpen] = useState<boolean>(false);
  const [showGhostsGlobal, setShowGhostsGlobal] = useState<boolean>(true);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playheadTick, setPlayheadTick] = useState<number>(0);
  const [selectedNoteIds, setSelectedNoteIds] = useState<Set<string>>(new Set());
  const [hoveredMoraId, setHoveredMoraId] = useState<string | null>(null);
  const [hoveredDeckNoteId, setHoveredDeckNoteId] = useState<string | null>(null);
  const [hoveredNoteMoraId, setHoveredNoteMoraId] = useState<string | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState<boolean>(false);
  const [flash, setFlash] = useState<{ key: FlashKey; ok: boolean } | null>(null);
  const [toast, setToast] = useState<{
    kind: "error" | "ok" | "info";
    text: string;
    seq: number;
    action?: { label: string; onClick: () => void };
  } | null>(null);
  const [extendedFormats, setExtendedFormats] = useState<ExtendedFormatInfo[]>([]);
  const [openExtensions, setOpenExtensions] = useState<string[]>([
    ".mid", ".midi", ".vsqx", ".vsq", ".vpr", ".vprx", ".xvsq", ".ppsf",
    ".ccs", ".svp", ".s5p", ".tssln", ".tsmsln", ".ustx", ".ust",
    ".acep", ".acet", ".ace", ".ds", ".dspx", ".tlp", ".tlpx", ".vvproj",
    ".dv", ".sk", ".nn", ".svip", ".svip3", ".json", ".ufdata",
    ".musicxml", ".xml", ".mxl", ".utatan", ".kroll",
  ]);
  const [focusTickTrigger, setFocusTickTrigger] = useState<{
    tick?: number;
    pitch?: number;
    scrollX?: number;
    scrollY?: number;
    seq: number;
  } | null>(null);

  // Studio appearance, embedded AI voicebank, DiffSinger Voicebank Hub & GitHub auto-update state
  const [settings, setSettings] = useState<StudioSettings>(() => loadPersistedSettings());
  const [prefsHydrated, setPrefsHydrated] = useState<boolean>(false);
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [voicebankHubOpen, setVoicebankHubOpen] = useState<boolean>(false);
  const [voicebankHubInitLang, setVoicebankHubInitLang] = useState<HubLangFilter>("all");
  const [voicebankCatalog, setVoicebankCatalog] = useState<VoicebankCatalogState | null>(null);
  const [voicebankLoading, setVoicebankLoading] = useState<boolean>(false);
  const [voicebankRefreshing, setVoicebankRefreshing] = useState<boolean>(false);
  const [builtinStatus, setBuiltinStatus] = useState<BuiltinSingerStatus | null>(null);
  const [audioComputeStatus, setAudioComputeStatus] = useState<AudioComputeStatus | null>(null);
  const [computeSwitching, setComputeSwitching] = useState<boolean>(false);
  const [aiBusy, setAiBusy] = useState<boolean>(false);
  const [aiBusyLabel, setAiBusyLabel] = useState<string>("");
  const [updateState, setUpdateState] = useState<UpdateState | null>(null);
  const [updateDialogOpen, setUpdateDialogOpen] = useState<boolean>(false);
  const [newProjectConfirmOpen, setNewProjectConfirmOpen] = useState<boolean>(false);
  const [newProjectSaving, setNewProjectSaving] = useState<boolean>(false);
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);
  const [loadedUtau, setLoadedUtau] = useState<LoadedVoicebankInfo | null>(null);
  const [backingMeta, setBackingMeta] = useState<BackingAudioMeta | null>(null);
  const [backingOffsetMs, setBackingOffsetMs] = useState<number>(0);
  const [backingMuted, setBackingMuted] = useState<boolean>(false);
  const backingName = backingMeta?.name ?? null;
  const [windowMaximized, setWindowMaximized] = useState<boolean>(false);
  const [desktopShellReady, setDesktopShellReady] = useState<boolean>(() => isDesktopShell());
  const [nativeNotepadReady, setNativeNotepadReady] = useState<boolean>(() => hasNativeNotepadWindow());
  const [nativeAiReady, setNativeAiReady] = useState<boolean>(() => hasNativeAiWindow());
  const [aiHighlightNoteIds, setAiHighlightNoteIds] = useState<Set<string>>(new Set());

  const [undoStack, setUndoStack] = useState<HistoryEntry[]>([]);
  const [redoStack, setRedoStack] = useState<HistoryEntry[]>([]);
  const [hasCopiedNotes, setHasCopiedNotes] = useState<boolean>(false);
  const [focusSlotInputTrigger, setFocusSlotInputTrigger] = useState<{
    slotId: string;
    seq: number;
  } | null>(null);

  const copiedNotesRef = useRef<NoteItem[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const backingFileInputRef = useRef<HTMLInputElement | null>(null);
  const alignSeqRef = useRef<number>(0);
  const bgAlignSeqMapRef = useRef<Map<string, number>>(new Map());
  const projectLoadEpochRef = useRef<number>(0);
  const exprCurveSeqRef = useRef<number>(0);
  const exprCurveAbortRef = useRef<AbortController | null>(null);
  const retakeSeqRef = useRef<number>(0);
  const retakeAbortRef = useRef<AbortController | null>(null);
  const retakeSeedHistoryRef = useRef<Map<string, Map<number, number>>>(new Map());
  const playSeqRef = useRef<number>(0);
  const dragPreviewTimerRef = useRef<number | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const viewportRef = useRef<{ scrollX: number; scrollY: number }>({ scrollX: 0, scrollY: 0 });
  const autosaveReadyRef = useRef<boolean>(false);
  const prefsHydratedRef = useRef<boolean>(false);
  const backendPrefsReadyRef = useRef<boolean>(false);
  const lastSavedPrefsJsonRef = useRef<string | null>(null);
  const settingsRef = useRef<StudioSettings>(settings);
  settingsRef.current = settings;
  const backingOffsetMsRef = useRef<number>(backingOffsetMs);
  backingOffsetMsRef.current = backingOffsetMs;
  const notepadSenderIdRef = useRef<string>(
    `main_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
  );
  const notepadChannelRef = useRef<BroadcastChannel | null>(null);
  const notepadLoadEpochRef = useRef<number>(0);
  const notepadRevisionRef = useRef<number>(1);
  const notepadLastSyncKeyRef = useRef<string>("");
  const notepadMirrorTimerRef = useRef<number | null>(null);
  const notepadStateRef = useRef<NotepadSyncState | null>(null);
  const notepadSaveActionRef = useRef<() => void>(() => {});
  const notepadToggleInFlightRef = useRef<boolean>(false);
  const aiSenderIdRef = useRef<string>(
    `main_ai_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
  );
  const aiChannelRef = useRef<BroadcastChannel | null>(null);
  const aiToggleInFlightRef = useRef<boolean>(false);
  const aiWsRef = useRef<WebSocket | null>(null);
  const aiSyncEpochRef = useRef<number>(Date.now());
  const aiSyncRevisionRef = useRef<number>(1);
  const aiLastSyncedProjectRef = useRef<KanaProject | null>(null);
  const aiLastRemoteProjectRef = useRef<KanaProject | null>(null);
  const aiLocalRevertInFlightRef = useRef<Set<string>>(new Set());
  const aiHighlightTimerRef = useRef<number | null>(null);
  const aiThemeRef = useRef<AiThemeState | null>(null);
  const aiContextHintRef = useRef<AiWorkspaceContextHint | null>(null);
  const companionSaveTimerRef = useRef<number | null>(null);
  const lastSavedCompanionKeyRef = useRef<string>("");
  const projectRef = useRef<KanaProject | null>(project);
  projectRef.current = project;
  const activeNotepadPageIdRef = useRef<string>(activeNotepadPageId);
  activeNotepadPageIdRef.current = activeNotepadPageId;
  const prevDownloadsActiveRef = useRef<boolean>(false);
  const prevInstalledIdsRef = useRef<Set<string>>(new Set());
  const prevVocoderInstalledRef = useRef<boolean>(false);
  const missingBankNotifiedKeyRef = useRef<string>("");
  const missingVocoderToastRef = useRef<{ bankId: string; at: number } | null>(null);

  const showToast = useCallback(
    (
      text: string,
      kind: "error" | "ok" | "info" = "info",
      action?: { label: string; onClick: () => void }
    ) => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
      setToast((prev) => ({ kind, text, seq: (prev?.seq ?? 0) + 1, action }));
      toastTimerRef.current = window.setTimeout(
        () => setToast(null),
        action ? 7200 : kind === "error" ? 6500 : 3800
      );
    },
    []
  );

  const openVoicebankHub = useCallback((initialLang: HubLangFilter = "all") => {
    setVoicebankHubInitLang(initialLang);
    setVoicebankHubOpen(true);
    void getVoicebankCatalogApi()
      .then((st) => setVoicebankCatalog(st))
      .catch(() => {});
  }, []);

  const installedDiffSingers = useMemo<InstalledDiffSingerBank[]>(
    () => voicebankCatalog?.installed_banks ?? [],
    [voicebankCatalog?.installed_banks]
  );

  const installedDiffSingerMap = useMemo(() => {
    const map = new Map<string, InstalledDiffSingerBank>();
    for (const bank of installedDiffSingers) {
      map.set(bank.id, bank);
    }
    return map;
  }, [installedDiffSingers]);

  const findCompatibleDiffSinger = useCallback(
    (lang: LyricLanguage): InstalledDiffSingerBank | null =>
      installedDiffSingers.find(
        (b) => bankSupportsLanguage(b.languages, lang) && b.vocoder_ready !== false
      ) ??
      installedDiffSingers.find((b) => bankSupportsLanguage(b.languages, lang)) ??
      null,
    [installedDiffSingers]
  );

  const hasActiveDownloads = useMemo(
    () => hasActiveVoicebankDownloads(voicebankCatalog),
    [voicebankCatalog]
  );

  const isVocoderDownloading = useMemo(() => {
    if (!voicebankCatalog) return false;
    if (voicebankCatalog.vocoder && isDownloadActiveStatus(voicebankCatalog.vocoder.status)) {
      return true;
    }
    const dlMap = normalizeDownloadMap(voicebankCatalog);
    const vocTask = dlMap.get("pc_nsf_hifigan");
    if (vocTask && isDownloadActiveStatus(vocTask.status)) return true;
    return (
      Array.isArray(voicebankCatalog.queue) &&
      voicebankCatalog.queue.includes("pc_nsf_hifigan")
    );
  }, [voicebankCatalog]);

  const handleDownloadVoicebanks = useCallback(
    async (bankIds: string[]) => {
      if (bankIds.length === 0) return;
      try {
        const st = await downloadVoicebanksApi(bankIds, settingsRef.current.useUpdateMirrors);
        setVoicebankCatalog(st);
        prevDownloadsActiveRef.current = true;
        showToast(
          bankIds.length === 1 && bankIds[0] === "pc_nsf_hifigan"
            ? t("app.toast.vocoderDownloadStarted")
            : t("app.toast.voicebankQueued", { count: bankIds.length }),
          "info"
        );
      } catch (err) {
        showToast(
          t("app.toast.voicebankDownloadFailed", {
            error: err instanceof Error ? err.message : t("app.err.checkNetworkOrDisk"),
          }),
          "error"
        );
      }
    },
    [showToast]
  );

  const notifyMissingVocoder = useCallback(
    (
      bank: InstalledDiffSingerBank,
      opts?: { force?: boolean; reason?: "select" | "audition" }
    ) => {
      const now = Date.now();
      const force = Boolean(opts?.force);
      const last = missingVocoderToastRef.current;
      if (!force && last && last.bankId === bank.id && now - last.at < 10_000) {
        return;
      }
      missingVocoderToastRef.current = { bankId: bank.id, at: now };

      if (isVocoderDownloading) {
        showToast(
          opts?.reason === "audition"
            ? t("app.toast.vocoderDownloadingAudition", { name: bank.name })
            : t("app.toast.vocoderDownloadingSelect", { name: bank.name }),
          "info",
          {
            label: t("app.action.viewProgress"),
            onClick: () => openVoicebankHub("all"),
          }
        );
        return;
      }

      const text =
        opts?.reason === "audition"
          ? t("app.toast.vocoderMissingAudition", { name: bank.name })
          : t("app.toast.vocoderMissingSelect", { name: bank.name });
      showToast(text, "info", {
        label: t("app.action.downloadVocoderNow"),
        onClick: () => void handleDownloadVoicebanks(["pc_nsf_hifigan"]),
      });
    },
    [isVocoderDownloading, showToast, openVoicebankHub, handleDownloadVoicebanks]
  );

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

  // Hydrate persistent user preferences from backend (%LOCALAPPDATA%/Utatan/settings.json)
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await getPreferencesApi();
        if (cancelled) return;
        if (res.has_preferences && res.preferences && typeof res.preferences === "object") {
          const merged = normalizeStudioSettings(res.preferences);
          lastSavedPrefsJsonRef.current = JSON.stringify(merged);
          setSettings(merged);
        } else {
          const current = settingsRef.current;
          const currentJson = JSON.stringify(current);
          const defaultJson = JSON.stringify(DEFAULT_STUDIO_SETTINGS);
          if (currentJson !== defaultJson) {
            lastSavedPrefsJsonRef.current = currentJson;
            void savePreferencesApi(current).catch(() => {});
          } else {
            lastSavedPrefsJsonRef.current = defaultJson;
          }
        }
        backendPrefsReadyRef.current = true;
      } catch {
        // Backend preferences endpoint unavailable: keep localStorage fallback and NEVER overwrite disk settings.json
      } finally {
        if (!cancelled) {
          prefsHydratedRef.current = true;
          setPrefsHydrated(true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Persist user studio settings (localStorage fallback + 300ms debounced backend persistence)
  useEffect(() => {
    if (!prefsHydratedRef.current) return;
    try {
      window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
    } catch {
      // Ignore quota errors
    }
    if (!backendPrefsReadyRef.current) return;
    const serialized = JSON.stringify(settings);
    if (serialized === lastSavedPrefsJsonRef.current) return;
    const timer = window.setTimeout(() => {
      void savePreferencesApi(settings)
        .then(() => {
          lastSavedPrefsJsonRef.current = serialized;
        })
        .catch(() => {});
    }, 300);
    return () => window.clearTimeout(timer);
  }, [settings, prefsHydrated]);

  // Desktop frameless window maximized state tracker (hides 8-way resize edges when maximized)
  useEffect(() => {
    let cancelled = false;
    const syncWindowState = async () => {
      const desktopNow = isDesktopShell();
      const nativeNpNow = hasNativeNotepadWindow();
      const nativeAiNow = hasNativeAiWindow();
      if (!cancelled) {
        setDesktopShellReady(desktopNow);
        setNativeNotepadReady(nativeNpNow);
        setNativeAiReady(nativeAiNow);
      }
      if (nativeNpNow && typeof window.pywebview?.api?.is_notepad_open === "function") {
        try {
          const npOpen = await window.pywebview.api.is_notepad_open();
          if (!cancelled) setNotepadOpen(Boolean(npOpen));
        } catch {
          // Ignore transient query errors
        }
      }
      if (nativeAiNow && typeof window.pywebview?.api?.is_ai_open === "function") {
        try {
          const aiOpen = await window.pywebview.api.is_ai_open();
          if (!cancelled) setAiChatOpen(Boolean(aiOpen));
        } catch {
          // Ignore transient query errors
        }
      }
      if (!desktopNow) {
        if (!cancelled) setWindowMaximized(false);
        return;
      }
      const queryMax = window.pywebview?.api?.is_maximized;
      if (typeof queryMax === "function") {
        try {
          const maxed = await queryMax();
          if (!cancelled) setWindowMaximized(Boolean(maxed));
          return;
        } catch {
          // Fall back to screen availability heuristic
        }
      }
      const availW = window.screen?.availWidth ?? 0;
      const availH = window.screen?.availHeight ?? 0;
      const heuristicMax =
        availW > 0 &&
        availH > 0 &&
        window.outerWidth >= availW - 2 &&
        window.outerHeight >= availH - 2;
      if (!cancelled) setWindowMaximized(heuristicMax);
    };

    void syncWindowState();
    const onResizeOrReady = () => {
      void syncWindowState();
    };
    const onMaxEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean" && !cancelled) {
        setWindowMaximized(detail);
      } else {
        void syncWindowState();
      }
    };
    window.addEventListener("resize", onResizeOrReady);
    window.addEventListener("pywebviewready", onResizeOrReady);
    window.addEventListener("utatan:window-max-change", onMaxEvent);
    return () => {
      cancelled = true;
      window.removeEventListener("resize", onResizeOrReady);
      window.removeEventListener("pywebviewready", onResizeOrReady);
      window.removeEventListener("utatan:window-max-change", onMaxEvent);
    };
  }, []);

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

  const lastSyncedUiLangRef = useRef<UiLanguage | null>(null);
  const lastDesktopUiLangRef = useRef<UiLanguage | null>(null);

  // Keep global i18n, HTML lang, desktop shell, and dynamic backend payloads synchronized with settings.uiLanguage
  useEffect(() => {
    const nextLang = settings.uiLanguage;
    const prevLang = lastSyncedUiLangRef.current;
    const changed = prevLang !== null && prevLang !== nextLang;
    lastSyncedUiLangRef.current = nextLang;

    setUiLanguage(nextLang);
    if (isDesktopShell() && typeof window.pywebview?.api?.set_ui_language === "function") {
      lastDesktopUiLangRef.current = nextLang;
    }

    if (changed) {
      void getVoicebankCatalogApi()
        .then((st) => setVoicebankCatalog(st))
        .catch(() => {});
      void getBuiltinSingerStatusApi()
        .then((st) => setBuiltinStatus(st))
        .catch(() => {});
      void getUpdateStatusApi()
        .then((st) => setUpdateState(st))
        .catch(() => {});
      void getAudioComputeStatusApi()
        .then((st) => setAudioComputeStatus(st))
        .catch(() => {});
    }
  }, [settings.uiLanguage]);

  // Ensure desktop shell receives initial language once PyWebView bridge finishes attaching
  useEffect(() => {
    if (!desktopShellReady) return;
    const nextLang = settings.uiLanguage;
    if (lastDesktopUiLangRef.current === nextLang) return;
    if (typeof window.pywebview?.api?.set_ui_language === "function") {
      lastDesktopUiLangRef.current = nextLang;
      void window.pywebview.api.set_ui_language(nextLang).catch(() => {});
    }
  }, [desktopShellReady, settings.uiLanguage]);

  const bumpTrackAlignSeq = useCallback((trackId: string): number => {
    const next = (bgAlignSeqMapRef.current.get(trackId) ?? 0) + 1;
    bgAlignSeqMapRef.current.set(trackId, next);
    return next;
  }, []);

  const invalidateAllTrackAlignSeqs = useCallback(() => {
    projectLoadEpochRef.current += 1;
    alignSeqRef.current += 1;
    exprCurveSeqRef.current += 1;
    retakeSeqRef.current += 1;
    if (exprCurveAbortRef.current) {
      exprCurveAbortRef.current.abort();
      exprCurveAbortRef.current = null;
    }
    if (retakeAbortRef.current) {
      retakeAbortRef.current.abort();
      retakeAbortRef.current = null;
    }
    retakeSeedHistoryRef.current.clear();
    bgAlignSeqMapRef.current.clear();
  }, []);

  // Structured per-slot lyric alignment (strictly matched by project epoch, project_id & track seq to prevent stale overwrite)
  const runSlotAlignment = useCallback(
    async (
      track: TrackItem,
      rules: VocalRulesConfig,
      _trackIdx?: number,
      explicitProjectId?: string | null
    ) => {
      const loadEpoch = projectLoadEpochRef.current;
      const targetProjectId = explicitProjectId ?? projectRef.current?.project_id ?? null;
      const targetTrackId = track.id;
      const seq = ++alignSeqRef.current;
      const trackSeq = bumpTrackAlignSeq(targetTrackId);
      try {
        const res = await alignSlotsApi({
          notes: track.notes,
          sections: track.sections,
          slots: track.slots,
          rules,
        });
        if (
          loadEpoch !== projectLoadEpochRef.current ||
          seq !== alignSeqRef.current ||
          bgAlignSeqMapRef.current.get(targetTrackId) !== trackSeq
        ) {
          return;
        }
        setReport(res);
        setProject((prev) => {
          if (
            !prev ||
            (targetProjectId !== null && prev.project_id !== targetProjectId) ||
            loadEpoch !== projectLoadEpochRef.current ||
            bgAlignSeqMapRef.current.get(targetTrackId) !== trackSeq ||
            !prev.tracks.some((t) => t.id === targetTrackId)
          ) {
            return prev;
          }
          const nextTracks = prev.tracks.map((t) =>
            t.id === targetTrackId
              ? { ...t, notes: res.notes, sections: res.sections, slots: res.slots }
              : t
          );
          return { ...prev, tracks: nextTracks };
        });
      } catch {
        // Retain current state gracefully
      }
    },
    [bumpTrackAlignSeq]
  );

  const focusTrackNotes = useCallback((trk: TrackItem | undefined, savedState?: EditorState | null) => {
    if (savedState && typeof savedState.scroll_x === "number" && typeof savedState.scroll_y === "number") {
      setFocusTickTrigger((prev) => ({
        scrollX: savedState.scroll_x,
        scrollY: savedState.scroll_y,
        seq: (prev?.seq ?? 0) + 1,
      }));
      return;
    }
    if (!trk || trk.notes.length === 0) {
      setFocusTickTrigger((prev) => ({ tick: 0, pitch: 68, seq: (prev?.seq ?? 0) + 1 }));
      return;
    }
    const firstTick = Math.min(...trk.notes.map((n) => n.start_pos));
    const avgPitch = trk.notes.reduce((sum, n) => sum + n.key_number, 0) / trk.notes.length;
    setFocusTickTrigger((prev) => ({
      tick: firstTick,
      pitch: avgPitch,
      seq: (prev?.seq ?? 0) + 1,
    }));
  }, []);

  const flushCompanionNotepad = useCallback(
    (proj: KanaProject | null, activePageId: string, keepalive = false) => {
      if (companionSaveTimerRef.current !== null) {
        window.clearTimeout(companionSaveTimerRef.current);
        companionSaveTimerRef.current = null;
      }
      if (!proj || !isExternalLocalProject(proj) || !proj.source_path) return;
      const pages =
        Array.isArray(proj.notepad_pages) && proj.notepad_pages.length > 0
          ? proj.notepad_pages
          : [{ id: "np_1", title: "01", content: "" }];
      const activeId = pages.some((p) => p.id === activePageId) ? activePageId : pages[0].id;
      const key = makeCompanionNotepadKey(proj.source_path, pages, activeId);
      if (key === lastSavedCompanionKeyRef.current) return;
      lastSavedCompanionKeyRef.current = key;
      void saveProjectCompanionNotepadApi(
        {
          source_path: proj.source_path,
          pages,
          active_page_id: activeId,
        },
        { keepalive }
      ).catch(() => {});
    },
    []
  );

  const applyLoadedProject = useCallback(
    async (proj: KanaProject, showImportFlash = false, restoreEditorState = false) => {
      // Invalidate all in-flight foreground & background alignment requests from the outgoing project
      invalidateAllTrackAlignSeqs();

      // Flush any pending notepad edits belonging to the outgoing external project before switching
      flushCompanionNotepad(projectRef.current, activeNotepadPageIdRef.current);
      if (notepadMirrorTimerRef.current !== null) {
        window.clearTimeout(notepadMirrorTimerRef.current);
        notepadMirrorTimerRef.current = null;
      }

      audioEngine.stop();
      setIsPlaying(false);
      setIsSynthesizing(false);
      setLivePreviewParams(null);
      setExpressionPreview(null);
      setIsRetaking(false);
      const safeIdx =
        proj.tracks.length > 0
          ? Math.max(0, Math.min(proj.active_track_index ?? 0, proj.tracks.length - 1))
          : 0;
      const normalizedTracks = proj.tracks.map((t, i) => ({
        ...t,
        index: i,
        volume: typeof t.volume === "number" ? t.volume : 1.0,
        color: t.color || TRACK_COLORS[i % TRACK_COLORS.length],
        show_ghost: t.show_ghost !== false,
      }));
      const normalizedPages: NotepadPage[] =
        Array.isArray(proj.notepad_pages) && proj.notepad_pages.length > 0
          ? proj.notepad_pages
          : [{ id: "np_1", title: "01", content: "" }];
      const savedActiveNotepadId = proj.editor_state?.active_notepad_page_id;
      const initialActiveNotepadId =
        savedActiveNotepadId && normalizedPages.some((p) => p.id === savedActiveNotepadId)
          ? savedActiveNotepadId
          : normalizedPages[0].id;
      const normalizedRules: VocalRulesConfig = {
        ...proj.rules,
        lyric_language: normalizeLyricLanguage(
          (restoreEditorState ? proj.editor_state?.lyric_language : undefined) ??
            proj.rules?.lyric_language ??
            "ja"
        ),
      };
      const normalizedProj: KanaProject = {
        ...proj,
        rules: normalizedRules,
        tracks: normalizedTracks,
        active_track_index: safeIdx,
        notepad_pages: normalizedPages,
      };

      // Record baseline key for newly loaded external file so loading does not echo a redundant write
      if (isExternalLocalProject(normalizedProj) && normalizedProj.source_path) {
        lastSavedCompanionKeyRef.current = makeCompanionNotepadKey(
          normalizedProj.source_path,
          normalizedPages,
          initialActiveNotepadId
        );
      } else {
        lastSavedCompanionKeyRef.current = "";
      }

      // Advance monotonic millisecond-backed load_epoch (survives main-window reloads without resetting below server epoch)
      const nextEpoch = Math.max(notepadLoadEpochRef.current + 1, Date.now());
      notepadLoadEpochRef.current = nextEpoch;
      notepadRevisionRef.current = 1;
      aiSyncEpochRef.current = Math.max(aiSyncEpochRef.current + 1, nextEpoch);
      aiSyncRevisionRef.current = 1;
      aiLastSyncedProjectRef.current = null;
      aiLastRemoteProjectRef.current = null;

      const curSettings = settingsRef.current;
      const nextPalette = THEME_PALETTES[curSettings.theme] ?? THEME_PALETTES.obsidian;
      const nextBaseMeta = ENGINE_META[normalizedProj.rules.target_engine ?? "v4"];
      const rawNextAccent =
        curSettings.accentMode === "custom" ? curSettings.customAccent : nextBaseMeta.accent;
      const effNextAccent = nextPalette.isLight
        ? adaptAccentForLight(rawNextAccent)
        : rawNextAccent;
      const immediatePayload: NotepadSyncState = {
        project_id: normalizedProj.project_id,
        project_name: normalizedProj.name,
        pages: normalizedPages,
        active_page_id: initialActiveNotepadId,
        theme: curSettings.theme,
        accent: effNextAccent,
        accent_soft: hexToRgba(effNextAccent, nextPalette.isLight ? 0.13 : 0.14),
        accent_glow: hexToRgba(effNextAccent, nextPalette.isLight ? 0.28 : 0.42),
        is_light: nextPalette.isLight,
        show_tooltips: curSettings.showTooltips,
        ui_language: curSettings.uiLanguage,
        sticky_prefs: curSettings.stickyNote ?? null,
        load_epoch: nextEpoch,
        revision: 1,
      };
      notepadStateRef.current = immediatePayload;
      notepadLastSyncKeyRef.current = JSON.stringify({
        load_epoch: nextEpoch,
        project_id: normalizedProj.project_id,
        pages: normalizedPages,
        active_page_id: initialActiveNotepadId,
        theme: curSettings.theme,
        accent: effNextAccent,
        is_light: nextPalette.isLight,
        show_tooltips: curSettings.showTooltips,
        ui_language: curSettings.uiLanguage,
        sticky_font_size: curSettings.stickyNote?.fontSize ?? 13,
      });
      notepadChannelRef.current?.postMessage({
        type: "state_push",
        senderId: notepadSenderIdRef.current,
        state: immediatePayload,
      } satisfies NotepadSyncMessage);
      void saveNotepadSyncStateApi(immediatePayload).catch(() => {});

      projectRef.current = normalizedProj;
      activeNotepadPageIdRef.current = initialActiveNotepadId;
      setNotepadLoadEpoch(nextEpoch);
      setProject(normalizedProj);
      setActiveNotepadPageId(initialActiveNotepadId);
      if (normalizedTracks.length > 1) {
        setTrackDockOpen(true);
      }
      setUndoStack([]);
      setRedoStack([]);
      setSelectedNoteIds(new Set());
      setCustomRange(null);
      setRangeEnabled(false);

      const savedState = restoreEditorState ? proj.editor_state ?? null : null;
      const trk = normalizedProj.tracks[safeIdx];
      if (hasActiveTrackParams(trk?.params)) {
        setShowPitchOverlay(true);
      }
      if (savedState) {
        if (typeof savedState.zoom_x === "number") {
          setZoomX(Math.max(MIN_ZOOM_X, Math.min(MAX_ZOOM_X, savedState.zoom_x)));
        }
        if (typeof savedState.row_height === "number") {
          setRowHeight(Math.max(MIN_ROW_HEIGHT, Math.min(MAX_ROW_HEIGHT, savedState.row_height)));
        }
        const restoredTick = Math.max(0, savedState.playhead_tick ?? 0);
        setPlayheadTick(restoredTick);
        audioEngine.setCurrentTick(restoredTick);
        const restoredOffset =
          typeof savedState.backing_offset_ms === "number" && Number.isFinite(savedState.backing_offset_ms)
            ? Math.round(savedState.backing_offset_ms)
            : 0;
        backingOffsetMsRef.current = restoredOffset;
        setBackingOffsetMs(restoredOffset);
        setBackingMuted(Boolean(savedState.backing_muted));
        // Restore persisted audition voicebank state safely (migrating legacy synth modes)
        if (savedState.audition_mode || savedState.diffsinger_bank_id) {
          setSettings((prev) => {
            const rawSavedMode = savedState.audition_mode || "";
            const nextMode: AuditionMode =
              rawSavedMode === "diffsinger" || Boolean(savedState.diffsinger_bank_id)
                ? "diffsinger"
                : rawSavedMode === "utau"
                  ? "utau"
                  : "ai";
            return {
              ...prev,
              auditionMode: nextMode,
              aiSingerId:
                typeof savedState.ai_singer_id === "number" && Number.isFinite(savedState.ai_singer_id)
                  ? savedState.ai_singer_id
                  : prev.aiSingerId,
              diffsingerBankId:
                typeof savedState.diffsinger_bank_id === "string" && savedState.diffsinger_bank_id.trim()
                  ? savedState.diffsinger_bank_id.trim()
                  : prev.diffsingerBankId,
              diffsingerSpeaker:
                typeof savedState.diffsinger_speaker === "string" && savedState.diffsinger_speaker.trim()
                  ? savedState.diffsinger_speaker.trim()
                  : prev.diffsingerSpeaker,
            };
          });
        }
      } else {
        const initialTick =
          trk && trk.notes.length > 0
            ? Math.min(...trk.notes.map((n) => n.start_pos))
            : 0;
        setPlayheadTick(initialTick);
        audioEngine.setCurrentTick(initialTick);
        backingOffsetMsRef.current = 0;
        setBackingOffsetMs(0);
        setBackingMuted(false);
      }

      if (showImportFlash) triggerFlash("import", true);

      if (trk) {
        const preferredSlot =
          savedState?.active_slot_id && trk.slots.some((s) => s.id === savedState.active_slot_id)
            ? savedState.active_slot_id
            : (trk.slots[0]?.id ?? null);
        setActiveSlotId(preferredSlot);
        focusTrackNotes(trk, savedState);
        if (trk.notes.length > 0 || trk.slots.length > 0) {
          await runSlotAlignment(trk, normalizedProj.rules, safeIdx, normalizedProj.project_id);
        } else {
          alignSeqRef.current++;
          bumpTrackAlignSeq(trk.id);
          setReport(null);
        }
      } else {
        alignSeqRef.current++;
        setActiveSlotId(null);
        setReport(null);
        focusTrackNotes(undefined, null);
      }
      autosaveReadyRef.current = true;
    },
    [
      invalidateAllTrackAlignSeqs,
      bumpTrackAlignSeq,
      flushCompanionNotepad,
      focusTrackNotes,
      runSlotAlignment,
      triggerFlash,
    ]
  );

  const loadNewBlankProject = useCallback(async (clearSaved = false) => {
    try {
      if (clearSaved) {
        void clearAutosaveApi().catch(() => {});
      }
      const proj = await createNewProjectApi();
      await applyLoadedProject(proj, false, false);
      if (clearSaved) {
        showToast(t("app.toast.newBlankProject"), "info");
      }
    } catch {
      // Backend still starting
    }
  }, [applyLoadedProject, showToast]);

  const handleSelectTrack = useCallback(
    (idx: number, opts?: { selectNoteId?: string; slotId?: string }) => {
      if (!project || idx < 0 || idx >= project.tracks.length || idx === project.active_track_index) {
        return;
      }
      const trk = project.tracks[idx];
      const trkLang = trk.lyric_language ? normalizeLyricLanguage(trk.lyric_language) : null;
      const nextRules: VocalRulesConfig =
        trkLang && project.rules.lyric_language !== trkLang
          ? { ...project.rules, lyric_language: trkLang }
          : project.rules;
      const nextProj: KanaProject = { ...project, rules: nextRules, active_track_index: idx };
      exprCurveSeqRef.current += 1;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
        exprCurveAbortRef.current = null;
      }
      retakeSeqRef.current += 1;
      if (retakeAbortRef.current) {
        retakeAbortRef.current.abort();
        retakeAbortRef.current = null;
      }
      setLivePreviewParams(null);
      setExpressionPreview(null);
      setIsRetaking(false);
      if (hasActiveTrackParams(trk?.params)) {
        setShowPitchOverlay(true);
      }
      setProject(nextProj);
      setUndoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setRedoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setSelectedNoteIds(opts?.selectNoteId ? new Set([opts.selectNoteId]) : new Set());
      setCustomRange(null);
      setRangeEnabled(false);
      const preferredSlot =
        opts?.slotId && trk.slots.some((s) => s.id === opts.slotId)
          ? opts.slotId
          : (trk.slots[0]?.id ?? null);
      setActiveSlotId(preferredSlot);
      // Preserve PianoRoll horizontal & vertical scroll position intact on track switches
      if (trk.notes.length > 0 || trk.slots.length > 0) {
        void runSlotAlignment(trk, nextProj.rules, idx, nextProj.project_id);
      } else {
        alignSeqRef.current++;
        bumpTrackAlignSeq(trk.id);
        setReport(null);
      }
    },
    [project, bumpTrackAlignSeq, runSlotAlignment]
  );

  // Notepad / Lyrics Book free-text multi-page operations (persisted in .utatan & autosave)
  const notepadPages = useMemo<NotepadPage[]>(() => {
    if (project?.notepad_pages && project.notepad_pages.length > 0) {
      return project.notepad_pages;
    }
    return [{ id: "np_1", title: "01", content: "" }];
  }, [project?.notepad_pages]);

  const updateNotepadPages = useCallback((updater: (pages: NotepadPage[]) => NotepadPage[]) => {
    setProject((prev) => {
      if (!prev) return prev;
      const base =
        prev.notepad_pages && prev.notepad_pages.length > 0
          ? prev.notepad_pages
          : [{ id: "np_1", title: "01", content: "" }];
      const next = updater(base);
      return {
        ...prev,
        notepad_pages: next.length > 0 ? next : [{ id: "np_1", title: "01", content: "" }],
      };
    });
  }, []);

  const handleAddNotepadPage = useCallback(() => {
    const id = `np_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
    const nextNum = String(notepadPages.length + 1).padStart(2, "0");
    updateNotepadPages((pages) => [
      ...pages,
      { id, title: nextNum, content: "", updated_at: new Date().toISOString() },
    ]);
    setActiveNotepadPageId(id);
  }, [notepadPages.length, updateNotepadPages]);

  const handleRenameNotepadPage = useCallback(
    (pageId: string, title: string) => {
      updateNotepadPages((pages) =>
        pages.map((p) => (p.id === pageId ? { ...p, title, updated_at: new Date().toISOString() } : p))
      );
    },
    [updateNotepadPages]
  );

  const handleUpdateNotepadContent = useCallback(
    (pageId: string, content: string) => {
      updateNotepadPages((pages) =>
        pages.map((p) => (p.id === pageId ? { ...p, content, updated_at: new Date().toISOString() } : p))
      );
    },
    [updateNotepadPages]
  );

  const handleDeleteOrClearNotepadPage = useCallback(
    (pageId: string) => {
      if (notepadPages.length <= 1) {
        updateNotepadPages((pages) =>
          pages.map((p) => (p.id === pageId ? { ...p, content: "", updated_at: new Date().toISOString() } : p))
        );
        return;
      }
      const idx = notepadPages.findIndex((p) => p.id === pageId);
      const remaining = notepadPages.filter((p) => p.id !== pageId);
      const nextActive = remaining[Math.max(0, idx - 1)] ?? remaining[0];
      updateNotepadPages(() => remaining);
      if (nextActive) setActiveNotepadPageId(nextActive.id);
    },
    [notepadPages, updateNotepadPages]
  );

  // Full DAW Multi-Track Operations (Add / Duplicate / Delete / Rename / Mute / Solo / Volume / Color / Singer / Ghost)
  const updateTracksList = useCallback(
    (updater: (tracks: TrackItem[]) => TrackItem[], nextActiveIdx?: number, liveMix = false) => {
      setProject((prev) => {
        if (!prev) return prev;
        const nextTracks = updater(prev.tracks).map((t, i) => ({ ...t, index: i }));
        const safeActive =
          nextActiveIdx !== undefined
            ? Math.max(0, Math.min(nextActiveIdx, nextTracks.length - 1))
            : Math.max(0, Math.min(prev.active_track_index, nextTracks.length - 1));
        if (liveMix) {
          audioEngine.updateTrackMix(nextTracks);
        }
        return { ...prev, tracks: nextTracks, active_track_index: safeActive };
      });
    },
    []
  );

  const handleAddTrack = useCallback(() => {
    if (!project) return;
    const nextIdx = project.tracks.length;
    const newTrack: TrackItem = {
      id: `trk_${Date.now().toString(36)}_${nextIdx}`,
      index: nextIdx,
      name: `Vocal ${nextIdx + 1}`,
      track_type: "singing",
      muted: false,
      solo: false,
      volume: 1.0,
      color: TRACK_COLORS[nextIdx % TRACK_COLORS.length],
      singer_id: null,
      diffsinger_bank_id: null,
      diffsinger_speaker: null,
      lyric_language: project.rules.lyric_language || "ja",
      show_ghost: true,
      notes: [],
      sections: [],
      slots: [],
      raw_lyric_text: "",
      anchor_note_index: 0,
      slur_spans: {},
      reading_overrides: {},
      params: null,
    };
    const nextTracks = [...project.tracks, newTrack];
    alignSeqRef.current++;
    exprCurveSeqRef.current++;
    if (exprCurveAbortRef.current) {
      exprCurveAbortRef.current.abort();
      exprCurveAbortRef.current = null;
    }
    bumpTrackAlignSeq(newTrack.id);
    // Adding tracks alters track topology vs original source file: disable in-place overwrite to prevent silent track drop
    setProject({ ...project, tracks: nextTracks, active_track_index: nextIdx, can_in_place_patch: false });
    setLivePreviewParams(null);
    setExpressionPreview(null);
    setIsRetaking(false);
    setUndoStack((prev) => prev.filter((item) => item.kind !== "track"));
    setRedoStack((prev) => prev.filter((item) => item.kind !== "track"));
    setSelectedNoteIds(new Set());
    setActiveSlotId(null);
    setReport(null);
    setTrackDockOpen(true);
    showToast(t("app.toast.trackCreated", { name: newTrack.name }), "ok");
  }, [project, bumpTrackAlignSeq, showToast]);

  const handleDuplicateTrack = useCallback(
    (idx: number) => {
      if (!project || idx < 0 || idx >= project.tracks.length) return;
      const src = project.tracks[idx];
      const cloned = cloneTrack(src);
      const nextIdx = project.tracks.length;
      cloned.id = `trk_${Date.now().toString(36)}_d${nextIdx}`;
      cloned.index = nextIdx;
      cloned.name = `${src.name || `Vocal ${idx + 1}`} (Copy)`;
      cloned.color = TRACK_COLORS[nextIdx % TRACK_COLORS.length];
      const idMap = new Map<string, string>();
      const stamp = Date.now().toString(36);
      cloned.notes = cloned.notes.map((n, ni) => {
        const nextId = `n_${stamp}_${ni}`;
        idMap.set(n.id, nextId);
        return {
          ...n,
          id: nextId,
          source_track_index: null,
          source_note_index: null,
        };
      });
      if (cloned.params && cloned.params.phoneme_overrides) {
        const remappedOverrides: TrackParams["phoneme_overrides"] = {};
        for (const [oldId, ov] of Object.entries(cloned.params.phoneme_overrides)) {
          const mappedId = idMap.get(oldId);
          if (mappedId && ov) {
            remappedOverrides[mappedId] = { ...ov, note_id: mappedId };
          }
        }
        cloned.params = { ...cloned.params, phoneme_overrides: remappedOverrides };
      }
      const nextTracks = [...project.tracks, cloned];
      alignSeqRef.current++;
      exprCurveSeqRef.current++;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
        exprCurveAbortRef.current = null;
      }
      bumpTrackAlignSeq(cloned.id);
      setProject({ ...project, tracks: nextTracks, active_track_index: nextIdx, can_in_place_patch: false });
      setLivePreviewParams(null);
      setExpressionPreview(null);
      setIsRetaking(false);
      setUndoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setRedoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setSelectedNoteIds(new Set());
      setActiveSlotId(cloned.slots[0]?.id ?? null);
      if (cloned.notes.length > 0) {
        void runSlotAlignment(cloned, project.rules, nextIdx, project.project_id);
      } else {
        setReport(null);
      }
      showToast(t("app.toast.trackDuplicated", { name: cloned.name }), "ok");
    },
    [project, bumpTrackAlignSeq, runSlotAlignment, showToast]
  );

  const handleDeleteTrack = useCallback(
    (idx: number) => {
      if (!project || project.tracks.length <= 1 || idx < 0 || idx >= project.tracks.length) return;
      const deletedTrack = project.tracks[idx];
      const remaining = project.tracks.filter((_, i) => i !== idx).map((t, i) => ({ ...t, index: i }));
      const nextActive = Math.max(0, Math.min(project.active_track_index >= idx ? project.active_track_index - 1 : project.active_track_index, remaining.length - 1));
      // Deleting a track shifts remaining track indices: disable in-place patch so Ctrl+S cannot overwrite wrong track on disk
      const nextProj: KanaProject = {
        ...project,
        tracks: remaining,
        active_track_index: nextActive,
        can_in_place_patch: false,
      };
      alignSeqRef.current++;
      exprCurveSeqRef.current++;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
        exprCurveAbortRef.current = null;
      }
      if (deletedTrack) bumpTrackAlignSeq(deletedTrack.id);
      setProject(nextProj);
      setLivePreviewParams(null);
      setExpressionPreview(null);
      setIsRetaking(false);
      audioEngine.updateTrackMix(remaining);
      setUndoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setRedoStack((prev) => prev.filter((item) => item.kind !== "track"));
      setSelectedNoteIds(new Set());
      const trk = remaining[nextActive];
      setActiveSlotId(trk?.slots[0]?.id ?? null);
      if (trk && (trk.notes.length > 0 || trk.slots.length > 0)) {
        void runSlotAlignment(trk, nextProj.rules, nextActive, nextProj.project_id);
      } else {
        if (trk) bumpTrackAlignSeq(trk.id);
        setReport(null);
      }
    },
    [project, bumpTrackAlignSeq, runSlotAlignment]
  );

  const handleRenameTrack = useCallback(
    (idx: number, name: string) => {
      updateTracksList((ts) => ts.map((t, i) => (i === idx ? { ...t, name } : t)));
    },
    [updateTracksList]
  );

  const handleToggleTrackMute = useCallback(
    (idx: number) => {
      updateTracksList(
        (ts) => ts.map((t, i) => (i === idx ? { ...t, muted: !t.muted } : t)),
        undefined,
        true
      );
    },
    [updateTracksList]
  );

  const handleToggleTrackSolo = useCallback(
    (idx: number) => {
      updateTracksList(
        (ts) => ts.map((t, i) => (i === idx ? { ...t, solo: !t.solo } : t)),
        undefined,
        true
      );
    },
    [updateTracksList]
  );

  const handleTrackVolumeChange = useCallback(
    (idx: number, volume: number) => {
      updateTracksList(
        (ts) => ts.map((t, i) => (i === idx ? { ...t, volume } : t)),
        undefined,
        true
      );
    },
    [updateTracksList]
  );

  const handleCycleTrackColor = useCallback(
    (idx: number) => {
      updateTracksList((ts) =>
        ts.map((t, i) => {
          if (i !== idx) return t;
          const curIdx = TRACK_COLORS.indexOf(t.color || TRACK_COLORS[i % TRACK_COLORS.length]);
          const nextColor = TRACK_COLORS[(curIdx + 1) % TRACK_COLORS.length];
          return { ...t, color: nextColor };
        })
      );
    },
    [updateTracksList]
  );

  const runBackgroundTrackAlignment = useCallback(
    (track: TrackItem, rules: VocalRulesConfig, explicitProjectId?: string | null) => {
      const loadEpoch = projectLoadEpochRef.current;
      const targetProjectId = explicitProjectId ?? projectRef.current?.project_id ?? null;
      const targetTrackId = track.id;
      const seq = bumpTrackAlignSeq(targetTrackId);
      void alignSlotsApi({
        notes: track.notes,
        sections: track.sections,
        slots: track.slots,
        rules,
      })
        .then((res) => {
          if (
            loadEpoch !== projectLoadEpochRef.current ||
            bgAlignSeqMapRef.current.get(targetTrackId) !== seq
          ) {
            return;
          }
          setProject((prev) => {
            if (
              !prev ||
              (targetProjectId !== null && prev.project_id !== targetProjectId) ||
              loadEpoch !== projectLoadEpochRef.current ||
              bgAlignSeqMapRef.current.get(targetTrackId) !== seq ||
              !prev.tracks.some((t) => t.id === targetTrackId)
            ) {
              return prev;
            }
            return {
              ...prev,
              tracks: prev.tracks.map((t) =>
                t.id === targetTrackId
                  ? { ...t, notes: res.notes, sections: res.sections, slots: res.slots }
                  : t
              ),
            };
          });
        })
        .catch(() => {});
    },
    [bumpTrackAlignSeq]
  );

  const handleTrackVoiceChange = useCallback(
    (idx: number, selection: TrackVoiceSelection) => {
      if (!project || idx < 0 || idx >= project.tracks.length) return;
      const prevTrack = project.tracks[idx];
      const projectLang = normalizeLyricLanguage(project.rules.lyric_language);
      const existingLang: LyricLanguage = prevTrack.lyric_language
        ? normalizeLyricLanguage(prevTrack.lyric_language)
        : projectLang;

      let nextTrackLang: LyricLanguage | null | undefined = prevTrack.lyric_language;
      let selectedDiffSingerBank: InstalledDiffSingerBank | undefined;

      if (selection.diffsingerBankId) {
        const bank = installedDiffSingerMap.get(selection.diffsingerBankId);
        selectedDiffSingerBank = bank;
        if (
          selection.lyricLanguage &&
          (!bank || bankSupportsLanguage(bank.languages, selection.lyricLanguage))
        ) {
          nextTrackLang = selection.lyricLanguage;
        } else if (bank && !bankSupportsLanguage(bank.languages, existingLang)) {
          nextTrackLang = normalizeLyricLanguage(
            bank.primary_language || bank.languages[0] || "ja"
          );
        } else {
          // Keep track's existing language (or project default) when the multilingual bank supports it
          nextTrackLang = prevTrack.lyric_language ?? existingLang;
        }
      } else if (typeof selection.singerId === "number") {
        nextTrackLang = "ja";
      } else {
        nextTrackLang = null;
      }

      const nextTracks = project.tracks.map((t, i) =>
        i === idx
          ? {
              ...t,
              singer_id: selection.singerId,
              diffsinger_bank_id: selection.diffsingerBankId,
              diffsinger_speaker: selection.diffsingerSpeaker,
              lyric_language: nextTrackLang ?? null,
            }
          : t
      );

      const isActiveTrack = idx === project.active_track_index;
      const resolvedActiveLang: LyricLanguage | null =
        isActiveTrack && nextTrackLang ? normalizeLyricLanguage(nextTrackLang) : null;
      const shouldUpdateRules = Boolean(
        resolvedActiveLang && project.rules.lyric_language !== resolvedActiveLang
      );
      const nextRules: VocalRulesConfig =
        shouldUpdateRules && resolvedActiveLang
          ? { ...project.rules, lyric_language: resolvedActiveLang }
          : project.rules;

      setProject({ ...project, rules: nextRules, tracks: nextTracks });
      if (selectedDiffSingerBank && selectedDiffSingerBank.vocoder_ready === false) {
        notifyMissingVocoder(selectedDiffSingerBank, { force: true, reason: "select" });
      }

      const effectiveNextLang: LyricLanguage = nextTrackLang
        ? normalizeLyricLanguage(nextTrackLang)
        : projectLang;
      const updatedTrack = nextTracks[idx];
      if (updatedTrack) {
        bumpTrackAlignSeq(updatedTrack.id);
      }
      if (updatedTrack && (updatedTrack.notes.length > 0 || updatedTrack.slots.length > 0)) {
        if (isActiveTrack && (shouldUpdateRules || effectiveNextLang !== existingLang)) {
          void runSlotAlignment(updatedTrack, nextRules, idx, project.project_id);
        } else if (!isActiveTrack && effectiveNextLang !== existingLang) {
          runBackgroundTrackAlignment(
            updatedTrack,
            {
              ...project.rules,
              lyric_language: effectiveNextLang,
            },
            project.project_id
          );
        }
      }
    },
    [
      project,
      installedDiffSingerMap,
      notifyMissingVocoder,
      bumpTrackAlignSeq,
      runSlotAlignment,
      runBackgroundTrackAlignment,
    ]
  );

  const handleTrackLanguageChange = useCallback(
    (trackIdx: number, lang: LyricLanguage) => {
      if (!project || trackIdx < 0 || trackIdx >= project.tracks.length) return;
      const trk = project.tracks[trackIdx];
      const isActiveTrack = trackIdx === project.active_track_index;

      let nextSingerId = trk.singer_id ?? null;
      let nextDsBankId = trk.diffsinger_bank_id ?? null;
      let nextDsSpeaker = trk.diffsinger_speaker ?? null;
      let missingLangNotice = false;
      let switchedBank: InstalledDiffSingerBank | null = null;
      let updateGlobalSettings:
        | ((prev: StudioSettings) => StudioSettings)
        | null = null;

      if (trk.diffsinger_bank_id) {
        const bank = installedDiffSingerMap.get(trk.diffsinger_bank_id) ?? null;
        if (!bank || !bankSupportsLanguage(bank.languages, lang)) {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            nextSingerId = null;
            nextDsBankId = match.id;
            nextDsSpeaker = match.speakers[0] ?? null;
            switchedBank = match;
          } else if (lang === "ja" && builtinStatus?.ready) {
            nextSingerId = settingsRef.current.aiSingerId;
            nextDsBankId = null;
            nextDsSpeaker = null;
          } else {
            missingLangNotice = true;
          }
        }
      } else if (typeof trk.singer_id === "number") {
        if (lang !== "ja") {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            nextSingerId = null;
            nextDsBankId = match.id;
            nextDsSpeaker = match.speakers[0] ?? null;
            switchedBank = match;
          } else {
            // Unbind incompatible VOICEVOX override and prompt Voicebank Hub
            nextSingerId = null;
            missingLangNotice = true;
          }
        }
      } else {
        // Track follows global singer
        const curSettings = settingsRef.current;
        const globalDsBank =
          curSettings.auditionMode === "diffsinger" && curSettings.diffsingerBankId
            ? installedDiffSingerMap.get(curSettings.diffsingerBankId) ?? null
            : null;
        const globalCompatible = globalDsBank
          ? bankSupportsLanguage(globalDsBank.languages, lang)
          : lang === "ja";
        if (!globalCompatible) {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            switchedBank = match;
            if (isActiveTrack) {
              updateGlobalSettings = (prev) => ({
                ...prev,
                auditionMode: "diffsinger",
                diffsingerBankId: match.id,
                diffsingerSpeaker: match.speakers[0] ?? null,
              });
            } else {
              nextSingerId = null;
              nextDsBankId = match.id;
              nextDsSpeaker = match.speakers[0] ?? null;
            }
          } else if (lang === "ja" && builtinStatus?.ready) {
            if (isActiveTrack) {
              updateGlobalSettings = (prev) =>
                prev.auditionMode === "ai" ? prev : { ...prev, auditionMode: "ai" };
            } else {
              nextSingerId = curSettings.aiSingerId;
              nextDsBankId = null;
              nextDsSpeaker = null;
            }
          } else {
            missingLangNotice = true;
          }
        }
      }

      const nextTracks = project.tracks.map((t, i) =>
        i === trackIdx
          ? {
              ...t,
              singer_id: nextSingerId,
              diffsinger_bank_id: nextDsBankId,
              diffsinger_speaker: nextDsSpeaker,
              lyric_language: lang,
            }
          : t
      );
      const nextRules: VocalRulesConfig = isActiveTrack
        ? { ...project.rules, lyric_language: lang }
        : project.rules;

      setProject({ ...project, rules: nextRules, tracks: nextTracks });
      if (updateGlobalSettings) {
        setSettings(updateGlobalSettings);
      }
      if (switchedBank && switchedBank.vocoder_ready === false) {
        notifyMissingVocoder(switchedBank, { force: true, reason: "select" });
      }
      if (missingLangNotice) {
        const langLabel = t(`app.lyricLang.${lang}`);
        showToast(
          t("app.toast.noVoicebankForLang", { lang: langLabel }),
          "info",
          {
            label: t("app.action.openVoicebankHub"),
            onClick: () => openVoicebankHub(lang),
          }
        );
      }

      const updatedTrack = nextTracks[trackIdx];
      if (updatedTrack) {
        bumpTrackAlignSeq(updatedTrack.id);
      }
      if (updatedTrack && (updatedTrack.notes.length > 0 || updatedTrack.slots.length > 0)) {
        if (isActiveTrack) {
          void runSlotAlignment(updatedTrack, nextRules, trackIdx, project.project_id);
        } else {
          runBackgroundTrackAlignment(
            updatedTrack,
            {
              ...project.rules,
              lyric_language: lang,
            },
            project.project_id
          );
        }
      }
    },
    [
      project,
      installedDiffSingerMap,
      findCompatibleDiffSinger,
      builtinStatus?.ready,
      notifyMissingVocoder,
      showToast,
      openVoicebankHub,
      bumpTrackAlignSeq,
      runSlotAlignment,
      runBackgroundTrackAlignment,
    ]
  );

  const handleToggleTrackGhost = useCallback(
    (idx: number) => {
      updateTracksList((ts) =>
        ts.map((t, i) => (i === idx ? { ...t, show_ghost: t.show_ghost === false } : t))
      );
    },
    [updateTracksList]
  );

  const buildProjectSnapshot = useCallback(
    (base: KanaProject): KanaProject => ({
      ...base,
      schema_version: "2.1",
      editor_state: {
        active_slot_id: activeSlotId,
        scroll_x: Math.round(viewportRef.current.scrollX),
        scroll_y: Math.round(viewportRef.current.scrollY),
        zoom_x: zoomX,
        row_height: rowHeight,
        playhead_tick: Math.round(audioEngine.getCurrentTick()),
        audition_mode: settings.auditionMode,
        ai_singer_id: settings.aiSingerId,
        diffsinger_bank_id: settings.diffsingerBankId,
        diffsinger_speaker: settings.diffsingerSpeaker,
        lyric_language: base.rules.lyric_language || "ja",
        backing_offset_ms: Math.round(backingOffsetMs),
        backing_muted: backingMuted,
        active_notepad_page_id: activeNotepadPageId,
      },
    }),
    [
      activeSlotId,
      zoomX,
      rowHeight,
      settings.auditionMode,
      settings.aiSingerId,
      settings.diffsingerBankId,
      settings.diffsingerSpeaker,
      backingOffsetMs,
      backingMuted,
      activeNotepadPageId,
    ]
  );

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const saved = await getAutosaveApi();
        if (!cancelled && saved.has_autosave && saved.project) {
          await applyLoadedProject(saved.project, false, true);
          showToast(t("app.toast.sessionRestored", { name: saved.project.name }), "info");
          return;
        }
      } catch {
        // Fallback to blank project
      }
      if (!cancelled) {
        await loadNewBlankProject(false);
      }
    })();

    void fetchFormatsApi()
      .then((res) => {
        if (cancelled) return;
        if (Array.isArray(res.extended_formats)) setExtendedFormats(res.extended_formats);
        if (Array.isArray(res.open_extensions) && res.open_extensions.length > 0) {
          setOpenExtensions(res.open_extensions);
        }
      })
      .catch(() => {});

    void getBuiltinSingerStatusApi()
      .then((st) => {
        if (cancelled) return;
        setBuiltinStatus(st);
        if (st.ready && st.singers.length > 0) {
          setSettings((prev) => {
            const nextId = st.singers.some((s) => s.id === prev.aiSingerId)
              ? prev.aiSingerId
              : st.default_singer_id;
            return nextId === prev.aiSingerId ? prev : { ...prev, aiSingerId: nextId };
          });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setBuiltinStatus({
            ready: false,
            default_singer_id: 6000,
            lead_in_frames: 15,
            frame_rate: 93.75,
            error: t("app.err.builtinEngineUnavailable"),
            singers: [],
          });
        }
      });
    setVoicebankLoading(true);
    void getVoicebankCatalogApi()
      .then((st) => {
        if (cancelled) return;
        setVoicebankCatalog(st);
        prevInstalledIdsRef.current = new Set((st.installed_banks ?? []).map((b) => b.id));
        prevVocoderInstalledRef.current = Boolean(
          st.vocoder?.installed || st.vocoders?.some((v) => v.installed)
        );
        prevDownloadsActiveRef.current = hasActiveVoicebankDownloads(st);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setVoicebankLoading(false);
      });

    return () => {
      cancelled = true;
      audioEngine.stop();
    };
  }, [applyLoadedProject, loadNewBlankProject, showToast]);

  // 700ms polling while DiffSinger voicebanks or shared vocoder are downloading/extracting
  useEffect(() => {
    if (!hasActiveDownloads) return;
    let cancelled = false;
    const poll = window.setInterval(() => {
      void getVoicebankCatalogApi()
        .then((st) => {
          if (cancelled) return;
          setVoicebankCatalog(st);
        })
        .catch(() => {});
    }, 700);
    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
  }, [hasActiveDownloads]);

  // Notify cleanly when queued voicebank downloads finish and refresh available singers
  useEffect(() => {
    if (!voicebankCatalog) return;
    const nowActive = hasActiveDownloads;
    const wasActive = prevDownloadsActiveRef.current;
    const curIds = new Set((voicebankCatalog.installed_banks ?? []).map((b) => b.id));
    const curVocoderInstalled = Boolean(
      voicebankCatalog.vocoder?.installed ||
        voicebankCatalog.vocoders?.some((v) => v.installed)
    );

    if (wasActive && !nowActive) {
      const newlyInstalled = (voicebankCatalog.installed_banks ?? []).filter(
        (b) => !prevInstalledIdsRef.current.has(b.id)
      );
      const vocoderNewlyInstalled = curVocoderInstalled && !prevVocoderInstalledRef.current;
      if (newlyInstalled.length > 0) {
        const names = newlyInstalled.map((b) => b.name).join(t("app.listSeparator"));
        showToast(t("app.toast.voicebankInstalled", { names }), "ok");
      } else if (vocoderNewlyInstalled) {
        missingVocoderToastRef.current = null;
        showToast(t("app.toast.vocoderInstalled"), "ok");
      } else {
        const tasks = normalizeDownloadMap(voicebankCatalog);
        const failed = Array.from(tasks.values()).find((t) => t.status === "error");
        if (failed?.error) {
          showToast(t("app.toast.voicebankDownloadIncomplete", { error: failed.error }), "error");
        }
      }
    }

    prevDownloadsActiveRef.current = nowActive;
    prevInstalledIdsRef.current = curIds;
    prevVocoderInstalledRef.current = curVocoderInstalled;
  }, [voicebankCatalog, hasActiveDownloads, showToast]);

  // Gently notify when an opened project references a DiffSinger voicebank not yet installed
  useEffect(() => {
    if (!project || !voicebankCatalog) return;
    const referencedIds = new Set<string>();
    const edBank = project.editor_state?.diffsinger_bank_id;
    if (typeof edBank === "string" && edBank.trim()) {
      referencedIds.add(edBank.trim());
    }
    for (const trk of project.tracks) {
      if (typeof trk.diffsinger_bank_id === "string" && trk.diffsinger_bank_id.trim()) {
        referencedIds.add(trk.diffsinger_bank_id.trim());
      }
    }
    if (referencedIds.size === 0) return;

    const missing = Array.from(referencedIds).filter((id) => !installedDiffSingerMap.has(id));
    if (missing.length === 0) return;

    const notifyKey = `${project.project_id}:${missing.sort().join(",")}`;
    if (missingBankNotifiedKeyRef.current === notifyKey) return;
    missingBankNotifiedKeyRef.current = notifyKey;

    const catalogNameMap = new Map((voicebankCatalog.catalog ?? []).map((c) => [c.id, c.name]));
    const displayNames = missing
      .map((id) => catalogNameMap.get(id) ?? id)
      .join(t("app.listSeparator"));
    const targetLang: HubLangFilter = normalizeLyricLanguage(project.rules?.lyric_language);
    showToast(
      t("app.toast.missingProjectVoicebank", { names: displayNames }),
      "info",
      {
        label: t("app.action.openVoicebankHub"),
        onClick: () => openVoicebankHub(targetLang),
      }
    );
  }, [project, voicebankCatalog, installedDiffSingerMap, showToast, openVoicebankHub]);

  // Resolve the effective audition engine & voice for any track (per-track override -> global -> safe fallback)
  const resolveTrackVoice = useCallback(
    (track: TrackItem | null | undefined): ResolvedTrackVoice => {
      const projectLang: LyricLanguage = normalizeLyricLanguage(project?.rules?.lyric_language);
      const pickBankLang = (bank: InstalledDiffSingerBank, preferred: LyricLanguage): LyricLanguage => {
        if (bankSupportsLanguage(bank.languages, preferred)) return preferred;
        if (bank.primary_language) return normalizeLyricLanguage(bank.primary_language);
        return normalizeLyricLanguage(bank.languages?.[0] ?? "ja");
      };

      const trackLang: LyricLanguage = track?.lyric_language
        ? normalizeLyricLanguage(track.lyric_language)
        : projectLang;

      // 1. Per-track DiffSinger override
      if (track?.diffsinger_bank_id) {
        const bank = installedDiffSingerMap.get(track.diffsinger_bank_id);
        if (bank && voicebankCatalog?.onnx_ready && (bank.vocoder_ready !== false)) {
          const spk =
            track.diffsinger_speaker && bank.speakers.includes(track.diffsinger_speaker)
              ? track.diffsinger_speaker
              : (bank.speakers[0] ?? null);
          return {
            kind: "diffsinger",
            bankId: bank.id,
            speaker: spk,
            language: pickBankLang(bank, trackLang),
          };
        }
      }

      // 2. Per-track VOICEVOX override
      if (typeof track?.singer_id === "number" && builtinStatus?.ready) {
        return { kind: "voicevox", singerId: track.singer_id };
      }

      // 3. Global UTAU mode
      if (settings.auditionMode === "utau" && loadedUtau) {
        return { kind: "utau", voicebankId: loadedUtau.voicebank_id };
      }

      // 4. Global DiffSinger mode
      if (settings.auditionMode === "diffsinger" && settings.diffsingerBankId) {
        const bank = installedDiffSingerMap.get(settings.diffsingerBankId);
        if (bank && voicebankCatalog?.onnx_ready && (bank.vocoder_ready !== false)) {
          const spk =
            settings.diffsingerSpeaker && bank.speakers.includes(settings.diffsingerSpeaker)
              ? settings.diffsingerSpeaker
              : (bank.speakers[0] ?? null);
          return {
            kind: "diffsinger",
            bankId: bank.id,
            speaker: spk,
            language: pickBankLang(bank, trackLang),
          };
        }
      }

      // 5. Global VOICEVOX AI singer
      if (builtinStatus?.ready) {
        return { kind: "voicevox", singerId: settings.aiSingerId };
      }

      return { kind: "fallback" };
    },
    [
      project?.rules?.lyric_language,
      installedDiffSingerMap,
      voicebankCatalog?.onnx_ready,
      builtinStatus?.ready,
      settings.auditionMode,
      settings.diffsingerBankId,
      settings.diffsingerSpeaker,
      settings.aiSingerId,
      loadedUtau,
    ]
  );

  // Compute effective active-track singer & language for MicroHeader (eliminates global vs per-track desync)
  const effectiveActiveVoice = useMemo(() => {
    const projectLang = normalizeLyricLanguage(project?.rules?.lyric_language);
    const effectiveLanguage: LyricLanguage = activeTrack?.lyric_language
      ? normalizeLyricLanguage(activeTrack.lyric_language)
      : projectLang;

    // 1. Per-track DiffSinger override (preserve UI identity even if vocoder is missing so MicroHeader badge warns clearly)
    if (activeTrack?.diffsinger_bank_id) {
      const bank = installedDiffSingerMap.get(activeTrack.diffsinger_bank_id);
      if (bank) {
        const spk =
          activeTrack.diffsinger_speaker && bank.speakers.includes(activeTrack.diffsinger_speaker)
            ? activeTrack.diffsinger_speaker
            : (bank.speakers[0] ?? null);
        return {
          effectiveAuditionMode: "diffsinger" as AuditionMode,
          effectiveAiSingerId: settings.aiSingerId,
          effectiveDiffsingerBankId: bank.id,
          effectiveDiffsingerSpeaker: spk,
          effectiveLanguage,
          effectiveSupportedLanguages: getSupportedLyricLanguages(bank.languages),
        };
      }
    }

    // 2. Per-track VOICEVOX override
    if (typeof activeTrack?.singer_id === "number") {
      const matchedVv = builtinStatus?.singers.find((s) => s.id === activeTrack.singer_id);
      return {
        effectiveAuditionMode: "ai" as AuditionMode,
        effectiveAiSingerId: activeTrack.singer_id,
        effectiveDiffsingerBankId: null as string | null,
        effectiveDiffsingerSpeaker: null as string | null,
        effectiveLanguage,
        effectiveSupportedLanguages: getSupportedLyricLanguages(matchedVv?.languages ?? ["ja"]),
      };
    }

    // 3. Global UTAU mode
    if (settings.auditionMode === "utau" && loadedUtau) {
      return {
        effectiveAuditionMode: "utau" as AuditionMode,
        effectiveAiSingerId: settings.aiSingerId,
        effectiveDiffsingerBankId: null as string | null,
        effectiveDiffsingerSpeaker: null as string | null,
        effectiveLanguage,
        effectiveSupportedLanguages: ["ja"] as LyricLanguage[],
      };
    }

    // 4. Global DiffSinger mode
    if (settings.auditionMode === "diffsinger" && settings.diffsingerBankId) {
      const bank = installedDiffSingerMap.get(settings.diffsingerBankId);
      if (bank) {
        const spk =
          settings.diffsingerSpeaker && bank.speakers.includes(settings.diffsingerSpeaker)
            ? settings.diffsingerSpeaker
            : (bank.speakers[0] ?? null);
        return {
          effectiveAuditionMode: "diffsinger" as AuditionMode,
          effectiveAiSingerId: settings.aiSingerId,
          effectiveDiffsingerBankId: bank.id,
          effectiveDiffsingerSpeaker: spk,
          effectiveLanguage,
          effectiveSupportedLanguages: getSupportedLyricLanguages(bank.languages),
        };
      }
    }

    // 5. Fallback via resolveTrackVoice / Global VOICEVOX
    const resolved = resolveTrackVoice(activeTrack);
    if (resolved.kind === "diffsinger") {
      const bank = installedDiffSingerMap.get(resolved.bankId);
      return {
        effectiveAuditionMode: "diffsinger" as AuditionMode,
        effectiveAiSingerId: settings.aiSingerId,
        effectiveDiffsingerBankId: resolved.bankId,
        effectiveDiffsingerSpeaker: resolved.speaker,
        effectiveLanguage,
        effectiveSupportedLanguages: getSupportedLyricLanguages(
          bank?.languages ?? [resolved.language]
        ),
      };
    }
    const effAiId = resolved.kind === "voicevox" ? resolved.singerId : settings.aiSingerId;
    const matchedVv = builtinStatus?.singers.find((s) => s.id === effAiId);
    return {
      effectiveAuditionMode: "ai" as AuditionMode,
      effectiveAiSingerId: effAiId,
      effectiveDiffsingerBankId: null as string | null,
      effectiveDiffsingerSpeaker: null as string | null,
      effectiveLanguage,
      effectiveSupportedLanguages: getSupportedLyricLanguages(matchedVv?.languages ?? ["ja"]),
    };
  }, [
    project?.rules?.lyric_language,
    activeTrack,
    installedDiffSingerMap,
    settings.auditionMode,
    settings.aiSingerId,
    settings.diffsingerBankId,
    settings.diffsingerSpeaker,
    builtinStatus?.singers,
    loadedUtau,
    resolveTrackVoice,
  ]);

  const activeVoicePortrait = useMemo<VoicePortraitInfo | null>(() => {
    if (!settings.showVoicePortrait) return null;
    const userOpacity = Math.max(0.15, Math.min(1.0, settings.voicePortraitOpacity));

    if (
      effectiveActiveVoice.effectiveAuditionMode === "diffsinger" &&
      effectiveActiveVoice.effectiveDiffsingerBankId
    ) {
      const bank = installedDiffSingerMap.get(effectiveActiveVoice.effectiveDiffsingerBankId);
      if (bank?.has_portrait && bank.portrait_url) {
        let url = bank.portrait_url;
        const spk = effectiveActiveVoice.effectiveDiffsingerSpeaker;
        if (spk && spk.trim()) {
          const sep = url.includes("?") ? "&" : "?";
          url = `${url}${sep}speaker=${encodeURIComponent(spk)}`;
        }
        const baseOpacity =
          typeof bank.portrait_opacity === "number" && Number.isFinite(bank.portrait_opacity)
            ? Math.max(0.1, Math.min(1.0, bank.portrait_opacity))
            : 0.55;
        return {
          url,
          opacity: Math.max(0.06, Math.min(1.0, baseOpacity * userOpacity)),
          height:
            typeof bank.portrait_height === "number" && bank.portrait_height > 0
              ? bank.portrait_height
              : null,
          kind: bank.portrait_kind ?? "portrait",
          name: bank.name,
        };
      }
      return null;
    }

    if (effectiveActiveVoice.effectiveAuditionMode === "utau") {
      if (loadedUtau?.has_portrait && loadedUtau.portrait_url) {
        const baseOpacity =
          typeof loadedUtau.portrait_opacity === "number" &&
          Number.isFinite(loadedUtau.portrait_opacity)
            ? Math.max(0.1, Math.min(1.0, loadedUtau.portrait_opacity))
            : 0.55;
        return {
          url: loadedUtau.portrait_url,
          opacity: Math.max(0.06, Math.min(1.0, baseOpacity * userOpacity)),
          height:
            typeof loadedUtau.portrait_height === "number" && loadedUtau.portrait_height > 0
              ? loadedUtau.portrait_height
              : null,
          kind: loadedUtau.portrait_kind ?? "portrait",
          name: loadedUtau.name,
        };
      }
      return null;
    }

    if (
      effectiveActiveVoice.effectiveAuditionMode === "ai" &&
      typeof effectiveActiveVoice.effectiveAiSingerId === "number" &&
      Number.isFinite(effectiveActiveVoice.effectiveAiSingerId)
    ) {
      const singerId = Math.round(effectiveActiveVoice.effectiveAiSingerId);
      const matchedVv = builtinStatus?.singers.find((s) => s.id === singerId);
      if (matchedVv?.has_portrait && matchedVv.portrait_url) {
        return {
          url: matchedVv.portrait_url,
          opacity: Math.max(0.06, Math.min(1.0, 0.55 * userOpacity)),
          height: null,
          kind: "portrait",
          name: matchedVv.character || matchedVv.name || `Singer ${singerId}`,
        };
      }
      return null;
    }

    return null;
  }, [
    settings.showVoicePortrait,
    settings.voicePortraitOpacity,
    effectiveActiveVoice.effectiveAuditionMode,
    effectiveActiveVoice.effectiveDiffsingerBankId,
    effectiveActiveVoice.effectiveDiffsingerSpeaker,
    effectiveActiveVoice.effectiveAiSingerId,
    installedDiffSingerMap,
    loadedUtau,
    builtinStatus?.singers,
  ]);

  // Identify when a track explicitly targets an installed DiffSinger bank that lacks a ready vocoder
  const getMissingVocoderBankForTrack = useCallback(
    (track: TrackItem | null | undefined): InstalledDiffSingerBank | null => {
      if (track?.diffsinger_bank_id) {
        const bank = installedDiffSingerMap.get(track.diffsinger_bank_id);
        if (bank) {
          return bank.vocoder_ready === false ? bank : null;
        }
        return null;
      }
      if (typeof track?.singer_id === "number") {
        return null;
      }
      if (settings.auditionMode === "diffsinger" && settings.diffsingerBankId) {
        const bank = installedDiffSingerMap.get(settings.diffsingerBankId);
        if (bank && bank.vocoder_ready === false) {
          return bank;
        }
      }
      return null;
    },
    [installedDiffSingerMap, settings.auditionMode, settings.diffsingerBankId]
  );

  // Proactive 1-chunk pre-warm after load/edit so even the very first Space press sings instantly
  useEffect(() => {
    if (!project || !activeTrack || activeTrack.notes.length === 0 || isPlaying) return;
    const resolved = resolveTrackVoice(activeTrack);
    if (resolved.kind !== "voicevox" && resolved.kind !== "diffsinger") return;

    const leadFrames = builtinStatus?.lead_in_frames ?? 15;
    const frameRate = builtinStatus?.frame_rate ?? 93.75;
    const projectLang = normalizeLyricLanguage(project.rules.lyric_language);
    const materializedNotes = materializeTrackNotesWithEffectiveLang(activeTrack, projectLang);
    const timer = window.setTimeout(() => {
      if (resolved.kind === "voicevox") {
        const materializedTrack: TrackItem = { ...activeTrack, notes: materializedNotes };
        audioEngine.prewarmOpeningChunk({
          track: materializedTrack,
          tempos: project.tempos,
          ticksPerBeat: project.ticks_per_beat,
          fromTick: audioEngine.getCurrentTick(),
          singerId: resolved.singerId,
          aiLeadInSec: leadFrames / frameRate,
          fetchAiChunk: (singerId, notes, signal, chunkParams) =>
            renderBuiltinSingerWavApi(
              {
                singer_id: singerId,
                notes,
                tempos: project.tempos,
                ticks_per_beat: project.ticks_per_beat,
                params: chunkParams,
              },
              signal
            ),
        });
      } else {
        const virtId = diffsingerVirtualId(resolved.bankId, resolved.speaker, resolved.language);
        const virtualTrack: TrackItem = {
          ...activeTrack,
          notes: materializedNotes,
          singer_id: virtId,
        };
        audioEngine.prewarmOpeningChunk({
          track: virtualTrack,
          tempos: project.tempos,
          ticksPerBeat: project.ticks_per_beat,
          fromTick: audioEngine.getCurrentTick(),
          singerId: virtId,
          aiLeadInSec: 0,
          fetchAiChunk: (_sid, notes, signal, chunkParams) =>
            renderDiffSingerWavWithMetaApi(
              {
                bank_id: resolved.bankId,
                speaker: resolved.speaker,
                language: resolved.language,
                notes,
                tempos: project.tempos,
                ticks_per_beat: project.ticks_per_beat,
                fast_preview: false,
                params: chunkParams,
              },
              signal
            ),
        });
      }
    }, 450);
    return () => window.clearTimeout(timer);
  }, [
    project,
    activeTrack,
    resolveTrackVoice,
    builtinStatus?.lead_in_frames,
    builtinStatus?.frame_rate,
    isPlaying,
  ]);

  // Silently prewarm 3 default-vowel pitch anchors (C4, F4, C5) for the active singer
  // so writing notes, holding empty notes, or pressing piano keys immediately sings with
  // the real active voicebank (<5ms latency, zero synthesized sound).
  const activePreviewVoice = useMemo(
    () => resolveTrackVoice(activeTrack),
    [resolveTrackVoice, activeTrack]
  );
  const activePreviewVoiceSig =
    activePreviewVoice.kind === "diffsinger"
      ? `ds:${activePreviewVoice.bankId}:${activePreviewVoice.speaker ?? ""}:${activePreviewVoice.language}`
      : activePreviewVoice.kind === "voicevox"
        ? `ai:${activePreviewVoice.singerId}`
        : activePreviewVoice.kind === "utau"
          ? `utau:${activePreviewVoice.voicebankId}`
          : "fallback";
  const activePreviewVoiceRef = useRef(activePreviewVoice);
  activePreviewVoiceRef.current = activePreviewVoice;

  useEffect(() => {
    if (isPlaying || activePreviewVoiceSig === "fallback") return;
    const voice = activePreviewVoiceRef.current;
    if (
      voice.kind !== "diffsinger" &&
      voice.kind !== "voicevox" &&
      voice.kind !== "utau"
    ) {
      return;
    }

    const leadFrames = builtinStatus?.lead_in_frames ?? 15;
    const frameRate = builtinStatus?.frame_rate ?? 93.75;
    const voicevoxTrimSec = Math.max(0, leadFrames / frameRate - 0.015);
    const anchors = [60, 65, 72] as const;

    const timer = window.setTimeout(() => {
      const items: PreviewPrewarmItem[] = anchors.map((midi) => {
        if (voice.kind === "diffsinger") {
          const lang = voice.language;
          const vowel = defaultPreviewVowel(lang);
          const groupKey = `ds:${voice.bankId}:${voice.speaker ?? ""}:${lang}:__vowel__`;
          const note = makePitchTemplateNote(midi, lang, vowel);
          return {
            cacheKey: `${groupKey}:${midi}`,
            groupKey,
            midi,
            trimStartSec: 0,
            fetchWav: (signal) =>
              renderDiffSingerWavApi(
                {
                  bank_id: voice.bankId,
                  speaker: voice.speaker,
                  language: lang,
                  notes: [note],
                  tempos: [{ position: 0, bpm: 120 }],
                  ticks_per_beat: 480,
                  fast_preview: true,
                },
                signal
              ),
          };
        }
        if (voice.kind === "voicevox") {
          const groupKey = `ai:${voice.singerId}:__vowel__`;
          const note = makePitchTemplateNote(midi, "ja", "あ");
          return {
            cacheKey: `${groupKey}:${midi}`,
            groupKey,
            midi,
            trimStartSec: voicevoxTrimSec,
            fetchWav: (signal) =>
              renderBuiltinSingerWavApi(
                {
                  singer_id: voice.singerId,
                  notes: [note],
                  tempos: [{ position: 0, bpm: 120 }],
                  ticks_per_beat: 480,
                },
                signal
              ),
          };
        }
        const groupKey = `utau:${voice.voicebankId}:__vowel__`;
        const note = makePitchTemplateNote(midi, "ja", "あ");
        return {
          cacheKey: `${groupKey}:${midi}`,
          groupKey,
          midi,
          trimStartSec: 0,
          fetchWav: (signal) =>
            renderUtauWavApi(
              {
                voicebank_id: voice.voicebankId,
                notes: [note],
                tempos: [{ position: 0, bpm: 120 }],
                ticks_per_beat: 480,
              },
              signal
            ),
        };
      });
      audioEngine.prewarmPreviewSamples(items);
    }, 120);

    return () => {
      window.clearTimeout(timer);
      audioEngine.cancelPreviewPrewarm(false);
    };
  }, [
    isPlaying,
    activePreviewVoiceSig,
    builtinStatus?.lead_in_frames,
    builtinStatus?.frame_rate,
  ]);

  const activeExprBaseline = useMemo(
    () => extractBaselineStageParams(activeTrack?.params),
    [activeTrack?.params]
  );

  // Sync local viewport focus tick only when viewport moves outside the already-fetched curve window
  const maybeAdvanceExprFocusTick = useCallback((candidateTick: number) => {
    const safeTick = Math.max(0, Math.round(candidateTick));
    const cur = expressionPreviewRef.current;
    if (!cur || cur.end_tick <= cur.start_tick) {
      setExprFocusTick((prev) => (Math.abs(prev - safeTick) >= 480 ? safeTick : prev));
      return;
    }
    const margin = Math.min(1440, Math.max(240, Math.round((cur.end_tick - cur.start_tick) * 0.18)));
    if (safeTick < cur.start_tick + margin || safeTick > cur.end_tick - margin) {
      setExprFocusTick((prev) => (Math.abs(prev - safeTick) >= 480 ? safeTick : prev));
    }
  }, []);

  // Race-free debounced local-viewport AI baseline expression curve preview (<0.5s, zero infer_lock starvation)
  useEffect(() => {
    const voice = activePreviewVoiceRef.current;
    if (
      !project ||
      !activeTrack ||
      (voice.kind !== "diffsinger" && voice.kind !== "voicevox")
    ) {
      exprCurveSeqRef.current += 1;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
        exprCurveAbortRef.current = null;
      }
      setExpressionPreview(null);
      return;
    }

    const loadEpoch = projectLoadEpochRef.current;
    const targetProjectId = project.project_id;
    const targetTrackId = activeTrack.id;
    const projectLang = normalizeLyricLanguage(project.rules.lyric_language);
    const materializedNotes = materializeTrackNotesWithEffectiveLang(activeTrack, projectLang);
    const focusTick = Math.max(0, exprFocusTick || audioEngine.getCurrentTick());
    const boundedNotes = selectPhraseBoundedNotesAroundTick(
      materializedNotes,
      focusTick,
      project.tempos,
      project.ticks_per_beat,
      EXPR_PREVIEW_WINDOW_NOTES,
      EXPR_PREVIEW_MAX_EXPANDED_NOTES
    );
    if (boundedNotes.length === 0) {
      exprCurveSeqRef.current += 1;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
        exprCurveAbortRef.current = null;
      }
      setExpressionPreview(null);
      return;
    }

    const baselineParams = activeExprBaseline.params;
    const timer = window.setTimeout(() => {
      if (loadEpoch !== projectLoadEpochRef.current) return;
      if (exprCurveAbortRef.current) {
        exprCurveAbortRef.current.abort();
      }
      const ctrl = new AbortController();
      exprCurveAbortRef.current = ctrl;
      const seq = ++exprCurveSeqRef.current;

      const req =
        voice.kind === "diffsinger"
          ? {
              engine: "diffsinger" as const,
              bank_id: voice.bankId,
              speaker: voice.speaker,
              singer_id: null,
              language: voice.language,
              notes: boundedNotes,
              tempos: project.tempos,
              ticks_per_beat: project.ticks_per_beat,
              params: baselineParams,
            }
          : {
              engine: "voicevox" as const,
              bank_id: null,
              speaker: null,
              singer_id: voice.singerId,
              language: "ja" as LyricLanguage,
              notes: boundedNotes,
              tempos: project.tempos,
              ticks_per_beat: project.ticks_per_beat,
              params: baselineParams,
            };

      void fetchExpressionCurvesApi(req, ctrl.signal)
        .then((res) => {
          if (
            ctrl.signal.aborted ||
            loadEpoch !== projectLoadEpochRef.current ||
            seq !== exprCurveSeqRef.current ||
            projectRef.current?.project_id !== targetProjectId ||
            projectRef.current?.tracks[projectRef.current.active_track_index]?.id !== targetTrackId
          ) {
            return;
          }
          setExpressionPreview(res);
        })
        .catch(() => {
          // Silently retain fallback curve rendering when offline or aborted
        });
    }, 220);

    return () => {
      window.clearTimeout(timer);
    };
  }, [
    project?.project_id,
    project?.tempos,
    project?.ticks_per_beat,
    project?.rules.lyric_language,
    activeTrack?.id,
    activeTrack?.notes,
    activeTrack?.lyric_language,
    activeExprBaseline.sig,
    exprFocusTick,
    effectiveActiveVoice.effectiveLanguage,
    activePreviewVoiceSig,
  ]);

  // Real-time live backing volume & mute sync during playback
  useEffect(() => {
    audioEngine.setBackingMix(settings.backingVolume, backingMuted);
  }, [settings.backingVolume, backingMuted]);

  useEffect(() => {
    audioEngine.setMetronomeConfig({
      volume: settings.metronomeVolume,
      timbre: settings.metronomeTimbre,
      accent: settings.metronomeAccent,
    });
  }, [settings.metronomeVolume, settings.metronomeTimbre, settings.metronomeAccent]);

  useEffect(() => {
    setHoveredDeckNoteId(null);
  }, [project?.project_id, activeTrack?.id]);

  // Automatic debounced session autosave (.utatan snapshot) for seamless resume across restarts
  useEffect(() => {
    if (!project || !autosaveReadyRef.current) return;
    const timer = window.setTimeout(() => {
      const snap = buildProjectSnapshot(project);
      void saveAutosaveApi(snap).catch(() => {});
    }, 1600);
    return () => window.clearTimeout(timer);
  }, [project, activeSlotId, zoomX, rowHeight, buildProjectSnapshot]);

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

  const deferBootUpdateCheckRef = useRef<boolean>(false);

  useEffect(() => {
    void getUpdateStatusApi()
      .then((st) => {
        setUpdateState(st);
        if (st.error) {
          deferBootUpdateCheckRef.current = true;
          showToast(st.error, "error");
        }
      })
      .catch(() => {});
  }, [showToast]);

  useEffect(() => {
    if (!settings.autoCheckUpdates) return;
    const bootTimer = window.setTimeout(() => {
      if (deferBootUpdateCheckRef.current) return;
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
    if (!isUpdateBusy(updateState?.phase) || updateState?.phase === "installing") return;
    const poll = window.setInterval(() => {
      void getUpdateStatusApi()
        .then((st) => setUpdateState(st))
        .catch(() => {});
    }, 400);
    return () => window.clearInterval(poll);
  }, [updateState?.phase]);

  // Mutate active track with full undo snapshot + real-time structured alignment
  const mutateTrack = useCallback(
    (updater: (track: TrackItem) => TrackItem, reAlign = true, paramsOnly = false) => {
      if (!project || !activeTrack) return;
      const trackIdx = project.active_track_index;
      // Invalidate any slower in-flight background/foreground alignment for this track immediately
      if (!paramsOnly) {
        bumpTrackAlignSeq(activeTrack.id);
        if (!reAlign) {
          alignSeqRef.current += 1;
        }
      }
      setUndoStack((prev) => [
        ...prev.slice(-(MAX_HISTORY - 1)),
        { kind: "track", trackId: activeTrack.id, snapshot: cloneTrack(activeTrack), paramsOnly },
      ]);
      setRedoStack([]);

      const updated = updater(cloneTrack(activeTrack));
      const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? updated : t));
      const nextProj: KanaProject = { ...project, tracks: nextTracks };
      setProject(nextProj);
      if (reAlign) {
        const effectiveRules: VocalRulesConfig = updated.lyric_language
          ? {
              ...nextProj.rules,
              lyric_language: normalizeLyricLanguage(updated.lyric_language),
            }
          : nextProj.rules;
        void runSlotAlignment(updated, effectiveRules, trackIdx, nextProj.project_id);
      }
    },
    [project, activeTrack, bumpTrackAlignSeq, runSlotAlignment]
  );

  const selectTool = useCallback((nextTool: EditTool) => {
    setTool(nextTool);
    if (CURVE_TOOLS.has(nextTool)) {
      setShowPitchOverlay(true);
    }
  }, []);

  const effectiveActiveTrackParams: TrackParams | null = useMemo(() => {
    if (!activeTrack) return null;
    if (livePreviewParams && livePreviewParams.trackId === activeTrack.id) {
      return livePreviewParams.params;
    }
    return activeTrack.params ?? null;
  }, [activeTrack, livePreviewParams]);

  const handlePreviewTrackParams = useCallback(
    (nextParams: TrackParams) => {
      if (!activeTrack) return;
      setLivePreviewParams({ trackId: activeTrack.id, params: nextParams });
    },
    [activeTrack]
  );

  const handleCommitTrackParams = useCallback(
    (nextParams: TrackParams) => {
      if (!activeTrack) return;
      setLivePreviewParams(null);
      mutateTrack((t) => ({ ...t, params: nextParams }), false, true);
      audioEngine.refreshTrackParams(activeTrack.id, nextParams);
    },
    [activeTrack, mutateTrack]
  );

  const handleActiveCurveLanesChange = useCallback((lanes: ExpressionLaneKey[]) => {
    const clean = sanitizeCurveLanes(lanes);
    setActiveCurveLanes(clean);
    try {
      window.localStorage.setItem(CURVE_LANES_STORAGE_KEY, JSON.stringify(clean));
    } catch {
      // Ignore storage quota errors
    }
  }, []);

  const handleExpressionDrawerHeightChange = useCallback((nextH: number) => {
    if (!Number.isFinite(nextH)) return;
    const clamped = Math.max(120, Math.min(360, Math.round(nextH)));
    setExpressionDrawerHeight(clamped);
    try {
      window.localStorage.setItem(EXPR_DRAWER_HEIGHT_STORAGE_KEY, String(clamped));
    } catch {
      // Ignore storage quota errors
    }
  }, []);

  const handleTriggerAiRetake = useCallback(
    async (startTick: number, endTick: number, target: "pitch" | "variance" | "both" = "pitch") => {
      if (!project || !activeTrack) return;
      const safeStart = Math.max(0, Math.round(startTick));
      const safeEnd = Math.max(safeStart, Math.round(endTick));
      if (safeEnd <= safeStart) return;

      const voice = resolveTrackVoice(activeTrack);
      if (voice.kind !== "diffsinger") {
        showToast(t("app.toast.retakeRequiresDiffSinger"), "info");
        return;
      }

      const projectLang = normalizeLyricLanguage(project.rules.lyric_language);
      const materializedNotes = materializeTrackNotesWithEffectiveLang(activeTrack, projectLang);
      const hasOverlappingNote = materializedNotes.some(
        (n) => !n.is_skipped && n.length > 0 && n.start_pos + n.length > safeStart && n.start_pos < safeEnd
      );
      if (!hasOverlappingNote) {
        showToast(t("app.toast.retakeNoNotes"), "info");
        return;
      }

      const boundedNotes = selectNotesWithinBudget(
        materializedNotes,
        MAX_EXPR_CURVE_NOTES,
        safeStart,
        safeEnd
      );
      const curParams = ensureTrackParams(activeTrack.params);

      const existing = curParams.retake_regions.find(
        (r) =>
          Math.abs(r.start_tick - safeStart) <= 60 &&
          Math.abs(r.end_tick - safeEnd) <= 60 &&
          r.target === target
      );
      let historyMap = existing ? retakeSeedHistoryRef.current.get(existing.id) : undefined;
      if (existing && !historyMap) {
        historyMap = new Map<number, number>();
        retakeSeedHistoryRef.current.set(existing.id, historyMap);
      }
      if (existing && historyMap) {
        historyMap.set(existing.take_index, existing.seed);
      }

      let maxSeed = curParams.active_seed || 0;
      for (const r of curParams.retake_regions) {
        if (r.seed > maxSeed) maxSeed = r.seed;
      }
      let maxTake = existing ? existing.take_index : -1;
      if (historyMap) {
        for (const [tk, sd] of historyMap.entries()) {
          if (tk > maxTake) maxTake = tk;
          if (sd > maxSeed) maxSeed = sd;
        }
      }
      const nextSeed = Math.min(2147483647, maxSeed + 1);
      const nextTakeIndex = existing ? (maxTake + 1) % 6 : 0;

      const loadEpoch = projectLoadEpochRef.current;
      const targetProjectId = project.project_id;
      const targetTrackId = activeTrack.id;
      if (retakeAbortRef.current) {
        retakeAbortRef.current.abort();
      }
      const ctrl = new AbortController();
      retakeAbortRef.current = ctrl;
      const seq = ++retakeSeqRef.current;
      setIsRetaking(true);

      try {
        const res = await triggerAiRetakeApi(
          {
            bank_id: voice.bankId,
            speaker: voice.speaker,
            language: voice.language,
            notes: boundedNotes,
            tempos: project.tempos,
            ticks_per_beat: project.ticks_per_beat,
            params: curParams,
            start_tick: safeStart,
            end_tick: safeEnd,
            target,
            seed: nextSeed,
          },
          ctrl.signal
        );

        if (
          ctrl.signal.aborted ||
          loadEpoch !== projectLoadEpochRef.current ||
          seq !== retakeSeqRef.current ||
          projectRef.current?.project_id !== targetProjectId ||
          projectRef.current?.tracks[projectRef.current.active_track_index]?.id !== targetTrackId
        ) {
          return;
        }

        const regionId =
          existing?.id ||
          res.applied_region?.id ||
          `rt_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
        const appliedRegion: AiRetakeRegion = {
          id: regionId,
          start_tick: res.applied_region?.start_tick ?? safeStart,
          end_tick: res.applied_region?.end_tick ?? safeEnd,
          target: res.applied_region?.target ?? target,
          seed: res.applied_region?.seed ?? nextSeed,
          take_index: nextTakeIndex,
        };

        let regionHistory = retakeSeedHistoryRef.current.get(regionId);
        if (!regionHistory) {
          regionHistory = new Map<number, number>();
          retakeSeedHistoryRef.current.set(regionId, regionHistory);
        }
        regionHistory.set(appliedRegion.take_index, appliedRegion.seed);

        const mergeRetakeIntoParams = (baseParams?: TrackParams | null): TrackParams => {
          const latest = ensureTrackParams(baseParams);
          const filtered = latest.retake_regions.filter(
            (r) =>
              r.id !== regionId &&
              !(
                Math.abs(r.start_tick - appliedRegion.start_tick) <= 60 &&
                Math.abs(r.end_tick - appliedRegion.end_tick) <= 60 &&
                r.target === appliedRegion.target
              )
          );
          return {
            ...latest,
            retake_regions: [...filtered, appliedRegion].slice(-64),
          };
        };

        exprCurveSeqRef.current += 1;
        setExpressionPreview(res);
        setShowPitchOverlay(true);
        setLivePreviewParams((prev) =>
          prev && prev.trackId === targetTrackId
            ? { trackId: prev.trackId, params: mergeRetakeIntoParams(prev.params) }
            : prev
        );
        const liveProjNow = projectRef.current;
        const liveTrackNow =
          liveProjNow && liveProjNow.project_id === targetProjectId
            ? liveProjNow.tracks.find((t) => t.id === targetTrackId)
            : undefined;
        if (liveTrackNow) {
          const snapshotBefore = cloneTrack(liveTrackNow);
          const mergedLatestParams = mergeRetakeIntoParams(liveTrackNow.params);
          setUndoStack((hist) => [
            ...hist.slice(-(MAX_HISTORY - 1)),
            { kind: "track", trackId: liveTrackNow.id, snapshot: snapshotBefore, paramsOnly: true },
          ]);
          setRedoStack([]);
          setProject((prev) => {
            if (
              !prev ||
              prev.project_id !== targetProjectId ||
              loadEpoch !== projectLoadEpochRef.current
            ) {
              return prev;
            }
            const matchedIdx = prev.tracks.findIndex((t) => t.id === targetTrackId);
            if (matchedIdx < 0) return prev;
            const curLatest = prev.tracks[matchedIdx];
            const nextParams = mergeRetakeIntoParams(curLatest.params);
            return {
              ...prev,
              tracks: prev.tracks.map((t, i) =>
                i === matchedIdx ? { ...curLatest, params: nextParams } : t
              ),
            };
          });
          audioEngine.refreshTrackParams(targetTrackId, mergedLatestParams);
        }
        showToast(t("app.toast.retakeApplied", { take: appliedRegion.take_index + 1 }), "ok");
      } catch (err) {
        if (!ctrl.signal.aborted) {
          showToast(
            t("app.toast.retakeFailed", {
              error: err instanceof Error ? err.message : t("app.err.checkDiffSingerStatus"),
            }),
            "error"
          );
        }
      } finally {
        if (retakeSeqRef.current === seq) {
          setIsRetaking(false);
        }
      }
    },
    [project, activeTrack, resolveTrackVoice, mutateTrack, showToast]
  );

  const handleSelectRetakeTake = useCallback(
    (regionId: string, takeIndex: number) => {
      if (!activeTrack) return;
      const curParams = ensureTrackParams(activeTrack.params);
      const targetRegion = curParams.retake_regions.find((r) => r.id === regionId);
      if (!targetRegion) return;

      let historyMap = retakeSeedHistoryRef.current.get(regionId);
      if (!historyMap) {
        historyMap = new Map<number, number>();
        retakeSeedHistoryRef.current.set(regionId, historyMap);
      }
      historyMap.set(targetRegion.take_index, targetRegion.seed);

      const safeTake = Math.max(0, Math.min(32, Math.round(takeIndex)));
      const baseSeed = historyMap.get(0) ?? Math.max(1, targetRegion.seed - targetRegion.take_index);
      const nextSeed = historyMap.get(safeTake) ?? Math.max(1, baseSeed + safeTake);
      historyMap.set(safeTake, nextSeed);

      const nextParams: TrackParams = {
        ...curParams,
        retake_regions: curParams.retake_regions.map((r) =>
          r.id === regionId ? { ...r, take_index: safeTake, seed: nextSeed } : r
        ),
      };
      setLivePreviewParams(null);
      mutateTrack((t) => ({ ...t, params: nextParams }), false, true);
      audioEngine.refreshTrackParams(activeTrack.id, nextParams);
    },
    [activeTrack, mutateTrack]
  );

  const handleShortcutAiRetake = useCallback(() => {
    if (!activeTrack) return;
    if (selectedNoteIds.size > 0) {
      const sel = activeTrack.notes.filter((n) => selectedNoteIds.has(n.id) && !n.is_skipped && n.length > 0);
      if (sel.length > 0) {
        const minStart = Math.min(...sel.map((n) => n.start_pos));
        const maxEnd = Math.max(...sel.map((n) => n.start_pos + n.length));
        void handleTriggerAiRetake(minStart, maxEnd, "pitch");
        return;
      }
    }
    if (activeSlot && activeSlot.end_tick > activeSlot.start_tick) {
      void handleTriggerAiRetake(activeSlot.start_tick, activeSlot.end_tick, "pitch");
      return;
    }
    showToast(t("app.toast.retakeSelectFirst"), "info");
  }, [activeTrack, selectedNoteIds, activeSlot, handleTriggerAiRetake, showToast]);

  const handleSlotLanguageChange = useCallback(
    (slotId: string, lang: LyricLanguage | null) => {
      mutateTrack((t) => ({
        ...t,
        slots: t.slots.map((sl) =>
          sl.id === slotId ? { ...sl, lyric_language: lang } : sl
        ),
        notes: t.notes.map((n) =>
          n.slot_id === slotId && !n.lyric_language && !n.custom_phoneme
            ? { ...n, phoneme: null }
            : n
        ),
      }));
    },
    [mutateTrack]
  );

  const handleNotesLanguageChange = useCallback(
    (noteIds: string[], lang: LyricLanguage | null) => {
      if (noteIds.length === 0) return;
      const idSet = new Set(noteIds);
      mutateTrack((t) => ({
        ...t,
        notes: t.notes.map((n) => {
          if (!idSet.has(n.id)) return n;
          const hasCustomPh = Boolean(n.custom_phoneme && n.custom_phoneme.trim());
          return {
            ...n,
            lyric_language: lang,
            phoneme: hasCustomPh ? n.phoneme : null,
          };
        }),
      }));
    },
    [mutateTrack]
  );

  // Undo / Redo (supports note/slot track snapshots, backing timeline offsets, and unified AI transactions)
  const handleUndo = useCallback(() => {
    if (undoStack.length === 0) return;
    const entry = undoStack[undoStack.length - 1];
    if (entry.kind === "backing_offset") {
      setUndoStack((s) => s.slice(0, -1));
      setRedoStack((s) => [...s.slice(-(MAX_HISTORY - 1)), entry]);
      backingOffsetMsRef.current = entry.prevMs;
      setBackingOffsetMs(entry.prevMs);
      audioEngine.updateBackingOffset(entry.prevMs);
      return;
    }
    if (entry.kind === "ai_transaction") {
      setUndoStack((s) => s.slice(0, -1));
      setRedoStack((s) => [...s.slice(-(MAX_HISTORY - 1)), entry]);
      setLivePreviewParams(null);
      const restored = cloneProject(entry.beforeProject);
      aiSyncRevisionRef.current += 1;
      projectRef.current = restored;
      setProject(restored);
      for (const trk of restored.tracks) {
        audioEngine.refreshTrackParams(trk.id, trk.params ?? null);
      }
      audioEngine.updateTrackMix(restored.tracks);
      const actIdx = Math.max(
        0,
        Math.min(restored.active_track_index ?? 0, Math.max(0, restored.tracks.length - 1))
      );
      const actTrk = restored.tracks[actIdx];
      if (actTrk && (actTrk.notes.length > 0 || actTrk.slots.length > 0)) {
        bumpTrackAlignSeq(actTrk.id);
        void runSlotAlignment(actTrk, restored.rules, actIdx, restored.project_id);
      }
      aiLocalRevertInFlightRef.current.add(entry.txId);
      window.setTimeout(() => aiLocalRevertInFlightRef.current.delete(entry.txId), 2500);
      void revertAiTransactionApi(entry.txId, "single")
        .catch(() => revertAiTransactionApi(entry.txId, "checkpoint"))
        .catch(() => {});
      showToast(
        t("app.toast.aiStepUndone", { title: entry.title || t("app.ai.defaultEditTitle") }),
        "info"
      );
      return;
    }
    if (!project || !activeTrack) return;
    const matchedIdx = project.tracks.findIndex((t) => t.id === entry.trackId);
    const trackIdx = matchedIdx >= 0 ? matchedIdx : project.active_track_index;
    const currentTrack = project.tracks[trackIdx];
    if (!currentTrack) return;
    setUndoStack((s) => s.slice(0, -1));
    setRedoStack((s) => [
      ...s.slice(-(MAX_HISTORY - 1)),
      {
        kind: "track",
        trackId: currentTrack.id,
        snapshot: cloneTrack(currentTrack),
        paramsOnly: entry.paramsOnly,
      },
    ]);
    setLivePreviewParams(null);
    const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? entry.snapshot : t));
    setProject({ ...project, tracks: nextTracks });
    audioEngine.refreshTrackParams(entry.snapshot.id, entry.snapshot.params ?? null);
    if (!entry.paramsOnly) {
      bumpTrackAlignSeq(entry.snapshot.id);
      void runSlotAlignment(entry.snapshot, project.rules, trackIdx, project.project_id);
    }
  }, [project, activeTrack, undoStack, bumpTrackAlignSeq, runSlotAlignment, showToast]);

  const handleRedo = useCallback(() => {
    if (redoStack.length === 0) return;
    const entry = redoStack[redoStack.length - 1];
    if (entry.kind === "backing_offset") {
      setRedoStack((s) => s.slice(0, -1));
      setUndoStack((s) => [...s.slice(-(MAX_HISTORY - 1)), entry]);
      backingOffsetMsRef.current = entry.nextMs;
      setBackingOffsetMs(entry.nextMs);
      audioEngine.updateBackingOffset(entry.nextMs);
      return;
    }
    if (entry.kind === "ai_transaction") {
      setRedoStack((s) => s.slice(0, -1));
      setUndoStack((s) => [...s.slice(-(MAX_HISTORY - 1)), entry]);
      setLivePreviewParams(null);
      const restored = cloneProject(entry.afterProject);
      aiSyncRevisionRef.current += 1;
      projectRef.current = restored;
      setProject(restored);
      for (const trk of restored.tracks) {
        audioEngine.refreshTrackParams(trk.id, trk.params ?? null);
      }
      audioEngine.updateTrackMix(restored.tracks);
      const actIdx = Math.max(
        0,
        Math.min(restored.active_track_index ?? 0, Math.max(0, restored.tracks.length - 1))
      );
      const actTrk = restored.tracks[actIdx];
      if (actTrk && (actTrk.notes.length > 0 || actTrk.slots.length > 0)) {
        bumpTrackAlignSeq(actTrk.id);
        void runSlotAlignment(actTrk, restored.rules, actIdx, restored.project_id);
      }
      aiLocalRevertInFlightRef.current.add(entry.txId);
      window.setTimeout(() => aiLocalRevertInFlightRef.current.delete(entry.txId), 2500);
      void redoAiTransactionApi(entry.txId).catch(() => {});
      showToast(
        t("app.toast.aiStepRedone", { title: entry.title || t("app.ai.defaultEditTitle") }),
        "info"
      );
      return;
    }
    if (!project || !activeTrack) return;
    const matchedIdx = project.tracks.findIndex((t) => t.id === entry.trackId);
    const trackIdx = matchedIdx >= 0 ? matchedIdx : project.active_track_index;
    const currentTrack = project.tracks[trackIdx];
    if (!currentTrack) return;
    setRedoStack((s) => s.slice(0, -1));
    setUndoStack((s) => [
      ...s.slice(-(MAX_HISTORY - 1)),
      {
        kind: "track",
        trackId: currentTrack.id,
        snapshot: cloneTrack(currentTrack),
        paramsOnly: entry.paramsOnly,
      },
    ]);
    setLivePreviewParams(null);
    const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? entry.snapshot : t));
    setProject({ ...project, tracks: nextTracks });
    audioEngine.refreshTrackParams(entry.snapshot.id, entry.snapshot.params ?? null);
    if (!entry.paramsOnly) {
      bumpTrackAlignSeq(entry.snapshot.id);
      void runSlotAlignment(entry.snapshot, project.rules, trackIdx, project.project_id);
    }
  }, [project, activeTrack, redoStack, bumpTrackAlignSeq, runSlotAlignment, showToast]);

  // Target engine switching
  const handleEngineChange = useCallback(
    (engine: EngineType) => {
      if (!project || !activeTrack) return;
      const nextRules: VocalRulesConfig = {
        ...project.rules,
        target_engine: engine,
        sokuon_strategy:
          engine === "cevio" ||
          engine === "synthv" ||
          engine === "voisona" ||
          engine === "ace" ||
          engine === "diffsinger" ||
          engine === "openutau"
            ? "native"
            : "shorten_prev",
      };
      setProject({ ...project, rules: nextRules });
      void runSlotAlignment(activeTrack, nextRules, project.active_track_index, project.project_id);
    },
    [project, activeTrack, runSlotAlignment]
  );

  const handleRulesChange = useCallback(
    (nextRules: VocalRulesConfig) => {
      if (!project || !activeTrack) return;
      setProject({ ...project, rules: nextRules });
      void runSlotAlignment(activeTrack, nextRules, project.active_track_index, project.project_id);
    },
    [project, activeTrack, runSlotAlignment]
  );

  // Switch active track's rendering language (ja / zh / en) independently of compatible multilingual singers
  const handleSelectLyricLanguage = useCallback(
    (lang: LyricLanguage) => {
      const curSettings = settingsRef.current;
      let missingLangNotice = false;
      let switchedBank: InstalledDiffSingerBank | null = null;
      let trackVoicePatch: Partial<TrackItem> | null = null;
      let updateGlobalSettings: ((prev: StudioSettings) => StudioSettings) | null = null;

      const hasTrackDs = Boolean(activeTrack?.diffsinger_bank_id);
      const hasTrackVv = !hasTrackDs && typeof activeTrack?.singer_id === "number";

      if (hasTrackDs && activeTrack?.diffsinger_bank_id) {
        const trackBank = installedDiffSingerMap.get(activeTrack.diffsinger_bank_id) ?? null;
        if (!trackBank || !bankSupportsLanguage(trackBank.languages, lang)) {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            switchedBank = match;
            trackVoicePatch = {
              singer_id: null,
              diffsinger_bank_id: match.id,
              diffsinger_speaker: match.speakers[0] ?? null,
            };
          } else if (lang === "ja" && builtinStatus?.ready) {
            trackVoicePatch = {
              singer_id: curSettings.aiSingerId,
              diffsinger_bank_id: null,
              diffsinger_speaker: null,
            };
          } else {
            missingLangNotice = true;
          }
        }
      } else if (hasTrackVv) {
        if (lang !== "ja") {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            switchedBank = match;
            trackVoicePatch = {
              singer_id: null,
              diffsinger_bank_id: match.id,
              diffsinger_speaker: match.speakers[0] ?? null,
            };
          } else {
            trackVoicePatch = { singer_id: null };
            missingLangNotice = true;
          }
        }
      } else {
        // Active track uses global singer
        const globalBank =
          curSettings.auditionMode === "diffsinger" && curSettings.diffsingerBankId
            ? installedDiffSingerMap.get(curSettings.diffsingerBankId) ?? null
            : null;
        const keepGlobalDiffSinger =
          curSettings.auditionMode === "diffsinger" &&
          Boolean(globalBank && bankSupportsLanguage(globalBank.languages, lang));
        const keepGlobalJa =
          !keepGlobalDiffSinger &&
          lang === "ja" &&
          (curSettings.auditionMode === "ai" ||
            (curSettings.auditionMode === "utau" && Boolean(loadedUtau)));

        if (!keepGlobalDiffSinger && !keepGlobalJa) {
          const match = findCompatibleDiffSinger(lang);
          if (match) {
            switchedBank = match;
            updateGlobalSettings = (prev) => ({
              ...prev,
              auditionMode: "diffsinger",
              diffsingerBankId: match.id,
              diffsingerSpeaker: match.speakers[0] ?? null,
            });
          } else if (lang === "ja" && builtinStatus?.ready) {
            updateGlobalSettings = (prev) =>
              prev.auditionMode === "ai" ? prev : { ...prev, auditionMode: "ai" };
          } else {
            missingLangNotice = true;
          }
        }
      }

      if (project && activeTrack) {
        const nextRules: VocalRulesConfig = {
          ...project.rules,
          lyric_language: lang,
        };
        const updatedTracks = project.tracks.map((t, i) =>
          i === project.active_track_index
            ? { ...t, ...(trackVoicePatch ?? {}), lyric_language: lang }
            : t
        );
        const updatedTrack = updatedTracks[project.active_track_index];
        setProject({ ...project, rules: nextRules, tracks: updatedTracks });
        if (updatedTrack) {
          bumpTrackAlignSeq(updatedTrack.id);
        }
        if (updatedTrack && (updatedTrack.notes.length > 0 || updatedTrack.slots.length > 0)) {
          void runSlotAlignment(
            updatedTrack,
            nextRules,
            project.active_track_index,
            project.project_id
          );
        }
      }

      if (updateGlobalSettings) {
        setSettings(updateGlobalSettings);
      }

      if (switchedBank && switchedBank.vocoder_ready === false) {
        notifyMissingVocoder(switchedBank, { force: true, reason: "select" });
      }

      if (missingLangNotice) {
        const langLabel = t(`app.lyricLang.${lang}`);
        showToast(
          t("app.toast.noVoicebankForLang", { lang: langLabel }),
          "info",
          {
            label: t("app.action.openVoicebankHub"),
            onClick: () => openVoicebankHub(lang),
          }
        );
      }
    },
    [
      project,
      activeTrack,
      bumpTrackAlignSeq,
      runSlotAlignment,
      installedDiffSingerMap,
      findCompatibleDiffSinger,
      builtinStatus?.ready,
      loadedUtau,
      notifyMissingVocoder,
      showToast,
      openVoicebankHub,
    ]
  );

  const handleSelectDiffSinger = useCallback(
    (bankId: string, speaker?: string | null, lang?: LyricLanguage) => {
      const bank = installedDiffSingerMap.get(bankId);
      const nextSpeaker = speaker !== undefined ? speaker : (bank?.speakers[0] ?? null);

      setSettings((prev) => ({
        ...prev,
        auditionMode: "diffsinger",
        diffsingerBankId: bankId,
        diffsingerSpeaker: nextSpeaker,
      }));

      if (bank && bank.vocoder_ready === false) {
        notifyMissingVocoder(bank, { force: true, reason: "select" });
      }

      if (!project || !activeTrack) return;

      const hadTrackVoiceOverride =
        Boolean(activeTrack.diffsinger_bank_id) || typeof activeTrack.singer_id === "number";
      const curLang = activeTrack.lyric_language
        ? normalizeLyricLanguage(activeTrack.lyric_language)
        : normalizeLyricLanguage(project.rules.lyric_language);

      // Only switch language when explicitly requested (and supported) or when the new bank does not support curLang
      let targetLang: LyricLanguage | null = null;
      if (lang !== undefined && (!bank || bankSupportsLanguage(bank.languages, lang))) {
        targetLang = lang;
      } else if (bank && !bankSupportsLanguage(bank.languages, curLang)) {
        targetLang = normalizeLyricLanguage(bank.primary_language || bank.languages[0] || "ja");
      }

      const langChanged = Boolean(
        targetLang &&
          (project.rules.lyric_language !== targetLang ||
            activeTrack.lyric_language !== targetLang)
      );

      if (!hadTrackVoiceOverride && !langChanged) return;

      const nextRules: VocalRulesConfig =
        langChanged && targetLang
          ? { ...project.rules, lyric_language: targetLang }
          : project.rules;
      const updatedTracks = project.tracks.map((t, i) => {
        if (i !== project.active_track_index) return t;
        return {
          ...t,
          ...(hadTrackVoiceOverride
            ? {
                singer_id: null,
                diffsinger_bank_id: bankId,
                diffsinger_speaker: nextSpeaker,
              }
            : {}),
          ...(langChanged && targetLang ? { lyric_language: targetLang } : {}),
        };
      });
      const updatedTrack = updatedTracks[project.active_track_index];
      setProject({ ...project, rules: nextRules, tracks: updatedTracks });
      if (langChanged && updatedTrack) {
        bumpTrackAlignSeq(updatedTrack.id);
      }
      if (
        langChanged &&
        updatedTrack &&
        (updatedTrack.notes.length > 0 || updatedTrack.slots.length > 0)
      ) {
        void runSlotAlignment(
          updatedTrack,
          nextRules,
          project.active_track_index,
          project.project_id
        );
      }
    },
    [
      installedDiffSingerMap,
      notifyMissingVocoder,
      project,
      activeTrack,
      bumpTrackAlignSeq,
      runSlotAlignment,
    ]
  );

  const handleSelectAiSinger = useCallback(
    (singerId: number) => {
      setSettings((prev) => ({
        ...prev,
        auditionMode: "ai",
        aiSingerId: singerId,
      }));

      if (!project || !activeTrack) return;

      const hadTrackVoiceOverride =
        Boolean(activeTrack.diffsinger_bank_id) || typeof activeTrack.singer_id === "number";
      const curLang = activeTrack.lyric_language
        ? normalizeLyricLanguage(activeTrack.lyric_language)
        : normalizeLyricLanguage(project.rules.lyric_language);
      const needSwitchToJa = curLang !== "ja" || project.rules.lyric_language !== "ja";

      if (!hadTrackVoiceOverride && !needSwitchToJa) return;

      const nextRules: VocalRulesConfig = needSwitchToJa
        ? { ...project.rules, lyric_language: "ja" }
        : project.rules;
      const updatedTracks = project.tracks.map((t, i) => {
        if (i !== project.active_track_index) return t;
        return {
          ...t,
          ...(hadTrackVoiceOverride
            ? {
                singer_id: singerId,
                diffsinger_bank_id: null,
                diffsinger_speaker: null,
              }
            : {}),
          ...(needSwitchToJa ? { lyric_language: "ja" as LyricLanguage } : {}),
        };
      });
      const updatedTrack = updatedTracks[project.active_track_index];
      setProject({ ...project, rules: nextRules, tracks: updatedTracks });
      if (needSwitchToJa && updatedTrack) {
        bumpTrackAlignSeq(updatedTrack.id);
      }
      if (
        needSwitchToJa &&
        updatedTrack &&
        (updatedTrack.notes.length > 0 || updatedTrack.slots.length > 0)
      ) {
        void runSlotAlignment(
          updatedTrack,
          nextRules,
          project.active_track_index,
          project.project_id
        );
      }
    },
    [project, activeTrack, bumpTrackAlignSeq, runSlotAlignment]
  );

  const handleSelectAuditionMode = useCallback(
    (mode: AuditionMode) => {
      setSettings((prev) => ({ ...prev, auditionMode: mode }));
      if (mode !== "utau" || !project || !activeTrack) return;
      const hadTrackVoiceOverride =
        Boolean(activeTrack.diffsinger_bank_id) || typeof activeTrack.singer_id === "number";
      if (!hadTrackVoiceOverride) return;
      const updatedTracks = project.tracks.map((t, i) =>
        i === project.active_track_index
          ? { ...t, singer_id: null, diffsinger_bank_id: null, diffsinger_speaker: null }
          : t
      );
      setProject({ ...project, tracks: updatedTracks });
    },
    [project, activeTrack]
  );

  // Voicebank Hub operations (refresh catalog, enqueue batch download, cancel, uninstall, local import)
  const handleRefreshVoicebankCatalog = useCallback(async () => {
    setVoicebankRefreshing(true);
    try {
      const st = await refreshVoicebankCatalogApi(settingsRef.current.useUpdateMirrors);
      setVoicebankCatalog(st);
      if (st.refreshed === false) {
        showToast(t("app.toast.catalogKeptBuiltin"), "info");
      } else {
        showToast(t("app.toast.catalogRefreshed"), "ok");
      }
    } catch (err) {
      showToast(
        t("app.toast.catalogRefreshFailed", {
          error: err instanceof Error ? err.message : t("app.err.networkUnavailable"),
        }),
        "error"
      );
    } finally {
      setVoicebankRefreshing(false);
    }
  }, [showToast]);

  const handleCancelVoicebankDownload = useCallback(
    async (bankId?: string | null) => {
      try {
        const st = await cancelVoicebankDownloadApi(bankId ?? null);
        setVoicebankCatalog(st);
        showToast(t("app.toast.downloadCancelled"), "info");
      } catch (err) {
        showToast(
          t("app.toast.downloadCancelFailed", {
            error: err instanceof Error ? err.message : t("app.err.operationBlocked"),
          }),
          "error"
        );
      }
    },
    [showToast]
  );

  const handleUninstallVoicebank = useCallback(
    async (bankId: string) => {
      try {
        const res = await uninstallVoicebankApi(bankId);
        audioEngine.clearPreviewCache(`ds:${bankId}:`);
        const extracted = extractCatalogState(res);
        if (extracted) {
          setVoicebankCatalog(extracted);
        } else {
          const fresh = await getVoicebankCatalogApi();
          setVoicebankCatalog(fresh);
        }
        setSettings((prev) => {
          if (prev.diffsingerBankId === bankId) {
            return {
              ...prev,
              auditionMode: "ai",
              diffsingerBankId: null,
              diffsingerSpeaker: null,
            };
          }
          return prev;
        });
        showToast(t("app.toast.voicebankUninstalled"), "ok");
      } catch (err) {
        showToast(
          t("app.toast.voicebankUninstallFailed", {
            error: err instanceof Error ? err.message : t("app.err.fileInUse"),
          }),
          "error"
        );
      }
    },
    [showToast]
  );

  const handleImportLocalDiffSingerPath = useCallback(
    async (pickedPath: string) => {
      try {
        const res = await importLocalDiffSingerApi(pickedPath);
        const extracted = extractCatalogState(res);
        if (extracted) {
          setVoicebankCatalog(extracted);
        } else {
          const fresh = await getVoicebankCatalogApi();
          setVoicebankCatalog(fresh);
        }
        const importedBank = res.imported ?? res.bank ?? res.installed_bank ?? null;
        if (importedBank) {
          audioEngine.clearPreviewCache(`ds:${importedBank.id}:`);
          showToast(t("app.toast.localBankImportedNamed", { name: importedBank.name }), "ok");
        } else {
          showToast(t("app.toast.localBankImported"), "ok");
        }
      } catch (err) {
        showToast(
          t("app.toast.localBankImportFailed", {
            error: err instanceof Error ? err.message : t("app.err.missingDsConfig"),
          }),
          "error"
        );
      }
    },
    [showToast]
  );

  const handleImportLocalDiffSingerZip = useCallback(async () => {
    const picker = window.pywebview?.api?.pick_diffsinger_archive;
    if (typeof picker !== "function") return;
    let picked: string | null = null;
    try {
      picked = await picker();
    } catch (err) {
      showToast(
        t("app.toast.pickArchiveFailed", {
          error: err instanceof Error ? err.message : t("app.err.invalidFilePath"),
        }),
        "error"
      );
      return;
    }
    if (!picked) return;
    await handleImportLocalDiffSingerPath(picked);
  }, [handleImportLocalDiffSingerPath, showToast]);

  const handleImportLocalDiffSingerDir = useCallback(async () => {
    const picker = window.pywebview?.api?.pick_voicebank_dir;
    if (typeof picker !== "function") return;
    let picked: string | null = null;
    try {
      picked = await picker();
    } catch (err) {
      showToast(
        t("app.toast.pickFolderFailed", {
          error: err instanceof Error ? err.message : t("app.err.invalidFolderPath"),
        }),
        "error"
      );
      return;
    }
    if (!picked) return;
    await handleImportLocalDiffSingerPath(picked);
  }, [handleImportLocalDiffSingerPath, showToast]);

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

  // Unified voicebank preview spec builder:
  // - Filled lyric notes sing their exact lyric (and slur notes inherit the head syllable)
  // - Empty / newly drawn / keyboard / skipped notes uniformly sing the active singer's default vowel
  // - Shares one unified 1.0s cache & anchor group across draw, hold, drag, double-click, and transpose
  const buildNotePreviewSpec = useCallback(
    (note: NoteItem, overridePitch?: number, overrideTrack?: TrackItem) => {
      const sourceTrack = overrideTrack ?? activeTrack;
      const pitch = Math.max(24, Math.min(108, Math.round(overridePitch ?? note.key_number)));
      const vel = Math.max(1, Math.min(127, Math.round(note.velocity || 86)));
      const velNorm = Math.max(0.2, Math.min(1, vel / 127));
      const rawLyric = (note.custom_lyric || note.lyric || "").trim();
      const hasLyric = Boolean(rawLyric) && !note.is_skipped;

      const projectLang = normalizeLyricLanguage(project?.rules?.lyric_language);
      const resolvedVoice = resolveTrackVoice(sourceTrack);
      let effNoteLang = resolveNoteEffectiveLanguageInTrack(note, sourceTrack, projectLang);
      let headNoteForSlur: NoteItem | null = null;

      if (hasLyric && (note.is_slur || rawLyric === "-" || rawLyric === "ー") && sourceTrack) {
        const idx = sourceTrack.notes.findIndex((n) => n.id === note.id);
        for (let k = idx - 1; k >= 0; k--) {
          const cand = sourceTrack.notes[k];
          const candLyr = (cand.custom_lyric || cand.lyric || "").trim();
          if (!cand.is_slur && !cand.is_skipped && candLyr && candLyr !== "-" && candLyr !== "ー") {
            headNoteForSlur = cand;
            if (!note.lyric_language) {
              effNoteLang = resolveNoteEffectiveLanguageInTrack(cand, sourceTrack, projectLang);
            }
            break;
          }
        }
      }

      const dsBank =
        resolvedVoice.kind === "diffsinger"
          ? installedDiffSingerMap.get(resolvedVoice.bankId) ?? null
          : null;
      const voiceLang: LyricLanguage =
        resolvedVoice.kind === "diffsinger"
          ? dsBank && bankSupportsLanguage(dsBank.languages, effNoteLang)
            ? effNoteLang
            : resolvedVoice.language
          : resolvedVoice.kind === "voicevox" || resolvedVoice.kind === "utau"
            ? "ja"
            : effNoteLang;

      const defaultVowel = defaultPreviewVowel(voiceLang);

      let resolvedLyric = defaultVowel;
      let cacheLyric = "";
      let isDefaultVowel = true;
      let effectivePhoneme: string | null = null;
      let effectiveCustomPhoneme: string | null = null;

      if (hasLyric) {
        if (note.is_slur || rawLyric === "-" || rawLyric === "ー") {
          const headLyric = headNoteForSlur
            ? (headNoteForSlur.custom_lyric || headNoteForSlur.lyric || "").trim()
            : "";
          if (headLyric) {
            resolvedLyric = headLyric;
            cacheLyric = `slur:${headLyric}`;
            effectivePhoneme = headNoteForSlur?.phoneme ?? null;
            effectiveCustomPhoneme = headNoteForSlur?.custom_phoneme ?? null;
            isDefaultVowel =
              resolvedLyric === defaultVowel && !effectivePhoneme && !effectiveCustomPhoneme;
          }
        } else {
          resolvedLyric = rawLyric;
          cacheLyric = rawLyric;
          effectivePhoneme = note.phoneme ?? null;
          effectiveCustomPhoneme = note.custom_phoneme ?? null;
          isDefaultVowel =
            resolvedLyric === defaultVowel && !effectivePhoneme && !effectiveCustomPhoneme;
        }
      }

      const cachePhoneme = (effectiveCustomPhoneme || effectivePhoneme || "").trim();
      const sourceTrackParams =
        note.id === "__sustain_pitch__"
          ? null
          : overrideTrack !== undefined
            ? (overrideTrack.params ?? null)
            : effectiveActiveTrackParams;
      const { params: localPreviewParams, sig: localPreviewSig } = extractNotePreviewParams(
        sourceTrackParams,
        note,
        960
      );
      if (localPreviewSig) {
        isDefaultVowel = false;
      }
      const paramsSuffix = localPreviewSig ? `:p:${localPreviewSig}` : "";
      const renderNotes: NoteItem[] = [
        {
          ...note,
          start_pos: 0,
          length: 960,
          key_number: pitch,
          velocity: vel,
          lyric: resolvedLyric,
          custom_lyric: null,
          phoneme: effectivePhoneme,
          custom_phoneme: effectiveCustomPhoneme,
          lyric_language: voiceLang,
          is_slur: false,
          is_skipped: false,
        },
      ];

      if (resolvedVoice.kind === "diffsinger") {
        const voiceKey = `ds:${resolvedVoice.bankId}:${resolvedVoice.speaker ?? ""}:${voiceLang}`;
        const groupKey = isDefaultVowel
          ? `${voiceKey}:__vowel__`
          : `${voiceKey}:lyr:${cacheLyric}:${cachePhoneme}${paramsSuffix}`;
        return {
          sourceTrack,
          resolvedVoice,
          pitch,
          velNorm,
          lyric: resolvedLyric,
          mode: "ai" as AuditionMode,
          rendered: {
            cacheKey: `${groupKey}:${pitch}`,
            groupKey,
            midi: pitch,
            trimStartSec: 0,
            maxOneShotSec: 0.4,
            fetchWav: (signal?: AbortSignal) =>
              renderDiffSingerWavApi(
                {
                  bank_id: resolvedVoice.bankId,
                  speaker: resolvedVoice.speaker,
                  language: voiceLang,
                  notes: renderNotes,
                  tempos: [{ position: 0, bpm: 120 }],
                  ticks_per_beat: 480,
                  fast_preview: true,
                  params: localPreviewParams,
                },
                signal
              ),
          },
        };
      }

      if (resolvedVoice.kind === "voicevox") {
        const leadFrames = builtinStatus?.lead_in_frames ?? 15;
        const frameRate = builtinStatus?.frame_rate ?? 93.75;
        const trimSec = Math.max(0, leadFrames / frameRate - 0.015);
        const voiceKey = `ai:${resolvedVoice.singerId}`;
        const groupKey = isDefaultVowel
          ? `${voiceKey}:__vowel__`
          : `${voiceKey}:lyr:${cacheLyric}:${cachePhoneme}${paramsSuffix}`;
        return {
          sourceTrack,
          resolvedVoice,
          pitch,
          velNorm,
          lyric: resolvedLyric,
          mode: "ai" as AuditionMode,
          rendered: {
            cacheKey: `${groupKey}:${pitch}`,
            groupKey,
            midi: pitch,
            trimStartSec: trimSec,
            maxOneShotSec: 0.4,
            fetchWav: (signal?: AbortSignal) =>
              renderBuiltinSingerWavApi(
                {
                  singer_id: resolvedVoice.singerId,
                  notes: renderNotes,
                  tempos: [{ position: 0, bpm: 120 }],
                  ticks_per_beat: 480,
                  params: localPreviewParams,
                },
                signal
              ),
          },
        };
      }

      if (resolvedVoice.kind === "utau") {
        const voiceKey = `utau:${resolvedVoice.voicebankId}`;
        const groupKey = isDefaultVowel
          ? `${voiceKey}:__vowel__`
          : `${voiceKey}:lyr:${cacheLyric}:${cachePhoneme}`;
        return {
          sourceTrack,
          resolvedVoice,
          pitch,
          velNorm,
          lyric: resolvedLyric,
          mode: "utau" as AuditionMode,
          rendered: {
            cacheKey: `${groupKey}:${pitch}`,
            groupKey,
            midi: pitch,
            trimStartSec: 0,
            maxOneShotSec: 0.4,
            fetchWav: (signal?: AbortSignal) =>
              renderUtauWavApi(
                {
                  voicebank_id: resolvedVoice.voicebankId,
                  notes: renderNotes,
                  tempos: [{ position: 0, bpm: 120 }],
                  ticks_per_beat: 480,
                },
                signal
              ),
          },
        };
      }

      return {
        sourceTrack,
        resolvedVoice,
        pitch,
        velNorm,
        lyric: resolvedLyric,
        mode: "vocal" as AuditionMode,
        rendered: undefined,
      };
    },
    [
      activeTrack,
      effectiveActiveTrackParams,
      project?.rules?.lyric_language,
      installedDiffSingerMap,
      resolveTrackVoice,
      builtinStatus?.lead_in_frames,
      builtinStatus?.frame_rate,
    ]
  );

  // Sing a clicked/transposed/double-clicked note with the active voicebank (filled -> lyric; empty -> default vowel)
  const handlePreviewNote = useCallback(
    (note: NoteItem, overridePitch?: number, immediate = true, overrideTrack?: TrackItem) => {
      if (dragPreviewTimerRef.current !== null) {
        window.clearTimeout(dragPreviewTimerRef.current);
        dragPreviewTimerRef.current = null;
      }

      const spec = buildNotePreviewSpec(note, overridePitch, overrideTrack);
      const run = () => {
        if (spec.resolvedVoice.kind !== "diffsinger") {
          const missingVocBank = getMissingVocoderBankForTrack(spec.sourceTrack);
          if (missingVocBank) {
            notifyMissingVocoder(missingVocBank, { reason: "audition" });
          }
        }

        if (spec.rendered) {
          void audioEngine.triggerRenderedNotePreview({
            cacheKey: spec.rendered.cacheKey,
            groupKey: spec.rendered.groupKey,
            midi: spec.rendered.midi,
            trimStartSec: spec.rendered.trimStartSec,
            maxDurationSec: spec.rendered.maxOneShotSec,
            velocityNorm: spec.velNorm,
            fallbackMidi: spec.pitch,
            fallbackLyric: spec.lyric,
            fetchWav: spec.rendered.fetchWav,
          });
          return;
        }

        audioEngine.triggerPreview(spec.pitch, 0.24, spec.velNorm, "vocal", spec.lyric);
      };

      if (immediate) {
        run();
      } else {
        dragPreviewTimerRef.current = window.setTimeout(run, 55);
      }
    },
    [buildNotePreviewSpec, getMissingVocoderBankForTrack, notifyMissingVocoder]
  );

  const handlePreviewKeyboardKey = useCallback(
    (pitch: number) => {
      handlePreviewNote(makePitchTemplateNote(pitch), pitch, true);
    },
    [handlePreviewNote]
  );

  // Sustained voice audition builders (hold note / draw note / hold piano key -> continuous singing)
  const buildNoteSustainedParams = useCallback(
    (note: NoteItem, overridePitch?: number, overrideTrack?: TrackItem): SustainedPreviewParams => {
      const spec = buildNotePreviewSpec(note, overridePitch, overrideTrack);
      return {
        midi: spec.pitch,
        velocityNorm: spec.velNorm,
        mode: spec.mode,
        lyric: spec.lyric,
        rendered: spec.rendered,
      };
    },
    [buildNotePreviewSpec]
  );

  const handleStartNoteSustain = useCallback(
    (note: NoteItem, overridePitch?: number, overrideTrack?: TrackItem) => {
      const sourceTrack = overrideTrack ?? activeTrack;
      const resolved = resolveTrackVoice(sourceTrack);
      if (resolved.kind !== "diffsinger") {
        const missingVocBank = getMissingVocoderBankForTrack(sourceTrack);
        if (missingVocBank) {
          notifyMissingVocoder(missingVocBank, { reason: "audition" });
        }
      }
      audioEngine.startSustainedPreview(buildNoteSustainedParams(note, overridePitch, overrideTrack));
    },
    [
      activeTrack,
      resolveTrackVoice,
      getMissingVocoderBankForTrack,
      notifyMissingVocoder,
      buildNoteSustainedParams,
    ]
  );

  const handleUpdateNoteSustainPitch = useCallback(
    (note: NoteItem, nextPitch: number, overrideTrack?: TrackItem) => {
      audioEngine.updateSustainedPreviewPitch(buildNoteSustainedParams(note, nextPitch, overrideTrack));
    },
    [buildNoteSustainedParams]
  );

  const handleStartPitchSustain = useCallback(
    (pitch: number) => {
      const resolved = resolveTrackVoice(activeTrack);
      if (resolved.kind !== "diffsinger") {
        const missingVocBank = getMissingVocoderBankForTrack(activeTrack);
        if (missingVocBank) {
          notifyMissingVocoder(missingVocBank, { reason: "audition" });
        }
      }
      audioEngine.startSustainedPreview(
        buildNoteSustainedParams(makePitchTemplateNote(pitch), pitch)
      );
    },
    [
      activeTrack,
      resolveTrackVoice,
      getMissingVocoderBankForTrack,
      notifyMissingVocoder,
      buildNoteSustainedParams,
    ]
  );

  const handleUpdatePitchSustain = useCallback(
    (pitch: number) => {
      audioEngine.updateSustainedPreviewPitch(
        buildNoteSustainedParams(makePitchTemplateNote(pitch), pitch)
      );
    },
    [buildNoteSustainedParams]
  );

  const handleStopSustain = useCallback(() => {
    audioEngine.stopSustainedPreview();
  }, []);

  // Real-time chunked streaming multi-track playback (supports mixed VOICEVOX + DiffSinger multi-track choir)
  const startAudition = useCallback(
    async (
      fromTick: number,
      overrideRange?: { start: number; end: number } | null,
      overrideLoop?: boolean,
      overrideTracks?: TrackItem[]
    ) => {
      const tracksToPlay = overrideTracks ?? project?.tracks ?? [];
      if (!project || tracksToPlay.length === 0) return;
      audioEngine.stopSustainedPreview();
      const mySeq = ++playSeqRef.current;
      setIsPlaying(true);

      const range = overrideRange !== undefined ? overrideRange : activePlayRange;
      const shouldLoop = Boolean(range) && (overrideLoop !== undefined ? overrideLoop : loopEnabled);
      const leadFrames = builtinStatus?.lead_in_frames ?? 15;
      const frameRate = builtinStatus?.frame_rate ?? 93.75;
      const voicevoxLeadInSec = leadFrames / frameRate;

      // Resolve each track's engine so mixed VOICEVOX + DiffSinger tracks render and mix simultaneously
      const virtualDsMap = new Map<
        number,
        { bankId: string; speaker: string | null; language: LyricLanguage }
      >();
      let hasVoicevoxTrack = false;
      let hasDiffSingerTrack = false;
      let hasUtauTrack = false;

      const hasSolo = tracksToPlay.some((t) => t.solo);
      const activeTrackId = activeTrack?.id ?? null;
      const projectLang = normalizeLyricLanguage(project.rules.lyric_language);
      let missingVocoderBankForPlayback: InstalledDiffSingerBank | null = null;
      const resolvedTracks: TrackItem[] = [];

      for (const trk of tracksToPlay) {
        if (trk.track_type === "instrumental") {
          resolvedTracks.push(trk);
          continue;
        }
        const rv = resolveTrackVoice(trk);
        const materializedNotes = materializeTrackNotesWithEffectiveLang(trk, projectLang);
        const isAudible = (hasSolo ? trk.solo : !trk.muted) && trk.notes.length > 0;
        if (isAudible && rv.kind !== "diffsinger") {
          const missingVoc = getMissingVocoderBankForTrack(trk);
          if (missingVoc && (!missingVocoderBankForPlayback || trk.id === activeTrackId)) {
            missingVocoderBankForPlayback = missingVoc;
          }
        }
        if (rv.kind === "diffsinger") {
          hasDiffSingerTrack = true;
          const virtId = diffsingerVirtualId(rv.bankId, rv.speaker, rv.language);
          virtualDsMap.set(virtId, {
            bankId: rv.bankId,
            speaker: rv.speaker,
            language: rv.language,
          });
          resolvedTracks.push({ ...trk, notes: materializedNotes, singer_id: virtId });
          continue;
        }
        if (rv.kind === "voicevox") {
          hasVoicevoxTrack = true;
          resolvedTracks.push({ ...trk, notes: materializedNotes, singer_id: rv.singerId });
          continue;
        }
        if (rv.kind === "utau") {
          hasUtauTrack = true;
        }
        resolvedTracks.push({ ...trk, notes: materializedNotes });
      }

      if (missingVocoderBankForPlayback) {
        notifyMissingVocoder(missingVocoderBankForPlayback, { reason: "audition" });
      }

      const useAiOrDsStream = hasVoicevoxTrack || hasDiffSingerTrack;
      const effectiveMode: AuditionMode =
        useAiOrDsStream
          ? "ai"
          : hasUtauTrack && loadedUtau
            ? "utau"
            : "hybrid";
      const effectiveLeadInSec = hasVoicevoxTrack ? voicevoxLeadInSec : 0;

      await audioEngine.startPlayback({
        tracks: resolvedTracks,
        tempos: project.tempos,
        timeSignatures: project.time_signatures,
        ticksPerBeat: project.ticks_per_beat,
        fromTick,
        playRange: range,
        loop: shouldLoop,
        metronome,
        mode: effectiveMode,
        defaultAiSingerId: settings.aiSingerId,
        aiLeadInSec: effectiveLeadInSec,
        utauVoicebankId: loadedUtau?.voicebank_id ?? null,
        backingVolume: settings.backingVolume,
        backingOffsetMs: backingOffsetMsRef.current,
        backingMuted,
        fetchAiChunk: useAiOrDsStream
          ? async (singerId, notes, signal, chunkParams) => {
              const dsTarget = virtualDsMap.get(singerId);
              if (dsTarget) {
                return renderDiffSingerWavWithMetaApi(
                  {
                    bank_id: dsTarget.bankId,
                    speaker: dsTarget.speaker,
                    language: dsTarget.language,
                    notes,
                    tempos: project.tempos,
                    ticks_per_beat: project.ticks_per_beat,
                    fast_preview: false,
                    params: chunkParams,
                  },
                  signal
                );
              }
              const vvWav = await renderBuiltinSingerWavApi(
                {
                  singer_id: singerId,
                  notes,
                  tempos: project.tempos,
                  ticks_per_beat: project.ticks_per_beat,
                  params: chunkParams,
                },
                signal
              );
              return { wav: vvWav, leadInSec: voicevoxLeadInSec };
            }
          : undefined,
        fetchUtauChunk:
          loadedUtau
            ? (voicebankId, notes, signal) =>
                renderUtauWavApi(
                  {
                    voicebank_id: voicebankId,
                    notes,
                    tempos: project.tempos,
                    ticks_per_beat: project.ticks_per_beat,
                  },
                  signal
                )
            : undefined,
        onBufferingChange: (buf) => {
          if (playSeqRef.current === mySeq) setIsSynthesizing(buf);
        },
        onEnded: (resetTick) => {
          if (playSeqRef.current === mySeq) {
            setIsSynthesizing(false);
            setIsPlaying(false);
            setPlayheadTick(resetTick);
          }
        },
      });
    },
    [
      project,
      activeTrack?.id,
      activePlayRange,
      loopEnabled,
      metronome,
      resolveTrackVoice,
      getMissingVocoderBankForTrack,
      notifyMissingVocoder,
      settings.backingVolume,
      settings.aiSingerId,
      backingMuted,
      builtinStatus?.lead_in_frames,
      builtinStatus?.frame_rate,
      loadedUtau,
    ]
  );

  const startLivePlayback = useCallback(
    (nextTracks: TrackItem[], fromTick: number) => {
      void startAudition(fromTick, undefined, undefined, nextTracks);
    },
    [startAudition]
  );

  const handleShiftTrackTicks = useCallback(
    (trackIdx: number, deltaTicks: number) => {
      if (!project || trackIdx < 0 || trackIdx >= project.tracks.length || deltaTicks === 0) return;
      const trk = project.tracks[trackIdx];
      if (!trk || (trk.notes.length === 0 && trk.slots.length === 0 && trk.sections.length === 0)) {
        return;
      }

      const minStart =
        trk.notes.length > 0
          ? Math.min(...trk.notes.map((n) => n.start_pos))
          : trk.slots.length > 0
            ? Math.min(...trk.slots.map((s) => s.start_tick))
            : Math.min(...trk.sections.map((s) => s.start_tick));
      const effectiveDelta = Math.max(-minStart, Math.round(deltaTicks));
      if (effectiveDelta === 0) return;

      const shiftedParams: TrackParams | null | undefined = trk.params
        ? {
            ...trk.params,
            pitch_points: (trk.params.pitch_points ?? []).map((pt) => ({
              ...pt,
              tick: Math.max(0, pt.tick + effectiveDelta),
            })),
            curves: Object.fromEntries(
              Object.entries(trk.params.curves ?? {}).map(([k, pts]) => [
                k,
                Array.isArray(pts)
                  ? pts.map((pt) => ({ ...pt, tick: Math.max(0, pt.tick + effectiveDelta) }))
                  : [],
              ])
            ),
            retake_regions: (trk.params.retake_regions ?? []).map((r) => {
              const ns = Math.max(0, r.start_tick + effectiveDelta);
              const ne = Math.max(ns + 1, r.end_tick + effectiveDelta);
              return { ...r, start_tick: ns, end_tick: ne };
            }),
          }
        : trk.params;

      const updated: TrackItem = {
        ...cloneTrack(trk),
        params: shiftedParams,
        notes: trk.notes
          .map((n) => ({ ...n, start_pos: Math.max(0, n.start_pos + effectiveDelta) }))
          .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number),
        slots: trk.slots.map((sl) => {
          const nextStart = Math.max(0, sl.start_tick + effectiveDelta);
          const nextEnd = Math.max(nextStart + 60, sl.end_tick + effectiveDelta);
          return { ...sl, start_tick: nextStart, end_tick: nextEnd };
        }),
        sections: trk.sections.map((sec) => {
          const nextStart = Math.max(0, sec.start_tick + effectiveDelta);
          const nextEnd = Math.max(nextStart + 60, sec.end_tick + effectiveDelta);
          return { ...sec, start_tick: nextStart, end_tick: nextEnd };
        }),
      };

      const isActiveTrack = trackIdx === project.active_track_index;
      if (isActiveTrack) {
        setUndoStack((prev) => [
          ...prev.slice(-(MAX_HISTORY - 1)),
          { kind: "track", trackId: trk.id, snapshot: cloneTrack(trk) },
        ]);
        setRedoStack([]);
      }

      const nextTracks = project.tracks.map((t, i) => (i === trackIdx ? updated : t));
      const nextProj: KanaProject = { ...project, tracks: nextTracks };
      setProject(nextProj);
      audioEngine.updateTrackMix(nextTracks);

      if (audioEngine.isCurrentlyPlaying()) {
        const curTick = Math.max(0, audioEngine.getCurrentTick());
        startLivePlayback(nextTracks, curTick);
      }

      bumpTrackAlignSeq(updated.id);
      if (isActiveTrack) {
        void runSlotAlignment(updated, nextProj.rules, trackIdx, nextProj.project_id);
      } else {
        const bgRules: VocalRulesConfig = updated.lyric_language
          ? {
              ...nextProj.rules,
              lyric_language: normalizeLyricLanguage(updated.lyric_language),
            }
          : nextProj.rules;
        runBackgroundTrackAlignment(updated, bgRules, nextProj.project_id);
      }
    },
    [project, bumpTrackAlignSeq, runSlotAlignment, runBackgroundTrackAlignment, startLivePlayback]
  );

  const handleAlignTrackToPlayhead = useCallback(
    (trackIdx: number) => {
      if (!project || trackIdx < 0 || trackIdx >= project.tracks.length) return;
      const trk = project.tracks[trackIdx];
      if (!trk || trk.notes.length === 0) return;
      const firstNoteStart = Math.min(...trk.notes.map((n) => n.start_pos));
      const targetTick = Math.max(0, Math.round(audioEngine.getCurrentTick()));
      const delta = targetTick - firstNoteStart;
      if (delta !== 0) {
        handleShiftTrackTicks(trackIdx, delta);
      }
    },
    [project, handleShiftTrackTicks]
  );

  const handleTogglePlay = useCallback(() => {
    if (isPlaying) {
      playSeqRef.current++;
      setIsSynthesizing(false);
      const stoppedAt = audioEngine.stop();
      setIsPlaying(false);
      setPlayheadTick(stoppedAt);
      return;
    }
    const curTick = audioEngine.getCurrentTick();
    if (activePlayRange) {
      const startAt =
        curTick >= activePlayRange.start && curTick < activePlayRange.end
          ? curTick
          : activePlayRange.start;
      void startAudition(startAt, activePlayRange, loopEnabled);
      return;
    }
    let maxTimelineEnd =
      project?.tracks.reduce(
        (acc, t) => t.notes.reduce((m, n) => Math.max(m, n.start_pos + n.length), acc),
        0
      ) ?? 0;
    if (backingMeta && project) {
      const tl = new TempoTimeline(project.tempos, project.ticks_per_beat);
      const backingEndSec = Math.max(0, backingOffsetMs / 1000 + backingMeta.durationSec);
      maxTimelineEnd = Math.max(maxTimelineEnd, Math.ceil(tl.secToTick(backingEndSec)));
    }
    const startAt = curTick >= maxTimelineEnd && maxTimelineEnd > 0 ? 0 : curTick;
    if (startAt !== curTick) {
      setPlayheadTick(startAt);
      audioEngine.setCurrentTick(startAt);
    }
    void startAudition(startAt, null, loopEnabled);
  }, [isPlaying, activePlayRange, loopEnabled, project, backingMeta, backingOffsetMs, startAudition]);

  const handleClearPlayRange = useCallback(() => {
    setRangeEnabled(false);
    setLoopEnabled(false);
    if (audioEngine.isCurrentlyPlaying()) {
      const curTick = Math.max(0, audioEngine.getCurrentTick());
      void startAudition(curTick, null, false);
    }
  }, [startAudition]);

  const resolveOrSeedRange = useCallback((): { start: number; end: number } => {
    if (customRange && customRange.end > customRange.start) {
      return customRange;
    }
    const seedSlot = activeSlot ?? activeTrack?.slots[0] ?? null;
    if (seedSlot) {
      const seeded = {
        start: seedSlot.start_tick,
        end: Math.max(seedSlot.end_tick, seedSlot.start_tick + 480),
      };
      setCustomRange(seeded);
      return seeded;
    }
    const fallback = { start: 0, end: 1920 };
    setCustomRange(fallback);
    return fallback;
  }, [customRange, activeSlot, activeTrack]);

  const handleToggleRange = useCallback(() => {
    if (rangeEnabled) {
      handleClearPlayRange();
      return;
    }
    const nextRange = resolveOrSeedRange();
    setRangeEnabled(true);
    if (audioEngine.isCurrentlyPlaying()) {
      const curTick = Math.max(0, audioEngine.getCurrentTick());
      const restartTick =
        curTick >= nextRange.start && curTick < nextRange.end ? curTick : nextRange.start;
      void startAudition(restartTick, nextRange, loopEnabled);
    }
  }, [rangeEnabled, handleClearPlayRange, resolveOrSeedRange, loopEnabled, startAudition]);

  const handleToggleLoop = useCallback(() => {
    if (rangeEnabled && loopEnabled) {
      setLoopEnabled(false);
      if (audioEngine.isCurrentlyPlaying()) {
        const curTick = Math.max(0, audioEngine.getCurrentTick());
        void startAudition(curTick, activePlayRange, false);
      }
      return;
    }
    const nextRange = rangeEnabled && activePlayRange ? activePlayRange : resolveOrSeedRange();
    if (!rangeEnabled) setRangeEnabled(true);
    setLoopEnabled(true);
    if (audioEngine.isCurrentlyPlaying()) {
      const curTick = Math.max(0, audioEngine.getCurrentTick());
      const restartTick =
        curTick >= nextRange.start && curTick < nextRange.end ? curTick : nextRange.start;
      void startAudition(restartTick, nextRange, true);
    }
  }, [rangeEnabled, loopEnabled, activePlayRange, resolveOrSeedRange, startAudition]);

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
      const startTick = Math.max(0, slot.start_tick);
      setActiveSlotId(slot.id);
      setRangeEnabled(false);
      setLoopEnabled(false);
      setFocusTickTrigger((prev) => ({ tick: startTick, seq: (prev?.seq ?? 0) + 1 }));
      setPlayheadTick(startTick);
      audioEngine.setCurrentTick(startTick);
      void startAudition(startTick, null, false);
    },
    [startAudition]
  );

  const handlePlaySectionLoop = useCallback(
    (section: SectionItem) => {
      const startTick = Math.max(0, section.start_tick);
      setRangeEnabled(false);
      setLoopEnabled(false);
      setFocusTickTrigger((prev) => ({ tick: startTick, seq: (prev?.seq ?? 0) + 1 }));
      setPlayheadTick(startTick);
      audioEngine.setCurrentTick(startTick);
      void startAudition(startTick, null, false);
    },
    [startAudition]
  );

  // Fetch live audio compute device status (DiffSinger + VOICEVOX GPU/CPU backends)
  useEffect(() => {
    let cancelled = false;
    void getAudioComputeStatusApi()
      .then((st) => {
        if (!cancelled) setAudioComputeStatus(st);
      })
      .catch(() => {
        // Backend compute status endpoint unavailable in offline dev preview
      });
    return () => {
      cancelled = true;
    };
  }, [prefsHydrated]);

  const handleUpdateRenderCompute = useCallback(
    async (nextMode: RenderDeviceMode, nextThreads: number) => {
      const clampedThreads = Math.max(0, Math.min(32, Math.round(nextThreads)));
      setSettings((prev) => ({
        ...prev,
        renderDevice: nextMode,
        renderCpuThreads: clampedThreads,
      }));
      setComputeSwitching(true);
      try {
        const st = await updateAudioComputeApi({
          mode: nextMode,
          cpu_threads: clampedThreads,
        });
        setAudioComputeStatus(st);
        setSettings((prev) =>
          prev.renderDevice === st.mode && prev.renderCpuThreads === st.cpu_threads
            ? prev
            : { ...prev, renderDevice: st.mode, renderCpuThreads: st.cpu_threads }
        );
        const dsProv = st.diffsinger.active_provider || "";
        const label =
          st.mode === "cpu"
            ? "CPU"
            : dsProv.includes("Dml")
              ? "GPU (DirectML)"
              : dsProv.includes("CUDA")
                ? "GPU (CUDA)"
                : st.diffsinger.active_device === "gpu" || st.voicevox.is_gpu_mode
                  ? "GPU"
                  : t("app.compute.cpuFallback");
        showToast(t("app.toast.computeSwitched", { device: label }), "ok");
      } catch (err) {
        showToast(
          t("app.toast.computeSwitchFailed", {
            error: err instanceof Error ? err.message : t("app.err.tryAgainLater"),
          }),
          "error"
        );
      } finally {
        setComputeSwitching(false);
      }
    },
    [showToast]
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

  const handleImportBackingClick = useCallback(() => {
    backingFileInputRef.current?.click();
  }, []);

  const handleLoadBackingFile = useCallback(
    async (file: File) => {
      try {
        const name = await audioEngine.loadBackingAudio(file);
        const meta = audioEngine.getBackingMeta();
        setBackingMeta(meta);
        setBackingMuted(false);
        audioEngine.setBackingMix(settings.backingVolume, false);
        setTrackDockOpen(true);
        showToast(t("app.toast.backingLoaded", { name }), "ok");
      } catch (err) {
        showToast(
          t("app.toast.backingLoadFailed", {
            error: err instanceof Error ? err.message : t("app.err.unsupportedAudio"),
          }),
          "error"
        );
      }
    },
    [settings.backingVolume, showToast]
  );

  const handleClearBacking = useCallback(() => {
    audioEngine.clearBackingAudio();
    setBackingMeta(null);
    backingOffsetMsRef.current = 0;
    setBackingOffsetMs(0);
    setBackingMuted(false);
    setUndoStack((prev) => prev.filter((item) => item.kind !== "backing_offset"));
    setRedoStack((prev) => prev.filter((item) => item.kind !== "backing_offset"));
    showToast(t("app.toast.backingRemoved"), "info");
  }, [showToast]);

  const handleChangeBackingOffsetMs = useCallback((nextMs: number) => {
    if (!Number.isFinite(nextMs)) return;
    const clamped = Math.max(-600000, Math.min(600000, Math.round(nextMs)));
    const prevMs = backingOffsetMsRef.current;
    if (clamped !== prevMs) {
      setUndoStack((prev) => [
        ...prev.slice(-(MAX_HISTORY - 1)),
        { kind: "backing_offset", prevMs, nextMs: clamped },
      ]);
      setRedoStack([]);
      backingOffsetMsRef.current = clamped;
      setBackingOffsetMs(clamped);
    }
    audioEngine.updateBackingOffset(clamped);
  }, []);

  const handlePreviewBackingOffsetMs = useCallback((nextMs: number) => {
    if (!Number.isFinite(nextMs)) return;
    audioEngine.updateBackingOffset(Math.max(-600000, Math.min(600000, Math.round(nextMs))));
  }, []);

  const handleBackingWaveHeightChange = useCallback((nextH: number) => {
    if (!Number.isFinite(nextH)) return;
    const clamped = Math.max(28, Math.min(160, Math.round(nextH)));
    setSettings((prev) =>
      prev.backingWaveHeight === clamped ? prev : { ...prev, backingWaveHeight: clamped }
    );
  }, []);

  const handleStickyPrefsChange = useCallback((next: StickyNotePrefs) => {
    const normalizedFontSize =
      typeof next.fontSize === "number" && Number.isFinite(next.fontSize)
        ? Math.max(10, Math.min(28, Math.round(next.fontSize)))
        : undefined;
    const { fontSize: _rawFontSize, ...rest } = next;
    const sanitized: StickyNotePrefs =
      normalizedFontSize !== undefined ? { ...rest, fontSize: normalizedFontSize } : rest;
    setSettings((prev) => {
      const cur = prev.stickyNote;
      if (
        cur &&
        cur.x === sanitized.x &&
        cur.y === sanitized.y &&
        cur.width === sanitized.width &&
        cur.height === sanitized.height &&
        cur.collapsed === sanitized.collapsed &&
        cur.translucent === sanitized.translucent &&
        (cur.onTop ?? true) === (sanitized.onTop ?? true) &&
        (cur.fontSize ?? 13) === (sanitized.fontSize ?? 13)
      ) {
        return prev;
      }
      return { ...prev, stickyNote: sanitized };
    });
  }, []);

  const buildCurrentNotepadSyncState = useCallback(
    (revision: number): NotepadSyncState => ({
      project_id: project?.project_id ?? "",
      project_name: project?.name ?? "",
      pages: notepadPages,
      active_page_id: activeNotepadPageId,
      theme: settings.theme,
      accent: engineMeta.accent,
      accent_soft: engineMeta.accentSoft,
      accent_glow: engineMeta.glow,
      is_light: themePalette.isLight,
      show_tooltips: settings.showTooltips,
      ui_language: settings.uiLanguage,
      sticky_prefs: settings.stickyNote ?? null,
      load_epoch: notepadLoadEpochRef.current,
      revision,
    }),
    [
      project?.project_id,
      project?.name,
      notepadPages,
      activeNotepadPageId,
      settings.theme,
      settings.showTooltips,
      settings.uiLanguage,
      settings.stickyNote,
      engineMeta.accent,
      engineMeta.accentSoft,
      engineMeta.glow,
      themePalette.isLight,
    ]
  );

  notepadStateRef.current = buildCurrentNotepadSyncState(notepadRevisionRef.current);

  // Sync notepad pages, active tab, and theme/accent bidirectionally with the standalone OS Notepad window
  useEffect(() => {
    const ch = openNotepadSyncChannel();
    notepadChannelRef.current = ch;

    if (ch) {
      ch.onmessage = (ev: MessageEvent<NotepadSyncMessage>) => {
        const msg = ev.data;
        if (!msg || msg.senderId === notepadSenderIdRef.current) return;
        if (msg.type === "request_state") {
          const cur = notepadStateRef.current;
          if (cur) {
            ch.postMessage({
              type: "state_push",
              senderId: notepadSenderIdRef.current,
              state: cur,
            } satisfies NotepadSyncMessage);
          }
        } else if (msg.type === "state_push" && msg.state) {
          const incoming = msg.state;
          const curState = notepadStateRef.current;
          const incomingEpoch = Number(incoming.load_epoch) || 0;
          // Reject unhydrated, stale-epoch, or cross-project state pushes and immediately resync active project
          if (
            !curState?.project_id ||
            !incoming.project_id ||
            incomingEpoch !== notepadLoadEpochRef.current ||
            incoming.project_id !== curState.project_id
          ) {
            if (curState?.project_id) {
              ch.postMessage({
                type: "state_push",
                senderId: notepadSenderIdRef.current,
                state: curState,
              } satisfies NotepadSyncMessage);
            }
            return;
          }
          const incomingRev = Number(incoming.revision) || 0;
          if (incomingRev < notepadRevisionRef.current) {
            return;
          }
          const incomingPages =
            Array.isArray(incoming.pages) && incoming.pages.length > 0
              ? incoming.pages
              : [{ id: "np_1", title: "01", content: "" }];
          const incomingActive = incomingPages.some((p) => p.id === incoming.active_page_id)
            ? incoming.active_page_id
            : incomingPages[0].id;
          notepadRevisionRef.current = Math.max(notepadRevisionRef.current, incomingRev);
          notepadLastSyncKeyRef.current = JSON.stringify({
            load_epoch: notepadLoadEpochRef.current,
            project_id: curState.project_id,
            pages: incomingPages,
            active_page_id: incomingActive,
            theme: curState.theme,
            accent: curState.accent,
            is_light: curState.is_light,
            show_tooltips: curState.show_tooltips,
            ui_language: curState.ui_language,
            sticky_font_size: curState.sticky_prefs?.fontSize ?? 13,
          });
          if (projectRef.current && projectRef.current.project_id === curState.project_id) {
            projectRef.current = { ...projectRef.current, notepad_pages: incomingPages };
          }
          activeNotepadPageIdRef.current = incomingActive;
          setProject((prev) =>
            prev && prev.project_id === curState.project_id
              ? { ...prev, notepad_pages: incomingPages }
              : prev
          );
          setActiveNotepadPageId(incomingActive);
        } else if (msg.type === "prefs_update" && msg.prefs) {
          const normalized = normalizeStickyNotePrefs(msg.prefs);
          if (normalized) {
            handleStickyPrefsChange(normalized);
          }
        } else if (msg.type === "visibility") {
          setNotepadOpen(Boolean(msg.open));
        } else if (msg.type === "request_save") {
          notepadSaveActionRef.current();
        }
      };
    }

    const onNativeNotepadVis = (ev: Event) => {
      const detail = (ev as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") {
        setNotepadOpen(detail);
      }
    };
    const onPageHideFlush = () => {
      flushCompanionNotepad(projectRef.current, activeNotepadPageIdRef.current, true);
    };
    window.addEventListener("utatan:notepad-visibility", onNativeNotepadVis);
    window.addEventListener("pagehide", onPageHideFlush);

    return () => {
      window.removeEventListener("utatan:notepad-visibility", onNativeNotepadVis);
      window.removeEventListener("pagehide", onPageHideFlush);
      if (notepadMirrorTimerRef.current !== null) {
        window.clearTimeout(notepadMirrorTimerRef.current);
      }
      if (companionSaveTimerRef.current !== null) {
        window.clearTimeout(companionSaveTimerRef.current);
      }
      if (ch) ch.close();
      notepadChannelRef.current = null;
    };
  }, [flushCompanionNotepad, handleStickyPrefsChange]);

  // Debounced companion notepad persistence for locally opened external formats (.vsqx/.vpr/.ccs/.svp/.mid/etc.)
  useEffect(() => {
    if (!project || !isExternalLocalProject(project) || !project.source_path) return;
    const sourcePath = project.source_path;
    const key = makeCompanionNotepadKey(sourcePath, notepadPages, activeNotepadPageId);
    if (key === lastSavedCompanionKeyRef.current) return;
    if (companionSaveTimerRef.current !== null) {
      window.clearTimeout(companionSaveTimerRef.current);
    }
    const pagesSnap = notepadPages;
    const activeSnap = activeNotepadPageId;
    companionSaveTimerRef.current = window.setTimeout(() => {
      companionSaveTimerRef.current = null;
      lastSavedCompanionKeyRef.current = key;
      void saveProjectCompanionNotepadApi({
        source_path: sourcePath,
        pages: pagesSnap,
        active_page_id: activeSnap,
      }).catch(() => {});
    }, 450);
    return () => {
      if (companionSaveTimerRef.current !== null) {
        window.clearTimeout(companionSaveTimerRef.current);
        companionSaveTimerRef.current = null;
      }
    };
  }, [project, notepadPages, activeNotepadPageId]);

  // Publish main-window notepad & theme updates to standalone Notepad window + backend memory mirror
  useEffect(() => {
    if (!project) return;
    // Drop stale passive-effect closures superseded by a newer project load or incoming standalone edit
    if (
      notepadLoadEpoch !== notepadLoadEpochRef.current ||
      projectRef.current?.project_id !== project.project_id ||
      projectRef.current?.notepad_pages !== project.notepad_pages ||
      activeNotepadPageIdRef.current !== activeNotepadPageId
    ) {
      return;
    }
    const syncKey = JSON.stringify({
      load_epoch: notepadLoadEpoch,
      project_id: project.project_id,
      pages: notepadPages,
      active_page_id: activeNotepadPageId,
      theme: settings.theme,
      accent: engineMeta.accent,
      is_light: themePalette.isLight,
      show_tooltips: settings.showTooltips,
      ui_language: settings.uiLanguage,
      sticky_font_size: settings.stickyNote?.fontSize ?? 13,
    });
    if (syncKey === notepadLastSyncKeyRef.current) return;
    notepadLastSyncKeyRef.current = syncKey;

    const nextRev = notepadRevisionRef.current + 1;
    notepadRevisionRef.current = nextRev;
    const payload = buildCurrentNotepadSyncState(nextRev);
    notepadStateRef.current = payload;

    notepadChannelRef.current?.postMessage({
      type: "state_push",
      senderId: notepadSenderIdRef.current,
      state: payload,
    } satisfies NotepadSyncMessage);

    if (notepadMirrorTimerRef.current !== null) {
      window.clearTimeout(notepadMirrorTimerRef.current);
    }
    notepadMirrorTimerRef.current = window.setTimeout(() => {
      void saveNotepadSyncStateApi(payload).catch(() => {});
    }, 140);
  }, [
    project,
    notepadLoadEpoch,
    notepadPages,
    activeNotepadPageId,
    settings.theme,
    settings.showTooltips,
    settings.uiLanguage,
    settings.stickyNote?.fontSize,
    engineMeta.accent,
    themePalette.isLight,
    buildCurrentNotepadSyncState,
  ]);

  const handleToggleNotepad = useCallback(() => {
    const toggleNative = window.pywebview?.api?.toggle_notepad_window;
    if (typeof toggleNative === "function" && nativeNotepadReady) {
      if (notepadToggleInFlightRef.current) return;
      notepadToggleInFlightRef.current = true;
      void (async () => {
        try {
          const curOpen = notepadOpen;
          if (!curOpen) {
            const nextRev = notepadRevisionRef.current + 1;
            notepadRevisionRef.current = nextRev;
            const payload = buildCurrentNotepadSyncState(nextRev);
            notepadStateRef.current = payload;
            notepadChannelRef.current?.postMessage({
              type: "state_push",
              senderId: notepadSenderIdRef.current,
              state: payload,
            } satisfies NotepadSyncMessage);
            try {
              await saveNotepadSyncStateApi(payload);
            } catch {
              // Standalone window will still sync via BroadcastChannel
            }
          }
          const savedSticky = settingsRef.current.stickyNote;
          const isNowOpen = await toggleNative({
            ...(savedSticky
              ? {
                  x: savedSticky.x,
                  y: savedSticky.y,
                  width: savedSticky.width,
                  height: savedSticky.height,
                  collapsed: savedSticky.collapsed,
                  translucent: savedSticky.translucent,
                  onTop: savedSticky.onTop ?? true,
                }
              : { onTop: true }),
            backgroundColor: themePalette.deckBg,
          });
          setNotepadOpen(Boolean(isNowOpen));
        } catch {
          // Graceful fallback to in-app overlay if native window creation fails
          setNativeNotepadReady(false);
          setNotepadOpen((v) => !v);
        } finally {
          notepadToggleInFlightRef.current = false;
        }
      })();
      return;
    }
    setNotepadOpen((v) => !v);
  }, [notepadOpen, nativeNotepadReady, buildCurrentNotepadSyncState, themePalette.deckBg]);

  const handleToggleBackingMute = useCallback(() => {
    setBackingMuted((v) => !v);
  }, []);

  const handleAlignBackingToPlayhead = useCallback(() => {
    if (!project || !backingMeta) return;
    const tl = new TempoTimeline(project.tempos, project.ticks_per_beat);
    const curTick = Math.max(0, audioEngine.getCurrentTick());
    handleChangeBackingOffsetMs(Math.round(tl.tickToSec(curTick) * 1000));
  }, [project, backingMeta, handleChangeBackingOffsetMs]);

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
    const nextIdx = activeTrack.sections.reduce(
      (maxI, s) => Math.max(maxI, (s.index ?? 0) + 1),
      activeTrack.sections.length
    );
    const labelIdx = activeTrack.sections.length;
    const newSec: SectionItem = {
      id: `sec_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
      index: nextIdx,
      label: ROMAN[labelIdx] ?? `S${labelIdx + 1}`,
      color: SECTION_COLORS[labelIdx % SECTION_COLORS.length],
      start_tick: maxEnd + 480,
      end_tick: maxEnd + 480 + 1920,
    };
    mutateTrack(
      (t) => ({
        ...t,
        sections: [...t.sections, newSec],
      }),
      false
    );
    setFocusTickTrigger((prev) => ({ tick: newSec.start_tick, seq: (prev?.seq ?? 0) + 1 }));
    showToast(t("app.toast.sectionAdded", { label: newSec.label }), "ok");
  }, [activeTrack, mutateTrack, showToast]);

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
        lyric_language: sl.lyric_language ?? null,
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

  const handleChangeSectionColor = useCallback(
    (sectionId: string, color: string) => {
      mutateTrack(
        (t) => ({
          ...t,
          sections: t.sections.map((s) => (s.id === sectionId ? { ...s, color } : s)),
        }),
        false
      );
    },
    [mutateTrack]
  );

  const handleAiRunningStateChange = useCallback((running: boolean, statusLine: string) => {
    setAiBusy(running);
    setAiBusyLabel(running ? statusLine : "");
  }, []);

  const handleDeleteSection = useCallback(
    (sectionId: string) => {
      if (!activeTrack || activeTrack.sections.length <= 1) return;
      const snapshotOrdered = [...activeTrack.sections].sort(
        (a, b) => (a.index ?? 0) - (b.index ?? 0) || a.start_tick - b.start_tick
      );
      if (snapshotOrdered.findIndex((s) => s.id === sectionId) < 0) return;

      mutateTrack(
        (t) => {
          if (t.sections.length <= 1) return t;
          const ordered = [...t.sections].sort(
            (a, b) => (a.index ?? 0) - (b.index ?? 0) || a.start_tick - b.start_tick
          );
          const idx = ordered.findIndex((s) => s.id === sectionId);
          if (idx < 0) return t;
          const fallback = idx > 0 ? ordered[idx - 1] : ordered[idx + 1];
          if (!fallback) return t;
          const movedSlots = t.slots.filter((sl) => sl.section_id === sectionId);
          const nextSlots = t.slots.map((sl) =>
            sl.section_id === sectionId ? { ...sl, section_id: fallback.id } : sl
          );
          const movedMin = movedSlots.length
            ? Math.min(...movedSlots.map((sl) => sl.start_tick))
            : null;
          const movedMax = movedSlots.length
            ? Math.max(...movedSlots.map((sl) => sl.end_tick))
            : null;
          const nextSections = ordered
            .filter((s) => s.id !== sectionId)
            .map((s, i) => {
              if (s.id === fallback.id) {
                return {
                  ...s,
                  index: i,
                  start_tick: movedMin !== null ? Math.min(s.start_tick, movedMin) : s.start_tick,
                  end_tick: movedMax !== null ? Math.max(s.end_tick, movedMax) : s.end_tick,
                };
              }
              return { ...s, index: i };
            });
          return { ...t, sections: nextSections, slots: nextSlots };
        },
        false
      );
      showToast(t("app.toast.sectionDeleted"), "info");
    },
    [activeTrack, mutateTrack, showToast]
  );

  const handleCreateSectionAtRange = useCallback(
    (startTick: number, endTick: number, label?: string) => {
      if (!activeTrack) return;
      const s = Math.max(0, Math.round(startTick));
      const e = Math.max(s + 960, Math.round(endTick));
      const nextIdx = activeTrack.sections.length;
      const newSec: SectionItem = {
        id: `sec_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        index: nextIdx,
        label: (label || ROMAN[nextIdx] || `S${nextIdx + 1}`).trim(),
        color: SECTION_COLORS[nextIdx % SECTION_COLORS.length],
        start_tick: s,
        end_tick: e,
      };
      mutateTrack(
        (t) => {
          const adjusted: SectionItem[] = [];
          const rightIdByOldSec = new Map<string, string>();
          const removedIds = new Set<string>();
          for (const sec of t.sections) {
            if (sec.end_tick <= s || sec.start_tick >= e) {
              adjusted.push(sec);
            } else if (sec.start_tick < s && sec.end_tick > e) {
              if (s - sec.start_tick >= 120) {
                adjusted.push({ ...sec, end_tick: s });
              } else {
                removedIds.add(sec.id);
              }
              if (sec.end_tick - e >= 240) {
                const rightId = `sec_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}_r`;
                rightIdByOldSec.set(sec.id, rightId);
                adjusted.push({
                  ...sec,
                  id: rightId,
                  start_tick: e,
                });
              }
            } else if (sec.start_tick < s) {
              if (s - sec.start_tick >= 120) {
                adjusted.push({ ...sec, end_tick: s });
              } else {
                removedIds.add(sec.id);
              }
            } else if (sec.end_tick > e) {
              if (sec.end_tick - e >= 120) {
                adjusted.push({ ...sec, start_tick: e });
              } else {
                removedIds.add(sec.id);
              }
            } else {
              removedIds.add(sec.id);
            }
          }
          adjusted.push(newSec);
          const nextSections = adjusted
            .sort((a, b) => a.start_tick - b.start_tick || a.index - b.index)
            .map((sec, i) => ({ ...sec, index: i }));
          const nextSlots = t.slots.map((sl) => {
            const mid = (sl.start_tick + sl.end_tick) * 0.5;
            if (mid >= s && mid < e) {
              return { ...sl, section_id: newSec.id };
            }
            const rightId = sl.section_id ? rightIdByOldSec.get(sl.section_id) : undefined;
            if (rightId && mid >= e) {
              return { ...sl, section_id: rightId };
            }
            if (sl.section_id && removedIds.has(sl.section_id)) {
              return { ...sl, section_id: newSec.id };
            }
            return sl;
          });
          return { ...t, sections: nextSections, slots: nextSlots };
        },
        false
      );
      showToast(t("app.toast.sectionCreated", { label: newSec.label }), "ok");
    },
    [activeTrack, mutateTrack, showToast]
  );

  const handleSplitSectionAtTick = useCallback(
    (sectionId: string, tick: number) => {
      if (!activeTrack) return;
      const sec = activeTrack.sections.find((s) => s.id === sectionId);
      if (!sec || tick <= sec.start_tick + 120 || tick >= sec.end_tick - 120) return;
      const splitTick = Math.round(tick);
      const nextIdx = activeTrack.sections.length;
      const rightSec: SectionItem = {
        id: `sec_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
        index: sec.index + 1,
        label: ROMAN[nextIdx] ?? `S${nextIdx + 1}`,
        color: SECTION_COLORS[nextIdx % SECTION_COLORS.length],
        start_tick: splitTick,
        end_tick: sec.end_tick,
      };
      mutateTrack(
        (t) => {
          const nextSections = t.sections
            .flatMap((s) => (s.id === sectionId ? [{ ...s, end_tick: splitTick }, rightSec] : [s]))
            .sort((a, b) => a.start_tick - b.start_tick || a.index - b.index)
            .map((s, i) => ({ ...s, index: i }));
          const nextSlots = t.slots.map((sl) => {
            if (sl.section_id !== sectionId) return sl;
            const mid = (sl.start_tick + sl.end_tick) * 0.5;
            return mid >= splitTick ? { ...sl, section_id: rightSec.id } : sl;
          });
          return { ...t, sections: nextSections, slots: nextSlots };
        },
        false
      );
      showToast(
        t("app.toast.sectionSplit", { left: sec.label, right: rightSec.label }),
        "ok"
      );
    },
    [activeTrack, mutateTrack, showToast]
  );

  const handleMergeSectionWithNext = useCallback(
    (sectionId: string) => {
      if (!activeTrack) return;
      const snapshotOrdered = [...activeTrack.sections].sort(
        (a, b) => (a.index ?? 0) - (b.index ?? 0) || a.start_tick - b.start_tick
      );
      const snapIdx = snapshotOrdered.findIndex((s) => s.id === sectionId);
      if (snapIdx < 0 || snapIdx >= snapshotOrdered.length - 1) return;
      const snapCurr = snapshotOrdered[snapIdx];
      const snapNxt = snapshotOrdered[snapIdx + 1];
      mutateTrack(
        (t) => {
          const ordered = [...t.sections].sort(
            (a, b) => (a.index ?? 0) - (b.index ?? 0) || a.start_tick - b.start_tick
          );
          const idx = ordered.findIndex((s) => s.id === sectionId);
          if (idx < 0 || idx >= ordered.length - 1) return t;
          const curr = ordered[idx];
          const nxt = ordered[idx + 1];
          const nextSections = ordered
            .filter((s) => s.id !== nxt.id)
            .map((s) =>
              s.id === curr.id
                ? {
                    ...s,
                    start_tick: Math.min(curr.start_tick, nxt.start_tick),
                    end_tick: Math.max(curr.end_tick, nxt.end_tick),
                  }
                : s
            )
            .map((s, i) => ({ ...s, index: i }));
          const nextSlots = t.slots.map((sl) =>
            sl.section_id === nxt.id ? { ...sl, section_id: curr.id } : sl
          );
          return { ...t, sections: nextSections, slots: nextSlots };
        },
        false
      );
      showToast(
        t("app.toast.sectionMerged", { left: snapCurr.label, right: snapNxt.label }),
        "ok"
      );
    },
    [activeTrack, mutateTrack, showToast]
  );

  const handleReorderSections = useCallback(
    (sourceSectionId: string, targetSectionId: string, position: "before" | "after" = "before") => {
      if (sourceSectionId === targetSectionId) return;
      mutateTrack(
        (t) => {
          const ordered = [...t.sections].sort(
            (a, b) => a.index - b.index || a.start_tick - b.start_tick
          );
          const fromIdx = ordered.findIndex((s) => s.id === sourceSectionId);
          if (fromIdx < 0) return t;
          const [moved] = ordered.splice(fromIdx, 1);
          const targetIdx = ordered.findIndex((s) => s.id === targetSectionId);
          if (targetIdx < 0) return t;
          const insertIdx = position === "after" ? targetIdx + 1 : targetIdx;
          ordered.splice(insertIdx, 0, moved);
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
        lyric_language: src.lyric_language ?? null,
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
                lyric_language: src.lyric_language ?? null,
                slur_spans: { ...src.slur_spans },
                reading_overrides: { ...src.reading_overrides },
              };
            }
            if (!copyOnly && sl.id === sourceSlotId) {
              return {
                ...sl,
                lyric_text: dst.lyric_text,
                lyric_language: dst.lyric_language ?? null,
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
        const sourceSectionId = sl.section_id;
        const nextSlots = t.slots.map((item) =>
          item.id === slotId ? { ...item, section_id: targetSectionId } : item
        );
        const nextSections = t.sections.map((sec) => {
          if (sec.id !== targetSectionId && sec.id !== sourceSectionId) return sec;
          const owned = nextSlots.filter((s) => s.section_id === sec.id);
          if (owned.length === 0) return sec;
          const minTick = Math.min(...owned.map((s) => s.start_tick));
          const maxTick = Math.max(...owned.map((s) => s.end_tick));
          return {
            ...sec,
            start_tick: minTick,
            end_tick: Math.max(minTick + 120, maxTick),
          };
        });
        return {
          ...t,
          sections: nextSections,
          slots: nextSlots,
        };
      });
    },
    [mutateTrack]
  );

  const handleBulkPour = useCallback(
    async (bulkText: string) => {
      if (!project || !activeTrack) return;
      const loadEpoch = projectLoadEpochRef.current;
      const targetProjectId = project.project_id;
      const targetTrackId = activeTrack.id;
      const seq = ++alignSeqRef.current;
      const trackSeq = bumpTrackAlignSeq(targetTrackId);
      setUndoStack((prev) => [
        ...prev.slice(-(MAX_HISTORY - 1)),
        { kind: "track", trackId: activeTrack.id, snapshot: cloneTrack(activeTrack) },
      ]);
      setRedoStack([]);
      try {
        const res = await bulkFillSlotsApi({
          notes: activeTrack.notes,
          sections: activeTrack.sections,
          slots: activeTrack.slots,
          bulk_text: bulkText,
          rules: project.rules,
        });
        if (
          loadEpoch !== projectLoadEpochRef.current ||
          seq !== alignSeqRef.current ||
          bgAlignSeqMapRef.current.get(targetTrackId) !== trackSeq
        ) {
          return;
        }
        setReport(res);
        setProject((prev) => {
          if (
            !prev ||
            prev.project_id !== targetProjectId ||
            loadEpoch !== projectLoadEpochRef.current ||
            bgAlignSeqMapRef.current.get(targetTrackId) !== trackSeq ||
            !prev.tracks.some((t) => t.id === targetTrackId)
          ) {
            return prev;
          }
          const nextTracks = prev.tracks.map((t) =>
            t.id === targetTrackId
              ? { ...t, notes: res.notes, sections: res.sections, slots: res.slots }
              : t
          );
          return { ...prev, tracks: nextTracks };
        });
      } catch {
        // Ignore
      }
    },
    [project, activeTrack, bumpTrackAlignSeq]
  );

  // File I/O handlers
  const handleImportClick = useCallback(async () => {
    if (isDesktopShell() && window.pywebview?.api?.pick_open_file) {
      const path = await window.pywebview.api.pick_open_file();
      if (path) {
        try {
          const proj = await openProjectByPath(path);
          const isUtatan = path.toLowerCase().endsWith(".utatan") || path.toLowerCase().endsWith(".kroll");
          await applyLoadedProject(proj, true, isUtatan);
          showToast(
            proj.tracks.length > 1
              ? t("app.toast.projectImportedMultiTrack", {
                  name: proj.name,
                  count: proj.tracks.length,
                })
              : t("app.toast.projectImported", { name: proj.name }),
            "ok"
          );
        } catch (err) {
          triggerFlash("import", false);
          showToast(
            t("app.toast.importFailed", {
              error: err instanceof Error ? err.message : t("app.err.parseProjectFailed"),
            }),
            "error"
          );
        }
      }
      return;
    }
    fileInputRef.current?.click();
  }, [applyLoadedProject, showToast, triggerFlash]);

  const handleFileSelected = useCallback(
    async (file: File) => {
      try {
        const proj = await importProjectFile(file);
        const isUtatan = file.name.toLowerCase().endsWith(".utatan") || file.name.toLowerCase().endsWith(".kroll");
        await applyLoadedProject(proj, true, isUtatan);
        showToast(
          proj.tracks.length > 1
            ? t("app.toast.projectImportedMultiTrack", {
                name: proj.name,
                count: proj.tracks.length,
              })
            : t("app.toast.projectImported", { name: proj.name }),
          "ok"
        );
      } catch (err) {
        triggerFlash("import", false);
        showToast(
          t("app.toast.importFailed", {
            error: err instanceof Error ? err.message : t("app.err.parseProjectFailed"),
          }),
          "error"
        );
      }
    },
    [applyLoadedProject, showToast, triggerFlash]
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
        const res = await exportProjectApi(buildProjectSnapshot(project), engine, outputPath);
        if (res.blob) triggerDownload(res.blob, res.filename);
        triggerFlash("export", true);
        showToast(t("app.toast.exportedEngine", { badge: meta.badge, ext: meta.ext }), "ok");
      } catch (err) {
        triggerFlash("export", false);
        showToast(
          t("app.toast.exportFailed", {
            error: err instanceof Error ? err.message : t("app.err.generateTargetFailed"),
          }),
          "error"
        );
      }
    },
    [buildProjectSnapshot, project, showToast, triggerFlash]
  );

  const handleExportPlugin = useCallback(
    async (fmt: ExtendedFormatInfo) => {
      if (!project) return;
      try {
        let outputPath: string | undefined;
        if (isDesktopShell() && window.pywebview?.api?.pick_save_file) {
          const chosen = await window.pywebview.api.pick_save_file(`${project.name}${fmt.ext}`, fmt.ext);
          if (!chosen) return;
          outputPath = chosen;
        }
        const res = await exportProjectApi(
          buildProjectSnapshot(project),
          project.rules.target_engine,
          outputPath,
          fmt.plugin
        );
        if (res.blob) triggerDownload(res.blob, res.filename);
        triggerFlash("export", true);
        showToast(t("app.toast.exportedPlugin", { label: fmt.label, ext: fmt.ext }), "ok");
      } catch (err) {
        triggerFlash("export", false);
        showToast(
          t("app.toast.exportPluginFailed", {
            label: fmt.label,
            error: err instanceof Error ? err.message : t("app.err.formatConversionError"),
          }),
          "error"
        );
      }
    },
    [buildProjectSnapshot, project, showToast, triggerFlash]
  );

  const handleSaveKroll = useCallback(async (): Promise<boolean> => {
    if (!project) return false;
    try {
      const snap = buildProjectSnapshot(project);
      let outputPath: string | undefined;
      const existingUtatan =
        project.source_path &&
        (project.source_path.toLowerCase().endsWith(".utatan") ||
          project.source_path.toLowerCase().endsWith(".kroll"));

      if (isDesktopShell() && window.pywebview?.api?.pick_save_file) {
        if (existingUtatan && project.source_path) {
          outputPath = project.source_path;
        } else {
          const chosen = await window.pywebview.api.pick_save_file(
            `${project.name || "Untitled"}.utatan`,
            ".utatan"
          );
          if (!chosen) return false;
          outputPath = chosen;
        }
      }
      const res = await saveUtatanApi(snap, outputPath);
      if (res.blob) {
        triggerDownload(res.blob, res.filename);
      } else if (res.savedPath) {
        setProject((prev) =>
          prev
            ? {
                ...prev,
                source_path: res.savedPath ?? prev.source_path,
                source_format: "utatan",
                can_in_place_patch: false,
              }
            : prev
        );
      }
      triggerFlash("kroll", true);
      showToast(t("app.toast.savedUtatan"), "ok");
      return true;
    } catch (err) {
      triggerFlash("kroll", false);
      showToast(
        t("app.toast.saveFailed", {
          error: err instanceof Error ? err.message : t("app.err.writeFailed"),
        }),
        "error"
      );
      return false;
    }
  }, [buildProjectSnapshot, project, showToast, triggerFlash]);

  const projectHasUserContent = useCallback((): boolean => {
    if (!project) return false;
    if (project.source_path || project.tracks.length > 1 || undoStack.length > 0) return true;
    if (backingMeta) return true;
    if (notepadPages.some((p) => p.content.trim().length > 0)) return true;
    return project.tracks.some(
      (trk) =>
        trk.notes.length > 0 ||
        trk.slots.some((sl) => sl.lyric_text.trim().length > 0) ||
        hasActiveTrackParams(trk.params)
    );
  }, [project, undoStack.length, backingMeta, notepadPages]);

  const handleRequestNewBlankProject = useCallback(() => {
    if (!projectHasUserContent()) {
      if (audioEngine.isCurrentlyPlaying()) {
        audioEngine.stop();
        setIsPlaying(false);
      }
      void loadNewBlankProject(true);
      return;
    }
    setNewProjectConfirmOpen(true);
  }, [projectHasUserContent, loadNewBlankProject]);

  const handleConfirmNewProject = useCallback(
    async (mode: "discard" | "utatan") => {
      if (newProjectSaving) return;
      setNewProjectSaving(true);
      try {
        if (mode === "utatan") {
          const ok = await handleSaveKroll();
          if (!ok) return;
        }
        setNewProjectConfirmOpen(false);
        if (audioEngine.isCurrentlyPlaying()) {
          audioEngine.stop();
          setIsPlaying(false);
        }
        await loadNewBlankProject(true);
      } finally {
        setNewProjectSaving(false);
      }
    },
    [newProjectSaving, handleSaveKroll, loadNewBlankProject]
  );

  useEffect(() => {
    if (!newProjectConfirmOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !newProjectSaving) {
        e.preventDefault();
        setNewProjectConfirmOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [newProjectConfirmOpen, newProjectSaving]);

  const handleCopyClipboard = useCallback(async () => {
    if (!project || !activeTrack) return;
    try {
      const text = await buildClipboardApi(activeTrack.notes, project.rules.target_engine);
      await navigator.clipboard.writeText(text);
      triggerFlash("copy", true);
    } catch (err) {
      triggerFlash("copy", false);
      showToast(
        t("app.toast.copyLyricsFailed", {
          error: err instanceof Error ? err.message : t("app.err.clipboardUnavailable"),
        }),
        "error"
      );
    }
  }, [project, activeTrack, showToast, triggerFlash]);

  const handleSelectAllNotes = useCallback(() => {
    if (!activeTrack) return;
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
  }, [activeTrack, activeSlotId, selectedNoteIds]);

  const handleCopyNotes = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      copiedNotesRef.current = activeTrack.notes
        .filter((n) => ids.has(n.id))
        .map((n) => ({ ...n }));
      setHasCopiedNotes(copiedNotesRef.current.length > 0);
    },
    [activeTrack, selectedNoteIds]
  );

  const handlePasteNotesAtTick = useCallback(
    (targetTick?: number) => {
      if (!activeTrack || copiedNotesRef.current.length === 0) return;
      const minStart = Math.min(...copiedNotesRef.current.map((n) => n.start_pos));
      const anchorTick = Math.max(
        0,
        Math.round(targetTick !== undefined ? targetTick : audioEngine.getCurrentTick())
      );
      const offset = anchorTick - minStart;
      const stamp = Date.now().toString(36);
      const pasted: NoteItem[] = copiedNotesRef.current.map((n, i) => ({
        ...n,
        id: `n_${stamp}_${i}_${Math.random().toString(36).slice(2, 5)}`,
        start_pos: Math.max(0, n.start_pos + offset),
        source_note_index: null,
      }));
      const pastedIds = new Set(pasted.map((n) => n.id));
      mutateTrack((t) => ({
        ...t,
        notes: resolveMonophonicOverlap([...t.notes, ...pasted], pastedIds),
      }));
      setSelectedNoteIds(pastedIds);
    },
    [activeTrack, mutateTrack]
  );

  const handleDuplicateNotes = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const sel = activeTrack.notes.filter((n) => ids.has(n.id));
      if (sel.length === 0) return;
      const minStart = Math.min(...sel.map((n) => n.start_pos));
      const maxEnd = Math.max(...sel.map((n) => n.start_pos + n.length));
      const span = Math.max(240, maxEnd - minStart);
      const stamp = Date.now().toString(36);
      const duped: NoteItem[] = sel.map((n, i) => ({
        ...n,
        id: `n_${stamp}_d${i}_${Math.random().toString(36).slice(2, 5)}`,
        start_pos: n.start_pos + span,
        source_note_index: null,
      }));
      const dupedIds = new Set(duped.map((n) => n.id));
      mutateTrack((t) => ({
        ...t,
        notes: resolveMonophonicOverlap([...t.notes, ...duped], dupedIds),
      }));
      setSelectedNoteIds(dupedIds);
    },
    [activeTrack, selectedNoteIds, mutateTrack]
  );

  const handleDeleteNotes = useCallback(
    (targetIds?: Set<string>) => {
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      mutateTrack((t) => ({
        ...t,
        notes: t.notes.filter((n) => !ids.has(n.id)),
      }));
      setSelectedNoteIds(new Set());
    },
    [selectedNoteIds, mutateTrack]
  );

  const handleTransposeNotes = useCallback(
    (semitones: number, targetIds?: Set<string>) => {
      if (!activeTrack || semitones === 0) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const firstHit = activeTrack.notes.find((n) => ids.has(n.id)) ?? null;
      const previewPitch = firstHit
        ? Math.max(36, Math.min(96, firstHit.key_number + semitones))
        : 64;
      mutateTrack((t) => ({
        ...t,
        notes: t.notes.map((n) => {
          if (!ids.has(n.id)) return n;
          return { ...n, key_number: Math.max(36, Math.min(96, n.key_number + semitones)) };
        }),
      }));
      if (firstHit) handlePreviewNote(firstHit, previewPitch, true);
    },
    [activeTrack, selectedNoteIds, mutateTrack, handlePreviewNote]
  );

  const handleQuantizeNotes = useCallback(
    (targetIds?: Set<string>) => {
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const step = gridTicks > 0 ? gridTicks : 120;
      const qIds = new Set(ids);
      mutateTrack((t) => ({
        ...t,
        notes: resolveMonophonicOverlap(
          t.notes.map((n) => {
            if (!qIds.has(n.id)) return n;
            const qStart = Math.max(0, Math.round(n.start_pos / step) * step);
            const qLen = Math.max(MIN_NOTE_TICKS, Math.round(n.length / step) * step || step);
            return { ...n, start_pos: qStart, length: qLen, original_length: qLen };
          }),
          qIds
        ),
      }));
      showToast(t("app.toast.notesQuantized"), "info");
    },
    [selectedNoteIds, gridTicks, mutateTrack, showToast]
  );

  const handleLegatoNotes = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const nextNotes = applyLegatoToSelectedNotes(activeTrack.notes, ids, MIN_NOTE_TICKS);
      if (nextNotes === activeTrack.notes) return;
      mutateTrack((t) => ({
        ...t,
        notes: resolveMonophonicOverlap(
          applyLegatoToSelectedNotes(t.notes, ids, MIN_NOTE_TICKS)
        ),
      }));
      showToast(t("app.toast.notesLegato"), "info");
    },
    [activeTrack, selectedNoteIds, mutateTrack, showToast]
  );

  const handleSplitNotesHalf = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const newSel = new Set<string>();
      const stamp = Date.now().toString(36);
      const nextNotes = activeTrack.notes
        .flatMap((n) => {
          if (!ids.has(n.id) || n.length < 60) return [n];
          const lenA = Math.floor(n.length / 2);
          const lenB = n.length - lenA;
          const noteA: NoteItem = { ...n, length: lenA, original_length: lenA };
          const noteB: NoteItem = {
            ...n,
            id: `n_${stamp}_s${Math.random().toString(36).slice(2, 6)}`,
            start_pos: n.start_pos + lenA,
            length: lenB,
            original_length: lenB,
            lyric: "",
            phoneme: null,
            custom_lyric: null,
            custom_phoneme: null,
            is_slur: false,
            source_note_index: null,
          };
          newSel.add(noteA.id);
          newSel.add(noteB.id);
          return [noteA, noteB];
        })
        .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
      if (newSel.size === 0) return;
      mutateTrack((t) => ({ ...t, notes: nextNotes }));
      setSelectedNoteIds(newSel);
    },
    [activeTrack, selectedNoteIds, mutateTrack]
  );

  const handleMergeSelectedNotes = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size < 2) return;
      const orderedSel = activeTrack.notes
        .filter((n) => ids.has(n.id))
        .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
      if (orderedSel.length < 2) return;
      const head = orderedSel[0];
      const maxEnd = Math.max(...orderedSel.map((n) => n.start_pos + n.length));
      const mergedLen = Math.max(MIN_NOTE_TICKS, maxEnd - head.start_pos);
      const dropIds = new Set(orderedSel.slice(1).map((n) => n.id));
      mutateTrack((t) => ({
        ...t,
        notes: resolveMonophonicOverlap(
          t.notes
            .filter((n) => !dropIds.has(n.id))
            .map((n) =>
              n.id === head.id ? { ...n, length: mergedLen, original_length: mergedLen } : n
            ),
          new Set([head.id])
        ),
      }));
      setSelectedNoteIds(new Set([head.id]));
    },
    [activeTrack, selectedNoteIds, mutateTrack]
  );

  const handleToggleLockNotes = useCallback(
    (targetIds?: Set<string>) => {
      if (!activeTrack) return;
      const ids = targetIds ?? selectedNoteIds;
      if (ids.size === 0) return;
      const selNotes = activeTrack.notes.filter((n) => ids.has(n.id));
      const allLocked = selNotes.length > 0 && selNotes.every((n) => n.locked);
      mutateTrack((t) => ({
        ...t,
        notes: t.notes.map((n) => (ids.has(n.id) ? { ...n, locked: !allLocked } : n)),
      }));
    },
    [activeTrack, selectedNoteIds, mutateTrack]
  );

  const handleCreateSlotFromRange = useCallback(
    (startTick: number, endTick: number) => {
      if (!activeTrack) return;
      const res = createSlotForRange({
        sections: activeTrack.sections,
        slots: activeTrack.slots,
        notes: activeTrack.notes,
        startTick,
        endTick,
        slotReports: report?.slot_reports,
        defaultLyricLanguage: activeTrack.lyric_language ?? null,
      });
      mutateTrack((t) => ({
        ...t,
        sections: res.sections,
        slots: res.slots,
      }));
      setActiveSlotId(res.createdSlotId);
      setDeckOpen(true);
      setFocusSlotInputTrigger((prev) => ({
        slotId: res.createdSlotId,
        seq: (prev?.seq ?? 0) + 1,
      }));
      showToast(
        res.reusedExisting ? t("app.toast.slotLocatedExisting") : t("app.toast.slotCreatedInRange"),
        "ok"
      );
    },
    [activeTrack, report?.slot_reports, mutateTrack, showToast]
  );

  const handleRegroupNotesIntoSlot = useCallback(
    (startTick: number, endTick: number) => {
      if (!activeTrack) return;
      const res = regroupNotesIntoSlot({
        sections: activeTrack.sections,
        slots: activeTrack.slots,
        notes: activeTrack.notes,
        startTick,
        endTick,
        slotReports: report?.slot_reports,
        defaultLyricLanguage: activeTrack.lyric_language ?? null,
      });
      mutateTrack((t) => ({
        ...t,
        sections: res.sections,
        slots: res.slots,
      }));
      setActiveSlotId(res.createdSlotId);
      setDeckOpen(true);
      setFocusSlotInputTrigger((prev) => ({
        slotId: res.createdSlotId,
        seq: (prev?.seq ?? 0) + 1,
      }));
      showToast(
        res.reusedExisting ? t("app.toast.slotTightenedExisting") : t("app.toast.slotRegrouped"),
        "ok"
      );
    },
    [activeTrack, report?.slot_reports, mutateTrack, showToast]
  );

  const handleClearNotesLyrics = useCallback(
    (noteIds: string[]) => {
      if (!activeTrack || noteIds.length === 0) return;
      const idSet = new Set(noteIds);
      const res = clearLyricsForSelectedNotes(
        activeTrack.notes,
        activeTrack.slots,
        idSet,
        report?.slot_reports
      );
      mutateTrack((t) => ({
        ...t,
        notes: res.notes,
        slots: res.slots,
      }));
      if (res.clearedCount > 0) {
        showToast(t("app.toast.notesLyricsCleared", { count: res.clearedCount }), "info");
      }
    },
    [activeTrack, report?.slot_reports, mutateTrack, showToast]
  );

  const handleClearSlotLyrics = useCallback(
    (slotId: string) => {
      if (!activeTrack) return;
      const res = clearSingleSlotLyrics(activeTrack.notes, activeTrack.slots, slotId);
      mutateTrack((t) => ({
        ...t,
        notes: res.notes,
        slots: res.slots,
      }));
      showToast(t("app.toast.slotLyricsCleared"), "info");
    },
    [activeTrack, mutateTrack, showToast]
  );

  const handleSetNotesSlur = useCallback(
    (noteIds: string[]) => {
      if (!activeTrack || noteIds.length === 0) return;
      const idSet = new Set(noteIds);
      mutateTrack((t) => ({
        ...t,
        notes: setNotesAsSlur(t.notes, idSet, "-"),
      }));
    },
    [activeTrack, mutateTrack]
  );

  const handlePlaySelectionRange = useCallback(
    (startTick: number, endTick: number) => {
      const safeStart = Math.max(0, Math.round(startTick));
      const safeEnd = Math.max(safeStart + 240, Math.round(endTick));
      const range = { start: safeStart, end: safeEnd };
      setCustomRange(range);
      setRangeEnabled(true);
      setLoopEnabled(true);
      setPlayheadTick(safeStart);
      audioEngine.setCurrentTick(safeStart);
      void startAudition(safeStart, range, true);
    },
    [startAudition]
  );

  const handleAiWindowPrefsChange = useCallback((next: AiWindowPrefs) => {
    setSettings((prev) => {
      const cur = prev.aiWindow;
      if (
        cur &&
        cur.x === next.x &&
        cur.y === next.y &&
        cur.width === next.width &&
        cur.height === next.height &&
        cur.collapsed === next.collapsed &&
        cur.translucent === next.translucent &&
        (cur.onTop ?? true) === (next.onTop ?? true)
      ) {
        return prev;
      }
      return { ...prev, aiWindow: next };
    });
  }, []);

  const currentAiTheme = useMemo<AiThemeState>(
    () => ({
      theme: settings.theme,
      accent: engineMeta.accent,
      accent_soft: engineMeta.accentSoft,
      accent_glow: engineMeta.glow,
      is_light: themePalette.isLight,
      show_tooltips: settings.showTooltips,
      ui_language: settings.uiLanguage,
    }),
    [
      settings.theme,
      settings.showTooltips,
      settings.uiLanguage,
      engineMeta.accent,
      engineMeta.accentSoft,
      engineMeta.glow,
      themePalette.isLight,
    ]
  );
  aiThemeRef.current = currentAiTheme;

  const currentAiContextHint = useMemo<AiWorkspaceContextHint>(() => {
    const slotIndex =
      activeSlotId && activeTrack
        ? activeTrack.slots.findIndex((s) => s.id === activeSlotId)
        : -1;
    return {
      project_id: project?.project_id ?? "",
      project_name: project?.name ?? "",
      active_track_id: activeTrack?.id ?? "",
      active_track_name: activeTrack?.name ?? "",
      selected_note_count: selectedNoteIds.size,
      active_slot_id: activeSlotId,
      active_slot_index: slotIndex >= 0 ? slotIndex : null,
      playhead_tick: Math.round(playheadTick),
    };
  }, [
    project?.project_id,
    project?.name,
    activeTrack,
    selectedNoteIds.size,
    activeSlotId,
    playheadTick,
  ]);
  aiContextHintRef.current = currentAiContextHint;

  // Sync theme, context hints, prefs, and visibility with the standalone AI floating window
  useEffect(() => {
    const ch = openAiSyncChannel();
    aiChannelRef.current = ch;
    if (ch) {
      ch.onmessage = (ev: MessageEvent<AiWindowSyncMessage>) => {
        const msg = ev.data;
        if (!msg || msg.senderId === aiSenderIdRef.current) return;
        if (msg.type === "request_theme") {
          if (aiThemeRef.current) {
            ch.postMessage({
              type: "theme_push",
              senderId: aiSenderIdRef.current,
              theme: aiThemeRef.current,
              context: aiContextHintRef.current ?? undefined,
            } satisfies AiWindowSyncMessage);
          }
        } else if (msg.type === "prefs_update" && msg.prefs) {
          const normalized = normalizeStickyNotePrefs(msg.prefs);
          if (normalized) {
            handleAiWindowPrefsChange(normalized);
          }
        } else if (msg.type === "visibility") {
          setAiChatOpen(Boolean(msg.open));
        } else if (msg.type === "activity_state") {
          setAiBusy(Boolean(msg.running));
          setAiBusyLabel(msg.running ? String(msg.statusLine || "") : "");
        } else if (msg.type === "request_save") {
          notepadSaveActionRef.current();
        }
      };
    }

    const onNativeAiVis = (ev: Event) => {
      const detail = (ev as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") {
        setAiChatOpen(detail);
      }
    };
    window.addEventListener("utatan-ai-window-visibility", onNativeAiVis);
    return () => {
      window.removeEventListener("utatan-ai-window-visibility", onNativeAiVis);
      if (ch) ch.close();
      aiChannelRef.current = null;
    };
  }, [handleAiWindowPrefsChange]);

  useEffect(() => {
    aiChannelRef.current?.postMessage({
      type: "theme_push",
      senderId: aiSenderIdRef.current,
      theme: currentAiTheme,
      context: currentAiContextHint,
    } satisfies AiWindowSyncMessage);
  }, [currentAiTheme, currentAiContextHint]);

  const handleToggleAiChat = useCallback(() => {
    const toggleNative = window.pywebview?.api?.toggle_ai_window;
    if (typeof toggleNative === "function" && nativeAiReady) {
      if (aiToggleInFlightRef.current) return;
      aiToggleInFlightRef.current = true;
      void (async () => {
        try {
          const savedAi = settingsRef.current.aiWindow;
          const isNowOpen = await toggleNative({
            ...(savedAi
              ? {
                  x: savedAi.x,
                  y: savedAi.y,
                  width: savedAi.width,
                  height: savedAi.height,
                  collapsed: savedAi.collapsed,
                  translucent: savedAi.translucent,
                  onTop: savedAi.onTop ?? true,
                }
              : { onTop: true }),
            backgroundColor: themePalette.deckBg,
          });
          setAiChatOpen(Boolean(isNowOpen));
          if (isNowOpen && aiThemeRef.current) {
            aiChannelRef.current?.postMessage({
              type: "theme_push",
              senderId: aiSenderIdRef.current,
              theme: aiThemeRef.current,
              context: aiContextHintRef.current ?? undefined,
            } satisfies AiWindowSyncMessage);
          }
        } catch {
          // Graceful fallback to embedded browser overlay if native window fails
          setNativeAiReady(false);
          setAiChatOpen((v) => !v);
        } finally {
          aiToggleInFlightRef.current = false;
        }
      })();
      return;
    }
    setAiChatOpen((v) => !v);
  }, [nativeAiReady, themePalette.deckBg]);

  // Apply remote AI project mutation/rollback safely (audio refresh + alignment + zero echo loop)
  const applyRemoteAiProject = useCallback(
    (incoming: KanaProject, affectedTrackIds?: string[]) => {
      if (!incoming || !Array.isArray(incoming.tracks)) return;
      const safeIdx =
        incoming.tracks.length > 0
          ? Math.max(0, Math.min(incoming.active_track_index ?? 0, incoming.tracks.length - 1))
          : 0;
      const normalizedTracks = incoming.tracks.map((t, i) => ({
        ...t,
        index: i,
        volume: typeof t.volume === "number" ? t.volume : 1.0,
        color: t.color || TRACK_COLORS[i % TRACK_COLORS.length],
        show_ghost: t.show_ghost !== false,
      }));
      const normalizedProj: KanaProject = {
        ...incoming,
        tracks: normalizedTracks,
        active_track_index: safeIdx,
      };

      aiLastRemoteProjectRef.current = normalizedProj;
      aiLastSyncedProjectRef.current = normalizedProj;
      projectRef.current = normalizedProj;
      setLivePreviewParams(null);
      setProject(normalizedProj);

      const affectedSet =
        Array.isArray(affectedTrackIds) && affectedTrackIds.length > 0
          ? new Set(affectedTrackIds)
          : null;
      for (const trk of normalizedTracks) {
        if (!affectedSet || affectedSet.has(trk.id)) {
          audioEngine.refreshTrackParams(trk.id, trk.params ?? null);
        }
      }
      audioEngine.updateTrackMix(normalizedTracks);

      const actTrk = normalizedTracks[safeIdx];
      if (actTrk) {
        if (hasActiveTrackParams(actTrk.params)) {
          setShowPitchOverlay(true);
        }
        if (actTrk.slots.length > 0 && !actTrk.slots.some((s) => s.id === activeSlotId)) {
          setActiveSlotId(actTrk.slots[0]?.id ?? null);
        }
        if (actTrk.notes.length > 0 || actTrk.slots.length > 0) {
          bumpTrackAlignSeq(actTrk.id);
          void runSlotAlignment(actTrk, normalizedProj.rules, safeIdx, normalizedProj.project_id);
        } else {
          setReport(null);
        }
      }
    },
    [activeSlotId, bumpTrackAlignSeq, runSlotAlignment]
  );

  // Build current WorkspaceSelection snapshot for AI WS sync
  const buildWorkspaceSelection = useCallback((): WorkspaceSelection => {
    const start = activePlayRange ? activePlayRange.start : (customRange?.start ?? 0);
    const end = activePlayRange ? activePlayRange.end : (customRange?.end ?? 0);
    return {
      selected_note_ids: Array.from(selectedNoteIds),
      active_slot_id: activeSlotId,
      playhead_tick: Math.max(0, Math.round(playheadTick)),
      play_range_enabled: rangeEnabled,
      play_range_start: Math.max(0, Math.round(start)),
      play_range_end: Math.max(0, Math.round(end)),
      loop_enabled: loopEnabled,
      metronome_enabled: metronome,
      backing_muted: backingMuted,
      backing_offset_ms: Math.round(backingOffsetMs),
    };
  }, [
    selectedNoteIds,
    activeSlotId,
    playheadTick,
    rangeEnabled,
    activePlayRange,
    customRange,
    loopEnabled,
    metronome,
    backingMuted,
    backingOffsetMs,
  ]);

  const sendAiSyncState = useCallback(
    (forceProject = false) => {
      const ws = aiWsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      const curProj = projectRef.current;
      if (!curProj) return;
      const projectChangedLocally =
        forceProject ||
        (curProj !== aiLastSyncedProjectRef.current && curProj !== aiLastRemoteProjectRef.current);
      if (projectChangedLocally && curProj !== aiLastRemoteProjectRef.current) {
        aiSyncRevisionRef.current += 1;
      }
      aiLastSyncedProjectRef.current = curProj;
      try {
        ws.send(
          JSON.stringify({
            type: "sync_state",
            project: curProj,
            selection: buildWorkspaceSelection(),
            theme: aiThemeRef.current,
            load_epoch: aiSyncEpochRef.current,
            revision: aiSyncRevisionRef.current,
          })
        );
      } catch {
        // Ignore transient WS send errors
      }
    },
    [buildWorkspaceSelection]
  );

  const sendAiSyncStateRef = useRef(sendAiSyncState);
  sendAiSyncStateRef.current = sendAiSyncState;

  // Handle incoming UI commands from AI tools or AI floating window step cards
  const handleAiUiCommand = useCallback(
    (rawCmd: AiUiCommand | Record<string, unknown>) => {
      const cmd = String(rawCmd.command ?? "");
      const data = rawCmd as Record<string, unknown>;
      if (cmd === "focus_range") {
        const targetTrackId = typeof data.track_id === "string" ? data.track_id : null;
        const curProj = projectRef.current;
        let targetTrack: TrackItem | undefined =
          curProj?.tracks[curProj.active_track_index];
        if (targetTrackId && curProj) {
          const foundIdx = curProj.tracks.findIndex((t) => t.id === targetTrackId);
          if (foundIdx >= 0) {
            targetTrack = curProj.tracks[foundIdx];
            if (foundIdx !== curProj.active_track_index) {
              handleSelectTrack(foundIdx);
            }
          }
        }
        const startTick = Math.max(0, Math.round(Number(data.start_tick ?? 0) || 0));
        const endTick =
          typeof data.end_tick === "number" && Number.isFinite(data.end_tick)
            ? Math.max(startTick, Math.round(data.end_tick))
            : startTick + 960;

        let avgPitch: number | undefined;
        const highlightIds = new Set<string>();
        if (Array.isArray(data.note_ids)) {
          for (const nid of data.note_ids) {
            if (typeof nid === "string") highlightIds.add(nid);
          }
        }
        if (targetTrack && targetTrack.notes.length > 0) {
          const inRange = targetTrack.notes.filter(
            (n) =>
              highlightIds.has(n.id) ||
              (n.start_pos + n.length > startTick && n.start_pos < endTick)
          );
          if (inRange.length > 0) {
            avgPitch = inRange.reduce((sum, n) => sum + n.key_number, 0) / inRange.length;
            if (highlightIds.size === 0 && data.highlight !== false) {
              for (const n of inRange) highlightIds.add(n.id);
            }
          }
        }
        setFocusTickTrigger((prev) => ({
          tick: startTick,
          pitch: avgPitch,
          seq: (prev?.seq ?? 0) + 1,
        }));
        if (highlightIds.size > 0) {
          setAiHighlightNoteIds(highlightIds);
          if (aiHighlightTimerRef.current !== null) {
            window.clearTimeout(aiHighlightTimerRef.current);
          }
          aiHighlightTimerRef.current = window.setTimeout(() => {
            setAiHighlightNoteIds(new Set());
          }, 1800);
        }
      } else if (cmd === "play_range") {
        const startTick = Math.max(0, Math.round(Number(data.start_tick ?? 0) || 0));
        const endTick = Math.max(
          startTick + 240,
          Math.round(Number(data.end_tick ?? startTick + 1920) || startTick + 1920)
        );
        const loop = typeof data.loop === "boolean" ? data.loop : false;
        const explicitLock = data.lock_range === true;
        const isTransient = data.transient === true;
        const shouldLockRange = explicitLock || loop;
        const range = { start: startTick, end: endTick };

        // Briefly highlight notes inside the auditioned span for immediate visual clarity
        const curProj = projectRef.current;
        const curTrack = curProj?.tracks[curProj.active_track_index];
        if (curTrack && curTrack.notes.length > 0) {
          const highlightIds = new Set<string>();
          for (const n of curTrack.notes) {
            if (n.start_pos + n.length > startTick && n.start_pos < endTick) {
              highlightIds.add(n.id);
            }
          }
          if (highlightIds.size > 0) {
            setAiHighlightNoteIds(highlightIds);
            if (aiHighlightTimerRef.current !== null) {
              window.clearTimeout(aiHighlightTimerRef.current);
            }
            aiHighlightTimerRef.current = window.setTimeout(() => {
              setAiHighlightNoteIds(new Set());
            }, 1800);
          }
        }

        if (shouldLockRange) {
          setCustomRange(range);
          setRangeEnabled(true);
          setLoopEnabled(loop);
        } else if (!isTransient) {
          setCustomRange(range);
          if (typeof data.loop === "boolean") {
            setLoopEnabled(data.loop);
          }
        } else if (!rangeEnabledRef.current) {
          // Transient audition while range lock was off: keep rangeEnabled false so user can play freely afterward
          setCustomRange(range);
        }

        setPlayheadTick(startTick);
        audioEngine.setCurrentTick(startTick);
        void startAudition(startTick, range, loop);
      } else if (cmd === "toggle_play") {
        if (typeof data.playhead_tick === "number" && Number.isFinite(data.playhead_tick)) {
          const tick = Math.max(0, Math.round(data.playhead_tick));
          setPlayheadTick(tick);
          audioEngine.setCurrentTick(tick);
        }
        const mode = typeof data.mode === "string" ? data.mode : null;
        const explicitPlaying =
          mode === "play"
            ? true
            : mode === "pause"
              ? false
              : typeof data.playing === "boolean"
                ? data.playing
                : null;
        if (explicitPlaying === null) {
          handleTogglePlay();
        } else if (explicitPlaying && !isPlaying) {
          handleTogglePlay();
        } else if (!explicitPlaying && isPlaying) {
          handleTogglePlay();
        }
      } else if (cmd === "set_transport") {
        const subAction = typeof data.sub_action === "string" ? data.sub_action : "";
        if (typeof data.playhead_tick === "number" && Number.isFinite(data.playhead_tick)) {
          const tick = Math.max(0, Math.round(data.playhead_tick));
          setPlayheadTick(tick);
          audioEngine.setCurrentTick(tick);
        }
        if (subAction === "set_loop" && typeof data.enabled === "boolean") {
          setLoopEnabled(data.enabled);
        } else if (typeof data.loop_enabled === "boolean") {
          setLoopEnabled(data.loop_enabled);
        }
        if (subAction === "set_metronome" && typeof data.enabled === "boolean") {
          setMetronome(data.enabled);
        } else if (typeof data.metronome_enabled === "boolean") {
          setMetronome(data.metronome_enabled);
        }
        if (typeof data.backing_muted === "boolean") setBackingMuted(data.backing_muted);
        if (
          typeof data.backing_offset_ms === "number" &&
          Number.isFinite(data.backing_offset_ms)
        ) {
          handleChangeBackingOffsetMs(data.backing_offset_ms);
        }
        const rangeStart =
          typeof data.play_range_start === "number"
            ? data.play_range_start
            : typeof data.start_tick === "number"
              ? data.start_tick
              : null;
        const rangeEnd =
          typeof data.play_range_end === "number"
            ? data.play_range_end
            : typeof data.end_tick === "number"
              ? data.end_tick
              : null;
        if (rangeStart !== null && rangeEnd !== null && rangeEnd > rangeStart) {
          setCustomRange({
            start: Math.max(0, Math.round(rangeStart)),
            end: Math.max(0, Math.round(rangeEnd)),
          });
        }
        if (subAction === "set_range" && typeof data.enabled === "boolean") {
          setRangeEnabled(data.enabled);
        } else if (typeof data.play_range_enabled === "boolean") {
          setRangeEnabled(data.play_range_enabled);
        } else if (subAction === "set_range" && rangeStart !== null && rangeEnd !== null && rangeEnd > rangeStart) {
          setRangeEnabled(true);
        }
      } else if (cmd === "set_view") {
        const showCurves =
          typeof data.show_curves === "boolean"
            ? data.show_curves
            : typeof data.show_velocity === "boolean"
              ? data.show_velocity
              : null;
        if (showCurves !== null) setShowVelocity(showCurves);
        if (typeof data.show_pitch_overlay === "boolean") {
          setShowPitchOverlay(data.show_pitch_overlay);
        }
        if (typeof data.show_phonemes === "boolean") setShowPhonemes(data.show_phonemes);
        const showTracks =
          typeof data.show_tracks === "boolean"
            ? data.show_tracks
            : typeof data.track_dock_open === "boolean"
              ? data.track_dock_open
              : null;
        if (showTracks !== null) setTrackDockOpen(showTracks);
        const showSlots =
          typeof data.show_slots === "boolean"
            ? data.show_slots
            : typeof data.deck_open === "boolean"
              ? data.deck_open
              : null;
        if (showSlots !== null) setDeckOpen(showSlots);
        if (typeof data.spotlight === "boolean") setSpotlight(data.spotlight);

        const rawChannels = Array.isArray(data.visible_curve_channels)
          ? (data.visible_curve_channels as ExpressionLaneKey[])
          : Array.isArray(data.active_curve_lanes)
            ? (data.active_curve_lanes as ExpressionLaneKey[])
            : [];
        const singleChan =
          typeof data.active_curve_channel === "string"
            ? (data.active_curve_channel as ExpressionLaneKey)
            : null;
        if (singleChan || rawChannels.length > 0) {
          const ordered: ExpressionLaneKey[] = [];
          if (singleChan) ordered.push(singleChan);
          for (const ch of rawChannels) {
            if (!ordered.includes(ch)) ordered.push(ch);
          }
          handleActiveCurveLanesChange(ordered);
          if (showCurves === null) setShowVelocity(true);
        }
      } else if (cmd === "request_save_confirmation") {
        const reason =
          typeof data.reason === "string" && data.reason.trim()
            ? data.reason.trim()
            : t("app.toast.aiSuggestSave");
        const saveKind = String(data.save_kind ?? data.suggested_action ?? "utatan");
        const suggestedEngineRaw = String(data.suggested_engine ?? data.target_engine ?? "");
        const suggestedEngine =
          suggestedEngineRaw && suggestedEngineRaw in ENGINE_META
            ? (suggestedEngineRaw as EngineType)
            : null;

        if (saveKind === "export" && suggestedEngine) {
          const meta = ENGINE_META[suggestedEngine];
          showToast(reason, "info", {
            label: t("app.action.confirmExportEngine", { badge: meta.badge }),
            onClick: () => void handleExportEngine(suggestedEngine),
          });
        } else {
          showToast(reason, "info", {
            label: t("app.action.saveUtatan"),
            onClick: () => void handleSaveKroll(),
          });
        }
      }
    },
    [
      handleSelectTrack,
      startAudition,
      handleTogglePlay,
      isPlaying,
      handleChangeBackingOffsetMs,
      handleActiveCurveLanesChange,
      showToast,
      handleExportEngine,
      handleSaveKroll,
    ]
  );

  const handleAiWsMessageRef = useRef<(msg: AiWsServerMessage) => void>(() => {});
  handleAiWsMessageRef.current = (msg: AiWsServerMessage) => {
    const ws = aiWsRef.current;
    const ack = (extra?: Record<string, unknown>) => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      try {
        ws.send(
          JSON.stringify({
            type: "command_ack",
            ok: true,
            revision: aiSyncRevisionRef.current,
            ...(extra ?? {}),
          })
        );
      } catch {
        // Ignore ack error
      }
    };

    const raw = msg as Record<string, unknown>;
    if (typeof raw.load_epoch === "number" && Number.isFinite(raw.load_epoch)) {
      aiSyncEpochRef.current = Math.max(aiSyncEpochRef.current, raw.load_epoch);
    }
    if (typeof raw.revision === "number" && Number.isFinite(raw.revision)) {
      aiSyncRevisionRef.current = Math.max(aiSyncRevisionRef.current, raw.revision);
    }

    if (raw.type === "workspace_preview" && raw.project) {
      applyRemoteAiProject(
        raw.project as KanaProject,
        Array.isArray(raw.affected_track_ids) ? (raw.affected_track_ids as string[]) : undefined
      );
      return;
    }

    if (msg.type === "apply_transaction") {
      const txMsg = msg as AiWsApplyTransactionMsg & {
        is_redo?: boolean;
        before_project?: KanaProject;
        after_project?: KanaProject;
      };
      const txId = txMsg.tx_id;
      const afterProj = txMsg.after_project ?? txMsg.project;
      const beforeProj =
        txMsg.before_project ??
        (projectRef.current ? cloneProject(projectRef.current) : afterProj);

      if (aiLocalRevertInFlightRef.current.has(txId)) {
        aiLocalRevertInFlightRef.current.delete(txId);
        ack({ request_id: txMsg.request_id, tx_id: txId });
        return;
      }

      const histEntry: HistoryEntry = {
        kind: "ai_transaction",
        txId,
        title: txMsg.title || t("app.ai.defaultStepTitle"),
        beforeProject: cloneProject(beforeProj),
        afterProject: cloneProject(afterProj),
      };

      if (txMsg.is_redo) {
        setRedoStack((prev) => prev.filter((e) => !(e.kind === "ai_transaction" && e.txId === txId)));
        setUndoStack((prev) => [...prev.slice(-(MAX_HISTORY - 1)), histEntry]);
      } else {
        setUndoStack((prev) => [
          ...prev.filter((e) => !(e.kind === "ai_transaction" && e.txId === txId)).slice(-(MAX_HISTORY - 1)),
          histEntry,
        ]);
        setRedoStack([]);
      }

      applyRemoteAiProject(afterProj, txMsg.affected_track_ids);
      ack({ request_id: txMsg.request_id, tx_id: txId });
      return;
    }

    if (msg.type === "revert_transaction") {
      const revMsg = msg as AiWsRevertTransactionMsg;
      const txId = revMsg.tx_id;
      const revertedIds = new Set<string>(
        Array.isArray(revMsg.reverted_tx_ids) && revMsg.reverted_tx_ids.length > 0
          ? revMsg.reverted_tx_ids
          : [txId]
      );

      if (aiLocalRevertInFlightRef.current.has(txId)) {
        aiLocalRevertInFlightRef.current.delete(txId);
        ack({ request_id: revMsg.request_id, tx_id: txId });
        return;
      }

      if (revMsg.project) {
        applyRemoteAiProject(revMsg.project, revMsg.affected_track_ids);
      }

      setUndoStack((prev) => {
        const movedToRedo: HistoryEntry[] = [];
        const kept: HistoryEntry[] = [];
        for (const item of prev) {
          if (item.kind === "ai_transaction" && revertedIds.has(item.txId)) {
            movedToRedo.push(item);
          } else {
            kept.push(item);
          }
        }
        if (movedToRedo.length > 0) {
          setRedoStack((rPrev) => [...rPrev, ...movedToRedo.reverse()].slice(-MAX_HISTORY));
        }
        return kept;
      });

      ack({ request_id: revMsg.request_id, tx_id: txId });
      return;
    }

    if (msg.type === "ui_command") {
      const payloadObj =
        msg.payload && typeof msg.payload === "object"
          ? (msg.payload as Record<string, unknown>)
          : {};
      const mergedCmd: Record<string, unknown> = {
        ...payloadObj,
        command: String(msg.command ?? payloadObj.command ?? ""),
      };
      handleAiUiCommand(mergedCmd);
      ack({ request_id: msg.request_id, command: mergedCmd.command });
    }
  };

  // Auto-reconnecting WebSocket to /api/ai/ws?token=<SESSION_TOKEN>
  useEffect(() => {
    let disposed = false;
    let reconnectTimer: number | null = null;
    let backoffMs = 600;

    const connect = async () => {
      if (disposed) return;
      try {
        const url = await buildAiWsUrl();
        if (disposed) return;
        const ws = new WebSocket(url);
        aiWsRef.current = ws;

        ws.onopen = () => {
          backoffMs = 600;
          sendAiSyncStateRef.current(true);
        };
        ws.onmessage = (ev) => {
          try {
            const parsed = JSON.parse(String(ev.data)) as AiWsServerMessage;
            handleAiWsMessageRef.current(parsed);
          } catch {
            // Ignore malformed frame
          }
        };
        ws.onclose = () => {
          if (aiWsRef.current === ws) aiWsRef.current = null;
          if (!disposed) {
            const delay = backoffMs;
            backoffMs = Math.min(5000, Math.round(backoffMs * 1.6));
            reconnectTimer = window.setTimeout(() => {
              reconnectTimer = null;
              void connect();
            }, delay);
          }
        };
        ws.onerror = () => {
          try {
            ws.close();
          } catch {
            // Ignore close failure
          }
        };
      } catch {
        if (!disposed) {
          const delay = backoffMs;
          backoffMs = Math.min(5000, Math.round(backoffMs * 1.6));
          reconnectTimer = window.setTimeout(() => {
            reconnectTimer = null;
            void connect();
          }, delay);
        }
      }
    };

    void connect();

    return () => {
      disposed = true;
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      if (aiHighlightTimerRef.current !== null) {
        window.clearTimeout(aiHighlightTimerRef.current);
      }
      if (aiWsRef.current) {
        try {
          aiWsRef.current.close();
        } catch {
          // Ignore
        }
        aiWsRef.current = null;
      }
    };
  }, []);

  // Debounced (~120ms) live workspace state push over AI WebSocket
  useEffect(() => {
    if (!project) return;
    const timer = window.setTimeout(() => {
      sendAiSyncState(false);
    }, 120);
    return () => window.clearTimeout(timer);
  }, [
    project,
    selectedNoteIds,
    activeSlotId,
    playheadTick,
    rangeEnabled,
    customRange,
    loopEnabled,
    metronome,
    backingMuted,
    backingOffsetMs,
    currentAiTheme,
    sendAiSyncState,
  ]);

  const keymap = useMemo(
    () => resolveKeymap(settings.shortcutOverrides),
    [settings.shortcutOverrides]
  );

  notepadSaveActionRef.current = () => {
    void handleSaveKroll();
  };

  // Extensible registry-driven DAW keyboard shortcut engine (IME-safe, user-customizable)
  useEffect(() => {
    const handlers: Record<ShortcutActionId, () => void> = {
      "project.save": () => {
        void handleSaveKroll();
      },
      "project.undo": () => handleUndo(),
      "project.redo": () => handleRedo(),

      "transport.playPause": () => handleTogglePlay(),
      "transport.toggleLoop": () => handleToggleLoop(),
      "transport.toggleRange": () => handleToggleRange(),
      "transport.toggleMetronome": () => setMetronome((v) => !v),

      "tool.select": () => selectTool("select"),
      "tool.split": () => selectTool("split"),
      "tool.merge": () => selectTool("merge"),
      "tool.draw": () => selectTool("draw"),
      "tool.slotSlice": () => selectTool("slot_slice"),
      "tool.pitchPen": () => selectTool("pitch_pen"),
      "tool.pitchAnchor": () => selectTool("pitch_anchor"),
      "tool.pitchSmooth": () => selectTool("pitch_smooth"),
      "tool.pitchEraser": () => selectTool("pitch_eraser"),

      "curve.aiRetake": () => handleShortcutAiRetake(),

      "view.toggleTrackDock": () => setTrackDockOpen((v) => !v),
      "view.toggleDeck": () => setDeckOpen((v) => !v),
      "view.toggleNotepad": () => handleToggleNotepad(),
      "view.toggleAiChat": () => handleToggleAiChat(),
      "view.toggleVelocity": () => setShowVelocity((v) => !v),
      "view.togglePitchOverlay": () => setShowPitchOverlay((v) => !v),
      "view.toggleSpotlight": () => setSpotlight((v) => !v),
      "view.togglePhonemes": () => setShowPhonemes((v) => !v),

      "note.selectAll": () => handleSelectAllNotes(),
      "note.copy": () => handleCopyNotes(),
      "note.paste": () => handlePasteNotesAtTick(),
      "note.duplicate": () => handleDuplicateNotes(),
      "note.delete": () => handleDeleteNotes(),
      "note.transposeUp": () => handleTransposeNotes(1),
      "note.transposeDown": () => handleTransposeNotes(-1),
      "note.octaveUp": () => handleTransposeNotes(12),
      "note.octaveDown": () => handleTransposeNotes(-12),
      "note.nudgeLeft": () => {
        if (selectedNoteIds.size === 0) return;
        const step = gridTicks > 0 ? gridTicks : 60;
        const movedIds = new Set(selectedNoteIds);
        mutateTrack((t) => ({
          ...t,
          notes: resolveMonophonicOverlap(
            t.notes.map((n) => (movedIds.has(n.id) ? { ...n, start_pos: Math.max(0, n.start_pos - step) } : n)),
            movedIds
          ),
        }));
      },
      "note.nudgeRight": () => {
        if (selectedNoteIds.size === 0) return;
        const step = gridTicks > 0 ? gridTicks : 60;
        const movedIds = new Set(selectedNoteIds);
        mutateTrack((t) => ({
          ...t,
          notes: resolveMonophonicOverlap(
            t.notes.map((n) => (movedIds.has(n.id) ? { ...n, start_pos: Math.max(0, n.start_pos + step) } : n)),
            movedIds
          ),
        }));
      },
      "note.lengthen": () => {
        if (selectedNoteIds.size === 0) return;
        const step = gridTicks > 0 ? gridTicks : 60;
        const resizedIds = new Set(selectedNoteIds);
        mutateTrack((t) => ({
          ...t,
          notes: resolveMonophonicOverlap(
            t.notes.map((n) => {
              if (!resizedIds.has(n.id)) return n;
              const nextLen = n.length + step;
              return { ...n, length: nextLen, original_length: nextLen };
            }),
            resizedIds
          ),
        }));
      },
      "note.shorten": () => {
        if (selectedNoteIds.size === 0) return;
        const step = gridTicks > 0 ? gridTicks : 60;
        mutateTrack((t) => ({
          ...t,
          notes: t.notes.map((n) => {
            if (!selectedNoteIds.has(n.id)) return n;
            const nextLen = Math.max(MIN_NOTE_TICKS, n.length - step);
            return { ...n, length: nextLen, original_length: nextLen };
          }),
        }));
      },
      "note.quantize": () => handleQuantizeNotes(),
      "note.splitHalf": () => handleSplitNotesHalf(),
      "note.mergeSelected": () => handleMergeSelectedNotes(),
      "note.toggleLock": () => handleToggleLockNotes(),
    };

    const onKeyDown = (e: KeyboardEvent) => {
      // Never intercept keys while IME is actively composing characters
      if (e.isComposing || e.keyCode === 229) return;
      // Pause workbench shortcuts while Settings, Voicebank Hub, or Update modal is open
      if (settingsOpen || updateDialogOpen || voicebankHubOpen || newProjectConfirmOpen) return;

      const targetEl = e.target as HTMLElement | null;
      const tag = targetEl?.tagName;
      const inText =
        tag === "TEXTAREA" ||
        tag === "INPUT" ||
        tag === "SELECT" ||
        Boolean(targetEl?.isContentEditable);

      // Never hijack text selection / copy / select-all inside the embedded AI floating window or active DOM selection
      const inAiShell = Boolean(targetEl?.closest?.(".ai-chat-shell"));
      const activeSelection = window.getSelection();
      const hasTextSelection = Boolean(
        activeSelection && !activeSelection.isCollapsed && activeSelection.toString().length > 0
      );
      if (inAiShell) {
        return;
      }
      if (
        hasTextSelection &&
        (e.ctrlKey || e.metaKey) &&
        !e.altKey &&
        e.key.toLowerCase() === "c"
      ) {
        return;
      }

      // Escape: prioritize clearing note selection when no popover/menu/inline editor is active
      if (
        e.key === "Escape" &&
        !inText &&
        !e.defaultPrevented &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        !e.shiftKey
      ) {
        if (
          document.querySelector(
            ".candidate-bubble, .expr-popover, .inline-note-editor, .glass-popover, .modal-backdrop, .slot-lang-popover"
          )
        ) {
          return;
        }
        if (selectedNoteIds.size > 0) {
          e.preventDefault();
          setSelectedNoteIds(new Set());
          return;
        }
        if (rangeEnabled) {
          e.preventDefault();
          handleClearPlayRange();
          return;
        }
        return;
      }

      const combo = eventToShortcutCombo(e);
      if (!combo) return;

      // Secondary convenience aliases: Ctrl+Y -> redo (when default Ctrl+Shift+Z), Backspace -> delete (when default Delete)
      let matchedId: ShortcutActionId | null = null;
      const hasNonShiftModifier = e.ctrlKey || e.metaKey || e.altKey || /^F(?:[1-9]|1[0-2])$/.test(combo);
      for (const def of SHORTCUT_ACTIONS) {
        if (keymap[def.id] && keymap[def.id] === combo) {
          if (inText && (!def.allowInTextInput || !hasNonShiftModifier)) continue;
          matchedId = def.id;
          break;
        }
      }
      if (!matchedId && !inText) {
        if (combo === "Ctrl+Y" && keymap["project.redo"] === "Ctrl+Shift+Z") matchedId = "project.redo";
        else if (combo === "Backspace" && keymap["note.delete"] === "Delete") matchedId = "note.delete";
      }

      if (!matchedId) return;
      e.preventDefault();
      handlers[matchedId]();
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    settingsOpen,
    updateDialogOpen,
    voicebankHubOpen,
    newProjectConfirmOpen,
    keymap,
    selectedNoteIds,
    rangeEnabled,
    gridTicks,
    handleUndo,
    handleRedo,
    handleSaveKroll,
    handleTogglePlay,
    handleToggleLoop,
    handleToggleRange,
    handleClearPlayRange,
    handleToggleNotepad,
    handleToggleAiChat,
    selectTool,
    handleShortcutAiRetake,
    handleSelectAllNotes,
    handleCopyNotes,
    handlePasteNotesAtTick,
    handleDuplicateNotes,
    handleDeleteNotes,
    handleTransposeNotes,
    handleQuantizeNotes,
    handleSplitNotesHalf,
    handleMergeSelectedNotes,
    handleToggleLockNotes,
    mutateTrack,
  ]);

  // Bidirectional roll <-> slot mora / rhythm-dot highlight set (merged with brief AI focus_range highlight)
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
    if (hoveredDeckNoteId) {
      set.add(hoveredDeckNoteId);
    }
    if (aiHighlightNoteIds.size > 0) {
      for (const nid of aiHighlightNoteIds) set.add(nid);
    }
    return set;
  }, [hoveredMoraId, hoveredDeckNoteId, report, aiHighlightNoteIds]);

  // Translucent ghost notes for all other visible tracks in multi-track projects (preserving exact trackIndex)
  const ghostTracks = useMemo(() => {
    if (!project || !showGhostsGlobal || project.tracks.length <= 1) return [];
    return project.tracks
      .map((t, idx) => ({
        id: t.id,
        trackIndex: idx,
        name: t.name,
        color: t.color || TRACK_COLORS[idx % TRACK_COLORS.length],
        notes: t.notes,
        visible: idx !== project.active_track_index && t.show_ghost !== false && t.notes.length > 0,
      }))
      .filter((item) => item.visible)
      .map(({ id, trackIndex, name, color, notes }) => ({ id, trackIndex, name, color, notes }));
  }, [project, showGhostsGlobal]);

  const handleSelectGhostTrack = useCallback(
    (trackIndex: number, note: NoteItem) => {
      const targetTrk = project?.tracks[trackIndex];
      handleSelectTrack(trackIndex, { selectNoteId: note.id, slotId: note.slot_id ?? undefined });
      handlePreviewNote(note, note.key_number, true, targetTrk);
    },
    [project?.tracks, handleSelectTrack, handlePreviewNote]
  );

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
        const files = Array.from(e.dataTransfer.files);
        const audioFile = files.find((item) => isBackingAudioFile(item.name));
        const projFile = files.find((item) => !isBackingAudioFile(item.name));
        if (projFile) void handleFileSelected(projFile);
        if (audioFile) void handleLoadBackingFile(audioFile);
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept={openExtensions.join(",")}
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void handleFileSelected(f);
          e.target.value = "";
        }}
      />

      <input
        ref={backingFileInputRef}
        type="file"
        accept=".wav,.mp3,.ogg,.flac,.m4a"
        data-backing-input="true"
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void handleLoadBackingFile(f);
          e.target.value = "";
        }}
      />

      <MicroHeader
        projectName={project?.name ?? "Utatan"}
        tracks={project?.tracks ?? []}
        activeTrackIndex={project?.active_track_index ?? 0}
        extendedFormats={extendedFormats}
        rules={
          project?.rules ?? {
            target_engine: "v4",
            lyric_language: "ja",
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
        metronomeVolume={settings.metronomeVolume}
        metronomeTimbre={settings.metronomeTimbre}
        metronomeAccent={settings.metronomeAccent}
        rangeEnabled={rangeEnabled}
        loopEnabled={loopEnabled}
        isPlaying={isPlaying}
        isSynthesizing={isSynthesizing}
        showPhonemes={showPhonemes}
        deckOpen={deckOpen}
        notepadOpen={notepadOpen}
        aiChatOpen={aiChatOpen}
        aiBusy={aiBusy}
        aiBusyLabel={aiBusyLabel}
        auditionMode={settings.auditionMode}
        aiSingerId={settings.aiSingerId}
        diffsingerBankId={settings.diffsingerBankId}
        diffsingerSpeaker={settings.diffsingerSpeaker}
        effectiveAuditionMode={effectiveActiveVoice.effectiveAuditionMode}
        effectiveAiSingerId={effectiveActiveVoice.effectiveAiSingerId}
        effectiveDiffsingerBankId={effectiveActiveVoice.effectiveDiffsingerBankId}
        effectiveDiffsingerSpeaker={effectiveActiveVoice.effectiveDiffsingerSpeaker}
        effectiveLanguage={effectiveActiveVoice.effectiveLanguage}
        effectiveSupportedLanguages={effectiveActiveVoice.effectiveSupportedLanguages}
        builtinReady={Boolean(builtinStatus?.ready)}
        builtinSingers={builtinStatus?.singers ?? []}
        installedDiffSingers={installedDiffSingers}
        hasActiveDownloads={hasActiveDownloads}
        loadedUtau={loadedUtau}
        backingName={backingName}
        backingOffsetMs={backingOffsetMs}
        flash={flash}
        keymap={keymap}
        onImportClick={() => void handleImportClick()}
        onImportBackingClick={handleImportBackingClick}
        onSaveKroll={() => void handleSaveKroll()}
        onExportEngine={(eng) => void handleExportEngine(eng)}
        onExportPlugin={(fmt) => void handleExportPlugin(fmt)}
        onSelectTrack={handleSelectTrack}
        onCopyClipboard={() => void handleCopyClipboard()}
        onNewProject={handleRequestNewBlankProject}
        onTogglePlay={handleTogglePlay}
        onToggleRange={handleToggleRange}
        onToggleLoop={handleToggleLoop}
        onToggleMetronome={() => setMetronome((v) => !v)}
        onChangeMetronomeVolume={(vol) => {
          const clamped = Math.max(0, Math.min(1.5, vol));
          audioEngine.setMetronomeConfig({
            volume: clamped,
            timbre: settings.metronomeTimbre,
            accent: settings.metronomeAccent,
          });
          setSettings((prev) => ({ ...prev, metronomeVolume: clamped }));
        }}
        onChangeMetronomeTimbre={(timbre) => {
          audioEngine.setMetronomeConfig({
            volume: settings.metronomeVolume,
            timbre,
            accent: settings.metronomeAccent,
          });
          setSettings((prev) => ({ ...prev, metronomeTimbre: timbre }));
        }}
        onToggleMetronomeAccent={() => {
          const nextAccent = !settings.metronomeAccent;
          audioEngine.setMetronomeConfig({
            volume: settings.metronomeVolume,
            timbre: settings.metronomeTimbre,
            accent: nextAccent,
          });
          setSettings((prev) => ({ ...prev, metronomeAccent: nextAccent }));
        }}
        onPreviewMetronome={() => audioEngine.previewMetronomeClick(true)}
        onSelectAuditionMode={handleSelectAuditionMode}
        onSelectLyricLanguage={handleSelectLyricLanguage}
        onSelectAiSinger={handleSelectAiSinger}
        onSelectDiffSinger={handleSelectDiffSinger}
        onOpenVoicebankHub={openVoicebankHub}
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
        onToggleNotepad={handleToggleNotepad}
        onToggleAiChat={handleToggleAiChat}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <main className="spatial-stage">
        {/* Dedicated 42px Left Hardware Tool Rail (Clear Piano-to-Note Sightline Corridor) */}
        <aside className="tool-rail" aria-label={t("app.rail.ariaLabel")}>
          <div className="tool-rail-group">
            <button
              className={`rail-btn ${tool === "select" ? "active" : ""}`}
              aria-label={t("app.tool.select.aria")}
              data-tip={t("app.tool.select.tip")}
              data-kbd={keymap["tool.select"] ? formatShortcutLabel(keymap["tool.select"]) : undefined}
              onClick={() => selectTool("select")}
            >
              <IconPointer />
            </button>
            <button
              className={`rail-btn ${tool === "split" ? "active" : ""}`}
              aria-label={t("app.tool.split.aria")}
              data-tip={t("app.tool.split.tip")}
              data-kbd={keymap["tool.split"] ? formatShortcutLabel(keymap["tool.split"]) : undefined}
              onClick={() => selectTool("split")}
            >
              <IconScissors />
            </button>
            <button
              className={`rail-btn ${tool === "merge" ? "active" : ""}`}
              aria-label={t("app.tool.merge.aria")}
              data-tip={t("app.tool.merge.tip")}
              data-kbd={keymap["tool.merge"] ? formatShortcutLabel(keymap["tool.merge"]) : undefined}
              onClick={() => selectTool("merge")}
            >
              <IconGlue />
            </button>
            <button
              className={`rail-btn ${tool === "draw" ? "active" : ""}`}
              aria-label={t("app.tool.draw.aria")}
              data-tip={t("app.tool.draw.tip")}
              data-kbd={keymap["tool.draw"] ? formatShortcutLabel(keymap["tool.draw"]) : undefined}
              onClick={() => selectTool("draw")}
            >
              <IconPen />
            </button>
            <button
              className={`rail-btn ${tool === "slot_slice" ? "active" : ""}`}
              aria-label={t("app.tool.slotSlice.aria")}
              data-tip={t("app.tool.slotSlice.tip")}
              data-kbd={keymap["tool.slotSlice"] ? formatShortcutLabel(keymap["tool.slotSlice"]) : undefined}
              onClick={() => selectTool("slot_slice")}
            >
              <IconSlotSlice />
            </button>

            <div className="tool-rail-sep" />

            <button
              className={`rail-btn ${tool === "pitch_pen" ? "active" : ""}`}
              aria-label={t("app.tool.pitchPen.aria")}
              data-tip={t("app.tool.pitchPen.tip")}
              data-kbd={keymap["tool.pitchPen"] ? formatShortcutLabel(keymap["tool.pitchPen"]) : undefined}
              onClick={() => selectTool("pitch_pen")}
            >
              <IconPitchPen />
            </button>
            <button
              className={`rail-btn ${tool === "pitch_anchor" ? "active" : ""}`}
              aria-label={t("app.tool.pitchAnchor.aria")}
              data-tip={t("app.tool.pitchAnchor.tip")}
              data-kbd={keymap["tool.pitchAnchor"] ? formatShortcutLabel(keymap["tool.pitchAnchor"]) : undefined}
              onClick={() => selectTool("pitch_anchor")}
            >
              <IconPitchAnchor />
            </button>
            <button
              className={`rail-btn ${tool === "pitch_smooth" ? "active" : ""}`}
              aria-label={t("app.tool.pitchSmooth.aria")}
              data-tip={t("app.tool.pitchSmooth.tip")}
              data-kbd={keymap["tool.pitchSmooth"] ? formatShortcutLabel(keymap["tool.pitchSmooth"]) : undefined}
              onClick={() => selectTool("pitch_smooth")}
            >
              <IconSmoothBrush />
            </button>
            <button
              className={`rail-btn ${tool === "pitch_eraser" ? "active" : ""}`}
              aria-label={t("app.tool.pitchEraser.aria")}
              data-tip={t("app.tool.pitchEraser.tip")}
              data-kbd={keymap["tool.pitchEraser"] ? formatShortcutLabel(keymap["tool.pitchEraser"]) : undefined}
              onClick={() => selectTool("pitch_eraser")}
            >
              <IconEraser />
            </button>

            <div className="tool-rail-sep" />

            <button
              className={`rail-btn ${spotlight ? "active" : ""}`}
              aria-label={t("app.view.spotlight.aria")}
              data-tip={t("app.view.spotlight.tip")}
              data-kbd={keymap["view.toggleSpotlight"] ? formatShortcutLabel(keymap["view.toggleSpotlight"]) : undefined}
              onClick={() => setSpotlight((v) => !v)}
            >
              <IconSpotlight />
            </button>
            <button
              className={`rail-btn ${showPitchOverlay ? "active" : ""}`}
              aria-label={t("app.view.pitchOverlay.aria")}
              data-tip={t("app.view.pitchOverlay.tip")}
              data-kbd={keymap["view.togglePitchOverlay"] ? formatShortcutLabel(keymap["view.togglePitchOverlay"]) : undefined}
              onClick={() => setShowPitchOverlay((v) => !v)}
            >
              <IconPitchWave />
            </button>

            <div className="tool-rail-sep" />

            <button
              className={`rail-btn track-dock-toggle ${trackDockOpen ? "active" : ""}`}
              aria-label={t("app.view.trackDock.aria")}
              data-tip={t("app.view.trackDock.tip", { count: project?.tracks.length ?? 1 })}
              data-kbd={keymap["view.toggleTrackDock"] ? formatShortcutLabel(keymap["view.toggleTrackDock"]) : undefined}
              onClick={() => setTrackDockOpen((v) => !v)}
            >
              <IconTracks />
              {project && project.tracks.length > 1 && (
                <span className="rail-badge">{project.tracks.length}</span>
              )}
            </button>

            {project && project.tracks.length > 1 && !trackDockOpen && (
              <>
                {project.tracks.map((trk, idx) => (
                  <button
                    key={trk.id}
                    className={`track-node ${project.active_track_index === idx ? "active" : ""}`}
                    style={{ "--trk-dot": trk.color || TRACK_COLORS[idx % TRACK_COLORS.length] } as React.CSSProperties}
                    data-tip={t("app.view.switchTrack.tip", {
                      index: idx + 1,
                      name: trk.name,
                      count: trk.notes.length,
                    })}
                    onClick={() => handleSelectTrack(idx)}
                  >
                    {idx + 1}
                  </button>
                ))}
              </>
            )}
          </div>

          <div className="tool-rail-group">
            <button
              className={`rail-btn ${showVelocity ? "active" : ""}`}
              aria-label={t("app.view.expressionLanes.aria")}
              data-tip={t("app.view.expressionLanes.tip")}
              data-kbd={keymap["view.toggleVelocity"] ? formatShortcutLabel(keymap["view.toggleVelocity"]) : undefined}
              onClick={() => setShowVelocity((v) => !v)}
            >
              <IconExpressionLanes />
            </button>
          </div>
        </aside>

        {trackDockOpen && project && (
          <TrackDock
            tracks={project.tracks}
            activeTrackIndex={project.active_track_index}
            projectLanguage={normalizeLyricLanguage(project.rules.lyric_language)}
            auditionMode={settings.auditionMode}
            builtinSingers={builtinStatus?.singers ?? []}
            installedDiffSingers={installedDiffSingers}
            defaultAiSingerId={settings.aiSingerId}
            defaultDiffsingerBankId={settings.diffsingerBankId}
            defaultDiffsingerSpeaker={settings.diffsingerSpeaker}
            showGhostsGlobal={showGhostsGlobal}
            ticksPerBeat={project.ticks_per_beat}
            gridTicks={gridTicks}
            backingMeta={backingMeta}
            backingVolume={settings.backingVolume}
            backingMuted={backingMuted}
            backingOffsetMs={backingOffsetMs}
            onImportBackingClick={handleImportBackingClick}
            onClearBacking={handleClearBacking}
            onToggleBackingMute={handleToggleBackingMute}
            onChangeBackingVolume={(vol) =>
              setSettings((prev) => ({ ...prev, backingVolume: vol }))
            }
            onChangeBackingOffsetMs={handleChangeBackingOffsetMs}
            onAlignBackingToPlayhead={handleAlignBackingToPlayhead}
            onShiftTrackTicks={handleShiftTrackTicks}
            onAlignTrackToPlayhead={handleAlignTrackToPlayhead}
            onSelectTrack={handleSelectTrack}
            onAddTrack={handleAddTrack}
            onDuplicateTrack={handleDuplicateTrack}
            onDeleteTrack={handleDeleteTrack}
            onRenameTrack={handleRenameTrack}
            onToggleMute={handleToggleTrackMute}
            onToggleSolo={handleToggleTrackSolo}
            onChangeVolume={handleTrackVolumeChange}
            onCycleColor={handleCycleTrackColor}
            onChangeTrackVoice={handleTrackVoiceChange}
            onChangeTrackLanguage={handleTrackLanguageChange}
            onToggleTrackGhost={handleToggleTrackGhost}
            onToggleGhostsGlobal={() => setShowGhostsGlobal((v) => !v)}
          />
        )}

        <div className="canvas-stage">
          <PianoRoll
            notes={activeTrack?.notes ?? []}
            ghostTracks={ghostTracks}
            sections={activeTrack?.sections ?? []}
            slots={activeTrack?.slots ?? []}
            slotReports={report?.slot_reports ?? {}}
            activeSlotId={activeSlotId}
            ticksPerBeat={project?.ticks_per_beat ?? 480}
            tempos={project?.tempos ?? [{ position: 0, bpm: 128 }]}
            backingMeta={backingMeta}
            backingOffsetMs={backingOffsetMs}
            backingMuted={backingMuted}
            backingWaveHeight={settings.backingWaveHeight}
            engineMeta={engineMeta}
            themePalette={themePalette}
            gridOpacity={settings.gridOpacity}
            spotlightDim={settings.spotlightDim}
            noteRadius={settings.noteRadius}
            voicePortrait={activeVoicePortrait}
            lyricLanguage={effectiveActiveVoice.effectiveLanguage}
            tool={tool}
            gridTicks={gridTicks}
            showPhonemes={showPhonemes}
            showVelocity={showVelocity}
            spotlight={spotlight}
            playRange={activePlayRange}
            loopEnabled={loopEnabled}
            playheadTick={playheadTick}
            isPlaying={isPlaying}
            hoveredNoteIds={hoveredNoteIds}
            selectedNoteIds={selectedNoteIds}
            zoomX={zoomX}
            rowHeight={rowHeight}
            focusTickTrigger={focusTickTrigger}
            trackParams={effectiveActiveTrackParams}
            expressionPreview={expressionPreview}
            showPitchOverlay={showPitchOverlay}
            activeCurveLanes={activeCurveLanes}
            expressionDrawerHeight={expressionDrawerHeight}
            isRetaking={isRetaking}
            onCommitTrackParams={handleCommitTrackParams}
            onPreviewTrackParams={handlePreviewTrackParams}
            onActiveCurveLanesChange={handleActiveCurveLanesChange}
            onExpressionDrawerHeightChange={handleExpressionDrawerHeightChange}
            onTogglePitchOverlay={() => setShowPitchOverlay((v) => !v)}
            onTriggerAiRetake={(s, e, t) => void handleTriggerAiRetake(s, e, t)}
            onSelectRetakeTake={handleSelectRetakeTake}
            onViewportChange={(vp) => {
              viewportRef.current = vp;
              const centerTick = Math.max(0, Math.round((vp.scrollX + 420) / (0.16 * zoomX)));
              maybeAdvanceExprFocusTick(centerTick);
            }}
            onSelectSlot={(id) => handleSelectSlot(id, false)}
            onSelectGhostTrack={handleSelectGhostTrack}
            onPlaySlotLoop={handlePlaySlotLoop}
            onSelectNotes={setSelectedNoteIds}
            onHoverNote={(n) => setHoveredNoteMoraId(n?.mora_id ?? null)}
            onSeekPlayhead={(tick, opts) => {
              if (opts?.scrub) {
                if (isPlaying || audioEngine.isCurrentlyPlaying()) {
                  playSeqRef.current++;
                  setIsSynthesizing(false);
                  audioEngine.stop(false);
                  setIsPlaying(false);
                }
                audioEngine.setCurrentTick(tick);
                setPlayheadTick(tick);
                maybeAdvanceExprFocusTick(tick);
                return;
              }
              if (opts?.resume) {
                audioEngine.setCurrentTick(tick);
                setPlayheadTick(tick);
                maybeAdvanceExprFocusTick(tick);
                const keepRange =
                  activePlayRange && tick >= activePlayRange.start && tick < activePlayRange.end
                    ? activePlayRange
                    : null;
                void startAudition(tick, keepRange, Boolean(keepRange && loopEnabled));
                return;
              }
              setPlayheadTick(tick);
              audioEngine.setCurrentTick(tick);
              maybeAdvanceExprFocusTick(tick);
              if (isPlaying) {
                playSeqRef.current++;
                setIsSynthesizing(false);
                audioEngine.stop(false);
                audioEngine.setCurrentTick(tick);
                setIsPlaying(false);
              }
            }}
            onChangePlayRange={handleChangePlayRange}
            onClearPlayRange={handleClearPlayRange}
            onToggleLoop={handleToggleLoop}
            onChangeBackingOffsetMs={handleChangeBackingOffsetMs}
            onPreviewBackingOffsetMs={handlePreviewBackingOffsetMs}
            onBackingWaveHeightChange={handleBackingWaveHeightChange}
            onPreviewNote={handlePreviewNote}
            onPreviewKeyboardKey={handlePreviewKeyboardKey}
            onStartNoteSustain={handleStartNoteSustain}
            onUpdateNoteSustainPitch={handleUpdateNoteSustainPitch}
            onStartPitchSustain={handleStartPitchSustain}
            onUpdatePitchSustain={handleUpdatePitchSustain}
            onStopSustain={handleStopSustain}
            onCommitNotes={(nextNotes) => {
              mutateTrack((t) => ({ ...t, notes: nextNotes }));
            }}
            onChangeNotesLanguage={handleNotesLanguageChange}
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
            keymap={keymap}
            hasCopiedNotes={hasCopiedNotes}
            onCreateSlotFromRange={handleCreateSlotFromRange}
            onRegroupNotesIntoSlot={handleRegroupNotesIntoSlot}
            onClearNotesLyrics={handleClearNotesLyrics}
            onClearSlotLyrics={handleClearSlotLyrics}
            onDuplicateSlot={handleDuplicateSlot}
            onPlaySectionLoop={handlePlaySectionLoop}
            onRenameSection={handleRenameSection}
            onChangeSectionColor={handleChangeSectionColor}
            onAddSlotInSection={handleAddSlotInSection}
            onSplitSectionAtTick={handleSplitSectionAtTick}
            onMergeSectionWithNext={handleMergeSectionWithNext}
            onDeleteSection={handleDeleteSection}
            onCreateSectionAtRange={handleCreateSectionAtRange}
            onAutoDetectStructure={() => void handleAutoDetectStructure()}
            onSetNotesSlur={handleSetNotesSlur}
            onTransposeNotes={handleTransposeNotes}
            onQuantizeNotes={handleQuantizeNotes}
            onLegatoNotes={handleLegatoNotes}
            onCopyNotes={handleCopyNotes}
            onPasteNotesAtTick={handlePasteNotesAtTick}
            onDuplicateNotes={handleDuplicateNotes}
            onSplitNotesHalf={handleSplitNotesHalf}
            onMergeSelectedNotes={handleMergeSelectedNotes}
            onToggleLockNotes={handleToggleLockNotes}
            onDeleteNotes={handleDeleteNotes}
            onSelectAllNotes={handleSelectAllNotes}
            onPlaySelectionRange={handlePlaySelectionRange}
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
            focusSlotInputTrigger={focusSlotInputTrigger}
            hoveredMoraId={hoveredMoraId ?? hoveredNoteMoraId}
            lyricLanguage={effectiveActiveVoice.effectiveLanguage}
            onSelectSlot={handleSelectSlot}
            onChangeSlotLanguage={handleSlotLanguageChange}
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
            onPlaySectionLoop={handlePlaySectionLoop}
            onChangeSectionColor={handleChangeSectionColor}
            onMergeSectionWithNext={handleMergeSectionWithNext}
            onDeleteSection={handleDeleteSection}
            onAddSlotInSection={handleAddSlotInSection}
            onClearSlotLyrics={handleClearSlotLyrics}
            onDuplicateSlot={handleDuplicateSlot}
            onMergeSlotWithNext={handleMergeSlotWithNext}
            onDeleteSlot={handleDeleteSlot}
            onSwapOrCopySlotLyric={handleSwapOrCopySlotLyric}
            onMoveSlotToSection={handleMoveSlotToSection}
            onBulkPour={(txt) => void handleBulkPour(txt)}
            onHoverMora={setHoveredMoraId}
            onHoverNoteId={setHoveredDeckNoteId}
            onClickMora={(slotId, m: MoraUnit) => {
              const noteIds = report?.slot_reports[slotId]?.mora_to_note_ids[m.id] ?? [];
              if (noteIds.length > 0) {
                setSelectedNoteIds(new Set(noteIds));
                const hit = activeTrack?.notes.find((n) => n.id === noteIds[0]);
                if (hit) {
                  setPlayheadTick(hit.start_pos);
                  audioEngine.setCurrentTick(hit.start_pos);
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

      {notepadOpen && !nativeNotepadReady && (
        <NotepadDeck
          pages={notepadPages}
          activePageId={activeNotepadPageId}
          stickyPrefs={settings.stickyNote ?? null}
          onStickyPrefsChange={handleStickyPrefsChange}
          onSelectPage={setActiveNotepadPageId}
          onAddPage={handleAddNotepadPage}
          onRenamePage={handleRenameNotepadPage}
          onChangeContent={handleUpdateNotepadContent}
          onDeleteOrClearPage={handleDeleteOrClearNotepadPage}
          onClose={() => setNotepadOpen(false)}
        />
      )}

      {aiChatOpen && !nativeAiReady && (
        <StandaloneAiApp
          embedded
          floatingPrefs={settings.aiWindow ?? null}
          onFloatingPrefsChange={handleAiWindowPrefsChange}
          onCloseEmbedded={() => {
            setAiBusy(false);
            setAiBusyLabel("");
            setAiChatOpen(false);
          }}
          onRequestSaveFromEmbedded={() => notepadSaveActionRef.current()}
          onRunningStateChange={handleAiRunningStateChange}
          externalContextHint={currentAiContextHint}
        />
      )}

      {settingsOpen && (
        <SettingsModal
          settings={settings}
          lyricLanguage={effectiveActiveVoice.effectiveLanguage}
          builtinStatus={builtinStatus}
          installedDiffSingers={installedDiffSingers}
          hasActiveDownloads={hasActiveDownloads}
          updateState={updateState}
          loadedUtau={loadedUtau}
          audioComputeStatus={audioComputeStatus}
          computeSwitching={computeSwitching}
          onChange={setSettings}
          onUpdateRenderCompute={(mode, threads) => void handleUpdateRenderCompute(mode, threads)}
          onSelectLyricLanguage={handleSelectLyricLanguage}
          onSelectDiffSinger={(bankId, speaker) => handleSelectDiffSinger(bankId, speaker)}
          onOpenVoicebankHub={openVoicebankHub}
          onPickUtauFolder={() => void handlePickUtauFolder()}
          onCheckUpdates={() => void handleCheckUpdates(true)}
          onOpenUpdateDialog={() => {
            setSettingsOpen(false);
            setUpdateDialogOpen(true);
          }}
          onOpenReleasePage={() => void openUpdateReleaseApi().catch(() => {})}
          onClose={() => setSettingsOpen(false)}
        />
      )}

      {voicebankHubOpen && (
        <VoicebankHubModal
          initialLang={voicebankHubInitLang}
          catalogState={voicebankCatalog}
          loading={voicebankLoading}
          refreshing={voicebankRefreshing}
          useMirrors={settings.useUpdateMirrors}
          activeDiffsingerBankId={effectiveActiveVoice.effectiveDiffsingerBankId}
          auditionMode={effectiveActiveVoice.effectiveAuditionMode}
          onRefresh={() => void handleRefreshVoicebankCatalog()}
          onDownloadBanks={(ids) => void handleDownloadVoicebanks(ids)}
          onCancelDownload={(bankId) => void handleCancelVoicebankDownload(bankId)}
          onUninstallBank={(bankId) => void handleUninstallVoicebank(bankId)}
          onImportLocalZip={() => void handleImportLocalDiffSingerZip()}
          onImportLocalDir={() => void handleImportLocalDiffSingerDir()}
          onSelectBank={(bank, targetLang) => {
            handleSelectDiffSinger(
              bank.id,
              bank.speakers.length > 0 ? bank.speakers[0] : null,
              targetLang
            );
            setVoicebankHubOpen(false);
            if (bank.vocoder_ready !== false) {
              showToast(t("app.toast.singerSwitched", { name: bank.name }), "ok");
            }
          }}
          onToggleMirrors={(next) => setSettings((prev) => ({ ...prev, useUpdateMirrors: next }))}
          onClose={() => setVoicebankHubOpen(false)}
        />
      )}

      {updateDialogOpen && updateState?.update && (
        <UpdateDialog
          state={updateState}
          onStart={() =>
            void downloadUpdateApi(settings.useUpdateMirrors)
              .then((st) => setUpdateState(st))
              .catch((err) => {
                const msg =
                  err instanceof Error ? err.message : t("app.err.updateDownloadStartFailed");
                setUpdateState((prev) => (prev ? { ...prev, phase: "error", error: msg } : prev));
                showToast(msg, "error");
              })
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

      {newProjectConfirmOpen && project && (
        <div
          className="modal-backdrop"
          onMouseDown={() => {
            if (!newProjectSaving) setNewProjectConfirmOpen(false);
          }}
        >
          <div
            className="settings-modal confirm-dialog"
            role="dialog"
            aria-modal="true"
            aria-label={t("app.dialog.newProject.aria")}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="settings-header">
              <span className="settings-label" style={{ fontSize: 13 }}>
                {t("app.dialog.newProject.title")}
              </span>
              <button
                className="icon-btn"
                aria-label={t("app.dialog.newProject.closeAria")}
                disabled={newProjectSaving}
                onClick={() => setNewProjectConfirmOpen(false)}
              >
                <IconWinClose size={14} />
              </button>
            </div>

            <div className="settings-body">
              <div className="settings-hint" style={{ lineHeight: 1.6 }}>
                {(() => {
                  const totalN = project.tracks.reduce((sum, tItem) => sum + tItem.notes.length, 0);
                  const projName = project.name || "Untitled";
                  if (totalN > 0) {
                    return t("app.dialog.newProject.descWithNotes", {
                      name: projName,
                      tracks: project.tracks.length,
                      notes: totalN,
                    });
                  }
                  if (project.tracks.length > 1) {
                    return t("app.dialog.newProject.descWithTracks", {
                      name: projName,
                      tracks: project.tracks.length,
                    });
                  }
                  return t("app.dialog.newProject.descPlain", { name: projName });
                })()}
              </div>

              <div className="confirm-dialog-actions">
                <button
                  type="button"
                  className="action-pill danger-ghost"
                  disabled={newProjectSaving}
                  onClick={() => void handleConfirmNewProject("discard")}
                >
                  {t("app.dialog.newProject.discard")}
                </button>

                <div className="confirm-dialog-right">
                  <button
                    type="button"
                    className="action-pill"
                    disabled={newProjectSaving}
                    onClick={() => setNewProjectConfirmOpen(false)}
                  >
                    {t("app.dialog.newProject.cancel")}
                  </button>
                  <button
                    type="button"
                    className="action-pill primary"
                    disabled={newProjectSaving}
                    onClick={() => void handleConfirmNewProject("utatan")}
                  >
                    {newProjectSaving
                      ? t("app.dialog.newProject.saving")
                      : t("app.dialog.newProject.saveAndNew")}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`studio-toast ${toast.kind}`} role="status" aria-live="polite">
          <span className="studio-toast-dot" />
          <span className="studio-toast-text">{toast.text}</span>
          {toast.action && (
            <button
              className="studio-toast-action"
              onClick={() => {
                const fn = toast.action?.onClick;
                setToast(null);
                fn?.();
              }}
            >
              {toast.action.label}
            </button>
          )}
          <button
            className="studio-toast-close"
            aria-label={t("app.toast.closeAria")}
            onClick={() => setToast(null)}
          >
            <IconWinClose size={11} />
          </button>
        </div>
      )}

      <StudioTooltip enabled={settings.showTooltips} />

      {isDraggingFile && (
        <div className="drop-veil">
          <div className="drop-veil-ring">
            <IconImport size={32} />
          </div>
        </div>
      )}

      {(desktopShellReady || isDesktopShell()) && !windowMaximized && (
        <>
          {WINDOW_RESIZE_EDGES.map((edge) => (
            <div
              key={edge}
              className={`win-resize-edge win-resize-${edge}`}
              data-resize-edge={edge}
              aria-hidden="true"
              onMouseDown={(e) => {
                if (e.button !== 0) return;
                e.preventDefault();
                void window.pywebview?.api?.start_resize?.(edge);
              }}
            />
          ))}
        </>
      )}
    </div>
  );
};
