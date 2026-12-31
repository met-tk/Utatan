/**
 * Studio-grade real-time streaming multi-track Web Audio audition engine:
 * 1. Exact piecewise-linear Tempo Map (tick <-> seconds) for multi-tempo DAW projects.
 * 2. Deterministic fixed-boundary phrase chunking + 256-entry decoded AudioBuffer LRU cache:
 *    - First play starts after rendering ONLY the ~4-6s opening chunk (~0.2-0.5s).
 *    - Pause / Resume / Seek hits warm decoded buffers with <5ms instant playback (0 synthesis wait).
 *    - Background lookahead prefetch streams multi-minute songs seamlessly with zero 75s truncation.
 *    - Editing one phrase invalidates ONLY that chunk's hash; all untouched phrases stay cached.
 * 3. True multi-track simultaneous mixing with per-track live GainNode (real-time Mute/Solo/Volume)
 *    and soft master limiter so 4+ vocal harmony tracks never clip.
 * 4. 200ms lookahead Web Audio scheduler for piano / formant / hybrid modes & metronome.
 * 5. Zero-React-re-render 60fps playhead pub/sub bus driving PianoRoll overlay canvas directly.
 */
import type {
  AiRetakeRegion,
  AuditionMode,
  CurveChannelKey,
  CurvePoint,
  MetronomeTimbre,
  NoteItem,
  PhonemeTimingOverride,
  PitchControlPoint,
  TempoPoint,
  TimeSignaturePoint,
  TrackItem,
  TrackParams,
} from "../types";

function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

type JapaneseVowel = "a" | "i" | "u" | "e" | "o" | "n";

const VOWEL_FORMANTS: Record<JapaneseVowel, Array<[number, number, number]>> = {
  a: [
    [820, 7.5, 1.0],
    [1320, 9.0, 0.72],
    [2850, 12.0, 0.28],
  ],
  i: [
    [350, 8.5, 0.85],
    [2450, 11.0, 0.78],
    [3150, 13.0, 0.34],
  ],
  u: [
    [390, 8.5, 0.9],
    [1350, 9.5, 0.55],
    [2550, 12.0, 0.24],
  ],
  e: [
    [530, 8.0, 0.92],
    [2050, 10.5, 0.75],
    [2850, 12.5, 0.3],
  ],
  o: [
    [510, 8.0, 1.0],
    [960, 9.5, 0.68],
    [2650, 12.0, 0.22],
  ],
  n: [
    [310, 9.0, 0.75],
    [1150, 10.0, 0.35],
    [2350, 12.0, 0.14],
  ],
};

const ROW_A = new Set("あかさたなはまやらわがざだばぱぁゃアカサタナハマヤラワガザダバパァャ");
const ROW_I = new Set("いきしちにひみりぎじぢびぴぃゐイキシチニヒミリギジヂビピィヰ");
const ROW_U = new Set("うくすつぬふむゆるぐずづぶぷぅゅゔウクスツヌフムユルグズヅブプゥュヴ");
const ROW_E = new Set("えけせてねへめれげぜでべぺぇゑエケセテネヘメレゲゼデベペェヱ");
const ROW_O = new Set("おこそとのほもよろをごぞどぼぽぉょオコソトノホモヨロヲゴゾドボポォョ");

function detectVowelFromLyric(lyric: string, fallback: JapaneseVowel): JapaneseVowel {
  const clean = lyric.trim();
  if (!clean || clean === "-" || clean === "ー") return fallback;
  const last = clean[clean.length - 1];
  if (last === "ん" || last === "ン") return "n";
  if (ROW_A.has(last)) return "a";
  if (ROW_I.has(last)) return "i";
  if (ROW_U.has(last)) return "u";
  if (ROW_E.has(last)) return "e";
  if (ROW_O.has(last)) return "o";
  const low = clean.toLowerCase();
  if (low.endsWith("i")) return "i";
  if (low.endsWith("u")) return "u";
  if (low.endsWith("e")) return "e";
  if (low.endsWith("o")) return "o";
  if (low.endsWith("n")) return "n";
  return "a";
}

function hasConsonantAttack(lyric: string): boolean {
  const clean = lyric.trim();
  if (!clean || clean === "-" || clean === "ー") return false;
  const ch = clean[0];
  return !"あいうえおんぁぃぅぇぉアイウエオンァィゥェォaeiou".includes(ch.toLowerCase());
}

/** Exact piecewise-linear multi-tempo timeline converter (tick <-> seconds). */
export class TempoTimeline {
  private readonly segments: Array<{ tick: number; bpm: number; sec: number }> = [];
  public readonly tpb: number;
  public readonly sig: string;

  constructor(tempos: TempoPoint[], ticksPerBeat: number) {
    this.tpb = Math.max(1, Math.min(9600, Math.round(ticksPerBeat || 480)));
    const sorted = [...(tempos || [])].sort((a, b) => a.position - b.position);
    const cleaned: Array<{ tick: number; bpm: number }> = [];
    for (const tp of sorted) {
      const tick = Number.isFinite(tp.position) ? Math.max(0, Math.min(1e9, Math.round(tp.position))) : 0;
      const bpm = Number.isFinite(tp.bpm) ? Math.max(20, Math.min(400, tp.bpm)) : 120;
      if (cleaned.length > 0 && cleaned[cleaned.length - 1].tick === tick) {
        cleaned[cleaned.length - 1].bpm = bpm;
      } else {
        cleaned.push({ tick, bpm });
      }
    }
    if (cleaned.length === 0 || cleaned[0].tick > 0) {
      cleaned.unshift({ tick: 0, bpm: cleaned[0]?.bpm ?? 120 });
    }
    let accSec = 0;
    for (let i = 0; i < cleaned.length; i++) {
      if (i > 0) {
        const prev = cleaned[i - 1];
        accSec += ((cleaned[i].tick - prev.tick) * 60) / (prev.bpm * this.tpb);
      }
      this.segments.push({ tick: cleaned[i].tick, bpm: cleaned[i].bpm, sec: accSec });
    }
    this.sig = `${this.tpb}|${cleaned.map((c) => `${c.tick}:${c.bpm.toFixed(2)}`).join(",")}`;
  }

  public tickToSec(tick: number): number {
    if (tick <= 0) return 0;
    let lo = 0;
    let hi = this.segments.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.segments[mid].tick <= tick) lo = mid;
      else hi = mid - 1;
    }
    const seg = this.segments[lo];
    return seg.sec + ((tick - seg.tick) * 60) / (seg.bpm * this.tpb);
  }

  public secToTick(sec: number): number {
    if (sec <= 0) return 0;
    let lo = 0;
    let hi = this.segments.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.segments[mid].sec <= sec) lo = mid;
      else hi = mid - 1;
    }
    const seg = this.segments[lo];
    return seg.tick + ((sec - seg.sec) * seg.bpm * this.tpb) / 60;
  }
}

export type ChunkFetchResult = ArrayBuffer | { wav: ArrayBuffer; leadInSec?: number };

export interface PhraseChunk {
  trackId: string;
  voiceId: string | number;
  /** Notes sent to synthesis engine (may include 1-2 context overlap notes on >14s continuous runs). */
  notes: NoteItem[];
  /** Core owned note boundaries in ticks & seconds (for playback scheduling & trimming). */
  startTick: number;
  endTick: number;
  startSec: number;
  endSec: number;
  /** Song-time start of notes[0] (<= startSec when overlapLeft is true). */
  renderStartSec: number;
  overlapLeft: boolean;
  overlapRight: boolean;
  leadInSec: number;
  params: TrackParams | null;
  cacheKey: string;
}

const CURVE_CHANNEL_ORDER: readonly CurveChannelKey[] = [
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

const CURVE_CHANNEL_DEFAULTS: Record<CurveChannelKey, number> = {
  pitch_dev: 0,
  pitch_abs: 6000,
  vibrato_depth: 0,
  vibrato_rate: 5.5,
  expr: 1.0,
  dynamics: 0,
  tension: 0,
  breathiness: 0,
  voicing: 1.0,
  gender: 0,
  velocity: 1.0,
  growl: 0,
  timbre_morph: 0,
};

function fnv1aHash(str: string): string {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

function round3(v: number): number {
  return Math.round(v * 1000) / 1000;
}

function cleanSortedCurvePoints(raw: CurvePoint[] | undefined): CurvePoint[] {
  if (!Array.isArray(raw) || raw.length === 0) return [];
  const valid: CurvePoint[] = [];
  for (const pt of raw) {
    if (
      pt &&
      typeof pt.tick === "number" &&
      Number.isFinite(pt.tick) &&
      typeof pt.value === "number" &&
      Number.isFinite(pt.value)
    ) {
      valid.push({ tick: Math.max(0, Math.round(pt.tick)), value: pt.value });
    }
  }
  if (valid.length <= 1) return valid;
  let sorted = true;
  for (let i = 1; i < valid.length; i++) {
    if (valid[i].tick < valid[i - 1].tick) {
      sorted = false;
      break;
    }
  }
  if (!sorted) {
    valid.sort((a, b) => a.tick - b.tick);
  }
  const dedup: CurvePoint[] = [];
  for (const pt of valid) {
    if (dedup.length > 0 && dedup[dedup.length - 1].tick === pt.tick) {
      dedup[dedup.length - 1] = pt;
    } else {
      dedup.push(pt);
    }
  }
  return dedup;
}

function lerpCurveAt(a: CurvePoint, b: CurvePoint, tick: number): number {
  const span = b.tick - a.tick;
  if (span <= 0) return b.value;
  const t = Math.max(0, Math.min(1, (tick - a.tick) / span));
  return a.value + (b.value - a.value) * t;
}

function sliceFreehandCurveWindow(
  rawPoints: CurvePoint[] | undefined,
  winStart: number,
  winEnd: number,
  defaultVal: number,
  alwaysActive: boolean
): CurvePoint[] | null {
  const pts = cleanSortedCurvePoints(rawPoints);
  if (pts.length === 0) return null;

  let prev: CurvePoint | null = null;
  let next: CurvePoint | null = null;
  const interior: CurvePoint[] = [];

  for (const pt of pts) {
    if (pt.tick < winStart) {
      prev = pt;
    } else if (pt.tick > winEnd) {
      if (!next) next = pt;
      break;
    } else {
      interior.push(pt);
    }
  }

  const out: CurvePoint[] = [];

  if (prev && (interior.length > 0 || next)) {
    const rightRef = interior.length > 0 ? interior[0] : next!;
    if (rightRef.tick > winStart) {
      const vStart = lerpCurveAt(prev, rightRef, winStart);
      if (
        alwaysActive ||
        Math.abs(vStart - defaultVal) > 1e-4 ||
        (interior.length > 0 && Math.abs(prev.value - defaultVal) > 1e-4)
      ) {
        out.push({ tick: winStart, value: round3(vStart) });
      }
    }
  }

  for (const pt of interior) {
    if (out.length > 0 && out[out.length - 1].tick === pt.tick) {
      out[out.length - 1] = { tick: pt.tick, value: round3(pt.value) };
    } else {
      out.push({ tick: pt.tick, value: round3(pt.value) });
    }
  }

  if (next && (interior.length > 0 || prev)) {
    const leftRef = interior.length > 0 ? interior[interior.length - 1] : prev!;
    if (leftRef.tick < winEnd) {
      const vEnd = lerpCurveAt(leftRef, next, winEnd);
      if (
        alwaysActive ||
        Math.abs(vEnd - defaultVal) > 1e-4 ||
        (interior.length > 0 && Math.abs(next.value - defaultVal) > 1e-4)
      ) {
        if (out.length > 0 && out[out.length - 1].tick === winEnd) {
          out[out.length - 1] = { tick: winEnd, value: round3(vEnd) };
        } else {
          out.push({ tick: winEnd, value: round3(vEnd) });
        }
      }
    }
  }

  if (out.length === 0) return null;
  if (!alwaysActive && !out.some((p) => Math.abs(p.value - defaultVal) > 1e-4)) {
    return null;
  }
  return out;
}

function buildTrackParamsSignature(p: TrackParams, windowRange?: [number, number]): string {
  const parts: string[] = [
    `m:${p.pitch_mode}`,
    `s:${p.active_seed || 0}`,
    `sp:${p.morph_target_speaker ?? ""}`,
  ];
  if (windowRange) {
    parts.push(`w:${windowRange[0]}-${windowRange[1]}`);
  }
  if (p.pitch_points.length > 0) {
    parts.push(
      "pp:" +
        p.pitch_points
          .map((pt) => `${Math.round(pt.tick)},${pt.value.toFixed(2)},${pt.interp}`)
          .join("|")
    );
  }
  for (const ch of CURVE_CHANNEL_ORDER) {
    const pts = p.curves[ch];
    if (pts && pts.length > 0) {
      parts.push(
        `c:${ch}=${pts.map((pt) => `${Math.round(pt.tick)}:${pt.value.toFixed(3)}`).join(",")}`
      );
    }
  }
  const phKeys = Object.keys(p.phoneme_overrides).sort();
  if (phKeys.length > 0) {
    parts.push(
      "ph:" +
        phKeys
          .map((nid) => {
            const ov = p.phoneme_overrides[nid];
            return `${nid}:${ov.consonant_scale.toFixed(3)}:${ov.vowel_offset_ms.toFixed(1)}`;
          })
          .join("|")
    );
  }
  if (p.retake_regions.length > 0) {
    parts.push(
      "rt:" +
        p.retake_regions
          .map(
            (r) =>
              `${Math.round(r.start_tick)}-${Math.round(r.end_tick)}:${r.target}:${r.seed}:${Math.max(0, Math.round(r.take_index || 0))}`
          )
          .join("|")
    );
  }
  return fnv1aHash(parts.join("#"));
}

/** Check whether a track carries any non-neutral curve, pitch anchor, phoneme override, or retake edit. */
export function hasActiveTrackParams(rawParams: TrackParams | null | undefined): boolean {
  if (!rawParams) return false;
  if (typeof rawParams.active_seed === "number" && rawParams.active_seed > 0) return true;
  if (
    Array.isArray(rawParams.retake_regions) &&
    rawParams.retake_regions.some(
      (r) =>
        r &&
        typeof r.seed === "number" &&
        Number.isFinite(r.seed) &&
        r.seed >= 0 &&
        r.end_tick > r.start_tick
    )
  ) {
    return true;
  }
  const pitchMode = rawParams.pitch_mode === "absolute" ? "absolute" : "offset";
  if (Array.isArray(rawParams.pitch_points) && rawParams.pitch_points.length > 0) {
    if (pitchMode === "absolute" || rawParams.pitch_points.some((p) => Number.isFinite(p.value) && Math.abs(p.value) > 1e-4)) {
      return true;
    }
  }
  if (rawParams.curves && typeof rawParams.curves === "object") {
    for (const ch of CURVE_CHANNEL_ORDER) {
      const pts = rawParams.curves[ch];
      if (!Array.isArray(pts) || pts.length === 0) continue;
      if (ch === "pitch_abs") {
        if (pitchMode === "absolute") return true;
        continue;
      }
      const def = CURVE_CHANNEL_DEFAULTS[ch];
      if (pts.some((p) => p && Number.isFinite(p.value) && Math.abs(p.value - def) > 1e-4)) {
        return true;
      }
    }
  }
  if (rawParams.phoneme_overrides && typeof rawParams.phoneme_overrides === "object") {
    for (const ov of Object.values(rawParams.phoneme_overrides)) {
      if (
        ov &&
        ((Number.isFinite(ov.consonant_scale) && Math.abs(ov.consonant_scale - 1.0) > 1e-4) ||
          (Number.isFinite(ov.vowel_offset_ms) && Math.abs(ov.vowel_offset_ms) > 1e-3))
      ) {
        return true;
      }
    }
  }
  return false;
}

/**
 * Extract the exact sub-slice of TrackParams affecting [startTick - 480, endTick + 480]
 * and compute a stable short hash so editing phrase #3 invalidates ONLY phrase #3's audio cache.
 */
export function sliceTrackParamsForWindow(
  rawParams: TrackParams | null | undefined,
  startTick: number,
  endTick: number,
  noteIds: Set<string>
): { params: TrackParams | null; sig: string } {
  if (!rawParams) return { params: null, sig: "" };

  const winStart = Math.max(0, Math.floor(startTick) - 480);
  const winEnd = Math.ceil(endTick) + 480;
  const pitchMode: "offset" | "absolute" = rawParams.pitch_mode === "absolute" ? "absolute" : "offset";

  const pitchPoints: PitchControlPoint[] = [];
  if (Array.isArray(rawParams.pitch_points) && rawParams.pitch_points.length > 0) {
    const cleanedAll: PitchControlPoint[] = [];
    for (let idx = 0; idx < rawParams.pitch_points.length; idx++) {
      const pt = rawParams.pitch_points[idx];
      if (
        pt &&
        typeof pt.tick === "number" &&
        Number.isFinite(pt.tick) &&
        typeof pt.value === "number" &&
        Number.isFinite(pt.value)
      ) {
        const cleanId = typeof pt.id === "string" && pt.id.trim() ? pt.id.trim() : `pt_${idx}`;
        cleanedAll.push({
          id: cleanId,
          tick: Math.max(0, Math.round(pt.tick)),
          value: round3(pt.value),
          interp: pt.interp === "linear" || pt.interp === "ease" ? pt.interp : "pchip",
        });
      }
    }
    cleanedAll.sort((a, b) => a.tick - b.tick);

    const leftOutside: PitchControlPoint[] = [];
    const inside: PitchControlPoint[] = [];
    const rightOutside: PitchControlPoint[] = [];
    for (const pt of cleanedAll) {
      if (pt.tick < winStart) {
        leftOutside.push(pt);
      } else if (pt.tick > winEnd) {
        rightOutside.push(pt);
      } else {
        inside.push(pt);
      }
    }

    // Keep up to 2 nearest outside anchors on each side whenever inside points exist
    // OR a spline segment spans across [winStart, winEnd] (both sides present) so PCHIP
    // endpoint derivatives & boundary transitions match full-track evaluation exactly.
    const spansWindow = leftOutside.length > 0 && rightOutside.length > 0;
    if (inside.length > 0 || spansWindow) {
      const leftAnchors = leftOutside.slice(-2);
      const rightAnchors = rightOutside.slice(0, 2);
      pitchPoints.push(...leftAnchors, ...inside, ...rightAnchors);
    }
  }
  const hasPitchPoints =
    pitchMode === "absolute"
      ? pitchPoints.length > 0
      : pitchPoints.some((p) => Math.abs(p.value) > 1e-4);

  const slicedCurves: Partial<Record<CurveChannelKey, CurvePoint[]>> = {};
  let activeCurveCount = 0;
  if (rawParams.curves && typeof rawParams.curves === "object") {
    for (const ch of CURVE_CHANNEL_ORDER) {
      if (ch === "pitch_abs" && pitchMode !== "absolute") continue;
      const alwaysActive = ch === "pitch_abs" && pitchMode === "absolute";
      const sliced = sliceFreehandCurveWindow(
        rawParams.curves[ch],
        winStart,
        winEnd,
        CURVE_CHANNEL_DEFAULTS[ch],
        alwaysActive
      );
      if (sliced && sliced.length > 0) {
        slicedCurves[ch] = sliced;
        activeCurveCount++;
      }
    }
  }

  const slicedPhonemeOverrides: Record<string, PhonemeTimingOverride> = {};
  let phonemeOverrideCount = 0;
  if (rawParams.phoneme_overrides && typeof rawParams.phoneme_overrides === "object") {
    for (const [nid, ov] of Object.entries(rawParams.phoneme_overrides)) {
      if (!ov || !noteIds.has(nid)) continue;
      const cScale = Number.isFinite(ov.consonant_scale) ? ov.consonant_scale : 1.0;
      const vOff = Number.isFinite(ov.vowel_offset_ms) ? ov.vowel_offset_ms : 0.0;
      if (Math.abs(cScale - 1.0) > 1e-4 || Math.abs(vOff) > 1e-3) {
        slicedPhonemeOverrides[nid] = {
          note_id: nid,
          consonant_scale: round3(cScale),
          vowel_offset_ms: round3(vOff),
        };
        phonemeOverrideCount++;
      }
    }
  }

  const slicedRetakes: AiRetakeRegion[] = [];
  if (Array.isArray(rawParams.retake_regions)) {
    for (let idx = 0; idx < rawParams.retake_regions.length; idx++) {
      const r = rawParams.retake_regions[idx];
      if (
        r &&
        Number.isFinite(r.start_tick) &&
        Number.isFinite(r.end_tick) &&
        r.end_tick > r.start_tick &&
        r.end_tick > winStart &&
        r.start_tick < winEnd &&
        typeof r.seed === "number" &&
        Number.isFinite(r.seed) &&
        r.seed >= 0
      ) {
        const cleanId = typeof r.id === "string" && r.id.trim() ? r.id.trim() : `rt_${idx}`;
        slicedRetakes.push({
          id: cleanId,
          start_tick: Math.max(0, Math.round(r.start_tick)),
          end_tick: Math.max(0, Math.round(r.end_tick)),
          target: r.target === "variance" || r.target === "both" ? r.target : "pitch",
          seed: Math.round(r.seed),
          take_index: Math.max(0, Math.round(r.take_index || 0)),
        });
      }
    }
    slicedRetakes.sort((a, b) => a.start_tick - b.start_tick || a.end_tick - b.end_tick);
  }

  const activeSeed =
    typeof rawParams.active_seed === "number" &&
    Number.isFinite(rawParams.active_seed) &&
    rawParams.active_seed > 0
      ? Math.round(rawParams.active_seed)
      : 0;

  if (
    !hasPitchPoints &&
    activeCurveCount === 0 &&
    phonemeOverrideCount === 0 &&
    slicedRetakes.length === 0 &&
    activeSeed === 0
  ) {
    return { params: null, sig: "" };
  }

  const morphSpeaker = slicedCurves.timbre_morph
    ? (rawParams.morph_target_speaker ?? null)
    : null;

  const sliced: TrackParams = {
    pitch_mode: pitchMode,
    pitch_points: hasPitchPoints ? pitchPoints : [],
    curves: slicedCurves,
    morph_target_speaker: morphSpeaker,
    phoneme_overrides: slicedPhonemeOverrides,
    retake_regions: slicedRetakes,
    active_seed: activeSeed,
  };

  return {
    params: sliced,
    sig: buildTrackParamsSignature(sliced, [winStart, winEnd]),
  };
}

/**
 * Extract local expression curves around a single note, remapping ticks onto [0, previewLengthTicks]
 * so auditioning a note with growl / tension / gender / vibrato / pitch_dev reflects its exact timbre.
 */
export function extractNotePreviewParams(
  rawParams: TrackParams | null | undefined,
  note: NoteItem,
  previewLengthTicks = 960
): { params: TrackParams | null; sig: string } {
  if (!rawParams || note.length <= 0) return { params: null, sig: "" };

  const nStart = Math.max(0, Math.round(note.start_pos));
  const nLen = Math.max(1, Math.round(note.length));
  const nEnd = nStart + nLen;
  const scale = previewLengthTicks / nLen;
  const remapTick = (tick: number): number =>
    Math.max(0, Math.min(previewLengthTicks, Math.round((tick - nStart) * scale)));

  const slicedCurves: Partial<Record<CurveChannelKey, CurvePoint[]>> = {};
  let activeCurveCount = 0;
  if (rawParams.curves && typeof rawParams.curves === "object") {
    for (const ch of CURVE_CHANNEL_ORDER) {
      if (ch === "pitch_abs") continue;
      const sliced = sliceFreehandCurveWindow(
        rawParams.curves[ch],
        nStart,
        nEnd,
        CURVE_CHANNEL_DEFAULTS[ch],
        false
      );
      if (sliced && sliced.length > 0) {
        const remapped: CurvePoint[] = [];
        for (const pt of sliced) {
          const rt = remapTick(pt.tick);
          if (remapped.length > 0 && remapped[remapped.length - 1].tick === rt) {
            remapped[remapped.length - 1] = { tick: rt, value: pt.value };
          } else {
            remapped.push({ tick: rt, value: pt.value });
          }
        }
        slicedCurves[ch] = remapped;
        activeCurveCount++;
      }
    }
  }

  const pitchPoints: PitchControlPoint[] = [];
  if (rawParams.pitch_mode !== "absolute" && Array.isArray(rawParams.pitch_points)) {
    for (let idx = 0; idx < rawParams.pitch_points.length; idx++) {
      const pt = rawParams.pitch_points[idx];
      if (
        pt &&
        Number.isFinite(pt.tick) &&
        Number.isFinite(pt.value) &&
        pt.tick >= nStart &&
        pt.tick <= nEnd
      ) {
        const cleanId = typeof pt.id === "string" && pt.id.trim() ? pt.id.trim() : `pt_${idx}`;
        pitchPoints.push({
          id: cleanId,
          tick: remapTick(pt.tick),
          value: round3(pt.value),
          interp: pt.interp === "linear" || pt.interp === "ease" ? pt.interp : "pchip",
        });
      }
    }
    pitchPoints.sort((a, b) => a.tick - b.tick);
  }
  const hasPitchPoints = pitchPoints.some((p) => Math.abs(p.value) > 1e-4);

  const phonemeOverrides: Record<string, PhonemeTimingOverride> = {};
  const rawOv = rawParams.phoneme_overrides?.[note.id];
  let hasPhonemeOverride = false;
  if (rawOv) {
    const cScale = Number.isFinite(rawOv.consonant_scale) ? rawOv.consonant_scale : 1.0;
    const vOff = Number.isFinite(rawOv.vowel_offset_ms) ? rawOv.vowel_offset_ms : 0.0;
    if (Math.abs(cScale - 1.0) > 1e-4 || Math.abs(vOff) > 1e-3) {
      phonemeOverrides[note.id] = {
        note_id: note.id,
        consonant_scale: round3(cScale),
        vowel_offset_ms: round3(vOff),
      };
      hasPhonemeOverride = true;
    }
  }

  if (!hasPitchPoints && activeCurveCount === 0 && !hasPhonemeOverride) {
    return { params: null, sig: "" };
  }

  const previewParams: TrackParams = {
    pitch_mode: "offset",
    pitch_points: hasPitchPoints ? pitchPoints : [],
    curves: slicedCurves,
    morph_target_speaker: slicedCurves.timbre_morph
      ? (rawParams.morph_target_speaker ?? null)
      : null,
    phoneme_overrides: phonemeOverrides,
    retake_regions: [],
    active_seed: 0,
  };

  return {
    params: previewParams,
    sig: buildTrackParamsSignature(previewParams),
  };
}

/**
 * Split a track's notes into deterministic musical phrase chunks aligned to real rests.
 * - Never hard-chops connected legato syllables (gap < 80ms) into separate SP-wrapped chunks,
 *   preserving natural OpenUtau DiffSinger vowel-to-vowel coarticulation (e.g. na -> i).
 * - If an uninterrupted legato passage exceeds 14s (or 48 notes), splits with 2-note
 *   context-overlap on both sides and trims/crossfades cleanly over 15ms so boundary
 *   coarticulation remains seamless.
 */
function buildTrackPhraseChunks(
  track: TrackItem,
  timeline: TempoTimeline,
  mode: "ai" | "utau",
  voiceId: string | number,
  leadInSec: number
): PhraseChunk[] {
  const active = track.notes
    .filter((n) => !n.is_skipped && n.length > 0)
    .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
  if (active.length === 0) return [];

  const MIN_REST_GAP_SEC = 0.08;
  const DEFINITE_REST_SEC = 0.34;
  const MAX_CONT_SPAN_SEC = 14.0;
  const MAX_CONT_NOTES = 48;
  const CONTEXT_OVERLAP_NOTES = 2;

  interface RawGroup {
    startIdx: number;
    endIdx: number; // exclusive
    overlapLeft: boolean;
    overlapRight: boolean;
  }

  const groups: RawGroup[] = [];
  let curStartIdx = 0;
  let curStartSec = timeline.tickToSec(active[0].start_pos);
  let prevEndSec = timeline.tickToSec(active[0].start_pos + active[0].length);
  let curOverlapLeft = false;

  for (let i = 1; i < active.length; i++) {
    const n = active[i];
    const nStartSec = timeline.tickToSec(n.start_pos);
    const nEndSec = timeline.tickToSec(n.start_pos + n.length);
    const gapSec = nStartSec - prevEndSec;
    const spanSec = nEndSec - curStartSec;
    const curCount = i - curStartIdx;

    const splitAtRest =
      gapSec >= DEFINITE_REST_SEC ||
      (gapSec >= MIN_REST_GAP_SEC && (spanSec >= 2.2 || curCount >= 8));
    const forcedOverlapSplit =
      !splitAtRest && (spanSec >= MAX_CONT_SPAN_SEC || curCount >= MAX_CONT_NOTES);

    if (splitAtRest || forcedOverlapSplit) {
      groups.push({
        startIdx: curStartIdx,
        endIdx: i,
        overlapLeft: curOverlapLeft,
        overlapRight: forcedOverlapSplit,
      });
      curStartIdx = i;
      curStartSec = nStartSec;
      curOverlapLeft = forcedOverlapSplit;
    }
    prevEndSec = Math.max(prevEndSec, nEndSec);
  }
  groups.push({
    startIdx: curStartIdx,
    endIdx: active.length,
    overlapLeft: curOverlapLeft,
    overlapRight: false,
  });

  const slotLangById = new Map<string, string>();
  for (const sl of track.slots || []) {
    if (sl.lyric_language) slotLangById.set(sl.id, sl.lyric_language);
  }

  return groups.map((grp) => {
    const coreNotes = active.slice(grp.startIdx, grp.endIdx);
    const renderStartIdx = grp.overlapLeft
      ? Math.max(0, grp.startIdx - CONTEXT_OVERLAP_NOTES)
      : grp.startIdx;
    const renderEndIdx = grp.overlapRight
      ? Math.min(active.length, grp.endIdx + CONTEXT_OVERLAP_NOTES)
      : grp.endIdx;
    const renderNotes = active.slice(renderStartIdx, renderEndIdx);

    const coreFirst = coreNotes[0];
    const coreEndTick = coreNotes.reduce(
      (m, x) => Math.max(m, x.start_pos + x.length),
      coreFirst.start_pos + coreFirst.length
    );
    const renderFirst = renderNotes[0];
    const renderEndTick = renderNotes.reduce(
      (m, x) => Math.max(m, x.start_pos + x.length),
      renderFirst.start_pos + renderFirst.length
    );

    const startSec = timeline.tickToSec(coreFirst.start_pos);
    const endSec = timeline.tickToSec(coreEndTick);
    const renderStartSec = timeline.tickToSec(renderFirst.start_pos);

    const chunkNoteIds = new Set(renderNotes.map((x) => x.id));
    const { params: chunkParams, sig: paramsSig } = sliceTrackParamsForWindow(
      track.params,
      renderFirst.start_pos,
      renderEndTick,
      chunkNoteIds
    );
    const bodySig = renderNotes
      .map((x) => {
        const effLyric = (x.custom_lyric || x.lyric || "").trim();
        const effPhoneme = (x.custom_phoneme || x.phoneme || "").trim();
        const effLang =
          x.lyric_language ||
          (x.slot_id ? slotLangById.get(x.slot_id) : "") ||
          track.lyric_language ||
          "";
        return `${x.start_pos},${x.length},${x.key_number}|${effLyric}|${effPhoneme}|${effLang}|${x.is_slur ? 1 : 0}`;
      })
      .join(";");
    const ovTag = grp.overlapLeft || grp.overlapRight
      ? `:ov:${coreFirst.start_pos}-${coreEndTick}:${grp.overlapLeft ? 1 : 0}${grp.overlapRight ? 1 : 0}`
      : "";
    const paramsSuffix = paramsSig ? `:p:${paramsSig}` : "";
    const cacheKey = `${mode}:${voiceId}:${fnv1aHash(timeline.sig)}:${fnv1aHash(bodySig)}:${renderNotes.length}${ovTag}${paramsSuffix}`;
    return {
      trackId: track.id,
      voiceId,
      notes: renderNotes,
      startTick: coreFirst.start_pos,
      endTick: coreEndTick,
      startSec,
      endSec,
      renderStartSec,
      overlapLeft: grp.overlapLeft,
      overlapRight: grp.overlapRight,
      leadInSec,
      params: chunkParams,
      cacheKey,
    };
  });
}

export interface BackingAudioMeta {
  name: string;
  durationSec: number;
  peaks: Float32Array;
  peaksPerSec: number;
}

export interface SustainedPreviewParams {
  midi: number;
  velocityNorm?: number;
  mode: AuditionMode;
  lyric: string;
  rendered?: {
    cacheKey: string;
    groupKey: string;
    midi: number;
    fetchWav: (signal?: AbortSignal) => Promise<ArrayBuffer>;
    trimStartSec?: number;
    maxOneShotSec?: number;
  };
}

export interface PreviewPrewarmItem {
  cacheKey: string;
  groupKey: string;
  midi: number;
  trimStartSec?: number;
  fetchWav: (signal: AbortSignal) => Promise<ArrayBuffer>;
}

export interface MultiTrackPlaybackParams {
  tracks: TrackItem[];
  tempos: TempoPoint[];
  timeSignatures?: TimeSignaturePoint[];
  ticksPerBeat: number;
  fromTick: number;
  playRange?: { start: number; end: number } | null;
  loop: boolean;
  metronome: boolean;
  mode: AuditionMode;
  defaultAiSingerId: number;
  aiLeadInSec: number;
  utauVoicebankId?: string | null;
  backingVolume: number;
  backingOffsetMs?: number;
  backingMuted?: boolean;
  fetchAiChunk?: (
    singerId: number,
    notes: NoteItem[],
    signal: AbortSignal,
    params?: TrackParams | null
  ) => Promise<ChunkFetchResult>;
  fetchUtauChunk?: (
    voicebankId: string,
    notes: NoteItem[],
    signal: AbortSignal,
    params?: TrackParams | null
  ) => Promise<ChunkFetchResult>;
  onBufferingChange?: (buffering: boolean) => void;
  onStop?: (finalTick: number) => void;
  onEnded: (resetTick: number) => void;
}

export interface RenderedPreviewParams {
  cacheKey: string;
  groupKey?: string;
  midi?: number;
  fetchWav: (signal?: AbortSignal) => Promise<ArrayBuffer>;
  trimStartSec?: number;
  maxDurationSec?: number;
  velocityNorm?: number;
  fallbackMidi: number;
  fallbackLyric: string;
}

type PlayheadListener = (tick: number, playing: boolean) => void;

const MAX_PREVIEW_CACHE = 128;
const MAX_CHUNK_CACHE = 256;
const LOOKAHEAD_INTERVAL_MS = 50;
const LOOKAHEAD_WINDOW_SEC = 0.28;
const BACKING_PEAKS_PER_SEC = 200;

interface PreviewCacheEntry {
  buffer: AudioBuffer;
  groupKey?: string;
  midi?: number;
  trimStartSec: number;
  isAnchor?: boolean;
}

interface ChunkCacheEntry {
  buffer: AudioBuffer;
  leadInSec: number;
}

const FADE_CURVE_SAMPLES = 32;
const FADE_IN_CURVE = new Float32Array(FADE_CURVE_SAMPLES);
const FADE_OUT_CURVE = new Float32Array(FADE_CURVE_SAMPLES);
for (let i = 0; i < FADE_CURVE_SAMPLES; i++) {
  const t = i / (FADE_CURVE_SAMPLES - 1);
  FADE_IN_CURVE[i] = Math.sin(t * Math.PI * 0.5);
  FADE_OUT_CURVE[i] = Math.cos(t * Math.PI * 0.5);
}
FADE_IN_CURVE[0] = 0;
FADE_IN_CURVE[FADE_CURVE_SAMPLES - 1] = 1;
FADE_OUT_CURVE[0] = 1;
FADE_OUT_CURVE[FADE_CURVE_SAMPLES - 1] = 0;

const OVERLAP_XFADE_SEC = 0.015;
const CHUNK_PEAK_GAIN = 1.45;
const CHUNK_FADE_IN_CURVE = new Float32Array(FADE_CURVE_SAMPLES);
const CHUNK_FADE_OUT_CURVE = new Float32Array(FADE_CURVE_SAMPLES);
for (let i = 0; i < FADE_CURVE_SAMPLES; i++) {
  const t = i / (FADE_CURVE_SAMPLES - 1);
  CHUNK_FADE_IN_CURVE[i] = Math.sin(t * Math.PI * 0.5) * CHUNK_PEAK_GAIN;
  CHUNK_FADE_OUT_CURVE[i] = Math.cos(t * Math.PI * 0.5) * CHUNK_PEAK_GAIN;
}
CHUNK_FADE_IN_CURVE[0] = 0;
CHUNK_FADE_IN_CURVE[FADE_CURVE_SAMPLES - 1] = CHUNK_PEAK_GAIN;
CHUNK_FADE_OUT_CURVE[0] = CHUNK_PEAK_GAIN;
CHUNK_FADE_OUT_CURVE[FADE_CURVE_SAMPLES - 1] = 0;

interface SustainedSynthRig {
  masterGain: GainNode;
  sources: AudioScheduledSourceNode[];
  allNodes: AudioNode[];
  pitchTargets: Array<{ param: AudioParam; multiplier: number }>;
  vibGain?: GainNode;
  filterParam?: AudioParam;
  filterRatio?: number;
  startedAt: number;
  kind: "piano" | "vocal" | "hybrid" | "bed";
  vowel: JapaneseVowel;
  released: boolean;
}

interface SustainedLoopRig {
  masterGain: GainNode;
  activeSources: Set<AudioBufferSourceNode>;
  activeNodes: Set<AudioNode>;
  timerId: number | null;
  startedAt: number;
  released: boolean;
}

export class StudioAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private masterLimiter: DynamicsCompressorNode | null = null;
  private noiseBuffer: AudioBuffer | null = null;
  private backingBuffer: AudioBuffer | null = null;
  private backingName: string | null = null;
  private backingMeta: BackingAudioMeta | null = null;
  private backingSource: AudioBufferSourceNode | null = null;
  private backingGain: GainNode | null = null;
  private backingCleanupEntries: Set<{ timerId: number; cleanup: () => void }> = new Set();
  private liveBackingMix: { volume: number; muted: boolean } | null = null;
  private activeBackingOffsetMs = 0;
  private backingSyncedOffsetMs: number | null = null;
  private activePlayRange: { start: number; end: number } | null = null;
  private activeEndSec = 0;
  private activeStartSec = 0;

  private rafId: number | null = null;
  private lookaheadTimer: number | null = null;
  private scheduledNodes: AudioNode[] = [];
  private trackGains: Map<string, GainNode> = new Map();
  private previewNodes: AudioNode[] = [];
  private previewCache: Map<string, PreviewCacheEntry> = new Map();
  private chunkCache: Map<string, ChunkCacheEntry> = new Map();
  private inFlightChunks: Map<string, { promise: Promise<ChunkCacheEntry | null>; signal: AbortSignal }> = new Map();

  private playheadListeners: Set<PlayheadListener> = new Set();
  private playbackAbort: AbortController | null = null;
  private prewarmAbort: AbortController | null = null;
  private previewPrewarmSeq = 0;
  private previewPrewarmQueueCancelled = false;
  private previewPrewarmAbort: AbortController | null = null;
  private previewInFlightByGroup: Map<string, Promise<PreviewCacheEntry | null>> = new Map();
  private playSeq = 0;
  private previewSeq = 0;
  private sustainSeq = 0;
  private sustainActive = false;
  private sustainStartedAtMs = 0;
  private sustainPlayedRendered = false;
  private sustainReleaseOneShotSeq: number | null = null;
  private sustainTailRig: SustainedLoopRig | null = null;
  private sustainTailTimer: number | null = null;
  private sustainMidi: number | null = null;
  private sustainMode: AuditionMode | null = null;
  private sustainLyric = "";
  private sustainCacheKey: string | null = null;
  private sustainSynthRig: SustainedSynthRig | null = null;
  private sustainLoopRig: SustainedLoopRig | null = null;
  private sustainFetchTimer: number | null = null;
  private sustainCleanupTimers: Set<number> = new Set();
  private backingLoadSeq = 0;
  private isPlaying = false;
  private currentTick = 0;
  private activeTimeline: TempoTimeline | null = null;
  private startAudioTime = 0;
  private startSec = 0;
  private activePlaybackParams: MultiTrackPlaybackParams | null = null;
  private activeRenderMode: "ai" | "utau" | null = null;
  private activeLeadInSec = 0;
  private activeScheduledChunks: Map<
    string,
    {
      trackId: string;
      cacheKey: string;
      startSec: number;
      endSec: number;
      src: AudioBufferSourceNode;
      env: GainNode;
    }
  > = new Map();
  private activeTrackChunkKeys: Map<string, Set<string>> = new Map();

  private ensureContext(resumeIfSuspended = true): AudioContext {
    if (!this.ctx) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx();
      this.masterLimiter = this.ctx.createDynamicsCompressor();
      this.masterLimiter.threshold.value = -4.0;
      this.masterLimiter.knee.value = 12.0;
      this.masterLimiter.ratio.value = 6.0;
      this.masterLimiter.attack.value = 0.004;
      this.masterLimiter.release.value = 0.12;

      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = 0.34;

      this.masterLimiter.connect(this.masterGain);
      this.masterGain.connect(this.ctx.destination);
    }
    if (resumeIfSuspended && this.ctx.state === "suspended") {
      void this.ctx.resume().catch(() => {});
    }
    if (!this.noiseBuffer && this.ctx) {
      const len = Math.floor(this.ctx.sampleRate * 0.06);
      const buf = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < len; i++) {
        ch[i] = (Math.random() * 2 - 1) * (1 - i / len);
      }
      this.noiseBuffer = buf;
    }
    return this.ctx;
  }

  private getBusInput(): AudioNode {
    this.ensureContext();
    return this.masterLimiter ?? this.masterGain!;
  }

  public subscribePlayhead(listener: PlayheadListener): () => void {
    this.playheadListeners.add(listener);
    return () => {
      this.playheadListeners.delete(listener);
    };
  }

  private emitPlayhead(tick: number, playing: boolean): void {
    this.currentTick = tick;
    for (const cb of this.playheadListeners) {
      cb(tick, playing);
    }
  }

  public getCurrentTick(): number {
    return this.currentTick;
  }

  public setCurrentTick(tick: number): void {
    this.emitPlayhead(Math.max(0, tick), this.isPlaying);
  }

  public isCurrentlyPlaying(): boolean {
    return this.isPlaying;
  }

  /** Live Mute / Solo / Volume mixer update with 15ms click-free ramp even while playing (silences deleted tracks). */
  public updateTrackMix(tracks: TrackItem[]): void {
    if (!this.ctx || this.trackGains.size === 0) return;
    const singingTracks = tracks.filter((t) => t.track_type !== "instrumental");
    const byId = new Map(singingTracks.map((t) => [t.id, t]));
    const hasSolo = singingTracks.some((t) => t.solo);
    const activeCount = Math.max(1, singingTracks.filter((t) => (hasSolo ? t.solo : !t.muted)).length);
    const norm = activeCount > 1 ? 1 / Math.sqrt(activeCount) : 1.0;
    const now = this.ctx.currentTime;
    for (const [trackId, g] of this.trackGains.entries()) {
      const trk = byId.get(trackId);
      if (!trk) {
        // Track was deleted mid-playback: smoothly silence orphan GainNode
        g.gain.setTargetAtTime(0.0, now, 0.015);
        continue;
      }
      const audible = hasSolo ? trk.solo : !trk.muted;
      const rawVol = typeof trk.volume === "number" && Number.isFinite(trk.volume) ? trk.volume : 1.0;
      const vol = Math.max(0, Math.min(2, rawVol));
      const target = audible ? vol * norm : 0.0;
      g.gain.setTargetAtTime(target, now, 0.015);
    }
  }

  private computeBackingMeta(name: string, buf: AudioBuffer): BackingAudioMeta {
    const peaksPerSec = BACKING_PEAKS_PER_SEC;
    const durationSec = Number.isFinite(buf.duration) ? Math.max(0, buf.duration) : 0;
    const totalBins = Math.max(1, Math.ceil(durationSec * peaksPerSec));
    const peaks = new Float32Array(totalBins);
    const totalSamples = buf.length;
    if (totalSamples > 0 && buf.numberOfChannels > 0) {
      const samplesPerBin = buf.sampleRate / peaksPerSec;
      for (let ch = 0; ch < buf.numberOfChannels; ch++) {
        const data = buf.getChannelData(ch);
        for (let bin = 0; bin < totalBins; bin++) {
          const start = Math.floor(bin * samplesPerBin);
          if (start >= totalSamples) break;
          const end = Math.min(totalSamples, Math.max(start + 1, Math.floor((bin + 1) * samplesPerBin)));
          let maxAbs = peaks[bin];
          for (let i = start; i < end; i++) {
            const v = Math.abs(data[i]);
            if (v > maxAbs) maxAbs = v;
          }
          peaks[bin] = maxAbs > 1 ? 1 : maxAbs;
        }
      }
    }
    return { name, durationSec, peaks, peaksPerSec };
  }

  private computeBackingGainValue(volume: number, muted: boolean): number {
    if (muted) return 0.0;
    const safeVol = Number.isFinite(volume) ? Math.max(0, Math.min(2, volume)) : 0.0;
    return safeVol * 1.4;
  }

  private clampBackingOffsetMs(offsetMs: number | undefined): number {
    return typeof offsetMs === "number" && Number.isFinite(offsetMs)
      ? Math.max(-600000, Math.min(600000, Math.round(offsetMs)))
      : 0;
  }

  private removeScheduledNode(node: AudioNode): void {
    const idx = this.scheduledNodes.indexOf(node);
    if (idx >= 0) this.scheduledNodes.splice(idx, 1);
  }

  private flushBackingCleanupTimers(): void {
    for (const entry of this.backingCleanupEntries) {
      window.clearTimeout(entry.timerId);
      entry.cleanup();
    }
    this.backingCleanupEntries.clear();
  }

  private detachBackingSource(fadeSec: number): void {
    const oldSrc = this.backingSource;
    const oldGain = this.backingGain;
    this.backingSource = null;
    this.backingGain = null;
    if (!oldSrc && !oldGain) return;

    if (oldSrc) {
      oldSrc.onended = null;
      this.removeScheduledNode(oldSrc);
    }
    if (oldGain) {
      this.removeScheduledNode(oldGain);
    }

    const cleanup = () => {
      if (oldSrc) {
        try {
          oldSrc.stop();
        } catch {
          // Already stopped
        }
        try {
          oldSrc.disconnect();
        } catch {
          // Already disconnected
        }
      }
      if (oldGain) {
        try {
          oldGain.disconnect();
        } catch {
          // Already disconnected
        }
      }
    };

    if (fadeSec > 0 && this.ctx) {
      const now = this.ctx.currentTime;
      if (oldGain) {
        this.rampGainToZero(oldGain.gain, now, fadeSec);
      }
      if (oldSrc) {
        try {
          oldSrc.stop(now + fadeSec + 0.005);
        } catch {
          // Already stopped or unstarted
        }
      }
      const entry = { timerId: 0, cleanup };
      const delayMs = Math.max(25, Math.ceil((fadeSec + 0.013) * 1000));
      entry.timerId = window.setTimeout(() => {
        this.backingCleanupEntries.delete(entry);
        cleanup();
      }, delayMs);
      this.backingCleanupEntries.add(entry);
    } else {
      cleanup();
    }
  }

  private startBackingSegmentAt(
    ctx: AudioContext,
    bus: AudioNode,
    atAudioTime: number,
    songSec: number,
    offsetMs: number,
    endSec: number,
    fadeInSec: number
  ): void {
    this.backingSource = null;
    this.backingGain = null;
    if (!this.backingBuffer) return;

    const backingOriginSec = offsetMs / 1000;
    const samplePos = songSec - backingOriginSec;
    const remainingPlaySec = Math.max(0, endSec - songSec);

    let startWhen: number | null = null;
    let bufferOffset = 0;
    let playLen = 0;
    let applyFadeIn = false;

    if (samplePos >= 0) {
      if (samplePos < this.backingBuffer.duration && remainingPlaySec > 0.01) {
        startWhen = atAudioTime;
        bufferOffset = samplePos;
        playLen = Math.min(remainingPlaySec, this.backingBuffer.duration - samplePos);
        applyFadeIn = fadeInSec > 0;
      }
    } else {
      const delaySec = -samplePos;
      const remainingWindow = remainingPlaySec - delaySec;
      if (remainingWindow > 0.01) {
        startWhen = atAudioTime + delaySec;
        bufferOffset = 0;
        playLen = Math.min(remainingWindow, this.backingBuffer.duration);
      }
    }

    if (startWhen === null || playLen <= 0.005) return;

    const bSrc = ctx.createBufferSource();
    bSrc.buffer = this.backingBuffer;
    const bGain = ctx.createGain();
    const mix = this.liveBackingMix ?? { volume: 1.0, muted: false };
    const targetGain = this.computeBackingGainValue(mix.volume, mix.muted);
    const now = ctx.currentTime;

    if (applyFadeIn && targetGain > 0.0001) {
      const rampDur = Math.min(fadeInSec, playLen);
      bGain.gain.setValueAtTime(0.0001, now);
      if (startWhen > now) {
        bGain.gain.setValueAtTime(0.0001, startWhen);
      }
      bGain.gain.linearRampToValueAtTime(targetGain, startWhen + rampDur);
    } else {
      bGain.gain.setValueAtTime(targetGain, now);
    }

    bSrc.connect(bGain);
    bGain.connect(bus);
    bSrc.start(startWhen, bufferOffset, playLen);

    this.backingSource = bSrc;
    this.backingGain = bGain;
    this.scheduledNodes.push(bSrc, bGain);

    bSrc.onended = () => {
      if (this.backingSource === bSrc) {
        this.backingSource = null;
      }
      if (this.backingGain === bGain) {
        this.backingGain = null;
      }
      this.removeScheduledNode(bSrc);
      this.removeScheduledNode(bGain);
      try {
        bSrc.disconnect();
        bGain.disconnect();
      } catch {
        // Already disconnected
      }
    };
  }

  public async loadBackingAudio(file: File): Promise<string> {
    const loadSeq = ++this.backingLoadSeq;
    const ctx = this.ensureContext();
    const arr = await file.arrayBuffer();
    if (this.backingLoadSeq !== loadSeq) return this.backingName ?? file.name;
    const decoded = await ctx.decodeAudioData(arr.slice(0));
    if (this.backingLoadSeq !== loadSeq) return this.backingName ?? file.name;
    this.backingBuffer = decoded;
    this.backingName = file.name;
    this.backingMeta = this.computeBackingMeta(file.name, decoded);
    this.backingSyncedOffsetMs = null;
    return file.name;
  }

  public clearBackingAudio(): void {
    this.backingLoadSeq++;
    this.backingBuffer = null;
    this.backingName = null;
    this.backingMeta = null;
    this.backingSyncedOffsetMs = null;
    this.flushBackingCleanupTimers();
    this.detachBackingSource(this.isPlaying && this.ctx ? 0.012 : 0);
  }

  public getBackingName(): string | null {
    return this.backingName;
  }

  public getBackingMeta(): BackingAudioMeta | null {
    return this.backingMeta;
  }

  /** Live click-free backing track volume / mute control during playback. */
  public setBackingMix(volume: number, muted: boolean): void {
    this.liveBackingMix = { volume, muted };
    if (!this.ctx || !this.backingGain) return;
    const now = this.ctx.currentTime;
    const target = this.computeBackingGainValue(volume, muted);
    const param = this.backingGain.gain;
    const extParam = param as AudioParam & {
      cancelAndHoldAtTime?: (cancelTime: number) => AudioParam;
    };
    try {
      if (typeof extParam.cancelAndHoldAtTime === "function") {
        extParam.cancelAndHoldAtTime(now);
      } else {
        param.cancelScheduledValues(now);
        param.setValueAtTime(param.value, now);
      }
    } catch {
      // Ignore AudioParam edge cases
    }
    param.setTargetAtTime(target, now, 0.015);
  }

  /** Seamlessly resync backing track audio to the live playhead while playing. */
  public updateBackingOffset(offsetMs: number): void {
    const safeMs = this.clampBackingOffsetMs(offsetMs);
    this.activeBackingOffsetMs = safeMs;
    if (!this.isPlaying || !this.ctx || !this.backingBuffer || !this.activeTimeline) {
      return;
    }
    if (this.backingSyncedOffsetMs === safeMs) {
      return;
    }

    this.detachBackingSource(0.012);
    const atAudioTime = Math.max(this.startAudioTime, this.ctx.currentTime + 0.004);
    const curSongSec = this.activeStartSec + Math.max(0, atAudioTime - this.startAudioTime);

    if (!this.activePlayRange) {
      this.activeEndSec = Math.max(
        this.activeEndSec,
        safeMs / 1000 + this.backingBuffer.duration
      );
    }

    this.startBackingSegmentAt(
      this.ctx,
      this.getBusInput(),
      atAudioTime,
      curSongSec,
      safeMs,
      this.activeEndSec,
      0.012
    );
    this.backingSyncedOffsetMs = safeMs;
  }

  private putCachedPreview(key: string, entry: PreviewCacheEntry): void {
    const existing = this.previewCache.get(key);
    const merged: PreviewCacheEntry = existing
      ? {
          ...entry,
          isAnchor: Boolean(entry.isAnchor || existing.isAnchor),
        }
      : entry;
    this.previewCache.delete(key);
    this.previewCache.set(key, merged);
    while (this.previewCache.size > MAX_PREVIEW_CACHE) {
      let evictKey: string | undefined;
      for (const [k, v] of this.previewCache.entries()) {
        if (!v.isAnchor) {
          evictKey = k;
          break;
        }
      }
      if (evictKey === undefined) {
        evictKey = this.previewCache.keys().next().value;
      }
      if (evictKey === undefined) break;
      this.previewCache.delete(evictKey);
    }
  }

  private getExactCachedPreview(key: string): PreviewCacheEntry | null {
    const hit = this.previewCache.get(key);
    if (!hit) return null;
    this.previewCache.delete(key);
    this.previewCache.set(key, hit);
    return hit;
  }

  private findNearestCachedPreview(
    groupKey: string | undefined,
    targetMidi: number | undefined
  ): PreviewCacheEntry | null {
    if (!groupKey || typeof targetMidi !== "number" || !Number.isFinite(targetMidi)) {
      return null;
    }
    let best: PreviewCacheEntry | null = null;
    let bestDist = 37; // Max ±36 semitones -> playbackRate clamped to [0.25, 4.0]
    for (const entry of this.previewCache.values()) {
      if (entry.groupKey !== groupKey || typeof entry.midi !== "number") continue;
      const dist = Math.abs(entry.midi - targetMidi);
      if (dist < bestDist) {
        bestDist = dist;
        best = entry;
        if (dist === 0) break;
      }
    }
    return best;
  }

  private computePitchRatio(baseMidi: number, targetMidi: number): number {
    const raw = Math.pow(2, (targetMidi - baseMidi) / 12);
    if (!Number.isFinite(raw)) return 1.0;
    return Math.max(0.25, Math.min(4.0, raw));
  }

  public clearPreviewCache(prefix?: string): void {
    this.cancelPreviewPrewarm(true);
    if (!prefix) {
      this.previewCache.clear();
      return;
    }
    for (const [k, v] of Array.from(this.previewCache.entries())) {
      if (k.startsWith(prefix) || (v.groupKey && v.groupKey.startsWith(prefix))) {
        this.previewCache.delete(k);
      }
    }
  }

  public cancelPreviewPrewarm(abortInFlight = false): void {
    this.previewPrewarmQueueCancelled = true;
    this.previewPrewarmSeq++;
    if (abortInFlight && this.previewPrewarmAbort) {
      this.previewPrewarmAbort.abort();
      this.previewPrewarmAbort = null;
      this.previewInFlightByGroup.clear();
    }
  }

  /**
   * Silently pre-render anchor default-vowel samples (e.g., C4/F4/C5) for the active voicebank
   * so writing notes immediately plays the real singer's vowel with <5ms latency and zero synth buzz.
   */
  public prewarmPreviewSamples(items: PreviewPrewarmItem[]): void {
    if (items.length === 0) return;
    if (this.isPlaying || this.playbackAbort !== null) return;

    const mySeq = ++this.previewPrewarmSeq;
    this.previewPrewarmQueueCancelled = false;
    if (this.previewPrewarmAbort) {
      this.previewPrewarmAbort.abort();
    }
    const ctrl = new AbortController();
    this.previewPrewarmAbort = ctrl;

    void (async () => {
      for (const item of items) {
        if (
          mySeq !== this.previewPrewarmSeq ||
          this.previewPrewarmQueueCancelled ||
          ctrl.signal.aborted ||
          this.isPlaying ||
          this.playbackAbort !== null
        ) {
          return;
        }
        if (this.previewCache.has(item.cacheKey)) {
          continue;
        }
        const runOne = (async (): Promise<PreviewCacheEntry | null> => {
          try {
            const raw = await item.fetchWav(ctrl.signal);
            if (ctrl.signal.aborted) return null;
            const ctx = this.ensureContext(false);
            const decoded = await ctx.decodeAudioData(raw.slice(0));
            if (ctrl.signal.aborted) return null;
            const entry: PreviewCacheEntry = {
              buffer: decoded,
              groupKey: item.groupKey,
              midi: item.midi,
              trimStartSec: item.trimStartSec ?? 0,
              isAnchor: true,
            };
            this.putCachedPreview(item.cacheKey, entry);
            return entry;
          } catch {
            return null;
          }
        })();

        this.previewInFlightByGroup.set(item.groupKey, runOne);
        try {
          await runOne;
        } finally {
          if (this.previewInFlightByGroup.get(item.groupKey) === runOne) {
            this.previewInFlightByGroup.delete(item.groupKey);
          }
        }
      }
    })();
  }

  private clearSustainTailRig(fadeSec: number): void {
    if (this.sustainTailTimer !== null) {
      window.clearTimeout(this.sustainTailTimer);
      this.sustainTailTimer = null;
    }
    if (this.sustainTailRig) {
      this.releaseLoopRig(this.sustainTailRig, fadeSec);
      this.sustainTailRig = null;
    }
  }

  private clearSustainFetchTimer(): void {
    if (this.sustainFetchTimer !== null) {
      window.clearTimeout(this.sustainFetchTimer);
      this.sustainFetchTimer = null;
    }
  }

  private rampGainToZero(param: AudioParam, now: number, fadeSec: number): void {
    try {
      const extParam = param as AudioParam & {
        cancelAndHoldAtTime?: (cancelTime: number) => AudioParam;
      };
      if (typeof extParam.cancelAndHoldAtTime === "function") {
        extParam.cancelAndHoldAtTime(now);
      } else {
        param.cancelScheduledValues(now);
        param.setValueAtTime(Math.max(0.0001, param.value), now);
      }
      param.linearRampToValueAtTime(0.0001, now + fadeSec);
    } catch {
      // Ignore AudioParam edge cases
    }
  }

  private releaseSynthRig(rig: SustainedSynthRig, fadeSec: number): void {
    if (rig.released) return;
    rig.released = true;
    const ctx = this.ctx;
    if (ctx) {
      const now = ctx.currentTime;
      this.rampGainToZero(rig.masterGain.gain, now, fadeSec);
      const stopAt = now + fadeSec + 0.014;
      for (const src of rig.sources) {
        try {
          src.stop(stopAt);
        } catch {
          // Already stopped
        }
      }
    }
    const timer = window.setTimeout(() => {
      this.sustainCleanupTimers.delete(timer);
      for (const src of rig.sources) {
        try {
          src.stop();
        } catch {
          // Already stopped
        }
      }
      for (const node of rig.allNodes) {
        try {
          node.disconnect();
        } catch {
          // Already disconnected
        }
      }
    }, Math.ceil((fadeSec + 0.045) * 1000));
    this.sustainCleanupTimers.add(timer);
  }

  private releaseLoopRig(rig: SustainedLoopRig, fadeSec: number): void {
    if (rig.released) return;
    rig.released = true;
    if (rig.timerId !== null) {
      window.clearInterval(rig.timerId);
      rig.timerId = null;
    }
    const ctx = this.ctx;
    if (ctx) {
      const now = ctx.currentTime;
      this.rampGainToZero(rig.masterGain.gain, now, fadeSec);
      const stopAt = now + fadeSec + 0.014;
      for (const src of rig.activeSources) {
        try {
          src.stop(stopAt);
        } catch {
          try {
            src.stop();
          } catch {
            // Already stopped
          }
        }
      }
    }
    const timer = window.setTimeout(() => {
      this.sustainCleanupTimers.delete(timer);
      for (const src of rig.activeSources) {
        try {
          src.stop();
        } catch {
          // Already stopped
        }
      }
      for (const node of rig.activeNodes) {
        try {
          node.disconnect();
        } catch {
          // Already disconnected
        }
      }
      try {
        rig.masterGain.disconnect();
      } catch {
        // Already disconnected
      }
      rig.activeSources.clear();
      rig.activeNodes.clear();
    }, Math.ceil((fadeSec + 0.05) * 1000));
    this.sustainCleanupTimers.add(timer);
  }

  private createSustainedSynthRig(
    ctx: AudioContext,
    bus: AudioNode,
    midi: number,
    velocityNorm: number,
    kind: "piano" | "vocal" | "hybrid" | "bed",
    lyric: string
  ): SustainedSynthRig {
    const now = ctx.currentTime;
    const freq = midiToFreq(midi);
    const vel = Math.max(0.08, Math.min(1, velocityNorm || 0.8));
    const vowel = detectVowelFromLyric(lyric, "a");
    const consonantBurst = kind !== "bed" && hasConsonantAttack(lyric);

    const masterGain = ctx.createGain();
    masterGain.gain.setValueAtTime(1.0, now);
    masterGain.connect(bus);

    const sources: AudioScheduledSourceNode[] = [];
    const allNodes: AudioNode[] = [masterGain];
    const pitchTargets: Array<{ param: AudioParam; multiplier: number }> = [];
    let vibGainOut: GainNode | undefined;
    let filterParamOut: AudioParam | undefined;
    let filterRatioOut: number | undefined;

    if (kind === "piano" || kind === "hybrid") {
      const pianoVel = kind === "hybrid" ? vel * 0.4 : vel;
      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      const openHz = Math.min(5400, freq * (4.5 + pianoVel * 3.0));
      const sustainHz = Math.max(520, Math.min(5400, freq * 2.4));
      filter.frequency.setValueAtTime(openHz, now);
      filter.frequency.exponentialRampToValueAtTime(sustainHz, now + 0.24);
      filterParamOut = filter.frequency;
      filterRatioOut = 2.4;

      const oscMain = ctx.createOscillator();
      oscMain.type = "triangle";
      oscMain.frequency.setValueAtTime(freq, now);

      const oscHarm = ctx.createOscillator();
      oscHarm.type = "sine";
      oscHarm.frequency.setValueAtTime(freq * 2, now);

      const harmGain = ctx.createGain();
      harmGain.gain.setValueAtTime(0.22 * pianoVel, now);
      harmGain.gain.exponentialRampToValueAtTime(Math.max(0.025, 0.07 * pianoVel), now + 0.24);

      const env = ctx.createGain();
      const peak = Math.max(0.04, pianoVel) * 0.62;
      env.gain.setValueAtTime(0.0001, now);
      env.gain.linearRampToValueAtTime(peak, now + 0.009);
      env.gain.exponentialRampToValueAtTime(peak * 0.48, now + 0.34);

      oscMain.connect(filter);
      oscHarm.connect(harmGain);
      harmGain.connect(filter);
      filter.connect(env);
      env.connect(masterGain);

      oscMain.start(now);
      oscHarm.start(now);

      sources.push(oscMain, oscHarm);
      allNodes.push(oscMain, oscHarm, harmGain, filter, env);
      pitchTargets.push(
        { param: oscMain.frequency, multiplier: 1 },
        { param: oscHarm.frequency, multiplier: 2 }
      );
    }

    if (kind === "vocal" || kind === "hybrid" || kind === "bed") {
      const vocalScale = kind === "bed" ? 0.38 : kind === "hybrid" ? 0.85 : 1.0;
      const glottal = ctx.createOscillator();
      glottal.type = "sawtooth";
      glottal.frequency.setValueAtTime(freq, now);

      const vib = ctx.createOscillator();
      vib.type = "sine";
      vib.frequency.setValueAtTime(5.4, now);
      const vibGain = ctx.createGain();
      vibGain.gain.setValueAtTime(0.0, now);
      vibGain.gain.setValueAtTime(0.0, now + 0.22);
      vibGain.gain.linearRampToValueAtTime(freq * 0.0075, now + 0.52);
      vib.connect(vibGain);
      vibGain.connect(glottal.frequency);
      vibGainOut = vibGain;

      const tilt = ctx.createBiquadFilter();
      tilt.type = "lowpass";
      tilt.frequency.setValueAtTime(kind === "bed" ? 2900 : 3600, now);
      glottal.connect(tilt);

      const noteEnv = ctx.createGain();
      const peak = Math.max(0.06, vel) * 0.55 * vocalScale;
      const attackSec = kind === "bed" ? 0.01 : 0.02;
      noteEnv.gain.setValueAtTime(0.0001, now);
      noteEnv.gain.linearRampToValueAtTime(peak, now + attackSec);
      noteEnv.gain.setTargetAtTime(peak * 0.92, now + attackSec, 0.08);
      noteEnv.connect(masterGain);

      allNodes.push(glottal, vib, vibGain, tilt, noteEnv);
      sources.push(glottal, vib);
      pitchTargets.push({ param: glottal.frequency, multiplier: 1 });

      for (const [fHz, qVal, gainWeight] of VOWEL_FORMANTS[vowel]) {
        const bp = ctx.createBiquadFilter();
        bp.type = "bandpass";
        bp.frequency.setValueAtTime(fHz, now);
        bp.Q.setValueAtTime(qVal, now);
        const fg = ctx.createGain();
        fg.gain.setValueAtTime(gainWeight, now);
        tilt.connect(bp);
        bp.connect(fg);
        fg.connect(noteEnv);
        allNodes.push(bp, fg);
      }

      if (consonantBurst && this.noiseBuffer) {
        const nSrc = ctx.createBufferSource();
        nSrc.buffer = this.noiseBuffer;
        const nFilter = ctx.createBiquadFilter();
        nFilter.type = "bandpass";
        nFilter.frequency.setValueAtTime(2400, now);
        nFilter.Q.setValueAtTime(1.8, now);
        const nGain = ctx.createGain();
        nGain.gain.setValueAtTime(peak * 0.24, now);
        nGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.032);
        nSrc.connect(nFilter);
        nFilter.connect(nGain);
        nGain.connect(masterGain);
        nSrc.start(now);
        sources.push(nSrc);
        allNodes.push(nSrc, nFilter, nGain);
      }

      glottal.start(now);
      vib.start(now);
    }

    return {
      masterGain,
      sources,
      allNodes,
      pitchTargets,
      vibGain: vibGainOut,
      filterParam: filterParamOut,
      filterRatio: filterRatioOut,
      startedAt: now,
      kind,
      vowel,
      released: false,
    };
  }

  private bendSustainedSynthRig(rig: SustainedSynthRig, midi: number): void {
    if (!this.ctx || rig.released) return;
    const now = this.ctx.currentTime;
    const newFreq = midiToFreq(midi);
    for (const target of rig.pitchTargets) {
      target.param.setTargetAtTime(newFreq * target.multiplier, now, 0.015);
    }
    if (rig.filterParam && rig.filterRatio) {
      const extParam = rig.filterParam as AudioParam & {
        cancelAndHoldAtTime?: (cancelTime: number) => AudioParam;
      };
      try {
        if (typeof extParam.cancelAndHoldAtTime === "function") {
          extParam.cancelAndHoldAtTime(now);
        } else {
          rig.filterParam.cancelScheduledValues(now);
        }
      } catch {
        // Ignore
      }
      rig.filterParam.setTargetAtTime(
        Math.max(520, Math.min(5400, newFreq * rig.filterRatio)),
        now,
        0.02
      );
    }
    if (rig.vibGain && now >= rig.startedAt + 0.52) {
      rig.vibGain.gain.setTargetAtTime(newFreq * 0.0075, now, 0.03);
    }
  }

  private analyzeLoopRegion(
    buf: AudioBuffer,
    trimStartSec: number
  ): {
    safeTrimStart: number;
    loopStart: number;
    loopEnd: number;
    xfadeSec: number;
    canLoop: boolean;
  } {
    const dur = buf.duration;
    const safeTrimStart = Math.max(0, Math.min(Math.max(0, dur - 0.08), trimStartSec));
    const sr = buf.sampleRate;
    const ch0 = buf.getChannelData(0);
    const startSample = Math.min(ch0.length, Math.floor(safeTrimStart * sr));
    const frameSize = Math.max(64, Math.floor(sr * 0.01));

    let globalPeak = 0;
    const framePeaks: number[] = [];
    for (let pos = startSample; pos < ch0.length; pos += frameSize) {
      const end = Math.min(ch0.length, pos + frameSize);
      let p = 0;
      for (let i = pos; i < end; i++) {
        const a = Math.abs(ch0[i]);
        if (a > p) p = a;
      }
      framePeaks.push(p);
      if (p > globalPeak) globalPeak = p;
    }

    let activeStart = safeTrimStart;
    let activeEnd = dur;
    if (globalPeak > 1e-4 && framePeaks.length > 4) {
      const startThresh = globalPeak * 0.08;
      const endThresh = globalPeak * 0.14;
      let firstIdx = 0;
      while (firstIdx < framePeaks.length && framePeaks[firstIdx] < startThresh) {
        firstIdx++;
      }
      let lastIdx = framePeaks.length - 1;
      while (lastIdx > firstIdx && framePeaks[lastIdx] < endThresh) {
        lastIdx--;
      }
      if (lastIdx > firstIdx + 3) {
        activeStart = safeTrimStart + (firstIdx * frameSize) / sr;
        activeEnd = Math.min(dur, safeTrimStart + ((lastIdx + 1) * frameSize) / sr);
      }
    }

    const activeSpan = activeEnd - activeStart;
    if (activeSpan < 0.1) {
      return {
        safeTrimStart,
        loopStart: safeTrimStart,
        loopEnd: dur,
        xfadeSec: 0.02,
        canLoop: false,
      };
    }

    const startRatio = activeSpan >= 0.35 ? 0.42 : 0.32;
    const endRatio = activeSpan >= 0.35 ? 0.78 : 0.84;
    let loopStart = activeStart + activeSpan * startRatio;
    let loopEnd = activeStart + activeSpan * endRatio;
    let loopLen = loopEnd - loopStart;
    if (loopLen < 0.06) {
      return {
        safeTrimStart,
        loopStart: safeTrimStart,
        loopEnd: dur,
        xfadeSec: 0.02,
        canLoop: false,
      };
    }

    const snapToZeroCrossing = (sec: number): number => {
      const center = Math.max(1, Math.min(ch0.length - 2, Math.floor(sec * sr)));
      const searchRadius = Math.min(Math.floor(sr * 0.006), center - 1, ch0.length - 2 - center);
      let bestIdx = center;
      let bestDist = searchRadius + 1;
      for (let offset = -searchRadius; offset <= searchRadius; offset++) {
        const idx = center + offset;
        if (ch0[idx - 1] <= 0 && ch0[idx] > 0) {
          const dist = Math.abs(offset);
          if (dist < bestDist) {
            bestDist = dist;
            bestIdx = idx;
          }
        }
      }
      return bestIdx / sr;
    };

    loopStart = snapToZeroCrossing(loopStart);
    loopEnd = snapToZeroCrossing(loopEnd);
    loopLen = loopEnd - loopStart;

    const xfadeSec = Math.max(0.015, Math.min(0.06, loopLen * 0.36));
    if (loopLen < 0.05 || loopEnd <= safeTrimStart + xfadeSec + 0.01) {
      return {
        safeTrimStart,
        loopStart: safeTrimStart,
        loopEnd: dur,
        xfadeSec: 0.02,
        canLoop: false,
      };
    }

    return {
      safeTrimStart,
      loopStart,
      loopEnd,
      xfadeSec,
      canLoop: true,
    };
  }

  private startSustainedBufferLoop(
    ctx: AudioContext,
    bus: AudioNode,
    buf: AudioBuffer,
    trimStartSec: number,
    velocityNorm: number,
    fadeInSec: number,
    playbackRate = 1.0
  ): SustainedLoopRig {
    const rate = Math.max(0.25, Math.min(4.0, Number.isFinite(playbackRate) ? playbackRate : 1.0));
    const region = this.analyzeLoopRegion(buf, trimStartSec);
    const now = ctx.currentTime;
    const peak = Math.max(0.25, Math.min(1.5, (velocityNorm || 0.82) * 1.45));

    const masterGain = ctx.createGain();
    masterGain.gain.setValueAtTime(0.0001, now);
    masterGain.gain.linearRampToValueAtTime(peak, now + Math.max(0.006, fadeInSec));
    masterGain.connect(bus);

    const rig: SustainedLoopRig = {
      masterGain,
      activeSources: new Set(),
      activeNodes: new Set([masterGain]),
      timerId: null,
      startedAt: now,
      released: false,
    };

    if (!region.canLoop) {
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.playbackRate.setValueAtTime(rate, now);
      const playRealDur = Math.max(0.05, (buf.duration - region.safeTrimStart) / rate);
      src.connect(masterGain);
      src.start(now, region.safeTrimStart);
      src.stop(now + playRealDur + 0.006);
      rig.activeSources.add(src);
      rig.activeNodes.add(src);
      src.onended = () => {
        rig.activeSources.delete(src);
        rig.activeNodes.delete(src);
        try {
          src.disconnect();
        } catch {
          // Ignore
        }
      };
      return rig;
    }

    const { safeTrimStart, loopStart, loopEnd, xfadeSec } = region;
    const loopBufLen = loopEnd - loopStart;
    const headBufDur = Math.max(xfadeSec + 0.01, loopEnd - safeTrimStart);
    const loopRealLen = Math.max(0.04, loopBufLen / rate);
    const headRealDur = Math.max(0.04, headBufDur / rate);
    const xfadeRealSec = Math.max(
      0.012,
      Math.min(0.055, xfadeSec / rate, loopRealLen * 0.4, headRealDur * 0.45)
    );

    // 1. Initial onset + vowel body up to loopEnd, fading out over final xfadeRealSec
    const headSrc = ctx.createBufferSource();
    headSrc.buffer = buf;
    headSrc.playbackRate.setValueAtTime(rate, now);
    const headGain = ctx.createGain();
    headGain.gain.setValueAtTime(1.0, now);
    headGain.gain.setValueCurveAtTime(
      FADE_OUT_CURVE,
      now + Math.max(0.004, headRealDur - xfadeRealSec),
      xfadeRealSec
    );
    headSrc.connect(headGain);
    headGain.connect(masterGain);
    headSrc.start(now, safeTrimStart);
    headSrc.stop(now + headRealDur + 0.006);
    rig.activeSources.add(headSrc);
    rig.activeNodes.add(headSrc);
    rig.activeNodes.add(headGain);
    headSrc.onended = () => {
      rig.activeSources.delete(headSrc);
      rig.activeNodes.delete(headSrc);
      rig.activeNodes.delete(headGain);
      try {
        headSrc.disconnect();
        headGain.disconnect();
      } catch {
        // Ignore
      }
    };

    // 2. Seamless equal-power overlapping crossfade grains across [loopStart, loopEnd]
    const loopRealStep = Math.max(0.015, loopRealLen - xfadeRealSec);
    let nextGrainTime = now + Math.max(0.004, headRealDur - xfadeRealSec);
    const lookaheadSec = Math.max(0.28, loopRealStep * 1.2);

    const scheduleLoopGrain = (when: number) => {
      if (rig.released) return;
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.playbackRate.setValueAtTime(rate, when);
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0, when);
      g.gain.setValueCurveAtTime(FADE_IN_CURVE, when, xfadeRealSec);
      g.gain.setValueCurveAtTime(
        FADE_OUT_CURVE,
        when + Math.max(0.004, loopRealLen - xfadeRealSec),
        xfadeRealSec
      );
      src.connect(g);
      g.connect(masterGain);
      src.start(when, loopStart);
      src.stop(when + loopRealLen + 0.006);
      rig.activeSources.add(src);
      rig.activeNodes.add(src);
      rig.activeNodes.add(g);
      src.onended = () => {
        rig.activeSources.delete(src);
        rig.activeNodes.delete(src);
        rig.activeNodes.delete(g);
        try {
          src.disconnect();
          g.disconnect();
        } catch {
          // Ignore
        }
      };
    };

    const pump = () => {
      if (rig.released) return;
      const cur = ctx.currentTime;
      if (nextGrainTime < cur + 0.005) {
        nextGrainTime = cur + 0.005;
      }
      while (nextGrainTime < cur + lookaheadSec) {
        scheduleLoopGrain(nextGrainTime);
        nextGrainTime += loopRealStep;
      }
    };

    pump();
    rig.timerId = window.setInterval(pump, 40);
    return rig;
  }

  private fetchAndCrossfadeRenderedSustain(
    params: SustainedPreviewParams,
    mySeq: number,
    delayMs: number
  ): void {
    const rendered = params.rendered;
    if (!rendered) return;
    const vel = params.velocityNorm ?? 0.82;
    const trim = rendered.trimStartSec ?? 0;
    const maxOneShotSec = rendered.maxOneShotSec ?? 0.38;

    const execute = async () => {
      const stillHeld = this.sustainActive && this.sustainSeq === mySeq;
      const pendingQuickClick = !this.sustainActive && this.sustainReleaseOneShotSeq === mySeq;
      if (!stillHeld && !pendingQuickClick) return;
      try {
        const ctx = this.ensureContext();
        const raw = await rendered.fetchWav();
        const decoded = await ctx.decodeAudioData(raw.slice(0));

        // Always store the freshly rendered vocal in cache so future interactions are instant
        this.putCachedPreview(rendered.cacheKey, {
          buffer: decoded,
          groupKey: rendered.groupKey,
          midi: rendered.midi,
          trimStartSec: trim,
        });

        if (this.sustainActive && this.sustainSeq === mySeq) {
          this.sustainPlayedRendered = true;
          const bus = this.getBusInput();
          if (this.sustainSynthRig) {
            this.releaseSynthRig(this.sustainSynthRig, 0.035);
            this.sustainSynthRig = null;
          }
          if (this.sustainLoopRig) {
            this.releaseLoopRig(this.sustainLoopRig, 0.035);
            this.sustainLoopRig = null;
          }
          this.sustainLoopRig = this.startSustainedBufferLoop(
            ctx,
            bus,
            decoded,
            trim,
            vel,
            0.035,
            1.0
          );
          return;
        }

        // Quick click on an uncached note finished rendering right after mouseup:
        // play one clean real-singer audition instead of silence or synth buzz.
        if (!this.sustainActive && this.sustainReleaseOneShotSeq === mySeq) {
          this.sustainReleaseOneShotSeq = null;
          this.playDecodedPreview(decoded, trim, vel, 1.0, maxOneShotSec);
        }
      } catch {
        if (this.sustainReleaseOneShotSeq === mySeq) {
          this.sustainReleaseOneShotSeq = null;
        }
      }
    };

    this.clearSustainFetchTimer();
    if (delayMs > 0) {
      this.sustainFetchTimer = window.setTimeout(() => {
        this.sustainFetchTimer = null;
        void execute();
      }, delayMs);
    } else {
      void execute();
    }
  }

  /**
   * Begin sustained real-time audition while holding a note, drawing a note, or pressing a piano key.
   * For real voicebanks (DiffSinger / VOICEVOX / UTAU), NEVER emits synthetic formant buzz:
   * plays exact cache or nearest pitch-shifted voicebank anchor immediately (<5ms), then upgrades
   * smoothly to native exact-pitch vocal.
   */
  public startSustainedPreview(params: SustainedPreviewParams): void {
    this.cancelPreviewPrewarm(false);
    this.previewSeq++;
    this.stopActivePreview();
    this.clearSustainTailRig(0.015);
    this.clearSustainFetchTimer();
    this.sustainReleaseOneShotSeq = null;

    const mySeq = ++this.sustainSeq;
    this.sustainActive = true;
    this.sustainStartedAtMs = performance.now();
    this.sustainPlayedRendered = false;
    this.sustainMidi = params.midi;
    this.sustainMode = params.mode;
    this.sustainLyric = params.lyric;
    this.sustainCacheKey = params.rendered?.cacheKey ?? null;

    if (this.sustainSynthRig) {
      this.releaseSynthRig(this.sustainSynthRig, 0.025);
      this.sustainSynthRig = null;
    }
    if (this.sustainLoopRig) {
      this.releaseLoopRig(this.sustainLoopRig, 0.025);
      this.sustainLoopRig = null;
    }

    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    const vel = params.velocityNorm ?? 0.82;

    if ((params.mode === "ai" || params.mode === "utau") && params.rendered) {
      const rendered = params.rendered;
      const exact = this.getExactCachedPreview(rendered.cacheKey);
      if (exact) {
        this.sustainPlayedRendered = true;
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          exact.buffer,
          rendered.trimStartSec ?? exact.trimStartSec,
          vel,
          0.008,
          1.0
        );
        return;
      }

      const nearest = this.findNearestCachedPreview(rendered.groupKey, rendered.midi);
      if (nearest && typeof nearest.midi === "number") {
        const ratio = this.computePitchRatio(nearest.midi, rendered.midi);
        const semitoneDist = Math.abs(rendered.midi - nearest.midi);
        this.sustainPlayedRendered = true;
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          nearest.buffer,
          nearest.trimStartSec,
          vel,
          0.01,
          ratio
        );
        // Debounce exact-pitch native upgrade so rapid pen drawing hits zero backend load,
        // while sustained holds seamlessly crossfade into native exact-pitch formants.
        this.fetchAndCrossfadeRenderedSustain(params, mySeq, semitoneDist <= 6 ? 180 : 80);
        return;
      }

      // Cold-start (no sample in this group yet): never play synthetic sawtooth buzz!
      // If an anchor prewarm for this exact group is already in-flight, ride it as soon as it lands.
      const inFlightAnchor = this.previewInFlightByGroup.get(rendered.groupKey);
      if (inFlightAnchor) {
        void inFlightAnchor.then((anchor) => {
          if (!anchor || typeof anchor.midi !== "number") return;
          if (this.sustainPlayedRendered) return;
          const ratio = this.computePitchRatio(anchor.midi, rendered.midi);
          if (this.sustainActive && this.sustainSeq === mySeq) {
            this.sustainPlayedRendered = true;
            const liveCtx = this.ensureContext();
            const liveBus = this.getBusInput();
            if (this.sustainLoopRig) {
              this.releaseLoopRig(this.sustainLoopRig, 0.025);
              this.sustainLoopRig = null;
            }
            this.sustainLoopRig = this.startSustainedBufferLoop(
              liveCtx,
              liveBus,
              anchor.buffer,
              anchor.trimStartSec,
              vel,
              0.016,
              ratio
            );
          } else if (!this.sustainActive && this.sustainReleaseOneShotSeq === mySeq) {
            this.sustainReleaseOneShotSeq = null;
            this.sustainPlayedRendered = true;
            this.playDecodedPreview(
              anchor.buffer,
              anchor.trimStartSec,
              vel,
              ratio,
              rendered.maxOneShotSec ?? 0.38
            );
          }
        });
      }

      this.fetchAndCrossfadeRenderedSustain(params, mySeq, 0);
      return;
    }

    const synthKind: "piano" | "vocal" | "hybrid" =
      params.mode === "vocal"
        ? "vocal"
        : params.mode === "hybrid" || params.mode === "ai" || params.mode === "utau"
          ? "hybrid"
          : "piano";
    this.sustainSynthRig = this.createSustainedSynthRig(ctx, bus, params.midi, vel, synthKind, params.lyric);
  }

  /** Smoothly transition the active sustained preview to a new pitch while dragging (zero synth buzz). */
  public updateSustainedPreviewPitch(params: SustainedPreviewParams): void {
    if (!this.sustainActive) {
      this.startSustainedPreview(params);
      return;
    }
    const nextCacheKey = params.rendered?.cacheKey ?? null;
    if (
      this.sustainMidi === params.midi &&
      this.sustainMode === params.mode &&
      this.sustainLyric === params.lyric &&
      this.sustainCacheKey === nextCacheKey
    ) {
      return;
    }

    this.cancelPreviewPrewarm(false);
    this.sustainReleaseOneShotSeq = null;
    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    const vel = params.velocityNorm ?? 0.82;

    if ((params.mode === "ai" || params.mode === "utau") && params.rendered) {
      const rendered = params.rendered;
      const mySeq = ++this.sustainSeq;
      this.sustainMidi = params.midi;
      this.sustainMode = params.mode;
      this.sustainLyric = params.lyric;
      this.sustainCacheKey = nextCacheKey;
      this.clearSustainFetchTimer();

      const exact = this.getExactCachedPreview(rendered.cacheKey);
      if (exact) {
        this.sustainPlayedRendered = true;
        if (this.sustainSynthRig) {
          this.releaseSynthRig(this.sustainSynthRig, 0.025);
          this.sustainSynthRig = null;
        }
        if (this.sustainLoopRig) {
          this.releaseLoopRig(this.sustainLoopRig, 0.025);
          this.sustainLoopRig = null;
        }
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          exact.buffer,
          rendered.trimStartSec ?? exact.trimStartSec,
          vel,
          0.014,
          1.0
        );
        return;
      }

      const nearest = this.findNearestCachedPreview(rendered.groupKey, rendered.midi);
      if (nearest && typeof nearest.midi === "number") {
        const ratio = this.computePitchRatio(nearest.midi, rendered.midi);
        this.sustainPlayedRendered = true;
        if (this.sustainSynthRig) {
          this.releaseSynthRig(this.sustainSynthRig, 0.025);
          this.sustainSynthRig = null;
        }
        if (this.sustainLoopRig) {
          this.releaseLoopRig(this.sustainLoopRig, 0.024);
          this.sustainLoopRig = null;
        }
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          nearest.buffer,
          nearest.trimStartSec,
          vel,
          0.016,
          ratio
        );
        // Upgrade smoothly to native formant once drag pauses briefly (65ms debounce)
        this.fetchAndCrossfadeRenderedSustain(params, mySeq, 65);
        return;
      }

      // Cold start while dragging: never spawn sawtooth synth; wait cleanly for debounced real vocal
      if (this.sustainSynthRig) {
        this.releaseSynthRig(this.sustainSynthRig, 0.025);
        this.sustainSynthRig = null;
      }
      if (this.sustainLoopRig) {
        this.releaseLoopRig(this.sustainLoopRig, 0.03);
        this.sustainLoopRig = null;
      }
      this.sustainPlayedRendered = false;
      this.fetchAndCrossfadeRenderedSustain(params, mySeq, 65);
      return;
    }

    this.sustainSeq++;
    this.clearSustainFetchTimer();

    const synthKind: "piano" | "vocal" | "hybrid" =
      params.mode === "vocal"
        ? "vocal"
        : params.mode === "hybrid" || params.mode === "ai" || params.mode === "utau"
          ? "hybrid"
          : "piano";
    const nextVowel = detectVowelFromLyric(params.lyric, "a");

    this.sustainMidi = params.midi;
    this.sustainMode = params.mode;
    this.sustainLyric = params.lyric;
    this.sustainCacheKey = null;

    if (this.sustainLoopRig) {
      this.releaseLoopRig(this.sustainLoopRig, 0.03);
      this.sustainLoopRig = null;
    }

    if (
      this.sustainSynthRig &&
      !this.sustainSynthRig.released &&
      this.sustainSynthRig.kind === synthKind &&
      (synthKind === "piano" || this.sustainSynthRig.vowel === nextVowel)
    ) {
      this.bendSustainedSynthRig(this.sustainSynthRig, params.midi);
    } else {
      if (this.sustainSynthRig) {
        this.releaseSynthRig(this.sustainSynthRig, 0.028);
        this.sustainSynthRig = null;
      }
      this.sustainSynthRig = this.createSustainedSynthRig(ctx, bus, params.midi, vel, synthKind, params.lyric);
    }
  }

  /**
   * Release active sustained preview cleanly.
   * - On a quick click (<190ms) of a cached real voicebank note, keeps a brief natural syllable tail (~230ms total)
   *   so consonants/vowels are not abruptly chopped; immediately cancelled if another note or playback starts.
   * - On a quick click of an uncached real voicebank note, preserves the in-flight render as a single one-shot
   *   preview so clicking any filled or new note still sings cleanly with the real voicebank.
   */
  public stopSustainedPreview(forceImmediate = false): void {
    const wasActive = this.sustainActive;
    const elapsedMs = performance.now() - this.sustainStartedAtMs;
    const hasPendingRenderedClick =
      !forceImmediate &&
      wasActive &&
      !this.sustainPlayedRendered &&
      this.sustainCacheKey !== null &&
      elapsedMs < 900;

    this.sustainActive = false;
    this.sustainMidi = null;
    this.sustainMode = null;
    this.sustainLyric = "";
    this.sustainCacheKey = null;

    if (hasPendingRenderedClick) {
      this.sustainReleaseOneShotSeq = this.sustainSeq;
    } else {
      this.sustainSeq++;
      this.sustainReleaseOneShotSeq = null;
      this.clearSustainFetchTimer();
    }

    if (this.sustainSynthRig) {
      this.releaseSynthRig(this.sustainSynthRig, 0.04);
      this.sustainSynthRig = null;
    }

    if (this.sustainLoopRig) {
      const rig = this.sustainLoopRig;
      this.sustainLoopRig = null;
      const playedSec = this.ctx ? Math.max(0, this.ctx.currentTime - rig.startedAt) : 1.0;
      const minAudibleSec = 0.23;
      if (!forceImmediate && playedSec < minAudibleSec - 0.03) {
        this.clearSustainTailRig(0.015);
        this.sustainTailRig = rig;
        const holdMs = Math.max(25, Math.min(220, Math.ceil((minAudibleSec - playedSec) * 1000)));
        this.sustainTailTimer = window.setTimeout(() => {
          this.sustainTailTimer = null;
          if (this.sustainTailRig === rig) {
            this.sustainTailRig = null;
            this.releaseLoopRig(rig, 0.045);
          }
        }, holdMs);
      } else {
        this.releaseLoopRig(rig, 0.04);
      }
    } else if (forceImmediate) {
      this.clearSustainTailRig(0.015);
    }
  }

  public stopActivePreview(): void {
    for (const node of this.previewNodes) {
      try {
        if ("stop" in node && typeof (node as AudioScheduledSourceNode).stop === "function") {
          (node as AudioScheduledSourceNode).stop();
        }
        node.disconnect();
      } catch {
        // Ignore already stopped nodes
      }
    }
    this.previewNodes = [];
  }

  private findAudibleStartOffset(buf: AudioBuffer, baseOffsetSec: number): number {
    const safeBase = Math.max(0, Math.min(Math.max(0, buf.duration - 0.06), baseOffsetSec));
    if (buf.numberOfChannels === 0 || buf.length === 0) return safeBase;
    const ch0 = buf.getChannelData(0);
    const sr = buf.sampleRate;
    const startSample = Math.min(ch0.length, Math.floor(safeBase * sr));
    const maxScanSample = Math.min(ch0.length, startSample + Math.floor(0.05 * sr));
    for (let i = startSample; i < maxScanSample; i++) {
      if (Math.abs(ch0[i]) >= 0.003) {
        return Math.max(safeBase, (i / sr) - 0.002);
      }
    }
    return safeBase;
  }

  private playDecodedPreview(
    buf: AudioBuffer,
    trimStartSec: number,
    velocityNorm: number,
    playbackRate = 1.0,
    maxDurationSec = 0.42
  ): void {
    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    this.stopActivePreview();
    this.clearSustainTailRig(0.015);

    const rate = Math.max(0.25, Math.min(4.0, Number.isFinite(playbackRate) ? playbackRate : 1.0));
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.playbackRate.setValueAtTime(rate, ctx.currentTime);
    const gain = ctx.createGain();
    const peak = Math.max(0.25, Math.min(1.5, (velocityNorm || 0.8) * 1.45));
    const now = ctx.currentTime;
    const safeOffset = this.findAudibleStartOffset(buf, trimStartSec);
    const availRealDur = Math.max(0.05, (buf.duration - safeOffset) / rate);
    const playDur = Math.max(0.07, Math.min(Math.max(0.12, maxDurationSec), availRealDur));
    const fadeOutSec = Math.min(0.042, playDur * 0.28);

    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(peak, now + 0.006);
    gain.gain.setValueAtTime(peak, now + Math.max(0.01, playDur - fadeOutSec));
    gain.gain.exponentialRampToValueAtTime(0.0001, now + playDur);

    src.connect(gain);
    gain.connect(bus);
    src.start(now, safeOffset);
    src.stop(now + playDur + 0.008);
    this.previewNodes.push(src, gain);
    src.onended = () => {
      try {
        src.disconnect();
        gain.disconnect();
      } catch {
        // Already disconnected
      }
      const sIdx = this.previewNodes.indexOf(src);
      if (sIdx >= 0) this.previewNodes.splice(sIdx, 1);
      const gIdx = this.previewNodes.indexOf(gain);
      if (gIdx >= 0) this.previewNodes.splice(gIdx, 1);
    };
  }

  public async triggerRenderedNotePreview(params: RenderedPreviewParams): Promise<void> {
    this.cancelPreviewPrewarm(false);
    this.sustainReleaseOneShotSeq = null;
    this.clearSustainTailRig(0.015);
    const mySeq = ++this.previewSeq;
    const trim = params.trimStartSec ?? 0;
    const vel = params.velocityNorm ?? 0.82;
    const maxDur = params.maxDurationSec ?? 0.42;

    const exact = this.getExactCachedPreview(params.cacheKey);
    if (exact) {
      this.playDecodedPreview(exact.buffer, trim, vel, 1.0, maxDur);
      return;
    }

    const nearest = this.findNearestCachedPreview(params.groupKey, params.midi);
    if (nearest && typeof nearest.midi === "number" && typeof params.midi === "number") {
      const ratio = this.computePitchRatio(nearest.midi, params.midi);
      const semitoneDist = Math.abs(params.midi - nearest.midi);
      this.playDecodedPreview(nearest.buffer, nearest.trimStartSec, vel, ratio, maxDur);
      // If far from the nearest anchor (>6 semitones), silently warm exact pitch in cache without double-playing
      if (semitoneDist > 6) {
        void (async () => {
          try {
            const ctx = this.ensureContext(false);
            const raw = await params.fetchWav();
            const decoded = await ctx.decodeAudioData(raw.slice(0));
            this.putCachedPreview(params.cacheKey, {
              buffer: decoded,
              groupKey: params.groupKey,
              midi: params.midi,
              trimStartSec: trim,
            });
          } catch {
            // Best-effort background exact-pitch cache fill
          }
        })();
      }
      return;
    }

    this.stopActivePreview();
    try {
      const ctx = this.ensureContext();
      const raw = await params.fetchWav();
      const decoded = await ctx.decodeAudioData(raw.slice(0));

      this.putCachedPreview(params.cacheKey, {
        buffer: decoded,
        groupKey: params.groupKey,
        midi: params.midi,
        trimStartSec: trim,
      });
      if (this.previewSeq !== mySeq) return;
      this.playDecodedPreview(decoded, trim, vel, 1.0, maxDur);
    } catch {
      // Never blast synthetic formant buzz when a real voicebank render fails or is aborted
    }
  }

  public triggerPreview(
    midi: number,
    durationSec = 0.26,
    velocityNorm = 0.75,
    mode: AuditionMode = "piano",
    lyric = "あ"
  ): void {
    this.sustainReleaseOneShotSeq = null;
    this.clearSustainTailRig(0.015);
    this.previewSeq++;
    this.stopActivePreview();
    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    const beforeLen = this.scheduledNodes.length;
    if (mode === "vocal") {
      this.scheduleVocalFormant(
        ctx,
        bus,
        midi,
        ctx.currentTime,
        durationSec,
        velocityNorm,
        detectVowelFromLyric(lyric, "a"),
        hasConsonantAttack(lyric)
      );
    } else if (mode === "hybrid" || mode === "ai") {
      this.schedulePianoTone(ctx, bus, midi, ctx.currentTime, durationSec, velocityNorm * 0.42);
      this.scheduleVocalFormant(
        ctx,
        bus,
        midi,
        ctx.currentTime,
        durationSec,
        velocityNorm * 0.85,
        detectVowelFromLyric(lyric, "a"),
        hasConsonantAttack(lyric)
      );
    } else {
      this.schedulePianoTone(ctx, bus, midi, ctx.currentTime, durationSec, velocityNorm);
    }
    const added = this.scheduledNodes.splice(beforeLen);
    this.previewNodes.push(...added);
  }

  private schedulePianoTone(
    ctx: AudioContext,
    dest: AudioNode,
    midi: number,
    when: number,
    durationSec: number,
    velocityNorm = 0.7
  ): void {
    const freq = midiToFreq(midi);
    const env = ctx.createGain();
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(Math.min(5400, freq * (4.5 + velocityNorm * 3.0)), when);
    filter.frequency.exponentialRampToValueAtTime(
      Math.max(460, freq * 2.0),
      when + Math.max(0.08, durationSec)
    );

    const oscMain = ctx.createOscillator();
    oscMain.type = "triangle";
    oscMain.frequency.setValueAtTime(freq, when);

    const oscHarm = ctx.createOscillator();
    oscHarm.type = "sine";
    oscHarm.frequency.setValueAtTime(freq * 2, when);

    const harmGain = ctx.createGain();
    harmGain.gain.setValueAtTime(0.22 * velocityNorm, when);
    harmGain.gain.exponentialRampToValueAtTime(0.015, when + Math.min(0.22, durationSec));

    const peak = Math.max(0.04, Math.min(1, velocityNorm)) * 0.62;
    env.gain.setValueAtTime(0.0001, when);
    env.gain.linearRampToValueAtTime(peak, when + 0.009);
    env.gain.exponentialRampToValueAtTime(peak * 0.56, when + Math.min(0.14, durationSec * 0.5));
    const releaseAt = when + Math.max(0.05, durationSec);
    env.gain.setValueAtTime(peak * 0.5, releaseAt);
    env.gain.exponentialRampToValueAtTime(0.0001, releaseAt + 0.085);

    oscMain.connect(filter);
    oscHarm.connect(harmGain);
    harmGain.connect(filter);
    filter.connect(env);
    env.connect(dest);

    oscMain.start(when);
    oscHarm.start(when);
    oscMain.stop(releaseAt + 0.1);
    oscHarm.stop(releaseAt + 0.1);

    const group: AudioNode[] = [oscMain, oscHarm, harmGain, filter, env];
    this.scheduledNodes.push(...group);
    oscMain.onended = () => {
      for (const node of group) {
        try {
          node.disconnect();
        } catch {
          // Already disconnected
        }
        const idx = this.scheduledNodes.indexOf(node);
        if (idx >= 0) this.scheduledNodes.splice(idx, 1);
      }
    };
  }

  private scheduleVocalFormant(
    ctx: AudioContext,
    dest: AudioNode,
    midi: number,
    when: number,
    durationSec: number,
    velocityNorm: number,
    vowel: JapaneseVowel,
    consonantBurst: boolean
  ): void {
    const freq = midiToFreq(midi);
    const releaseAt = when + Math.max(0.06, durationSec);

    const glottal = ctx.createOscillator();
    glottal.type = "sawtooth";
    glottal.frequency.setValueAtTime(freq, when);
    const localNodes: AudioNode[] = [glottal];

    if (durationSec > 0.24) {
      const vib = ctx.createOscillator();
      const vibGain = ctx.createGain();
      vib.frequency.setValueAtTime(5.4, when);
      vibGain.gain.setValueAtTime(0.0, when);
      vibGain.gain.linearRampToValueAtTime(freq * 0.0075, when + Math.min(0.28, durationSec * 0.55));
      vib.connect(vibGain);
      vibGain.connect(glottal.frequency);
      vib.start(when);
      vib.stop(releaseAt + 0.09);
      localNodes.push(vib, vibGain);
    }

    const noteEnv = ctx.createGain();
    const peak = Math.max(0.06, Math.min(1, velocityNorm)) * 0.55;
    noteEnv.gain.setValueAtTime(0.0001, when);
    noteEnv.gain.linearRampToValueAtTime(peak, when + 0.022);
    noteEnv.gain.setValueAtTime(peak * 0.9, releaseAt);
    noteEnv.gain.exponentialRampToValueAtTime(0.0001, releaseAt + 0.08);

    const tilt = ctx.createBiquadFilter();
    tilt.type = "lowpass";
    tilt.frequency.setValueAtTime(3600, when);
    glottal.connect(tilt);
    localNodes.push(tilt, noteEnv);

    for (const [fHz, qVal, gainWeight] of VOWEL_FORMANTS[vowel]) {
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(fHz, when);
      bp.Q.setValueAtTime(qVal, when);
      const fg = ctx.createGain();
      fg.gain.setValueAtTime(gainWeight, when);
      tilt.connect(bp);
      bp.connect(fg);
      fg.connect(noteEnv);
      localNodes.push(bp, fg);
    }

    if (consonantBurst && this.noiseBuffer) {
      const nSrc = ctx.createBufferSource();
      nSrc.buffer = this.noiseBuffer;
      const nFilter = ctx.createBiquadFilter();
      nFilter.type = "bandpass";
      nFilter.frequency.setValueAtTime(2400, when);
      nFilter.Q.setValueAtTime(1.8, when);
      const nGain = ctx.createGain();
      nGain.gain.setValueAtTime(peak * 0.24, when);
      nGain.gain.exponentialRampToValueAtTime(0.0001, when + 0.032);
      nSrc.connect(nFilter);
      nFilter.connect(nGain);
      nGain.connect(dest);
      nSrc.start(when);
      localNodes.push(nSrc, nFilter, nGain);
    }

    noteEnv.connect(dest);
    glottal.start(when);
    glottal.stop(releaseAt + 0.09);
    this.scheduledNodes.push(...localNodes);
    glottal.onended = () => {
      for (const node of localNodes) {
        try {
          node.disconnect();
        } catch {
          // Already disconnected
        }
        const idx = this.scheduledNodes.indexOf(node);
        if (idx >= 0) this.scheduledNodes.splice(idx, 1);
      }
    };
  }

  private liveMetronomeConfig: {
    volume: number;
    timbre: MetronomeTimbre;
    accent: boolean;
  } = { volume: 0.8, timbre: "woodblock", accent: true };
  private clickNoiseBuffer: AudioBuffer | null = null;

  public setMetronomeConfig(cfg: {
    volume: number;
    timbre: MetronomeTimbre;
    accent: boolean;
  }): void {
    this.liveMetronomeConfig = {
      volume: Math.max(0, Math.min(1.5, Number.isFinite(cfg.volume) ? cfg.volume : 0.8)),
      timbre: cfg.timbre,
      accent: Boolean(cfg.accent),
    };
  }

  public previewMetronomeClick(accent = true): void {
    const ctx = this.ensureContext();
    if (ctx.state === "closed") return;
    if (ctx.state === "suspended") {
      void ctx
        .resume()
        .then(() => {
          if (ctx.state === "running") {
            this.scheduleClick(ctx, ctx.currentTime + 0.008, accent);
          }
        })
        .catch(() => {});
      return;
    }
    this.scheduleClick(ctx, ctx.currentTime + 0.008, accent);
  }

  private trackClickNodes(stopper: AudioScheduledSourceNode, nodes: AudioNode[]): void {
    this.scheduledNodes.push(...nodes);
    stopper.onended = () => {
      for (const node of nodes) {
        try {
          node.disconnect();
        } catch {
          // already disconnected
        }
        const idx = this.scheduledNodes.indexOf(node);
        if (idx >= 0) this.scheduledNodes.splice(idx, 1);
      }
    };
  }

  private getClickNoiseBuffer(ctx: AudioContext): AudioBuffer {
    if (this.clickNoiseBuffer && this.clickNoiseBuffer.sampleRate === ctx.sampleRate) {
      return this.clickNoiseBuffer;
    }
    const len = Math.max(128, Math.floor(ctx.sampleRate * 0.03));
    const buf = ctx.createBuffer(1, len, ctx.sampleRate);
    const ch = buf.getChannelData(0);
    // Deterministic crisp percussion transient burst
    let seed = 0x51a7b3c9;
    for (let i = 0; i < len; i++) {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const white = (seed / 0xffffffff) * 2 - 1;
      ch[i] = white * Math.exp(-i / (len * 0.22));
    }
    this.clickNoiseBuffer = buf;
    return buf;
  }

  private scheduleClick(ctx: AudioContext, when: number, isDownbeat: boolean): void {
    const cfg = this.liveMetronomeConfig;
    const vol = Math.max(0, Math.min(1.5, cfg.volume));
    if (vol <= 0.001) return;
    const accent = isDownbeat && cfg.accent;
    const bus = this.getBusInput();

    if (cfg.timbre === "woodblock") {
      // Resonant wooden temple-block click: pitched woody body + subtle overtone knock
      const osc1 = ctx.createOscillator();
      const osc2 = ctx.createOscillator();
      const filter = ctx.createBiquadFilter();
      const env = ctx.createGain();
      const baseFreq = accent ? 1160 : 810;
      osc1.type = "sine";
      osc1.frequency.setValueAtTime(baseFreq * 1.16, when);
      osc1.frequency.exponentialRampToValueAtTime(baseFreq, when + 0.018);
      osc2.type = "triangle";
      osc2.frequency.setValueAtTime(baseFreq * 2.45, when);
      osc2.frequency.exponentialRampToValueAtTime(baseFreq * 1.9, when + 0.014);
      filter.type = "bandpass";
      filter.frequency.setValueAtTime(baseFreq * 1.25, when);
      filter.Q.setValueAtTime(2.6, when);
      const gain1 = ctx.createGain();
      const gain2 = ctx.createGain();
      gain1.gain.setValueAtTime(1.0, when);
      gain2.gain.setValueAtTime(0.28, when);
      const peak = (accent ? 0.34 : 0.2) * vol;
      env.gain.setValueAtTime(0.0001, when);
      env.gain.linearRampToValueAtTime(peak, when + 0.002);
      env.gain.exponentialRampToValueAtTime(0.0001, when + 0.048);
      osc1.connect(gain1);
      osc2.connect(gain2);
      gain1.connect(filter);
      gain2.connect(filter);
      filter.connect(env);
      env.connect(bus);
      osc1.start(when);
      osc2.start(when);
      osc1.stop(when + 0.054);
      osc2.stop(when + 0.054);
      this.trackClickNodes(osc1, [osc1, osc2, gain1, gain2, filter, env]);
      return;
    }

    if (cfg.timbre === "click") {
      // Ultra-crisp DAW digital click: high-transient noise burst + sharp triangle ping
      const osc = ctx.createOscillator();
      const oscEnv = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(accent ? 2280 : 1540, when);
      osc.frequency.exponentialRampToValueAtTime(accent ? 1620 : 1080, when + 0.016);
      oscEnv.gain.setValueAtTime((accent ? 0.24 : 0.14) * vol, when);
      oscEnv.gain.exponentialRampToValueAtTime(0.0001, when + 0.02);
      osc.connect(oscEnv);
      oscEnv.connect(bus);
      osc.start(when);
      osc.stop(when + 0.024);

      const noise = ctx.createBufferSource();
      noise.buffer = this.getClickNoiseBuffer(ctx);
      const hp = ctx.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.setValueAtTime(accent ? 3200 : 2400, when);
      const nEnv = ctx.createGain();
      nEnv.gain.setValueAtTime((accent ? 0.18 : 0.11) * vol, when);
      nEnv.gain.exponentialRampToValueAtTime(0.0001, when + 0.014);
      noise.connect(hp);
      hp.connect(nEnv);
      nEnv.connect(bus);
      noise.start(when);
      noise.stop(when + 0.018);
      this.trackClickNodes(osc, [osc, oscEnv, noise, hp, nEnv]);
      return;
    }

    if (cfg.timbre === "stick") {
      // Drumstick / rimshot count-in crack
      const noise = ctx.createBufferSource();
      noise.buffer = this.getClickNoiseBuffer(ctx);
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(accent ? 2650 : 1850, when);
      bp.Q.setValueAtTime(3.8, when);
      const nEnv = ctx.createGain();
      nEnv.gain.setValueAtTime((accent ? 0.42 : 0.26) * vol, when);
      nEnv.gain.exponentialRampToValueAtTime(0.0001, when + 0.026);
      noise.connect(bp);
      bp.connect(nEnv);
      nEnv.connect(bus);
      noise.start(when);
      noise.stop(when + 0.03);

      const body = ctx.createOscillator();
      const bEnv = ctx.createGain();
      body.type = "sine";
      body.frequency.setValueAtTime(accent ? 680 : 490, when);
      body.frequency.exponentialRampToValueAtTime(accent ? 340 : 260, when + 0.022);
      bEnv.gain.setValueAtTime((accent ? 0.16 : 0.1) * vol, when);
      bEnv.gain.exponentialRampToValueAtTime(0.0001, when + 0.026);
      body.connect(bEnv);
      bEnv.connect(bus);
      body.start(when);
      body.stop(when + 0.03);
      this.trackClickNodes(body, [noise, bp, nEnv, body, bEnv]);
      return;
    }

    // "sine": soft clean studio tone
    const osc = ctx.createOscillator();
    const env = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(accent ? 1360 : 900, when);
    env.gain.setValueAtTime((accent ? 0.22 : 0.12) * vol, when);
    env.gain.exponentialRampToValueAtTime(0.0001, when + 0.034);
    osc.connect(env);
    env.connect(bus);
    osc.start(when);
    osc.stop(when + 0.038);
    this.trackClickNodes(osc, [osc, env]);
  }

  private getCachedChunk(key: string): ChunkCacheEntry | null {
    const hit = this.chunkCache.get(key);
    if (!hit) return null;
    this.chunkCache.delete(key);
    this.chunkCache.set(key, hit);
    return hit;
  }

  private putCachedChunk(key: string, entry: ChunkCacheEntry): void {
    this.chunkCache.set(key, entry);
    if (this.chunkCache.size > MAX_CHUNK_CACHE) {
      const oldest = this.chunkCache.keys().next().value;
      if (oldest !== undefined) this.chunkCache.delete(oldest);
    }
  }

  private unpackChunkFetchResult(
    res: ChunkFetchResult,
    defaultLeadInSec: number
  ): { wav: ArrayBuffer; leadInSec: number } {
    if (res instanceof ArrayBuffer) {
      return { wav: res, leadInSec: defaultLeadInSec };
    }
    const lead =
      typeof res.leadInSec === "number" && Number.isFinite(res.leadInSec) && res.leadInSec >= 0
        ? res.leadInSec
        : defaultLeadInSec;
    return { wav: res.wav, leadInSec: lead };
  }

  private async fetchAndDecodeChunk(
    chunk: PhraseChunk,
    mode: "ai" | "utau",
    params: MultiTrackPlaybackParams,
    signal: AbortSignal
  ): Promise<ChunkCacheEntry | null> {
    const cached = this.getCachedChunk(chunk.cacheKey);
    if (cached) return cached;

    const existing = this.inFlightChunks.get(chunk.cacheKey);
    if (existing && !existing.signal.aborted) return existing.promise;

    let entry!: { promise: Promise<ChunkCacheEntry | null>; signal: AbortSignal };
    const promise = (async () => {
      try {
        let fetched: ChunkFetchResult;
        if (mode === "ai" && params.fetchAiChunk) {
          fetched = await params.fetchAiChunk(Number(chunk.voiceId), chunk.notes, signal, chunk.params);
        } else if (mode === "utau" && params.fetchUtauChunk) {
          fetched = await params.fetchUtauChunk(String(chunk.voiceId), chunk.notes, signal, chunk.params);
        } else {
          return null;
        }
        if (signal.aborted) return null;
        const { wav, leadInSec } = this.unpackChunkFetchResult(fetched, chunk.leadInSec);
        const ctx = this.ensureContext();
        const decoded = await ctx.decodeAudioData(wav.slice(0));
        const cacheEntry: ChunkCacheEntry = { buffer: decoded, leadInSec };
        this.putCachedChunk(chunk.cacheKey, cacheEntry);
        return cacheEntry;
      } catch {
        return null;
      } finally {
        if (this.inFlightChunks.get(chunk.cacheKey) === entry) {
          this.inFlightChunks.delete(chunk.cacheKey);
        }
      }
    })();

    entry = { promise, signal };
    this.inFlightChunks.set(chunk.cacheKey, entry);
    return promise;
  }

  private scheduleChunkBuffer(
    ctx: AudioContext,
    trackDest: AudioNode,
    cached: ChunkCacheEntry,
    chunk: PhraseChunk,
    startSec: number,
    endSec: number
  ): void {
    const buf = cached.buffer;
    const effLeadInSec = cached.leadInSec;
    const chunkOriginSec = chunk.renderStartSec - effLeadInSec;
    const nowCtx = ctx.currentTime;

    // Exact AudioContext timestamp where sample 0 of this chunk belongs
    const idealOriginCtx = this.startAudioTime + (chunkOriginSec - startSec);
    const bufferEndCtx = idealOriginCtx + buf.duration;

    // For normal rest-bounded chunks, preserve Note 0's anticipated onset consonant before startSec.
    // For extreme >14s context-overlapped splits, trim to core boundaries with 15ms equal-power crossfade.
    const halfXfade = OVERLAP_XFADE_SEC * 0.5;
    const desiredStartSongSec = chunk.overlapLeft
      ? Math.max(chunkOriginSec, chunk.startSec - halfXfade)
      : chunkOriginSec;
    const desiredEndSongSec = chunk.overlapRight
      ? Math.min(endSec, chunk.endSec + halfXfade)
      : endSec;

    const windowStartCtx = this.startAudioTime + (desiredStartSongSec - startSec);
    const effectiveEndCtx = Math.min(
      this.startAudioTime + (desiredEndSongSec - startSec),
      bufferEndCtx
    );

    if (effectiveEndCtx <= nowCtx + 0.008) return;

    const src = ctx.createBufferSource();
    src.buffer = buf;
    const env = ctx.createGain();
    src.connect(env);
    env.connect(trackDest);

    const lateOrMidChunk = windowStartCtx < nowCtx;
    const playWhen = lateOrMidChunk ? nowCtx + 0.006 : windowStartCtx;
    const bufOffset = Math.max(0, playWhen - idealOriginCtx);
    const playDur = Math.min(buf.duration - bufOffset, effectiveEndCtx - playWhen);
    if (playDur <= 0.008 || bufOffset >= buf.duration - 0.008) {
      try {
        src.disconnect();
        env.disconnect();
      } catch {
        // Ignore
      }
      return;
    }

    let fadeInEnd = playWhen;
    if (lateOrMidChunk) {
      const rampDur = Math.min(0.008, playDur * 0.4);
      env.gain.setValueAtTime(0.001, playWhen);
      env.gain.linearRampToValueAtTime(CHUNK_PEAK_GAIN, playWhen + rampDur);
      fadeInEnd = playWhen + rampDur;
    } else if (chunk.overlapLeft && playDur > OVERLAP_XFADE_SEC + 0.002) {
      env.gain.setValueCurveAtTime(CHUNK_FADE_IN_CURVE, playWhen, OVERLAP_XFADE_SEC);
      fadeInEnd = playWhen + OVERLAP_XFADE_SEC;
    } else {
      env.gain.setValueAtTime(CHUNK_PEAK_GAIN, playWhen);
    }

    if (chunk.overlapRight) {
      const fadeOutDur = Math.min(OVERLAP_XFADE_SEC, playWhen + playDur - fadeInEnd - 0.001);
      if (fadeOutDur > 0.002) {
        env.gain.setValueCurveAtTime(
          CHUNK_FADE_OUT_CURVE,
          playWhen + playDur - fadeOutDur,
          fadeOutDur
        );
      }
    }

    src.start(playWhen, bufOffset, playDur);

    const schedKey = `${chunk.trackId}:${chunk.cacheKey}`;
    const entry = {
      trackId: chunk.trackId,
      cacheKey: chunk.cacheKey,
      startSec: chunk.startSec,
      endSec: chunk.endSec,
      src,
      env,
    };
    this.activeScheduledChunks.set(schedKey, entry);
    src.onended = () => {
      if (this.activeScheduledChunks.get(schedKey) === entry) {
        this.activeScheduledChunks.delete(schedKey);
      }
      this.removeScheduledNode(src);
      this.removeScheduledNode(env);
      try {
        src.disconnect();
        env.disconnect();
      } catch {
        // Already disconnected
      }
    };

    this.scheduledNodes.push(src, env);
  }

  private retireScheduledChunk(
    schedKey: string,
    handle: {
      src: AudioBufferSourceNode;
      env: GainNode;
    },
    fadeSec = 0.015
  ): void {
    this.activeScheduledChunks.delete(schedKey);
    this.removeScheduledNode(handle.src);
    this.removeScheduledNode(handle.env);
    handle.src.onended = null;
    const now = this.ctx ? this.ctx.currentTime : 0;
    if (this.ctx && fadeSec > 0) {
      this.rampGainToZero(handle.env.gain, now, fadeSec);
      try {
        handle.src.stop(now + fadeSec + 0.005);
      } catch {
        try {
          handle.src.stop();
        } catch {
          // Already stopped
        }
      }
      window.setTimeout(() => {
        try {
          handle.src.disconnect();
          handle.env.disconnect();
        } catch {
          // Already disconnected
        }
      }, Math.max(35, Math.ceil((fadeSec + 0.02) * 1000)));
    } else {
      try {
        handle.src.stop();
        handle.src.disconnect();
        handle.env.disconnect();
      } catch {
        // Already stopped
      }
    }
  }

  public async startPlayback(params: MultiTrackPlaybackParams): Promise<void> {
    this.cancelPreviewPrewarm(true);
    this.stop(false);
    const mySeq = ++this.playSeq;
    const abortCtrl = new AbortController();
    this.playbackAbort = abortCtrl;
    this.previewSeq++;
    this.stopActivePreview();

    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    const timeline = new TempoTimeline(params.tempos, params.ticksPerBeat);
    this.activeTimeline = timeline;

    const singingTracks = params.tracks.filter((t) => t.track_type !== "instrumental");
    const hasSolo = singingTracks.some((t) => t.solo);
    const audibleTracks = singingTracks.filter((t) => (hasSolo ? t.solo : !t.muted));

    const activeRange =
      params.playRange && params.playRange.end > params.playRange.start ? params.playRange : null;
    const startFromTick = activeRange
      ? params.fromTick >= activeRange.start && params.fromTick < activeRange.end
        ? params.fromTick
        : activeRange.start
      : params.fromTick;

    const initialOffsetMs = this.clampBackingOffsetMs(params.backingOffsetMs);
    this.activeBackingOffsetMs = initialOffsetMs;
    const backingOriginSec = initialOffsetMs / 1000;
    const allMaxEndTick = singingTracks.reduce(
      (acc, trk) =>
        trk.notes.reduce((m, n) => Math.max(m, n.start_pos + n.length), acc),
      timeline.tpb * 4
    );
    const baseMinEndTick = Math.max(allMaxEndTick + timeline.tpb, startFromTick + timeline.tpb);
    const backingEndTick = this.backingBuffer
      ? timeline.secToTick(Math.max(0, backingOriginSec + this.backingBuffer.duration))
      : 0;
    const endTick = activeRange
      ? activeRange.end
      : Math.max(baseMinEndTick, backingEndTick);

    const startSec = timeline.tickToSec(startFromTick);
    const endSec = Math.max(startSec + 0.1, timeline.tickToSec(endTick));

    // Setup per-track GainNodes for live Mute/Solo/Volume control during playback
    this.trackGains.clear();
    const norm = audibleTracks.length > 1 ? 1 / Math.sqrt(audibleTracks.length) : 1.0;
    for (const trk of singingTracks) {
      const tg = ctx.createGain();
      const isAudible = hasSolo ? trk.solo : !trk.muted;
      const vol = typeof trk.volume === "number" ? Math.max(0, Math.min(2, trk.volume)) : 1.0;
      tg.gain.setValueAtTime(isAudible ? vol * norm : 0.0, ctx.currentTime);
      tg.connect(bus);
      this.trackGains.set(trk.id, tg);
      this.scheduledNodes.push(tg);
    }

    const useStreamedVoice =
      (params.mode === "ai" && Boolean(params.fetchAiChunk)) ||
      (params.mode === "utau" && Boolean(params.utauVoicebankId) && Boolean(params.fetchUtauChunk));

    let pendingChunks: PhraseChunk[] = [];
    const scheduledChunkKeys = new Set<string>();
    this.activeScheduledChunks.clear();
    this.activeTrackChunkKeys.clear();

    if (useStreamedVoice) {
      const renderMode = params.mode === "utau" ? "utau" : "ai";
      const leadInSec = renderMode === "ai" ? params.aiLeadInSec : 0;
      this.activePlaybackParams = {
        ...params,
        tracks: params.tracks.map((t) => ({ ...t })),
      };
      this.activeRenderMode = renderMode;
      this.activeLeadInSec = leadInSec;

      // Build deterministic phrase chunks for every audible track inside [startSec, endSec]
      for (const trk of audibleTracks) {
        const voiceId =
          renderMode === "utau"
            ? params.utauVoicebankId!
            : (trk.singer_id ?? params.defaultAiSingerId);
        const chunks = buildTrackPhraseChunks(trk, timeline, renderMode, voiceId, leadInSec);
        const keySet = new Set<string>();
        for (const ch of chunks) {
          if (ch.endSec > startSec && ch.startSec < endSec) {
            pendingChunks.push(ch);
            keySet.add(ch.cacheKey);
          }
        }
        this.activeTrackChunkKeys.set(trk.id, keySet);
      }
      pendingChunks.sort((a, b) => a.startSec - b.startSec);

      // Await immediate opening chunk(s) within 4.5s (capped at 2 uncached chunks per track)
      // so starting right before a freshly-edited phrase never misses its window and drops silent.
      const immediateByTrack = new Map<string, number>();
      const immediateChunks: PhraseChunk[] = [];
      for (const ch of pendingChunks) {
        if (ch.startSec > startSec + 4.5) break;
        if (this.getCachedChunk(ch.cacheKey)) continue;
        const cnt = immediateByTrack.get(ch.trackId) ?? 0;
        if (cnt >= 2) continue;
        immediateByTrack.set(ch.trackId, cnt + 1);
        immediateChunks.push(ch);
      }
      if (immediateChunks.length > 0) {
        params.onBufferingChange?.(true);
        await Promise.all(
          immediateChunks.map((ch) =>
            this.fetchAndDecodeChunk(ch, renderMode, params, abortCtrl.signal)
          )
        );
        params.onBufferingChange?.(false);
        if (this.playSeq !== mySeq || abortCtrl.signal.aborted) return;
      }
    }

    // Compute subtle consonant pre-roll when starting right on a consonant-initial chunk
    // so Note 0's anticipated onset consonant plays in full while its vowel lands on the exact beat.
    let openingPreRollSec = 0;
    if (useStreamedVoice) {
      for (const ch of pendingChunks) {
        const cached = this.getCachedChunk(ch.cacheKey);
        if (!cached || ch.overlapLeft) continue;
        const originDelta = ch.renderStartSec - cached.leadInSec - startSec;
        if (originDelta < 0 && ch.startSec >= startSec - 0.02) {
          openingPreRollSec = Math.max(openingPreRollSec, Math.min(0.14, -originDelta));
        }
      }
    }

    // Start master sample-accurate audio clock right now!
    const now = ctx.currentTime + 0.025 + openingPreRollSec;
    this.startAudioTime = now;
    this.startSec = startSec;
    this.activeStartSec = startSec;
    this.activePlayRange = activeRange;

    const effectiveOffsetMs = this.activeBackingOffsetMs;
    const effectiveEndSec =
      !activeRange && this.backingBuffer
        ? Math.max(
            startSec + 0.1,
            timeline.tickToSec(
              Math.max(
                baseMinEndTick,
                timeline.secToTick(Math.max(0, effectiveOffsetMs / 1000 + this.backingBuffer.duration))
              )
            )
          )
        : endSec;
    this.activeEndSec = effectiveEndSec;

    const effectiveBackingMix = this.liveBackingMix ?? {
      volume: params.backingVolume,
      muted: Boolean(params.backingMuted),
    };
    this.liveBackingMix = effectiveBackingMix;

    this.isPlaying = true;
    this.emitPlayhead(startFromTick, true);

    // 1. Synchronized Backing / Guide Audio Track with millisecond timeline alignment
    this.startBackingSegmentAt(
      ctx,
      bus,
      now,
      startSec,
      effectiveOffsetMs,
      this.activeEndSec,
      0
    );
    this.backingSyncedOffsetMs = effectiveOffsetMs;

    // 2. Schedule already-cached AI/UTAU chunks immediately + stream remaining chunks in background
    if (useStreamedVoice) {
      const renderMode = params.mode === "utau" ? "utau" : "ai";
      const missingQueue: PhraseChunk[] = [];
      for (const ch of pendingChunks) {
        const cached = this.getCachedChunk(ch.cacheKey);
        const dest = this.trackGains.get(ch.trackId) ?? bus;
        if (cached) {
          this.scheduleChunkBuffer(ctx, dest, cached, ch, startSec, endSec);
          scheduledChunkKeys.add(`${ch.trackId}:${ch.cacheKey}`);
        } else {
          missingQueue.push(ch);
        }
      }

      // Background streaming prefetcher (concurrency=2, keeps ahead of playhead with zero main-thread block)
      if (missingQueue.length > 0) {
        let qIdx = 0;
        const worker = async () => {
          while (qIdx < missingQueue.length) {
            if (this.playSeq !== mySeq || abortCtrl.signal.aborted || !this.isPlaying) return;
            const ch = missingQueue[qIdx++];
            // Throttle prefetch if already >28 seconds ahead of current playhead
            while (this.isPlaying && !abortCtrl.signal.aborted && this.playSeq === mySeq) {
              const curSongSec = this.startSec + Math.max(0, ctx.currentTime - this.startAudioTime);
              if (ch.startSec <= curSongSec + 28.0) break;
              await new Promise((r) => window.setTimeout(r, 200));
            }
            if (this.playSeq !== mySeq || abortCtrl.signal.aborted || !this.isPlaying) return;
            const buf = await this.fetchAndDecodeChunk(ch, renderMode, params, abortCtrl.signal);
            if (this.playSeq !== mySeq || abortCtrl.signal.aborted || !this.isPlaying) return;
            const liveTrackKeys = this.activeTrackChunkKeys.get(ch.trackId);
            if (liveTrackKeys && !liveTrackKeys.has(ch.cacheKey)) return;
            const dest = this.trackGains.get(ch.trackId) ?? bus;
            const schedId = `${ch.trackId}:${ch.cacheKey}`;
            if (buf && !scheduledChunkKeys.has(schedId) && !this.activeScheduledChunks.has(schedId)) {
              scheduledChunkKeys.add(schedId);
              this.scheduleChunkBuffer(ctx, dest, buf, ch, startSec, endSec);
            } else if (!buf) {
              // Graceful fallback: schedule formant vocal for this single failed chunk
              let lastV: JapaneseVowel = "a";
              for (const n of ch.notes) {
                const nStart = Math.max(timeline.tickToSec(n.start_pos), startSec);
                const nEnd = Math.min(timeline.tickToSec(n.start_pos + n.length), endSec);
                if (nEnd <= nStart) continue;
                const when = this.startAudioTime + (nStart - startSec);
                if (when < ctx.currentTime) continue;
                const lyr = n.custom_lyric || n.lyric || "あ";
                const v = detectVowelFromLyric(lyr, lastV);
                if (!n.is_slur) lastV = v;
                this.scheduleVocalFormant(ctx, dest, n.key_number, when, Math.max(0.05, (nEnd - nStart) * 0.94), 0.72, v, !n.is_slur && hasConsonantAttack(lyr));
              }
            }
          }
        };
        void Promise.all([worker(), worker()]);
      }
    }

    // 3. Sliding 200ms lookahead scheduler for real-time synth modes (piano/vocal/hybrid) AND metronome
    const trackNoteCursors = !useStreamedVoice
      ? singingTracks.map((trk) => {
          const sorted = trk.notes
            .filter((n) => !n.is_skipped && n.length > 0)
            .sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number)
            .map((n) => ({
              note: n,
              startSec: timeline.tickToSec(n.start_pos),
              endSec: timeline.tickToSec(n.start_pos + n.length),
            }))
            .filter((item) => item.endSec > startSec && item.startSec < endSec);
          return {
            trackId: trk.id,
            items: sorted,
            cursor: 0,
            lastVowel: "a" as JapaneseVowel,
          };
        })
      : [];

    let nextBeatIdx = Math.ceil(startFromTick / timeline.tpb);

    const runLookahead = () => {
      if (!this.isPlaying || this.playSeq !== mySeq) return;
      const curSongSec = this.startSec + Math.max(0, ctx.currentTime - this.startAudioTime);
      const currentEndSec = this.activeEndSec;
      const horizonSec = Math.min(currentEndSec, curSongSec + LOOKAHEAD_WINDOW_SEC);

      if (!useStreamedVoice) {
        for (const tc of trackNoteCursors) {
          const dest = this.trackGains.get(tc.trackId) ?? bus;
          while (tc.cursor < tc.items.length && tc.items[tc.cursor].startSec <= horizonSec) {
            const { note, startSec: ns, endSec: ne } = tc.items[tc.cursor++];
            const effStart = Math.max(ns, startSec);
            const effEnd = Math.min(ne, currentEndSec);
            if (effEnd <= effStart) continue;
            const when = Math.max(ctx.currentTime, this.startAudioTime + (effStart - startSec));
            const durSec = Math.max(0.05, (effEnd - effStart) * 0.94);
            const velNorm = Math.max(0.15, Math.min(1, (note.velocity || 80) / 127));
            const lyr = note.custom_lyric || note.lyric || "あ";
            const vowel = detectVowelFromLyric(lyr, tc.lastVowel);
            if (!note.is_slur) tc.lastVowel = vowel;

            if (params.mode === "vocal") {
              this.scheduleVocalFormant(
                ctx,
                dest,
                note.key_number,
                when,
                durSec,
                note.is_slur ? velNorm * 0.8 : velNorm,
                vowel,
                !note.is_slur && hasConsonantAttack(lyr)
              );
            } else if (params.mode === "hybrid" || params.mode === "ai") {
              this.schedulePianoTone(ctx, dest, note.key_number, when, durSec, velNorm * 0.36);
              this.scheduleVocalFormant(
                ctx,
                dest,
                note.key_number,
                when,
                durSec,
                note.is_slur ? velNorm * 0.72 : velNorm * 0.85,
                vowel,
                !note.is_slur && hasConsonantAttack(lyr)
              );
            } else {
              this.schedulePianoTone(
                ctx,
                dest,
                note.key_number,
                when,
                durSec,
                note.is_slur ? velNorm * 0.72 : velNorm
              );
            }
          }
        }
      }

      if (params.metronome) {
        const rawNum = params.timeSignatures?.[0]?.numerator;
        const beatsPerBar =
          typeof rawNum === "number" && Number.isFinite(rawNum) && rawNum >= 1
            ? Math.round(rawNum)
            : 4;
        const dynamicLastBeatIdx = Math.floor(timeline.secToTick(currentEndSec) / timeline.tpb);
        while (nextBeatIdx <= dynamicLastBeatIdx) {
          const beatSec = timeline.tickToSec(nextBeatIdx * timeline.tpb);
          if (beatSec > horizonSec) break;
          if (beatSec >= startSec - 0.005) {
            const when = Math.max(ctx.currentTime, this.startAudioTime + (beatSec - startSec));
            this.scheduleClick(ctx, when, nextBeatIdx % beatsPerBar === 0);
          }
          nextBeatIdx++;
        }
      }
    };

    runLookahead();
    if (!useStreamedVoice || params.metronome) {
      this.lookaheadTimer = window.setInterval(runLookahead, LOOKAHEAD_INTERVAL_MS);
    }

    // 4. Zero-React-Re-Render 60fps playhead animation loop
    const tickLoop = () => {
      if (!this.isPlaying || this.playSeq !== mySeq || !this.ctx || !this.activeTimeline) return;
      const elapsedSec = Math.max(0, this.ctx.currentTime - this.startAudioTime);
      const curSongSec = this.startSec + elapsedSec;
      if (curSongSec >= this.activeEndSec) {
        if (params.loop && activeRange) {
          const loopStart = activeRange ? activeRange.start : 0;
          const liveMix = this.liveBackingMix;
          const liveOffsetMs = this.activeBackingOffsetMs;
          const liveTracks = this.activePlaybackParams ? this.activePlaybackParams.tracks : params.tracks;
          void this.startPlayback({
            ...params,
            tracks: liveTracks,
            fromTick: loopStart,
            backingVolume: liveMix ? liveMix.volume : params.backingVolume,
            backingMuted: liveMix ? liveMix.muted : params.backingMuted,
            backingOffsetMs: liveOffsetMs,
          });
          return;
        }
        const resetTick = activeRange ? activeRange.start : startFromTick;
        this.stop(false);
        this.emitPlayhead(resetTick, false);
        params.onEnded(resetTick);
        return;
      }
      const curTick = this.activeTimeline.secToTick(curSongSec);
      this.emitPlayhead(curTick, true);
      this.rafId = requestAnimationFrame(tickLoop);
    };
    this.rafId = requestAnimationFrame(tickLoop);
  }

  /**
   * Seamlessly hot-swap ONLY affected phrase chunks when a track's expression curves change during playback.
   * Untouched phrase chunks keep playing with zero interruption and 100% cache hit.
   */
  public refreshTrackParams(trackId: string, nextParams: TrackParams | null): void {
    if (
      !this.isPlaying ||
      !this.ctx ||
      !this.activePlaybackParams ||
      !this.activeTimeline ||
      !this.activeRenderMode ||
      !this.playbackAbort
    ) {
      return;
    }

    const playbackParams = this.activePlaybackParams;
    const trkIdx = playbackParams.tracks.findIndex((t) => t.id === trackId);
    if (trkIdx < 0) return;

    const updatedTrack: TrackItem = {
      ...playbackParams.tracks[trkIdx],
      params: nextParams,
    };
    playbackParams.tracks[trkIdx] = updatedTrack;

    const renderMode = this.activeRenderMode;
    const voiceId =
      renderMode === "utau"
        ? playbackParams.utauVoicebankId!
        : (updatedTrack.singer_id ?? playbackParams.defaultAiSingerId);

    const newChunks = buildTrackPhraseChunks(
      updatedTrack,
      this.activeTimeline,
      renderMode,
      voiceId,
      this.activeLeadInSec
    ).filter((ch) => ch.endSec > this.activeStartSec && ch.startSec < this.activeEndSec);

    const nextKeySet = new Set(newChunks.map((ch) => ch.cacheKey));
    this.activeTrackChunkKeys.set(trackId, nextKeySet);

    const curSongSec = this.startSec + Math.max(0, this.ctx.currentTime - this.startAudioTime);
    const dest = this.trackGains.get(trackId) ?? this.getBusInput();
    const mySeq = this.playSeq;
    const signal = this.playbackAbort.signal;

    // Retire orphaned chunks immediately; keep playing chunks that have an incoming replacement
    // until the new buffer finishes decoding, preventing silence gaps while editing live!
    for (const [schedKey, handle] of Array.from(this.activeScheduledChunks.entries())) {
      if (handle.trackId !== trackId) continue;
      if (nextKeySet.has(handle.cacheKey)) continue;
      const hasReplacement = newChunks.some(
        (ch) => ch.endSec > curSongSec + 0.02 && ch.startSec < handle.endSec && ch.endSec > handle.startSec
      );
      if (!hasReplacement) {
        this.retireScheduledChunk(schedKey, handle, 0.014);
      }
    }

    const retireOverlappingOld = (ch: PhraseChunk) => {
      const liveKeys = this.activeTrackChunkKeys.get(trackId);
      for (const [schedKey, handle] of Array.from(this.activeScheduledChunks.entries())) {
        if (handle.trackId !== trackId) continue;
        if (liveKeys && liveKeys.has(handle.cacheKey)) continue;
        if (handle.startSec < ch.endSec && handle.endSec > ch.startSec) {
          this.retireScheduledChunk(schedKey, handle, 0.015);
        }
      }
    };

    for (const ch of newChunks) {
      if (ch.endSec <= curSongSec + 0.02) continue;
      const schedKey = `${ch.trackId}:${ch.cacheKey}`;
      if (this.activeScheduledChunks.has(schedKey)) continue;

      const cached = this.getCachedChunk(ch.cacheKey);
      if (cached) {
        retireOverlappingOld(ch);
        this.scheduleChunkBuffer(this.ctx, dest, cached, ch, this.activeStartSec, this.activeEndSec);
        continue;
      }

      void this.fetchAndDecodeChunk(ch, renderMode, playbackParams, signal).then((bufEntry) => {
        if (!bufEntry || !this.ctx || !this.isPlaying || this.playSeq !== mySeq || signal.aborted) {
          return;
        }
        const liveKeys = this.activeTrackChunkKeys.get(trackId);
        if (!liveKeys || !liveKeys.has(ch.cacheKey)) return;
        if (this.activeScheduledChunks.has(schedKey)) return;
        retireOverlappingOld(ch);
        const liveDest = this.trackGains.get(trackId) ?? this.getBusInput();
        this.scheduleChunkBuffer(
          this.ctx,
          liveDest,
          bufEntry,
          ch,
          this.activeStartSec,
          this.activeEndSec
        );
      });
    }
  }

  /** Silently pre-render the single opening phrase chunk so even the very first Space press is instant. */
  public prewarmOpeningChunk(params: {
    track: TrackItem;
    tempos: TempoPoint[];
    ticksPerBeat: number;
    fromTick: number;
    singerId: number;
    aiLeadInSec: number;
    fetchAiChunk: (
      singerId: number,
      notes: NoteItem[],
      signal: AbortSignal,
      params?: TrackParams | null
    ) => Promise<ChunkFetchResult>;
  }): void {
    // Never abort or start prewarm while playback is active or buffering immediate opening chunks
    if (this.isPlaying || this.playbackAbort !== null || params.track.notes.length === 0) return;
    if (this.prewarmAbort) {
      this.prewarmAbort.abort();
    }
    const ctrl = new AbortController();
    this.prewarmAbort = ctrl;
    const timeline = new TempoTimeline(params.tempos, params.ticksPerBeat);
    const startSec = timeline.tickToSec(params.fromTick);
    const voiceId = params.track.singer_id ?? params.singerId;
    const chunks = buildTrackPhraseChunks(params.track, timeline, "ai", voiceId, params.aiLeadInSec);
    const first = chunks.find((c) => c.endSec > startSec) ?? chunks[0];
    if (!first || this.getCachedChunk(first.cacheKey)) return;
    const existing = this.inFlightChunks.get(first.cacheKey);
    if (existing && !existing.signal.aborted) return;

    let entry!: { promise: Promise<ChunkCacheEntry | null>; signal: AbortSignal };
    const promise = (async () => {
      try {
        const fetched = await params.fetchAiChunk(Number(voiceId), first.notes, ctrl.signal, first.params);
        if (ctrl.signal.aborted) return null;
        const { wav, leadInSec } = this.unpackChunkFetchResult(fetched, first.leadInSec);
        const ctx = this.ensureContext();
        const decoded = await ctx.decodeAudioData(wav.slice(0));
        const cacheEntry: ChunkCacheEntry = { buffer: decoded, leadInSec };
        this.putCachedChunk(first.cacheKey, cacheEntry);
        return cacheEntry;
      } catch {
        return null;
      } finally {
        if (this.inFlightChunks.get(first.cacheKey) === entry) {
          this.inFlightChunks.delete(first.cacheKey);
        }
      }
    })();
    entry = { promise, signal: ctrl.signal };
    this.inFlightChunks.set(first.cacheKey, entry);
  }

  /** Stop playback cleanly, cancel pending background chunk fetches, keep decoded cache warm! */
  public stop(notifyPlayhead = true): number {
    this.playSeq++;
    this.isPlaying = false;
    this.activePlaybackParams = null;
    this.activeRenderMode = null;
    this.activeLeadInSec = 0;
    this.activeScheduledChunks.clear();
    this.activeTrackChunkKeys.clear();
    this.flushBackingCleanupTimers();
    this.detachBackingSource(0);
    this.backingSyncedOffsetMs = null;
    this.liveBackingMix = null;
    this.activePlayRange = null;
    this.activeEndSec = 0;
    this.activeStartSec = 0;
    this.stopSustainedPreview(true);
    this.stopActivePreview();
    if (this.playbackAbort) {
      this.playbackAbort.abort();
      this.playbackAbort = null;
    }
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.lookaheadTimer !== null) {
      window.clearInterval(this.lookaheadTimer);
      this.lookaheadTimer = null;
    }
    for (const node of this.scheduledNodes) {
      try {
        if ("stop" in node && typeof (node as AudioScheduledSourceNode).stop === "function") {
          (node as AudioScheduledSourceNode).stop();
        }
        node.disconnect();
      } catch {
        // Ignore already stopped nodes
      }
    }
    this.scheduledNodes = [];
    this.trackGains.clear();
    if (notifyPlayhead) {
      this.emitPlayhead(this.currentTick, false);
    }
    return this.currentTick;
  }
}

export const audioEngine = new StudioAudioEngine();
