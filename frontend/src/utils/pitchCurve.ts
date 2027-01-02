import { t, type UiLanguage } from "../i18n";
import type {
  AiRetakeRegion,
  CurveChannelKey,
  CurvePoint,
  ExpressionLaneKey,
  NoteItem,
  PhonemeTimingOverride,
  PitchControlPoint,
  TempoPoint,
  TrackParams,
} from "../types";

export interface CurveChannelMeta {
  key: ExpressionLaneKey;
  min: number;
  max: number;
  range: [number, number];
  defaultVal: number;
  shortLabelKey: string;
  nameKey: string;
  descriptionKey: string;
  readonly shortLabel: string;
  readonly name: string;
  readonly description: string;
  enName: string;
  color: string;
  unit: string;
  unitLabelKey: string | null;
  readonly unitLabel: string;
  bipolar: boolean;
}

export function getCurveChannelName(key: ExpressionLaneKey, lang?: UiLanguage): string {
  return t(`curve.ch.${key}.name`, undefined, lang);
}

export function getCurveChannelShortLabel(key: ExpressionLaneKey, lang?: UiLanguage): string {
  return t(`curve.ch.${key}.short`, undefined, lang);
}

export function getCurveChannelDescription(key: ExpressionLaneKey, lang?: UiLanguage): string {
  return t(`curve.ch.${key}.desc`, undefined, lang);
}

export function getCurveChannelUnitLabel(key: ExpressionLaneKey, lang?: UiLanguage): string {
  const meta = CURVE_CHANNEL_META[key];
  if (!meta) return "";
  return meta.unitLabelKey ? t(meta.unitLabelKey, undefined, lang) : meta.unit;
}

function defineChannelMeta(spec: {
  key: ExpressionLaneKey;
  min: number;
  max: number;
  defaultVal: number;
  enName: string;
  color: string;
  unit: string;
  unitLabelKey: string | null;
  bipolar: boolean;
}): CurveChannelMeta {
  const shortLabelKey = `curve.ch.${spec.key}.short`;
  const nameKey = `curve.ch.${spec.key}.name`;
  const descriptionKey = `curve.ch.${spec.key}.desc`;
  return {
    key: spec.key,
    min: spec.min,
    max: spec.max,
    range: [spec.min, spec.max],
    defaultVal: spec.defaultVal,
    shortLabelKey,
    nameKey,
    descriptionKey,
    get shortLabel() {
      return t(shortLabelKey);
    },
    get name() {
      return t(nameKey);
    },
    get description() {
      return t(descriptionKey);
    },
    enName: spec.enName,
    color: spec.color,
    unit: spec.unit,
    unitLabelKey: spec.unitLabelKey,
    get unitLabel() {
      return spec.unitLabelKey ? t(spec.unitLabelKey) : spec.unit;
    },
    bipolar: spec.bipolar,
  };
}

export const CURVE_CHANNEL_META: Record<ExpressionLaneKey, CurveChannelMeta> = {
  pitch_dev: defineChannelMeta({
    key: "pitch_dev",
    min: -1200,
    max: 1200,
    defaultVal: 0,
    enName: "Pitch Deviation",
    color: "#FB923C",
    unit: "c",
    unitLabelKey: "curve.unit.cents",
    bipolar: true,
  }),
  pitch_abs: defineChannelMeta({
    key: "pitch_abs",
    min: 2400,
    max: 10800,
    defaultVal: 6000,
    enName: "Absolute Pitch",
    color: "#E879F9",
    unit: "c",
    unitLabelKey: "curve.unit.cents",
    bipolar: false,
  }),
  vibrato_depth: defineChannelMeta({
    key: "vibrato_depth",
    min: 0,
    max: 300,
    defaultVal: 0,
    enName: "Vibrato Depth",
    color: "#C084FC",
    unit: "c",
    unitLabelKey: "curve.unit.cents",
    bipolar: false,
  }),
  vibrato_rate: defineChannelMeta({
    key: "vibrato_rate",
    min: 2,
    max: 12,
    defaultVal: 5.5,
    enName: "Vibrato Rate",
    color: "#A78BFA",
    unit: "Hz",
    unitLabelKey: "curve.unit.hz",
    bipolar: false,
  }),
  expr: defineChannelMeta({
    key: "expr",
    min: 0,
    max: 2,
    defaultVal: 1.0,
    enName: "Expressiveness",
    color: "#34D399",
    unit: "x",
    unitLabelKey: "curve.unit.ratio",
    bipolar: true,
  }),
  dynamics: defineChannelMeta({
    key: "dynamics",
    min: -24,
    max: 12,
    defaultVal: 0,
    enName: "Dynamics",
    color: "#F59E0B",
    unit: "dB",
    unitLabelKey: "curve.unit.db",
    bipolar: true,
  }),
  tension: defineChannelMeta({
    key: "tension",
    min: -1,
    max: 1,
    defaultVal: 0,
    enName: "Tension",
    color: "#FB7185",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: true,
  }),
  breathiness: defineChannelMeta({
    key: "breathiness",
    min: -1,
    max: 1,
    defaultVal: 0,
    enName: "Breathiness",
    color: "#60A5FA",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: true,
  }),
  voicing: defineChannelMeta({
    key: "voicing",
    min: 0,
    max: 1,
    defaultVal: 1,
    enName: "Voicing",
    color: "#22D3EE",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: false,
  }),
  gender: defineChannelMeta({
    key: "gender",
    min: -1,
    max: 1,
    defaultVal: 0,
    enName: "Gender",
    color: "#F472B6",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: true,
  }),
  velocity: defineChannelMeta({
    key: "velocity",
    min: 0.25,
    max: 3.0,
    defaultVal: 1.0,
    enName: "Velocity",
    color: "#FBBF24",
    unit: "x",
    unitLabelKey: "curve.unit.ratio",
    bipolar: true,
  }),
  growl: defineChannelMeta({
    key: "growl",
    min: 0,
    max: 1,
    defaultVal: 0,
    enName: "Growl",
    color: "#F97316",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: false,
  }),
  timbre_morph: defineChannelMeta({
    key: "timbre_morph",
    min: 0,
    max: 1,
    defaultVal: 0,
    enName: "Timbre Morph",
    color: "#818CF8",
    unit: "%",
    unitLabelKey: "curve.unit.percent",
    bipolar: false,
  }),
  note_velocity: defineChannelMeta({
    key: "note_velocity",
    min: 1,
    max: 127,
    defaultVal: 88,
    enName: "Note Velocity",
    color: "#94A3B8",
    unit: "",
    unitLabelKey: null,
    bipolar: false,
  }),
};

export const ALL_CURVE_CHANNELS: CurveChannelKey[] = [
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
];

export const DRAWER_LANE_ORDER: ExpressionLaneKey[] = [
  "pitch_dev",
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
];

export const MAX_CURVE_POINTS = 6000;
export const MAX_CONTROL_POINTS = 4000;
const CONTROL_POINT_EDGE_FADE_TICKS = 120;

export function isCurveChannelKey(key: ExpressionLaneKey): key is CurveChannelKey {
  return key !== "note_velocity";
}

function clamp(v: number, lo: number, hi: number): number {
  if (!Number.isFinite(v)) return lo;
  return v < lo ? lo : v > hi ? hi : v;
}

export function createEmptyTrackParams(): TrackParams {
  return {
    pitch_mode: "offset",
    pitch_points: [],
    curves: {},
    morph_target_speaker: null,
    phoneme_overrides: {},
    retake_regions: [],
    active_seed: 0,
  };
}

function sanitizeCurvePoints(
  points: CurvePoint[] | undefined,
  minVal: number,
  maxVal: number,
  maxPoints = MAX_CURVE_POINTS
): CurvePoint[] {
  if (!Array.isArray(points) || points.length === 0) return [];
  const valid: CurvePoint[] = [];
  for (let i = 0; i < points.length; i++) {
    const pt = points[i];
    if (!pt || !Number.isFinite(pt.tick) || !Number.isFinite(pt.value)) continue;
    valid.push({
      tick: Math.max(0, Math.round(pt.tick)),
      value: clamp(pt.value, minVal, maxVal),
    });
  }
  if (valid.length === 0) return [];
  valid.sort((a, b) => a.tick - b.tick);

  // Deduplicate identical ticks (keep latest)
  const deduped: CurvePoint[] = [];
  for (let i = 0; i < valid.length; i++) {
    const pt = valid[i];
    if (deduped.length > 0 && deduped[deduped.length - 1].tick === pt.tick) {
      deduped[deduped.length - 1] = pt;
    } else {
      deduped.push(pt);
    }
  }

  if (deduped.length <= maxPoints) return deduped;
  return downsampleCurvePoints(deduped, maxPoints);
}

export function normalizeTrackParams(raw?: TrackParams | null): TrackParams {
  const base = createEmptyTrackParams();
  if (!raw || typeof raw !== "object") return base;

  const pitchMode = raw.pitch_mode === "absolute" ? "absolute" : "offset";
  const pitchPoints: PitchControlPoint[] = [];
  if (Array.isArray(raw.pitch_points)) {
    for (let i = 0; i < raw.pitch_points.length && pitchPoints.length < MAX_CONTROL_POINTS; i++) {
      const p = raw.pitch_points[i];
      if (!p || !Number.isFinite(p.tick) || !Number.isFinite(p.value)) continue;
      const interp =
        p.interp === "linear" || p.interp === "ease" || p.interp === "pchip" ? p.interp : "pchip";
      pitchPoints.push({
        id: typeof p.id === "string" && p.id.trim() ? p.id : `pt_${i}_${Math.round(p.tick)}`,
        tick: Math.max(0, Math.round(p.tick)),
        value: clamp(p.value, -1200, 11500),
        interp,
      });
    }
    pitchPoints.sort((a, b) => a.tick - b.tick);
  }

  const curves: Partial<Record<CurveChannelKey, CurvePoint[]>> = {};
  if (raw.curves && typeof raw.curves === "object") {
    for (const ch of ALL_CURVE_CHANNELS) {
      const list = raw.curves[ch];
      if (!Array.isArray(list) || list.length === 0) continue;
      const meta = CURVE_CHANNEL_META[ch];
      const cleaned = sanitizeCurvePoints(list, meta.min, meta.max);
      if (cleaned.length > 0) {
        curves[ch] = cleaned;
      }
    }
  }

  const phonemeOverrides: Record<string, PhonemeTimingOverride> = {};
  if (raw.phoneme_overrides && typeof raw.phoneme_overrides === "object") {
    let count = 0;
    for (const [k, v] of Object.entries(raw.phoneme_overrides)) {
      if (count >= 2000) break;
      if (!v || typeof v !== "object") continue;
      const noteId = typeof v.note_id === "string" && v.note_id ? v.note_id : k;
      const cScale = Number.isFinite(v.consonant_scale) ? clamp(v.consonant_scale, 0.3, 2.5) : 1.0;
      const vOff = Number.isFinite(v.vowel_offset_ms) ? clamp(v.vowel_offset_ms, -120, 120) : 0.0;
      if (Math.abs(cScale - 1.0) > 1e-4 || Math.abs(vOff) > 1e-4) {
        phonemeOverrides[noteId] = {
          note_id: noteId,
          consonant_scale: Math.round(cScale * 100) / 100,
          vowel_offset_ms: Math.round(vOff * 10) / 10,
        };
        count++;
      }
    }
  }

  const retakeRegions: AiRetakeRegion[] = [];
  if (Array.isArray(raw.retake_regions)) {
    for (let i = 0; i < raw.retake_regions.length && retakeRegions.length < 64; i++) {
      const r = raw.retake_regions[i];
      if (!r || !Number.isFinite(r.start_tick) || !Number.isFinite(r.end_tick)) continue;
      const s = Math.max(0, Math.round(r.start_tick));
      const e = Math.max(s, Math.round(r.end_tick));
      const target =
        r.target === "variance" || r.target === "both" || r.target === "pitch" ? r.target : "pitch";
      retakeRegions.push({
        id: typeof r.id === "string" && r.id ? r.id : `rt_${i}_${s}`,
        start_tick: s,
        end_tick: e,
        target,
        seed: Number.isFinite(r.seed) ? Math.max(0, Math.min(2147483647, Math.round(r.seed))) : 1,
        take_index: Number.isFinite(r.take_index)
          ? Math.max(0, Math.min(32, Math.round(r.take_index)))
          : 0,
      });
    }
  }

  return {
    pitch_mode: pitchMode,
    pitch_points: pitchPoints,
    curves,
    morph_target_speaker:
      typeof raw.morph_target_speaker === "string" && raw.morph_target_speaker.trim()
        ? raw.morph_target_speaker
        : null,
    phoneme_overrides: phonemeOverrides,
    retake_regions: retakeRegions,
    active_seed: Number.isFinite(raw.active_seed)
      ? Math.max(0, Math.min(2147483647, Math.round(raw.active_seed)))
      : 0,
  };
}

export function hasActiveTrackParams(raw?: TrackParams | null): boolean {
  if (!raw) return false;
  if (raw.pitch_points && raw.pitch_points.length > 0) return true;
  if (raw.retake_regions && raw.retake_regions.length > 0) return true;
  if (raw.phoneme_overrides && Object.keys(raw.phoneme_overrides).length > 0) return true;
  if (raw.curves) {
    for (const ch of ALL_CURVE_CHANNELS) {
      const pts = raw.curves[ch];
      if (pts && pts.length > 0) return true;
    }
  }
  return false;
}

/** Format value for compact live HUD badges while painting (zero emoji). */
export function formatChannelValue(channel: ExpressionLaneKey, value: number): string {
  if (!Number.isFinite(value)) return "--";
  switch (channel) {
    case "pitch_dev": {
      const r = Math.round(value);
      return `${r > 0 ? "+" : ""}${r}c`;
    }
    case "pitch_abs": {
      const midi = Math.round(value / 100);
      const cents = Math.round(value - midi * 100);
      const names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
      const pc = ((midi % 12) + 12) % 12;
      const oct = Math.floor(midi / 12) - 1;
      return `${names[pc]}${oct}${cents >= 0 ? "+" : ""}${cents}c`;
    }
    case "vibrato_depth":
      return `${Math.round(value)}c`;
    case "vibrato_rate":
      return `${value.toFixed(1)}Hz`;
    case "expr":
    case "velocity":
      return `${value.toFixed(2)}x`;
    case "dynamics": {
      const r = Math.round(value * 10) / 10;
      return `${r > 0 ? "+" : ""}${r.toFixed(1)}dB`;
    }
    case "tension":
    case "breathiness":
    case "gender": {
      const pct = Math.round(value * 100);
      return `${pct > 0 ? "+" : ""}${pct}%`;
    }
    case "voicing":
    case "growl":
    case "timbre_morph":
      return `${Math.round(value * 100)}%`;
    case "note_velocity":
      return `${Math.round(value)}`;
    default:
      return value.toFixed(2);
  }
}

/* ============================================================================
 * 1. Fritsch-Carlson Monotone Cubic Hermite Spline (PCHIP) Control Point Engine
 * ============================================================================ */

interface PreparedPchip {
  pts: PitchControlPoint[];
  h: Float64Array;
  m: Float64Array;
}

function preparePchip(points: PitchControlPoint[]): PreparedPchip | null {
  if (!points || points.length === 0) return null;
  const sorted = [...points]
    .filter((p) => Number.isFinite(p.tick) && Number.isFinite(p.value))
    .sort((a, b) => a.tick - b.tick);
  if (sorted.length === 0) return null;

  // Deduplicate identical ticks (keep last)
  const deduped: PitchControlPoint[] = [];
  for (let i = 0; i < sorted.length; i++) {
    const p = sorted[i];
    if (deduped.length > 0 && deduped[deduped.length - 1].tick === p.tick) {
      deduped[deduped.length - 1] = p;
    } else {
      deduped.push(p);
    }
  }

  const n = deduped.length;
  const h = new Float64Array(Math.max(0, n - 1));
  const delta = new Float64Array(Math.max(0, n - 1));
  const m = new Float64Array(n);

  if (n === 1) {
    return { pts: deduped, h, m };
  }

  for (let k = 0; k < n - 1; k++) {
    const hk = Math.max(1e-6, deduped[k + 1].tick - deduped[k].tick);
    h[k] = hk;
    delta[k] = (deduped[k + 1].value - deduped[k].value) / hk;
  }

  if (n === 2) {
    m[0] = delta[0];
    m[1] = delta[0];
    return { pts: deduped, h, m };
  }

  // Interior tangents via Brodlie / SciPy weighted harmonic mean (strictly monotone, zero overshoot)
  for (let k = 1; k < n - 1; k++) {
    const dPrev = delta[k - 1];
    const dNext = delta[k];
    if (dPrev * dNext <= 0) {
      m[k] = 0;
    } else {
      const w1 = 2 * h[k] + h[k - 1];
      const w2 = h[k] + 2 * h[k - 1];
      m[k] = (w1 + w2) / (w1 / dPrev + w2 / dNext);
    }
  }

  // Endpoint tangents via non-centered 3-point shape-preserving formula
  const d0 = ((2 * h[0] + h[1]) * delta[0] - h[0] * delta[1]) / (h[0] + h[1]);
  if (Math.sign(d0) !== Math.sign(delta[0])) {
    m[0] = 0;
  } else if (Math.sign(delta[0]) !== Math.sign(delta[1]) && Math.abs(d0) > Math.abs(3 * delta[0])) {
    m[0] = 3 * delta[0];
  } else {
    m[0] = d0;
  }

  const dn =
    ((2 * h[n - 2] + h[n - 3]) * delta[n - 2] - h[n - 2] * delta[n - 3]) / (h[n - 2] + h[n - 3]);
  if (Math.sign(dn) !== Math.sign(delta[n - 2])) {
    m[n - 1] = 0;
  } else if (
    Math.sign(delta[n - 2]) !== Math.sign(delta[n - 3]) &&
    Math.abs(dn) > Math.abs(3 * delta[n - 2])
  ) {
    m[n - 1] = 3 * delta[n - 2];
  } else {
    m[n - 1] = dn;
  }

  return { pts: deduped, h, m };
}

function evalPreparedAt(
  prep: PreparedPchip,
  tick: number,
  defaultVal: number,
  outsideMode: "fade" | "hold"
): number {
  const { pts, h, m } = prep;
  const n = pts.length;
  const first = pts[0];
  const last = pts[n - 1];

  if (n === 1) {
    if (outsideMode === "hold") return first.value;
    const dist = Math.abs(tick - first.tick);
    if (dist >= CONTROL_POINT_EDGE_FADE_TICKS) return defaultVal;
    const w = 0.5 * (1 + Math.cos((Math.PI * dist) / CONTROL_POINT_EDGE_FADE_TICKS));
    return defaultVal + (first.value - defaultVal) * w;
  }

  if (tick <= first.tick) {
    if (outsideMode === "hold") return first.value;
    const dist = first.tick - tick;
    if (dist >= CONTROL_POINT_EDGE_FADE_TICKS) return defaultVal;
    const w = 0.5 * (1 + Math.cos((Math.PI * dist) / CONTROL_POINT_EDGE_FADE_TICKS));
    return defaultVal + (first.value - defaultVal) * w;
  }

  if (tick >= last.tick) {
    if (outsideMode === "hold") return last.value;
    const dist = tick - last.tick;
    if (dist >= CONTROL_POINT_EDGE_FADE_TICKS) return defaultVal;
    const w = 0.5 * (1 + Math.cos((Math.PI * dist) / CONTROL_POINT_EDGE_FADE_TICKS));
    return defaultVal + (last.value - defaultVal) * w;
  }

  // Binary search segment k such that pts[k].tick <= tick < pts[k+1].tick
  let lo = 0;
  let hi = n - 2;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (pts[mid].tick <= tick) {
      if (tick < pts[mid + 1].tick) {
        lo = mid;
        break;
      }
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  const k = Math.max(0, Math.min(n - 2, lo));
  const p0 = pts[k];
  const p1 = pts[k + 1];
  const hk = h[k];
  const t = (tick - p0.tick) / hk;

  if (p0.interp === "linear") {
    return p0.value + (p1.value - p0.value) * t;
  }
  if (p0.interp === "ease") {
    const u = 0.5 - 0.5 * Math.cos(Math.PI * t);
    return p0.value + (p1.value - p0.value) * u;
  }

  // Monotone Cubic Hermite (PCHIP)
  const t2 = t * t;
  const t3 = t2 * t;
  const h00 = 2 * t3 - 3 * t2 + 1;
  const h10 = t3 - 2 * t2 + t;
  const h01 = -2 * t3 + 3 * t2;
  const h11 = t3 - t2;
  return h00 * p0.value + h10 * hk * m[k] + h01 * p1.value + h11 * hk * m[k + 1];
}

export function evaluateControlPoints(
  points: PitchControlPoint[],
  tick: number,
  defaultVal = 0,
  outsideMode: "fade" | "hold" = "fade"
): number {
  const prep = preparePchip(points);
  if (!prep) return defaultVal;
  return evalPreparedAt(prep, tick, defaultVal, outsideMode);
}

export function evaluateControlPointsBatch(
  points: PitchControlPoint[],
  ticks: ArrayLike<number>,
  defaultVal = 0,
  outsideMode: "fade" | "hold" = "fade"
): Float64Array {
  const out = new Float64Array(ticks.length);
  const prep = preparePchip(points);
  if (!prep) {
    out.fill(defaultVal);
    return out;
  }
  for (let i = 0; i < ticks.length; i++) {
    out[i] = evalPreparedAt(prep, ticks[i], defaultVal, outsideMode);
  }
  return out;
}

/* ============================================================================
 * 2. Fast Freehand Curve & Sampled Series Evaluation (O(log N) / O(N+M))
 * ============================================================================ */

export function evaluateFreehandCurve(
  points: CurvePoint[] | undefined,
  tick: number,
  defaultVal: number,
  minVal: number,
  maxVal: number
): number {
  if (!points || points.length === 0) return clamp(defaultVal, minVal, maxVal);
  const n = points.length;
  if (n === 1) {
    return Math.abs(tick - points[0].tick) <= 1e-6
      ? clamp(points[0].value, minVal, maxVal)
      : clamp(defaultVal, minVal, maxVal);
  }

  if (tick < points[0].tick || tick > points[n - 1].tick) {
    return clamp(defaultVal, minVal, maxVal);
  }
  if (tick === points[0].tick) return clamp(points[0].value, minVal, maxVal);
  if (tick === points[n - 1].tick) return clamp(points[n - 1].value, minVal, maxVal);

  let lo = 0;
  let hi = n - 2;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid].tick <= tick) {
      if (tick <= points[mid + 1].tick) {
        lo = mid;
        break;
      }
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  const p0 = points[lo];
  const p1 = points[lo + 1];
  const dt = p1.tick - p0.tick;
  if (dt <= 0) return clamp(p1.value, minVal, maxVal);
  const t = (tick - p0.tick) / dt;
  return clamp(p0.value + (p1.value - p0.value) * t, minVal, maxVal);
}

/** O(N + M) sorted-ticks batch evaluator for 60fps canvas rendering. */
export function evaluateFreehandCurveBatch(
  points: CurvePoint[] | undefined,
  ticks: ArrayLike<number>,
  defaultVal: number,
  minVal: number,
  maxVal: number
): Float64Array {
  const out = new Float64Array(ticks.length);
  const safeDef = clamp(defaultVal, minVal, maxVal);
  if (!points || points.length === 0) {
    out.fill(safeDef);
    return out;
  }
  const n = points.length;
  const firstTick = points[0].tick;
  const lastTick = points[n - 1].tick;

  let j = 0;
  for (let i = 0; i < ticks.length; i++) {
    const tk = ticks[i];
    if (tk < firstTick || tk > lastTick) {
      out[i] = safeDef;
      continue;
    }
    if (n === 1) {
      out[i] = Math.abs(tk - firstTick) <= 1e-6 ? clamp(points[0].value, minVal, maxVal) : safeDef;
      continue;
    }
    while (j < n - 2 && points[j + 1].tick < tk) {
      j++;
    }
    const p0 = points[j];
    const p1 = points[j + 1];
    const dt = p1.tick - p0.tick;
    if (dt <= 0) {
      out[i] = clamp(p1.value, minVal, maxVal);
    } else {
      const t = (tk - p0.tick) / dt;
      out[i] = clamp(p0.value + (p1.value - p0.value) * t, minVal, maxVal);
    }
  }
  return out;
}

export function evaluateSampledSeries(
  series: Array<[number, number]> | undefined,
  tick: number
): number | null {
  if (!series || series.length === 0) return null;
  const n = series.length;
  if (tick < series[0][0] || tick > series[n - 1][0]) return null;
  if (n === 1) return series[0][1];

  let lo = 0;
  let hi = n - 2;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (series[mid][0] <= tick) {
      if (tick <= series[mid + 1][0]) {
        lo = mid;
        break;
      }
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  const p0 = series[lo];
  const p1 = series[lo + 1];
  const dt = p1[0] - p0[0];
  if (dt <= 0) return p1[1];
  return p0[1] + ((p1[1] - p0[1]) * (tick - p0[0])) / dt;
}

/* ============================================================================
 * 3. Instantaneous-Phase Vibrato Envelope Evaluator
 * ============================================================================ */

export interface TickSecConverter {
  tickToSec(tick: number): number;
}

function buildInlineTickToSec(tempos: TempoPoint[], ticksPerBeat: number): TickSecConverter {
  const tpb = Math.max(1, Math.round(ticksPerBeat || 480));
  const sorted = [...(tempos || [])].sort((a, b) => a.position - b.position);
  const segs: Array<{ tick: number; bpm: number; sec: number }> = [];
  if (sorted.length === 0 || sorted[0].position > 0) {
    segs.push({ tick: 0, bpm: sorted[0]?.bpm || 120, sec: 0 });
  }
  for (const tp of sorted) {
    const tick = Math.max(0, Math.round(tp.position));
    const bpm = clamp(tp.bpm || 120, 20, 400);
    if (segs.length > 0 && segs[segs.length - 1].tick === tick) {
      segs[segs.length - 1].bpm = bpm;
    } else {
      const prev = segs[segs.length - 1];
      const sec = prev ? prev.sec + ((tick - prev.tick) * 60) / (prev.bpm * tpb) : 0;
      segs.push({ tick, bpm, sec });
    }
  }
  return {
    tickToSec(tick: number) {
      if (tick <= 0 || segs.length === 0) return 0;
      let seg = segs[0];
      for (let i = 1; i < segs.length; i++) {
        if (segs[i].tick <= tick) seg = segs[i];
        else break;
      }
      return seg.sec + ((tick - seg.tick) * 60) / (seg.bpm * tpb);
    },
  };
}

export function evaluateVibratoAtTicks(
  depthPoints: CurvePoint[] | undefined,
  ratePoints: CurvePoint[] | undefined,
  ticks: ArrayLike<number>,
  tempoTimeline: TickSecConverter | TempoPoint[],
  ticksPerBeat = 480
): Float64Array {
  const len = ticks.length;
  const out = new Float64Array(len);
  if (len === 0 || !depthPoints || depthPoints.length === 0) return out;

  const converter: TickSecConverter = Array.isArray(tempoTimeline)
    ? buildInlineTickToSec(tempoTimeline, ticksPerBeat)
    : tempoTimeline;

  const depthMeta = CURVE_CHANNEL_META.vibrato_depth;
  const rateMeta = CURVE_CHANNEL_META.vibrato_rate;

  const depths = evaluateFreehandCurveBatch(
    depthPoints,
    ticks,
    depthMeta.defaultVal,
    depthMeta.min,
    depthMeta.max
  );
  const rates = evaluateFreehandCurveBatch(
    ratePoints,
    ticks,
    rateMeta.defaultVal,
    rateMeta.min,
    rateMeta.max
  );

  // Instantaneous phase integration: phi(t) = 2*pi * integral(rate(t) dt)
  let phase = 0;
  let prevSec = converter.tickToSec(ticks[0]);
  // Anchor phase continuously from song start using rate at start
  phase = 2 * Math.PI * rates[0] * prevSec;
  out[0] = depths[0] > 0.01 ? depths[0] * Math.sin(phase) : 0;

  for (let i = 1; i < len; i++) {
    const curSec = converter.tickToSec(ticks[i]);
    const dt = Math.max(0, curSec - prevSec);
    phase += Math.PI * (rates[i - 1] + rates[i]) * dt;
    prevSec = curSec;
    out[i] = depths[i] > 0.01 ? depths[i] * Math.sin(phase) : 0;
  }

  return out;
}

/* ============================================================================
 * 4. Fallback Note Pitch Contour (Instant 60fps Baseline Before AI Preview)
 * ============================================================================ */

export const PITCH_REST_BREAK_TICKS = 180;

/**
 * Compute per-sample visibility mask (1 = active phrase/edited curve, 0 = silent rest gap).
 * Consecutive notes with gap <= PITCH_REST_BREAK_TICKS stay seamlessly connected, while
 * genuine silent rests > 180 ticks break cleanly so pitch lines never bridge across empty space.
 */
export function buildActivePitchMask(
  ticks: ArrayLike<number>,
  notes: NoteItem[],
  params?: TrackParams | null
): Uint8Array {
  const len = ticks.length;
  const mask = new Uint8Array(len);
  if (len === 0) return mask;

  const rawNoteSpans: Array<[number, number]> = [];
  for (let i = 0; i < notes.length; i++) {
    const n = notes[i];
    if (n.is_skipped || n.length <= 0) continue;
    rawNoteSpans.push([n.start_pos, n.start_pos + n.length]);
  }
  rawNoteSpans.sort((a, b) => a[0] - b[0] || a[1] - b[1]);

  const phraseSpans: Array<[number, number]> = [];
  for (let i = 0; i < rawNoteSpans.length; i++) {
    const [s, e] = rawNoteSpans[i];
    if (phraseSpans.length > 0 && s - phraseSpans[phraseSpans.length - 1][1] <= PITCH_REST_BREAK_TICKS) {
      if (e > phraseSpans[phraseSpans.length - 1][1]) {
        phraseSpans[phraseSpans.length - 1][1] = e;
      }
    } else {
      phraseSpans.push([s, e]);
    }
  }

  const intervals: Array<[number, number]> = [];
  const edgePad = 36;
  for (let i = 0; i < phraseSpans.length; i++) {
    const [s, e] = phraseSpans[i];
    const leftPad =
      i > 0 ? Math.min(edgePad, Math.max(0, Math.floor((s - phraseSpans[i - 1][1]) * 0.4))) : edgePad;
    const rightPad =
      i + 1 < phraseSpans.length
        ? Math.min(edgePad, Math.max(0, Math.floor((phraseSpans[i + 1][0] - e) * 0.4)))
        : edgePad;
    intervals.push([Math.max(0, s - leftPad), e + rightPad]);
  }

  // Also keep regions where user explicitly painted pitch curves or placed anchors visible
  if (params) {
    const addSpan = (s: number, e: number) => {
      if (e >= s) intervals.push([Math.max(0, s), e]);
    };
    const devPts = params.curves?.pitch_dev;
    if (devPts && devPts.length > 0) {
      let runStart = -1;
      for (let i = 0; i < devPts.length; i++) {
        const active = Math.abs(devPts[i].value) > 0.5;
        if (active && runStart < 0) {
          runStart = i > 0 ? devPts[i - 1].tick : devPts[i].tick;
        } else if (!active && runStart >= 0) {
          addSpan(runStart, devPts[i].tick);
          runStart = -1;
        }
      }
      if (runStart >= 0) addSpan(runStart, devPts[devPts.length - 1].tick);
    }
    const absPts = params.curves?.pitch_abs;
    if (params.pitch_mode === "absolute" && absPts && absPts.length > 0) {
      addSpan(absPts[0].tick, absPts[absPts.length - 1].tick);
    }
    if (params.pitch_points && params.pitch_points.length > 0) {
      for (let i = 0; i < params.pitch_points.length; i++) {
        const pt = params.pitch_points[i];
        if (params.pitch_mode === "absolute" || Math.abs(pt.value) > 0.5) {
          addSpan(pt.tick - 60, pt.tick + 60);
        }
      }
    }
  }

  if (intervals.length === 0) return mask;
  intervals.sort((a, b) => a[0] - b[0]);
  const merged: Array<[number, number]> = [intervals[0]];
  for (let i = 1; i < intervals.length; i++) {
    const prev = merged[merged.length - 1];
    if (intervals[i][0] <= prev[1]) {
      if (intervals[i][1] > prev[1]) prev[1] = intervals[i][1];
    } else {
      merged.push(intervals[i]);
    }
  }

  let segIdx = 0;
  for (let i = 0; i < len; i++) {
    const tk = ticks[i];
    while (segIdx < merged.length && merged[segIdx][1] < tk) {
      segIdx++;
    }
    if (segIdx < merged.length && tk >= merged[segIdx][0] && tk <= merged[segIdx][1]) {
      mask[i] = 1;
    }
  }
  return mask;
}

export function buildFallbackBasePitch(notes: NoteItem[], tick: number): number {
  if (!notes || notes.length === 0) return 6000;

  // Binary search note covering or immediately preceding tick
  let lo = 0;
  let hi = notes.length - 1;
  let idx = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (notes[mid].start_pos <= tick) {
      idx = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }

  if (idx < 0) {
    return notes[0].key_number * 100;
  }

  const cur = notes[idx];
  const curCents = cur.key_number * 100;
  const curEnd = cur.start_pos + cur.length;

  // Smooth cosine portamento at note head if close to previous note
  if (idx > 0 && tick >= cur.start_pos && tick < curEnd) {
    const prev = notes[idx - 1];
    const prevEnd = prev.start_pos + prev.length;
    const gap = cur.start_pos - prevEnd;
    if (gap <= 120 && prev.key_number !== cur.key_number) {
      const glideHalf = Math.min(45, cur.length * 0.28, prev.length * 0.28);
      const fromHead = tick - cur.start_pos;
      if (fromHead < glideHalf) {
        const u = 0.5 + 0.5 * (fromHead / Math.max(1, glideHalf));
        const w = 0.5 - 0.5 * Math.cos(Math.PI * u);
        return prev.key_number * 100 + (curCents - prev.key_number * 100) * w;
      }
    }
  }

  // Smooth cosine portamento at note tail if close to next note
  if (idx + 1 < notes.length) {
    const nxt = notes[idx + 1];
    const gap = nxt.start_pos - curEnd;
    if (gap <= 120 && nxt.key_number !== cur.key_number) {
      const glideHalf = Math.min(45, cur.length * 0.28, nxt.length * 0.28);
      if (tick >= curEnd - glideHalf && tick <= nxt.start_pos + glideHalf) {
        const span = nxt.start_pos - curEnd + glideHalf * 2;
        const u = clamp((tick - (curEnd - glideHalf)) / Math.max(1, span), 0, 1);
        const w = 0.5 - 0.5 * Math.cos(Math.PI * u);
        return curCents + (nxt.key_number * 100 - curCents) * w;
      }
    } else if (tick > curEnd) {
      // Genuine silent rest (> 180 ticks): hold current note pitch instead of sweeping across silence
      if (gap > PITCH_REST_BREAK_TICKS) {
        return tick < curEnd + gap * 0.5 ? curCents : nxt.key_number * 100;
      }
      const span = Math.max(1, nxt.start_pos - curEnd);
      const u = clamp((tick - curEnd) / span, 0, 1);
      const w = 0.5 - 0.5 * Math.cos(Math.PI * u);
      return curCents + (nxt.key_number * 100 - curCents) * w;
    }
  }

  return curCents;
}

/** Combine AI base pitch (or fallback) + PCHIP control points + freehand pitch + vibrato for 60fps preview. */
export function evaluateCompositePitchAtTicks(
  ticks: ArrayLike<number>,
  notes: NoteItem[],
  params: TrackParams | null | undefined,
  baseSeries: Array<[number, number]> | undefined,
  tempoTimeline: TickSecConverter | TempoPoint[],
  ticksPerBeat = 480
): { base: Float64Array; final: Float64Array } {
  const len = ticks.length;
  const base = new Float64Array(len);
  const final = new Float64Array(len);
  if (len === 0) return { base, final };

  // 1. Base AI pitch (or instant fallback from notes)
  const hasBase = Boolean(baseSeries && baseSeries.length > 0);
  for (let i = 0; i < len; i++) {
    const tk = ticks[i];
    const fromAi = hasBase ? evaluateSampledSeries(baseSeries, tk) : null;
    base[i] = fromAi !== null ? fromAi : buildFallbackBasePitch(notes, tk);
  }

  if (!params) {
    final.set(base);
    return { base, final };
  }

  const vib = evaluateVibratoAtTicks(
    params.curves?.vibrato_depth,
    params.curves?.vibrato_rate,
    ticks,
    tempoTimeline,
    ticksPerBeat
  );

  if (params.pitch_mode === "absolute") {
    const absPts = params.curves?.pitch_abs;
    const ctrlPts = params.pitch_points || [];
    const hasAbs = Boolean(absPts && absPts.length > 0);
    const hasCtrl = ctrlPts.length > 0;
    const absFirst = hasAbs ? absPts![0].tick : Infinity;
    const absLast = hasAbs ? absPts![absPts!.length - 1].tick : -Infinity;
    const ctrlFirst = hasCtrl ? ctrlPts[0].tick : Infinity;
    const ctrlLast = hasCtrl ? ctrlPts[ctrlPts.length - 1].tick : -Infinity;

    const absBatch = hasAbs
      ? evaluateFreehandCurveBatch(absPts, ticks, 6000, 2400, 10800)
      : null;
    const ctrlBatch = hasCtrl
      ? evaluateControlPointsBatch(ctrlPts, ticks, 6000, "hold")
      : null;

    const blendMargin = 90;
    for (let i = 0; i < len; i++) {
      const tk = ticks[i];
      let target = base[i];

      if (absBatch && tk >= absFirst - blendMargin && tk <= absLast + blendMargin) {
        if (tk >= absFirst && tk <= absLast) {
          target = absBatch[i];
        } else {
          const edgeVal = tk < absFirst ? absPts![0].value : absPts![absPts!.length - 1].value;
          const dist = tk < absFirst ? absFirst - tk : tk - absLast;
          const w = 0.5 * (1 + Math.cos((Math.PI * dist) / blendMargin));
          target = base[i] + (edgeVal - base[i]) * w;
        }
      } else if (ctrlBatch && tk >= ctrlFirst - blendMargin && tk <= ctrlLast + blendMargin) {
        if (tk >= ctrlFirst && tk <= ctrlLast) {
          target = ctrlBatch[i];
        } else {
          const edgeVal = tk < ctrlFirst ? ctrlPts[0].value : ctrlPts[ctrlPts.length - 1].value;
          const dist = tk < ctrlFirst ? ctrlFirst - tk : tk - ctrlLast;
          const w = 0.5 * (1 + Math.cos((Math.PI * dist) / blendMargin));
          target = base[i] + (edgeVal - base[i]) * w;
        }
      }

      final[i] = clamp(target + vib[i], 2000, 11500);
    }
    return { base, final };
  }

  // Offset mode: base + PCHIP control points + freehand pitch_dev + vibrato
  const devMeta = CURVE_CHANNEL_META.pitch_dev;
  const ctrlOffset =
    params.pitch_points && params.pitch_points.length > 0
      ? evaluateControlPointsBatch(params.pitch_points, ticks, 0, "fade")
      : null;
  const devOffset =
    params.curves?.pitch_dev && params.curves.pitch_dev.length > 0
      ? evaluateFreehandCurveBatch(
          params.curves.pitch_dev,
          ticks,
          devMeta.defaultVal,
          devMeta.min,
          devMeta.max
        )
      : null;

  for (let i = 0; i < len; i++) {
    const cOff = ctrlOffset ? ctrlOffset[i] : 0;
    const dOff = devOffset ? devOffset[i] : 0;
    final[i] = clamp(base[i] + cOff + dOff + vib[i], 2000, 11500);
  }
  return { base, final };
}

/* ============================================================================
 * 5. Silky-Smooth Freehand Pen Painting, Smoothing, Erasing & RDP Simplification
 * ============================================================================ */

function rdpSimplify(
  points: CurvePoint[],
  epsilon: number,
  tickWeight: number
): CurvePoint[] {
  const n = points.length;
  if (n <= 2) return points;

  const keep = new Uint8Array(n);
  keep[0] = 1;
  keep[n - 1] = 1;

  // Iterative stack avoids recursion limits on long strokes
  const stack: Array<[number, number]> = [[0, n - 1]];
  while (stack.length > 0) {
    const [start, end] = stack.pop()!;
    if (end <= start + 1) continue;

    const ax = points[start].tick * tickWeight;
    const ay = points[start].value;
    const bx = points[end].tick * tickWeight;
    const by = points[end].value;
    const dx = bx - ax;
    const dy = by - ay;
    const lenSq = dx * dx + dy * dy;

    let maxDist = -1;
    let maxIdx = -1;

    for (let i = start + 1; i < end; i++) {
      const px = points[i].tick * tickWeight;
      const py = points[i].value;
      let dist: number;
      if (lenSq < 1e-12) {
        dist = Math.hypot(px - ax, py - ay);
      } else {
        const cross = Math.abs(dx * (py - ay) - dy * (px - ax));
        dist = cross / Math.sqrt(lenSq);
      }
      if (dist > maxDist) {
        maxDist = dist;
        maxIdx = i;
      }
    }

    if (maxDist > epsilon && maxIdx !== -1) {
      keep[maxIdx] = 1;
      stack.push([start, maxIdx], [maxIdx, end]);
    }
  }

  const out: CurvePoint[] = [];
  for (let i = 0; i < n; i++) {
    if (keep[i]) out.push(points[i]);
  }
  return out;
}

function downsampleCurvePoints(points: CurvePoint[], maxPoints: number): CurvePoint[] {
  if (points.length <= maxPoints) return points;
  const out: CurvePoint[] = [];
  const step = (points.length - 1) / (maxPoints - 1);
  for (let i = 0; i < maxPoints - 1; i++) {
    out.push(points[Math.round(i * step)]);
  }
  out.push(points[points.length - 1]);
  return out;
}

function pruneRedundantDefaultCurve(
  points: CurvePoint[],
  defaultVal: number,
  tolerance: number
): CurvePoint[] {
  if (points.length === 0) return [];
  let anyActive = false;
  for (let i = 0; i < points.length; i++) {
    if (Math.abs(points[i].value - defaultVal) > tolerance) {
      anyActive = true;
      break;
    }
  }
  if (!anyActive) return [];

  // Trim redundant consecutive default points in interior while preserving edge anchors
  const out: CurvePoint[] = [];
  for (let i = 0; i < points.length; i++) {
    const pt = points[i];
    const isDef = Math.abs(pt.value - defaultVal) <= tolerance;
    if (isDef && i > 0 && i < points.length - 1) {
      const prevDef = Math.abs(points[i - 1].value - defaultVal) <= tolerance;
      const nextDef = Math.abs(points[i + 1].value - defaultVal) <= tolerance;
      if (prevDef && nextDef) continue;
    }
    out.push(pt);
  }
  return out;
}

export interface PaintStrokeOptions {
  straightLine?: boolean;
  erase?: boolean;
  simplify?: boolean;
  sampleStepTicks?: number;
  transitionTicks?: number;
  maxPoints?: number;
  smoothPasses?: number;
}

export function eraseCurveRegion(
  existingPoints: CurvePoint[],
  startTick: number,
  endTick: number,
  defaultVal: number,
  transitionTicks = 18
): CurvePoint[] {
  if (!existingPoints || existingPoints.length === 0) return [];
  const lo = Math.max(0, Math.round(Math.min(startTick, endTick)));
  const hi = Math.max(lo, Math.round(Math.max(startTick, endTick)));

  const minVal = existingPoints.reduce((m, p) => Math.min(m, p.value), defaultVal);
  const maxVal = existingPoints.reduce((m, p) => Math.max(m, p.value), defaultVal);
  const rangeSpan = Math.max(1e-3, maxVal - minVal);
  const tol = Math.max(1e-4, rangeSpan * 0.001);

  const leftTick = Math.max(0, lo - transitionTicks);
  const rightTick = hi + transitionTicks;

  const leftPts = existingPoints.filter((p) => p.tick < leftTick);
  const rightPts = existingPoints.filter((p) => p.tick > rightTick);

  if (leftPts.length === 0 && rightPts.length === 0) {
    return [];
  }

  const out: CurvePoint[] = [...leftPts];
  if (leftPts.length > 0) {
    const valAtLeft = evaluateFreehandCurve(existingPoints, leftTick, defaultVal, minVal - 1, maxVal + 1);
    out.push({ tick: leftTick, value: valAtLeft });
    if (lo > leftTick) {
      out.push({ tick: lo, value: defaultVal });
    }
  }
  if (rightPts.length > 0) {
    if (hi < rightTick) {
      out.push({ tick: hi, value: defaultVal });
    }
    const valAtRight = evaluateFreehandCurve(existingPoints, rightTick, defaultVal, minVal - 1, maxVal + 1);
    out.push({ tick: rightTick, value: valAtRight });
    out.push(...rightPts);
  }

  return pruneRedundantDefaultCurve(sanitizeCurvePoints(out, minVal - 1, maxVal + 1), defaultVal, tol);
}

/**
 * Silky-smooth freehand stroke painter supporting:
 * - Forward & backward scrubbing (later pass naturally overwrites earlier pass in same stroke)
 * - Fast drag dense interpolation (zero jagged gaps)
 * - Shift straight-line ramps
 * - Alt / erase smooth revert to default
 * - Edge transition anchors preserving untouched curve outside stroke bounds
 * - Release-time Ramer-Douglas-Peucker simplification & <= 6000 point cap
 */
export function paintCurveStroke(
  existingPoints: CurvePoint[],
  strokeSamples: CurvePoint[],
  channelKey: CurveChannelKey,
  opts: PaintStrokeOptions = {}
): CurvePoint[] {
  const meta = CURVE_CHANNEL_META[channelKey];
  if (!strokeSamples || strokeSamples.length === 0) {
    return existingPoints ? [...existingPoints] : [];
  }

  const cleanSamples: CurvePoint[] = [];
  for (let i = 0; i < strokeSamples.length; i++) {
    const s = strokeSamples[i];
    if (!s || !Number.isFinite(s.tick) || !Number.isFinite(s.value)) continue;
    cleanSamples.push({
      tick: Math.max(0, Math.round(s.tick)),
      value: clamp(s.value, meta.min, meta.max),
    });
  }
  if (cleanSamples.length === 0) return existingPoints ? [...existingPoints] : [];

  const transitionTicks = opts.transitionTicks ?? 24;
  const maxPoints = Math.min(MAX_CURVE_POINTS, opts.maxPoints ?? MAX_CURVE_POINTS);

  // Alt / Eraser mode
  if (opts.erase) {
    let sMin = cleanSamples[0].tick;
    let sMax = cleanSamples[0].tick;
    for (let i = 1; i < cleanSamples.length; i++) {
      if (cleanSamples[i].tick < sMin) sMin = cleanSamples[i].tick;
      if (cleanSamples[i].tick > sMax) sMax = cleanSamples[i].tick;
    }
    return eraseCurveRegion(existingPoints, sMin, sMax, meta.defaultVal, transitionTicks);
  }

  // Shift straight-line mode
  const effectiveSamples: CurvePoint[] =
    opts.straightLine && cleanSamples.length >= 2
      ? [cleanSamples[0], cleanSamples[cleanSamples.length - 1]]
      : cleanSamples;

  const step = Math.max(4, Math.round(opts.sampleStepTicks ?? 8));

  // Chronological rasterization onto fine tick buckets:
  // Handles fast drags (no gaps) AND back-and-forth scrubbing (latest pass wins cleanly)
  const bucketMap = new Map<number, number>();
  let strokeMin = effectiveSamples[0].tick;
  let strokeMax = effectiveSamples[0].tick;

  if (effectiveSamples.length === 1) {
    const p = effectiveSamples[0];
    bucketMap.set(p.tick, p.value);
  } else {
    for (let i = 0; i < effectiveSamples.length - 1; i++) {
      const a = effectiveSamples[i];
      const b = effectiveSamples[i + 1];
      if (a.tick < strokeMin) strokeMin = a.tick;
      if (a.tick > strokeMax) strokeMax = a.tick;
      if (b.tick < strokeMin) strokeMin = b.tick;
      if (b.tick > strokeMax) strokeMax = b.tick;

      const dt = b.tick - a.tick;
      if (Math.abs(dt) < 1) {
        bucketMap.set(b.tick, b.value);
        continue;
      }
      const steps = Math.max(1, Math.ceil(Math.abs(dt) / step));
      for (let s = 0; s <= steps; s++) {
        const u = s / steps;
        const tk = Math.round(a.tick + dt * u);
        const val = a.value + (b.value - a.value) * u;
        bucketMap.set(tk, clamp(val, meta.min, meta.max));
      }
    }
  }

  // Extract sorted painted stroke points
  let painted: CurvePoint[] = Array.from(bucketMap.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([tick, value]) => ({ tick, value }));

  // Gentle hand-jitter smoothing (preserves exact endpoints; skipped for Shift straight lines)
  const smoothPasses = opts.straightLine ? 0 : (opts.smoothPasses ?? 2);
  for (let pass = 0; pass < smoothPasses && painted.length >= 3; pass++) {
    const next: CurvePoint[] = new Array(painted.length);
    next[0] = painted[0];
    next[painted.length - 1] = painted[painted.length - 1];
    for (let i = 1; i < painted.length - 1; i++) {
      const v =
        0.2 * painted[i - 1].value + 0.6 * painted[i].value + 0.2 * painted[i + 1].value;
      next[i] = { tick: painted[i].tick, value: clamp(v, meta.min, meta.max) };
    }
    painted = next;
  }

  // Merge painted stroke with untouched existing curve outside [strokeMin, strokeMax]
  const safeExisting = existingPoints || [];
  const leftEdge = Math.max(0, strokeMin - transitionTicks);
  const rightEdge = strokeMax + transitionTicks;

  const leftExisting = safeExisting.filter((p) => p.tick < leftEdge);
  const rightExisting = safeExisting.filter((p) => p.tick > rightEdge);

  const merged: CurvePoint[] = [...leftExisting];

  if (strokeMin > 0 && leftEdge < strokeMin) {
    const valBefore =
      channelKey === "pitch_abs"
        ? leftExisting.length > 0
          ? evaluateFreehandCurve(safeExisting, leftEdge, meta.defaultVal, meta.min, meta.max)
          : painted[0].value
        : evaluateFreehandCurve(safeExisting, leftEdge, meta.defaultVal, meta.min, meta.max);
    if (channelKey !== "pitch_abs" || leftExisting.length > 0) {
      merged.push({ tick: leftEdge, value: valBefore });
    }
  }

  for (let i = 0; i < painted.length; i++) {
    merged.push(painted[i]);
  }

  if (rightEdge > strokeMax) {
    const valAfter =
      channelKey === "pitch_abs"
        ? rightExisting.length > 0
          ? evaluateFreehandCurve(safeExisting, rightEdge, meta.defaultVal, meta.min, meta.max)
          : painted[painted.length - 1].value
        : evaluateFreehandCurve(safeExisting, rightEdge, meta.defaultVal, meta.min, meta.max);
    if (channelKey !== "pitch_abs" || rightExisting.length > 0) {
      merged.push({ tick: rightEdge, value: valAfter });
    }
  }

  for (let i = 0; i < rightExisting.length; i++) {
    merged.push(rightExisting[i]);
  }

  let result = sanitizeCurvePoints(merged, meta.min, meta.max, maxPoints * 2);

  if (opts.simplify) {
    const valueSpan = Math.max(1e-3, meta.max - meta.min);
    const tickWeight = valueSpan / 9600;
    let eps = valueSpan * 0.0008;
    result = rdpSimplify(result, eps, tickWeight);
    // Adaptively tighten tolerance if curve exceeds hard cap
    while (result.length > maxPoints && eps < valueSpan * 0.15) {
      eps *= 1.6;
      result = rdpSimplify(result, eps, tickWeight);
    }
    if (result.length > maxPoints) {
      result = downsampleCurvePoints(result, maxPoints);
    }
    if (channelKey !== "pitch_abs") {
      result = pruneRedundantDefaultCurve(result, meta.defaultVal, valueSpan * 0.0008);
    }
  } else if (result.length > maxPoints) {
    result = downsampleCurvePoints(result, maxPoints);
  }

  return result;
}

/**
 * Gaussian-weighted curve smoothing brush over the tick span swept by brushSamples.
 */
export function smoothCurveRegion(
  existingPoints: CurvePoint[],
  brushSamples: CurvePoint[],
  channelKey: CurveChannelKey,
  radiusTicks = 120,
  strength = 0.55,
  simplify = false
): CurvePoint[] {
  const meta = CURVE_CHANNEL_META[channelKey];
  if (!existingPoints || existingPoints.length < 3 || !brushSamples || brushSamples.length === 0) {
    return existingPoints ? [...existingPoints] : [];
  }

  let bMin = Infinity;
  let bMax = -Infinity;
  for (let i = 0; i < brushSamples.length; i++) {
    const tk = brushSamples[i].tick;
    if (!Number.isFinite(tk)) continue;
    if (tk < bMin) bMin = tk;
    if (tk > bMax) bMax = tk;
  }
  if (!Number.isFinite(bMin)) return [...existingPoints];

  const r = Math.max(24, Math.round(radiusTicks));
  const s = clamp(strength, 0.05, 1.0);
  const winStart = Math.max(0, Math.round(bMin - r));
  const winEnd = Math.round(bMax + r);
  const sampleStep = 15;

  const sampleTicks: number[] = [];
  for (let tk = winStart; tk <= winEnd; tk += sampleStep) {
    sampleTicks.push(tk);
  }
  if (sampleTicks[sampleTicks.length - 1] !== winEnd) {
    sampleTicks.push(winEnd);
  }

  const rawVals = evaluateFreehandCurveBatch(
    existingPoints,
    sampleTicks,
    meta.defaultVal,
    meta.min,
    meta.max
  );

  const sigma = Math.max(12, r * 0.45);
  const twoSigmaSq = 2 * sigma * sigma;
  const kernelSteps = Math.max(1, Math.ceil((r * 1.2) / sampleStep));

  const smoothedPts: CurvePoint[] = [];
  for (let i = 0; i < sampleTicks.length; i++) {
    const tk = sampleTicks[i];
    // Softly taper smoothing intensity near outer edges of [winStart, winEnd]
    const distFromCore = tk < bMin ? bMin - tk : tk > bMax ? tk - bMax : 0;
    const edgeFalloff = distFromCore >= r ? 0 : 0.5 * (1 + Math.cos((Math.PI * distFromCore) / r));
    const localStrength = s * edgeFalloff;
    if (localStrength <= 1e-4) {
      smoothedPts.push({ tick: tk, value: rawVals[i] });
      continue;
    }

    let wSum = 0;
    let vSum = 0;
    const jLo = Math.max(0, i - kernelSteps);
    const jHi = Math.min(sampleTicks.length - 1, i + kernelSteps);
    for (let j = jLo; j <= jHi; j++) {
      const dt = sampleTicks[j] - tk;
      const w = Math.exp(-(dt * dt) / twoSigmaSq);
      wSum += w;
      vSum += w * rawVals[j];
    }
    const avg = wSum > 0 ? vSum / wSum : rawVals[i];
    const blended = rawVals[i] + (avg - rawVals[i]) * localStrength;
    smoothedPts.push({ tick: tk, value: clamp(blended, meta.min, meta.max) });
  }

  const leftExisting = existingPoints.filter((p) => p.tick < winStart);
  const rightExisting = existingPoints.filter((p) => p.tick > winEnd);
  let merged = sanitizeCurvePoints(
    [...leftExisting, ...smoothedPts, ...rightExisting],
    meta.min,
    meta.max,
    MAX_CURVE_POINTS * 2
  );

  if (simplify) {
    const valueSpan = Math.max(1e-3, meta.max - meta.min);
    merged = rdpSimplify(merged, valueSpan * 0.0022, valueSpan / 9600);
  }
  if (merged.length > MAX_CURVE_POINTS) {
    merged = downsampleCurvePoints(merged, MAX_CURVE_POINTS);
  }
  return merged;
}

/* ============================================================================
 * 6. Multi-Point Smart Control Point Bounding Box Scaling
 * ============================================================================ */

export interface ControlPointBox {
  minTick: number;
  maxTick: number;
  minVal: number;
  maxVal: number;
}

export function getControlPointsBox(
  points: PitchControlPoint[],
  selectedIds: Set<string>
): ControlPointBox | null {
  let minTick = Infinity;
  let maxTick = -Infinity;
  let minVal = Infinity;
  let maxVal = -Infinity;
  let count = 0;

  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    if (!selectedIds.has(p.id)) continue;
    count++;
    if (p.tick < minTick) minTick = p.tick;
    if (p.tick > maxTick) maxTick = p.tick;
    if (p.value < minVal) minVal = p.value;
    if (p.value > maxVal) maxVal = p.value;
  }

  if (count < 2) return null;
  return { minTick, maxTick, minVal, maxVal };
}

export function scaleControlPointsInBox(
  points: PitchControlPoint[],
  selectedIds: Set<string>,
  oldBox: ControlPointBox,
  newBox: ControlPointBox,
  minVal = -1200,
  maxVal = 11500
): PitchControlPoint[] {
  const oldW = oldBox.maxTick - oldBox.minTick;
  const oldH = oldBox.maxVal - oldBox.minVal;
  const newW = newBox.maxTick - newBox.minTick;
  const newH = newBox.maxVal - newBox.minVal;
  const newMidTick = (newBox.minTick + newBox.maxTick) * 0.5;
  const newMidVal = (newBox.minVal + newBox.maxVal) * 0.5;

  const updated = points.map((p) => {
    if (!selectedIds.has(p.id)) return p;
    const tx = oldW > 1e-4 ? (p.tick - oldBox.minTick) / oldW : 0.5;
    const ty = oldH > 1e-4 ? (p.value - oldBox.minVal) / oldH : 0.5;
    const nextTick =
      oldW > 1e-4 ? Math.max(0, Math.round(newBox.minTick + tx * newW)) : Math.max(0, Math.round(newMidTick));
    const nextVal =
      oldH > 1e-4
        ? clamp(newBox.minVal + ty * newH, minVal, maxVal)
        : clamp(newMidVal, minVal, maxVal);
    return {
      ...p,
      tick: nextTick,
      value: Math.round(nextVal * 10) / 10,
    };
  });

  updated.sort((a, b) => a.tick - b.tick);
  return updated;
}
