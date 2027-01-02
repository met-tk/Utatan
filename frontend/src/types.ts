import type { ShortcutOverrides } from "./shortcuts";
import type { UiLanguage } from "./i18n/types";
import { getUiLanguage, t } from "./i18n";

export type EngineType =
  | "v4"
  | "v6"
  | "cevio"
  | "synthv"
  | "voisona"
  | "openutau"
  | "utau"
  | "ace"
  | "diffsinger"
  | "midi"
  | "musicxml";

export type SokuonStrategy = "native" | "shorten_prev" | "phoneme_cl" | "drop";
export type ChoonStrategy = "slur" | "expand_vowel" | "keep";
export type KanaOutputMode = "hiragana" | "katakana" | "romaji";
export type LyricLanguage = "ja" | "zh" | "en";
export type EditTool =
  | "select"
  | "split"
  | "merge"
  | "draw"
  | "slot_slice"
  | "pitch_pen"
  | "pitch_anchor"
  | "pitch_smooth"
  | "pitch_eraser";

export type CurveChannelKey =
  | "pitch_dev"
  | "pitch_abs"
  | "vibrato_depth"
  | "vibrato_rate"
  | "expr"
  | "dynamics"
  | "tension"
  | "breathiness"
  | "voicing"
  | "gender"
  | "velocity"
  | "growl"
  | "timbre_morph";

export type ExpressionLaneKey = CurveChannelKey | "note_velocity";

export interface PitchControlPoint {
  id: string;
  tick: number;
  value: number;
  interp: "pchip" | "linear" | "ease";
}

export interface CurvePoint {
  tick: number;
  value: number;
}

export interface PhonemeTimingOverride {
  note_id: string;
  consonant_scale: number;
  vowel_offset_ms: number;
}

export interface AiRetakeRegion {
  id: string;
  start_tick: number;
  end_tick: number;
  target: "pitch" | "variance" | "both";
  seed: number;
  take_index: number;
}

export interface TrackParams {
  pitch_mode: "offset" | "absolute";
  pitch_points: PitchControlPoint[];
  curves: Partial<Record<CurveChannelKey, CurvePoint[]>>;
  morph_target_speaker?: string | null;
  phoneme_overrides: Record<string, PhonemeTimingOverride>;
  retake_regions: AiRetakeRegion[];
  active_seed: number;
}

export interface ExpressionCapabilities {
  native_channels: CurveChannelKey[];
  dsp_channels: CurveChannelKey[];
  speakers: string[];
  supports_retake: boolean;
  supports_phoneme_timing: boolean;
}

export interface ExpressionCurvesResponse {
  sample_step_ticks: number;
  start_tick: number;
  end_tick: number;
  base_pitch_cents: Array<[number, number]>;
  final_pitch_cents: Array<[number, number]>;
  base_variance: Record<string, Array<[number, number]>>;
  capabilities: ExpressionCapabilities;
  applied_region?: AiRetakeRegion;
}

const KNOWN_LANG_CODES = new Set(["ja", "zh", "en", "yue", "ko"]);

export function getLyricLanguageLabel(
  lang: LyricLanguage | string,
  uiLang?: UiLanguage
): string {
  const norm = normalizeLanguageCode(lang);
  if (KNOWN_LANG_CODES.has(norm)) {
    return t(`lang.${norm}`, undefined, uiLang ?? getUiLanguage());
  }
  return norm.toUpperCase();
}

export function getLangShortLabel(code: string, uiLang?: UiLanguage): string {
  const norm = normalizeLanguageCode(code);
  if (KNOWN_LANG_CODES.has(norm)) {
    return t(`lang.short.${norm}`, undefined, uiLang ?? getUiLanguage());
  }
  return norm.toUpperCase();
}

export const LYRIC_LANGUAGE_LABELS: Record<LyricLanguage, string> = {
  get ja() {
    return getLyricLanguageLabel("ja");
  },
  get zh() {
    return getLyricLanguageLabel("zh");
  },
  get en() {
    return getLyricLanguageLabel("en");
  },
};

export const LANG_SHORT_LABELS: Record<string, string> = {
  get zh() {
    return getLangShortLabel("zh");
  },
  get ja() {
    return getLangShortLabel("ja");
  },
  get en() {
    return getLangShortLabel("en");
  },
  get yue() {
    return getLangShortLabel("yue");
  },
  get ko() {
    return getLangShortLabel("ko");
  },
};

export function normalizeLanguageCode(code: string): string {
  const low = (code || "").trim().toLowerCase();
  if (low === "jp" || low === "jpn" || low === "japanese") return "ja";
  if (low === "cn" || low === "chn" || low === "cmn" || low === "mandarin" || low === "chinese") return "zh";
  if (low === "eng" || low === "english") return "en";
  if (low === "cantonese" || low === "can" || low === "yue") return "yue";
  return low || "ja";
}

export function formatLangShort(code: string, uiLang?: UiLanguage): string {
  return getLangShortLabel(code, uiLang);
}

export function formatLangBracket(languages?: string[], uiLang?: UiLanguage): string {
  const list = languages && languages.length > 0 ? languages : ["ja"];
  const seen = new Set<string>();
  const labels: string[] = [];
  for (const raw of list) {
    const norm = normalizeLanguageCode(raw);
    if (seen.has(norm)) continue;
    seen.add(norm);
    labels.push(formatLangShort(norm, uiLang));
  }
  return `[${labels.join("/")}]`;
}

function toLyricLanguage(code: string | null | undefined): LyricLanguage | null {
  if (!code || !code.trim()) return null;
  const norm = normalizeLanguageCode(code);
  if (norm === "ja" || norm === "zh" || norm === "en") return norm;
  return null;
}

export function resolveEffectiveNoteLanguage(
  note: Pick<NoteItem, "lyric_language" | "slot_id">,
  slotLangById:
    | Map<string, LyricLanguage | null | undefined>
    | Record<string, LyricLanguage | null | undefined>
    | null
    | undefined,
  trackLang: LyricLanguage | null | undefined,
  projectLang: LyricLanguage
): LyricLanguage {
  const fromNote = toLyricLanguage(note.lyric_language);
  if (fromNote) return fromNote;

  if (note.slot_id && slotLangById) {
    const rawSlotLang =
      slotLangById instanceof Map
        ? slotLangById.get(note.slot_id)
        : Object.prototype.hasOwnProperty.call(slotLangById, note.slot_id)
          ? slotLangById[note.slot_id]
          : undefined;
    const fromSlot = toLyricLanguage(rawSlotLang);
    if (fromSlot) return fromSlot;
  }

  const fromTrack = toLyricLanguage(trackLang);
  if (fromTrack) return fromTrack;

  return toLyricLanguage(projectLang) ?? "ja";
}

export function getSupportedLyricLanguages(languages?: string[] | null): LyricLanguage[] {
  if (!languages || languages.length === 0) return ["ja"];
  const seen = new Set<LyricLanguage>();
  const out: LyricLanguage[] = [];
  for (const raw of languages) {
    const norm = normalizeLanguageCode(raw);
    if (norm === "ja" || norm === "zh" || norm === "en") {
      if (!seen.has(norm)) {
        seen.add(norm);
        out.push(norm);
      }
    }
  }
  return out.length > 0 ? out : ["ja"];
}

export interface ParticleRules {
  ha_to_wa: boolean;
  he_to_e: boolean;
  wo_to_o: boolean;
}

export interface VocalRulesConfig {
  target_engine: EngineType;
  lyric_language: LyricLanguage;
  kana_mode: KanaOutputMode;
  particles: ParticleRules;
  sokuon_strategy: SokuonStrategy;
  choon_strategy: ChoonStrategy;
  newline_align_rest: boolean;
  rest_threshold_ticks: number;
  auto_fill_phonemes: boolean;
  shorten_sokuon_ticks: number;
}

export interface TempoPoint {
  position: number;
  bpm: number;
}

export interface TimeSignaturePoint {
  bar_index: number;
  numerator: number;
  denominator: number;
}

export interface SectionItem {
  id: string;
  index: number;
  label: string;
  color: string;
  start_tick: number;
  end_tick: number;
}

export interface PhraseSlot {
  id: string;
  section_id: string | null;
  index: number;
  start_tick: number;
  end_tick: number;
  lyric_text: string;
  lyric_language?: LyricLanguage | null;
  slur_spans: Record<string, number>;
  reading_overrides: Record<string, string>;
}

export interface NoteItem {
  id: string;
  start_pos: number;
  length: number;
  key_number: number;
  velocity: number;
  lyric: string;
  phoneme: string | null;
  custom_lyric: string | null;
  custom_phoneme: string | null;
  lyric_language?: LyricLanguage | null;
  is_slur: boolean;
  is_sokuon_trimmed: boolean;
  is_skipped: boolean;
  locked: boolean;
  slot_id: string | null;
  token_id: string | null;
  mora_id: string | null;
  surface: string | null;
  reading_candidates: string[];
  source_track_index: number | null;
  source_part_index: number | null;
  source_note_index: number | null;
  original_length: number | null;
}

export interface TrackItem {
  id: string;
  index: number;
  name: string;
  track_type: "singing" | "instrumental";
  muted: boolean;
  solo: boolean;
  volume?: number;
  color?: string | null;
  singer_id?: number | null;
  diffsinger_bank_id?: string | null;
  diffsinger_speaker?: string | null;
  lyric_language?: LyricLanguage | null;
  show_ghost?: boolean;
  notes: NoteItem[];
  sections: SectionItem[];
  slots: PhraseSlot[];
  raw_lyric_text: string;
  anchor_note_index: number;
  slur_spans: Record<string, number>;
  reading_overrides: Record<string, string>;
  params?: TrackParams | null;
}

export const TRACK_COLORS = [
  "#2DD4BF",
  "#38BDF8",
  "#A78BFA",
  "#FB7185",
  "#F59E0B",
  "#34D399",
  "#60A5FA",
  "#F472B6",
];

export interface EditorState {
  active_slot_id: string | null;
  scroll_x: number;
  scroll_y: number;
  zoom_x: number;
  row_height: number;
  playhead_tick: number;
  audition_mode: string | null;
  ai_singer_id: number | null;
  diffsinger_bank_id?: string | null;
  diffsinger_speaker?: string | null;
  lyric_language?: LyricLanguage | null;
  backing_offset_ms?: number;
  backing_muted?: boolean;
  active_notepad_page_id?: string | null;
}

export interface ExtendedFormatInfo {
  plugin: string;
  ext: string;
  tag: string;
  label: string;
  available: boolean;
  in_place_patch: boolean;
}

export interface NotepadPage {
  id: string;
  title: string;
  content: string;
  updated_at?: string | null;
}

export interface KanaProject {
  schema_version: string;
  project_id: string;
  name: string;
  source_format: string;
  source_path: string | null;
  can_in_place_patch: boolean;
  ticks_per_beat: number;
  tempos: TempoPoint[];
  time_signatures: TimeSignaturePoint[];
  tracks: TrackItem[];
  active_track_index: number;
  rules: VocalRulesConfig;
  editor_state?: EditorState | null;
  notepad_pages?: NotepadPage[];
  metadata: Record<string, unknown>;
}

export interface MoraUnit {
  id: string;
  token_id: string;
  kana: string;
  display: string;
  kind: "normal" | "sokuon" | "choon" | "slur" | "skip" | "breath" | "newline";
  surface: string;
  reading_candidates: string[];
  line_index: number;
  char_start: number;
  char_end: number;
}

export interface LyricToken {
  id: string;
  surface: string;
  reading: string;
  candidates: string[];
  pos: string;
  is_particle: boolean;
  char_start: number;
  char_end: number;
  line_index: number;
  mora_ids: string[];
}

export interface SlotAlignmentDetail {
  slot_id: string;
  note_ids: string[];
  note_count: number;
  assigned_count: number;
  tokens: LyricToken[];
  morae: MoraUnit[];
  overflow_morae: MoraUnit[];
  unfilled_note_ids: string[];
  mora_to_note_ids: Record<string, string[]>;
  rhythm_weights: number[];
}

export interface StructuredAlignmentReport {
  notes: NoteItem[];
  sections: SectionItem[];
  slots: PhraseSlot[];
  slot_reports: Record<string, SlotAlignmentDetail>;
  total_notes: number;
  total_assigned: number;
  total_overflow: number;
}

export type EngineGroup = "vocal" | "score";

export interface EngineMeta {
  id: EngineType;
  badge: string;
  name: string;
  ext: string;
  group: EngineGroup;
  ruleTip: string;
  accent: string;
  accentSoft: string;
  glow: string;
  primary?: boolean;
}

export function getEngineDisplayName(engine: EngineType, uiLang?: UiLanguage): string {
  return t(`engine.name.${engine}`, undefined, uiLang ?? getUiLanguage());
}

export function getEngineRuleTip(engine: EngineType, uiLang?: UiLanguage): string {
  return t(`engine.ruleTip.${engine}`, undefined, uiLang ?? getUiLanguage());
}

export const ENGINE_META: Record<EngineType, EngineMeta> = {
  v6: {
    id: "v6",
    badge: "V6",
    name: "VOCALOID 6",
    ext: ".vpr",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("v6");
    },
    accent: "#38BDF8",
    accentSoft: "rgba(56, 189, 248, 0.14)",
    glow: "rgba(56, 189, 248, 0.42)",
    primary: true,
  },
  synthv: {
    id: "synthv",
    badge: "SV",
    name: "Synthesizer V",
    ext: ".svp",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("synthv");
    },
    accent: "#34D399",
    accentSoft: "rgba(52, 211, 153, 0.14)",
    glow: "rgba(52, 211, 153, 0.42)",
    primary: true,
  },
  ace: {
    id: "ace",
    badge: "ACE",
    name: "ACE Studio",
    ext: ".acep",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("ace");
    },
    accent: "#FB7185",
    accentSoft: "rgba(251, 113, 133, 0.14)",
    glow: "rgba(251, 113, 133, 0.42)",
  },
  diffsinger: {
    id: "diffsinger",
    badge: "DS",
    name: "DiffSinger",
    ext: ".ds",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("diffsinger");
    },
    accent: "#F472B6",
    accentSoft: "rgba(244, 114, 182, 0.14)",
    glow: "rgba(244, 114, 182, 0.42)",
  },
  voisona: {
    id: "voisona",
    badge: "VSn",
    name: "VoiSona",
    ext: ".tssln",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("voisona");
    },
    accent: "#C084FC",
    accentSoft: "rgba(192, 132, 252, 0.14)",
    glow: "rgba(192, 132, 252, 0.42)",
  },
  openutau: {
    id: "openutau",
    badge: "OU",
    name: "OpenUtau",
    ext: ".ustx",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("openutau");
    },
    accent: "#60A5FA",
    accentSoft: "rgba(96, 165, 250, 0.14)",
    glow: "rgba(96, 165, 250, 0.42)",
  },
  cevio: {
    id: "cevio",
    badge: "CeV",
    name: "CeVIO AI",
    ext: ".ccs",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("cevio");
    },
    accent: "#A78BFA",
    accentSoft: "rgba(167, 139, 250, 0.14)",
    glow: "rgba(167, 139, 250, 0.42)",
    primary: true,
  },
  v4: {
    id: "v4",
    badge: "V4",
    name: "VOCALOID 4",
    ext: ".vsqx",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("v4");
    },
    accent: "#2DD4BF",
    accentSoft: "rgba(45, 212, 191, 0.14)",
    glow: "rgba(45, 212, 191, 0.42)",
    primary: true,
  },
  utau: {
    id: "utau",
    badge: "UT",
    name: "UTAU",
    ext: ".ust",
    group: "vocal",
    get ruleTip() {
      return getEngineRuleTip("utau");
    },
    accent: "#818CF8",
    accentSoft: "rgba(129, 140, 248, 0.14)",
    glow: "rgba(129, 140, 248, 0.42)",
  },
  musicxml: {
    id: "musicxml",
    badge: "XML",
    name: "MusicXML",
    ext: ".musicxml",
    group: "score",
    get ruleTip() {
      return getEngineRuleTip("musicxml");
    },
    accent: "#94A3B8",
    accentSoft: "rgba(148, 163, 184, 0.14)",
    glow: "rgba(148, 163, 184, 0.42)",
  },
  midi: {
    id: "midi",
    badge: "MID",
    name: "MIDI",
    ext: ".mid",
    group: "score",
    get ruleTip() {
      return getEngineRuleTip("midi");
    },
    accent: "#FBBF24",
    accentSoft: "rgba(251, 191, 36, 0.14)",
    glow: "rgba(251, 191, 36, 0.42)",
  },
};

export const VOCAL_ENGINES: EngineType[] = [
  "v6",
  "synthv",
  "ace",
  "diffsinger",
  "voisona",
  "openutau",
  "cevio",
  "v4",
  "utau",
];

export const SCORE_ENGINES: EngineType[] = ["musicxml", "midi"];

export const PRIMARY_ENGINES: EngineType[] = ["v6", "synthv", "cevio", "v4"];

export const ALL_EXPORT_ENGINES: EngineType[] = [
  ...VOCAL_ENGINES,
  ...SCORE_ENGINES,
];

export const SECTION_COLORS = [
  "#2DD4BF",
  "#38BDF8",
  "#A78BFA",
  "#F59E0B",
  "#FB7185",
  "#34D399",
];

export type ThemePresetId =
  | "obsidian"
  | "midnight"
  | "warm"
  | "platinum"
  | "daylight"
  | "paper"
  | "mist"
  | "sakura";
export type AuditionMode = "ai" | "diffsinger" | "utau" | "hybrid" | "vocal" | "piano";
export type RenderDeviceMode = "auto" | "gpu" | "cpu";
export type MetronomeTimbre = "woodblock" | "click" | "stick" | "sine";

export interface AudioComputeStatus {
  mode: RenderDeviceMode;
  cpu_threads: number;
  effective_cpu_threads: number;
  cpu_count: number;
  max_cpu_threads: number;
  diffsinger: {
    onnx_ready: boolean;
    onnx_providers: string[];
    selected_providers: string[];
    mode: RenderDeviceMode;
    gpu_available: boolean;
    active_device: "gpu" | "cpu";
    active_provider: string;
    cpu_threads: number;
    effective_cpu_threads: number;
    cpu_count: number;
  };
  voicevox: {
    ready: boolean;
    is_gpu_mode: boolean;
    gpu_available: boolean;
    supported_devices: { cpu: boolean; dml: boolean; cuda: boolean };
    acceleration_mode: RenderDeviceMode;
    cpu_threads: number;
    error: string | null;
  };
}

export interface StickyNotePrefs {
  x: number;
  y: number;
  width: number;
  height: number;
  collapsed: boolean;
  translucent: boolean;
  onTop?: boolean;
  fontSize?: number;
}

export interface AiWindowPrefs {
  x: number;
  y: number;
  width: number;
  height: number;
  collapsed: boolean;
  translucent: boolean;
  onTop?: boolean;
}

export interface StudioSettings {
  uiLanguage: UiLanguage;
  theme: ThemePresetId;
  accentMode: "engine" | "custom";
  customAccent: string;
  gridOpacity: number; // 0.6 .. 1.6 multiplier
  spotlightDim: number; // 0.2 .. 0.75
  noteRadius: number; // 2 .. 7 px
  showTooltips: boolean;
  showVoicePortrait: boolean;
  voicePortraitOpacity: number; // 0.15 .. 1.0 multiplier
  auditionMode: AuditionMode;
  backingVolume: number; // 0 .. 1
  backingWaveHeight: number; // 28 .. 160 px
  metronomeVolume: number; // 0 .. 1.5
  metronomeTimbre: MetronomeTimbre;
  metronomeAccent: boolean;
  aiSingerId: number;
  diffsingerBankId: string | null;
  diffsingerSpeaker: string | null;
  renderDevice: RenderDeviceMode;
  renderCpuThreads: number;
  autoCheckUpdates: boolean;
  useUpdateMirrors: boolean;
  ignoredUpdateVersion: string | null;
  shortcutOverrides: ShortcutOverrides;
  stickyNote?: StickyNotePrefs | null;
  aiWindow?: AiWindowPrefs | null;
}

export const DEFAULT_STUDIO_SETTINGS: StudioSettings = {
  uiLanguage: "zh",
  theme: "obsidian",
  accentMode: "engine",
  customAccent: "#2DD4BF",
  gridOpacity: 1.0,
  spotlightDim: 0.34,
  noteRadius: 5.5,
  showTooltips: true,
  showVoicePortrait: true,
  voicePortraitOpacity: 0.85,
  auditionMode: "ai",
  backingVolume: 0.45,
  backingWaveHeight: 44,
  metronomeVolume: 0.8,
  metronomeTimbre: "woodblock",
  metronomeAccent: true,
  aiSingerId: 6000,
  diffsingerBankId: null,
  diffsingerSpeaker: null,
  renderDevice: "auto",
  renderCpuThreads: 0,
  autoCheckUpdates: true,
  useUpdateMirrors: true,
  ignoredUpdateVersion: null,
  shortcutOverrides: {},
  stickyNote: null,
  aiWindow: null,
};

export interface ThemePalette {
  id: ThemePresetId;
  name: string;
  isLight: boolean;
  voidBg: string;
  canvasBg: string;
  railBg: string;
  deckBg: string;
  laneWhite: string;
  laneBlack: string;
  keyWhite: string;
  keyBlack: string;
  headerBg: string;
  previewSwatches: [string, string, string];
}

export function getThemeDisplayName(id: ThemePresetId, uiLang?: UiLanguage): string {
  return t(`theme.${id}`, undefined, uiLang ?? getUiLanguage());
}

export const THEME_PALETTES: Record<ThemePresetId, ThemePalette> = {
  obsidian: {
    id: "obsidian",
    get name() {
      return getThemeDisplayName("obsidian");
    },
    isLight: false,
    voidBg: "#09090b",
    canvasBg: "#0d0e11",
    railBg: "#0b0c0f",
    deckBg: "#0b0c0f",
    laneWhite: "#111216",
    laneBlack: "#0c0d10",
    keyWhite: "#23262e",
    keyBlack: "#0b0c0f",
    headerBg: "#0d0e12",
    previewSwatches: ["#09090b", "#111216", "#23262e"],
  },
  midnight: {
    id: "midnight",
    get name() {
      return getThemeDisplayName("midnight");
    },
    isLight: false,
    voidBg: "#070a10",
    canvasBg: "#0b1019",
    railBg: "#090d15",
    deckBg: "#090d15",
    laneWhite: "#101724",
    laneBlack: "#0b101a",
    keyWhite: "#1f2a3d",
    keyBlack: "#090d15",
    headerBg: "#0c121d",
    previewSwatches: ["#070a10", "#101724", "#1f2a3d"],
  },
  warm: {
    id: "warm",
    get name() {
      return getThemeDisplayName("warm");
    },
    isLight: false,
    voidBg: "#0c0b0a",
    canvasBg: "#12100e",
    railBg: "#0f0d0c",
    deckBg: "#0f0d0c",
    laneWhite: "#181512",
    laneBlack: "#110f0d",
    keyWhite: "#2b2621",
    keyBlack: "#0e0c0b",
    headerBg: "#13110f",
    previewSwatches: ["#0c0b0a", "#181512", "#2b2621"],
  },
  platinum: {
    id: "platinum",
    get name() {
      return getThemeDisplayName("platinum");
    },
    isLight: false,
    voidBg: "#15171c",
    canvasBg: "#1b1e25",
    railBg: "#181b21",
    deckBg: "#181b21",
    laneWhite: "#232730",
    laneBlack: "#1c1f27",
    keyWhite: "#383e4b",
    keyBlack: "#17191f",
    headerBg: "#1d2028",
    previewSwatches: ["#15171c", "#232730", "#383e4b"],
  },
  daylight: {
    id: "daylight",
    get name() {
      return getThemeDisplayName("daylight");
    },
    isLight: true,
    voidBg: "#eef0f4",
    canvasBg: "#f6f7fa",
    railBg: "#f1f3f7",
    deckBg: "#f7f8fb",
    laneWhite: "#fcfcfd",
    laneBlack: "#eff1f6",
    keyWhite: "#ffffff",
    keyBlack: "#2a2f3b",
    headerBg: "#eceff4",
    previewSwatches: ["#ffffff", "#eef0f4", "#cbd5e1"],
  },
  paper: {
    id: "paper",
    get name() {
      return getThemeDisplayName("paper");
    },
    isLight: true,
    voidBg: "#efeae0",
    canvasBg: "#f7f4ec",
    railBg: "#f2eee5",
    deckBg: "#f8f5ee",
    laneWhite: "#fcfaf5",
    laneBlack: "#f0ebe0",
    keyWhite: "#fdfbf7",
    keyBlack: "#332e29",
    headerBg: "#ede8dd",
    previewSwatches: ["#fcfaf5", "#efeae0", "#d4cab8"],
  },
  mist: {
    id: "mist",
    get name() {
      return getThemeDisplayName("mist");
    },
    isLight: true,
    voidBg: "#dde3ec",
    canvasBg: "#e8edf4",
    railBg: "#e2e7f0",
    deckBg: "#ebf0f6",
    laneWhite: "#f2f5fa",
    laneBlack: "#e3e8f0",
    keyWhite: "#f8fafc",
    keyBlack: "#242c3a",
    headerBg: "#dce3ed",
    previewSwatches: ["#f2f5fa", "#dde3ec", "#94a3b8"],
  },
  sakura: {
    id: "sakura",
    get name() {
      return getThemeDisplayName("sakura");
    },
    isLight: true,
    voidBg: "#f4ecef",
    canvasBg: "#faf5f7",
    railBg: "#f6eff2",
    deckBg: "#fbf7f9",
    laneWhite: "#fffcfd",
    laneBlack: "#f4eaee",
    keyWhite: "#ffffff",
    keyBlack: "#362b33",
    headerBg: "#f2e8ec",
    previewSwatches: ["#fffcfd", "#f4ecef", "#e2c6d1"],
  },
};

export interface VoicePortraitInfo {
  url: string;
  opacity: number;
  height?: number | null;
  kind?: "portrait" | "avatar" | null;
  name: string;
}

export interface LoadedVoicebankInfo {
  voicebank_id: string;
  name: string;
  entry_count: number;
  has_portrait?: boolean;
  portrait_url?: string | null;
  portrait_opacity?: number;
  portrait_height?: number | null;
  portrait_kind?: "portrait" | "avatar" | null;
}

export interface BuiltinSingerInfo {
  id: number;
  character: string;
  style: string;
  name: string;
  kind: "sing" | "frame_decode";
  credit: string;
  languages?: string[];
  has_portrait?: boolean;
  portrait_url?: string | null;
}

export interface BuiltinSingerStatus {
  ready: boolean;
  default_singer_id: number;
  lead_in_frames: number;
  frame_rate: number;
  is_gpu_mode?: boolean;
  supported_devices?: { cpu: boolean; dml: boolean; cuda: boolean };
  error: string | null;
  singers: BuiltinSingerInfo[];
}

export type VoicebankDownloadPhase =
  | "idle"
  | "queued"
  | "downloading"
  | "extracting"
  | "completed"
  | "done"
  | "cancelled"
  | "error";

export interface VocoderStatusInfo {
  id: string;
  name: string;
  installed: boolean;
  size_bytes?: number;
  version?: string;
  license_summary?: string;
  status?: VoicebankDownloadPhase | string;
  progress_percent?: number | null;
  received_bytes?: number;
  total_bytes?: number;
  error?: string | null;
}

export interface DiffSingerCatalogEntry {
  id: string;
  name: string;
  author: string;
  languages: string[];
  primary_language: LyricLanguage | string;
  voice_style: string;
  size_bytes: number;
  version: string;
  license_summary: string;
  homepage?: string;
  download_url?: string;
  mirror_kind?: "github" | "huggingface" | string;
  requires_vocoder?: boolean;
  vocoder_id?: string | null;
  installed?: boolean;
  is_local?: boolean;
  speakers?: string[];
}

export interface InstalledDiffSingerBank {
  id: string;
  name: string;
  author?: string;
  languages: string[];
  primary_language?: LyricLanguage | string;
  voice_style?: string;
  version?: string;
  license_summary?: string;
  speakers: string[];
  requires_vocoder?: boolean;
  vocoder_ready?: boolean;
  is_local?: boolean;
  size_bytes?: number;
  has_portrait?: boolean;
  portrait_url?: string | null;
  portrait_opacity?: number;
  portrait_height?: number | null;
  portrait_kind?: "portrait" | "avatar" | null;
}

export interface VoicebankDownloadTask {
  bank_id: string;
  name?: string;
  kind?: "singer" | "vocoder" | string;
  status: VoicebankDownloadPhase | string;
  received_bytes: number;
  total_bytes: number;
  progress_percent: number | null;
  error?: string | null;
  source?: string | null;
}

export interface VoicebankCatalogState {
  vocoder: VocoderStatusInfo;
  vocoders?: VocoderStatusInfo[];
  onnx_ready: boolean;
  onnx_providers: string[];
  installed_banks: InstalledDiffSingerBank[];
  catalog: DiffSingerCatalogEntry[];
  downloads: Record<string, VoicebankDownloadTask> | VoicebankDownloadTask[];
  active_download?: VoicebankDownloadTask | null;
  queue?: string[];
  catalog_source?: string;
  last_refreshed_at?: number | null;
  refreshed?: boolean;
  refresh_notice?: string | null;
  error?: string | null;
}

export type UpdatePhase =
  | "idle"
  | "checking"
  | "available"
  | "up-to-date"
  | "downloading"
  | "verifying"
  | "extracting"
  | "installing"
  | "error";

export interface UpdateReleaseInfo {
  version: string;
  tag: string;
  notes: string;
  url: string;
  release_url: string;
  asset_name: string;
  size: number;
  sha256: string;
  channel: string;
  source?: string;
}

export interface UpdateState {
  current_version: string;
  repository: string;
  releases_url: string;
  mode: "installed" | "portable" | "dev";
  can_auto_update: boolean;
  phase: UpdatePhase;
  error: string | null;
  received_bytes: number;
  total_bytes: number;
  percent: number | null;
  ready_to_apply: boolean;
  update: UpdateReleaseInfo | null;
}
