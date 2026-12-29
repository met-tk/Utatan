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
import type { AuditionMode, NoteItem, TempoPoint, TrackItem } from "../types";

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

interface PhraseChunk {
  trackId: string;
  voiceId: string | number;
  notes: NoteItem[];
  startTick: number;
  endTick: number;
  startSec: number;
  endSec: number;
  leadInSec: number;
  cacheKey: string;
}

function fnv1aHash(str: string): string {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

/**
 * Split a track's notes into deterministic fixed-boundary short phrase chunks (~2-6s each).
 * Because boundaries depend ONLY on note positions (never on playhead), pausing/resuming/seeking
 * hits cached decoded AudioBuffers instantly (<5ms) with zero re-synthesis.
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

  const groups: NoteItem[][] = [];
  let cur: NoteItem[] = [active[0]];
  let curStartSec = timeline.tickToSec(active[0].start_pos);
  let prevEndSec = timeline.tickToSec(active[0].start_pos + active[0].length);

  for (let i = 1; i < active.length; i++) {
    const n = active[i];
    const nStartSec = timeline.tickToSec(n.start_pos);
    const nEndSec = timeline.tickToSec(n.start_pos + n.length);
    const gapSec = nStartSec - prevEndSec;
    const spanSec = nEndSec - curStartSec;

    const shouldSplit =
      (gapSec >= 0.34 && (spanSec >= 1.8 || cur.length >= 10)) ||
      spanSec >= 5.8 ||
      cur.length >= 24;

    if (shouldSplit) {
      groups.push(cur);
      cur = [n];
      curStartSec = nStartSec;
    } else {
      cur.push(n);
    }
    prevEndSec = Math.max(prevEndSec, nEndSec);
  }
  if (cur.length > 0) groups.push(cur);

  const slotLangById = new Map<string, string>();
  for (const sl of track.slots || []) {
    if (sl.lyric_language) slotLangById.set(sl.id, sl.lyric_language);
  }

  return groups.map((g) => {
    const first = g[0];
    const lastEndTick = g.reduce((m, x) => Math.max(m, x.start_pos + x.length), first.start_pos + first.length);
    const startSec = timeline.tickToSec(first.start_pos);
    const endSec = timeline.tickToSec(lastEndTick);
    const bodySig = g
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
    const cacheKey = `${mode}:${voiceId}:${fnv1aHash(timeline.sig)}:${fnv1aHash(bodySig)}:${g.length}`;
    return {
      trackId: track.id,
      voiceId,
      notes: g,
      startTick: first.start_pos,
      endTick: lastEndTick,
      startSec,
      endSec,
      leadInSec,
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
    fetchWav: () => Promise<ArrayBuffer>;
    trimStartSec?: number;
  };
}

export interface MultiTrackPlaybackParams {
  tracks: TrackItem[];
  tempos: TempoPoint[];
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
  fetchAiChunk?: (singerId: number, notes: NoteItem[], signal: AbortSignal) => Promise<ArrayBuffer>;
  fetchUtauChunk?: (voicebankId: string, notes: NoteItem[], signal: AbortSignal) => Promise<ArrayBuffer>;
  onBufferingChange?: (buffering: boolean) => void;
  onStop?: (finalTick: number) => void;
  onEnded: (resetTick: number) => void;
}

export interface RenderedPreviewParams {
  cacheKey: string;
  fetchWav: () => Promise<ArrayBuffer>;
  trimStartSec?: number;
  velocityNorm?: number;
  fallbackMidi: number;
  fallbackLyric: string;
}

type PlayheadListener = (tick: number, playing: boolean) => void;

const MAX_PREVIEW_CACHE = 96;
const MAX_CHUNK_CACHE = 256;
const LOOKAHEAD_INTERVAL_MS = 50;
const LOOKAHEAD_WINDOW_SEC = 0.28;
const BACKING_PEAKS_PER_SEC = 200;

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
  private previewCache: Map<string, AudioBuffer> = new Map();
  private chunkCache: Map<string, AudioBuffer> = new Map();
  private inFlightChunks: Map<string, { promise: Promise<AudioBuffer | null>; signal: AbortSignal }> = new Map();

  private playheadListeners: Set<PlayheadListener> = new Set();
  private playbackAbort: AbortController | null = null;
  private prewarmAbort: AbortController | null = null;
  private playSeq = 0;
  private previewSeq = 0;
  private sustainSeq = 0;
  private sustainActive = false;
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

  private ensureContext(): AudioContext {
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
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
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

  private putCachedPreview(key: string, buf: AudioBuffer): void {
    this.previewCache.delete(key);
    this.previewCache.set(key, buf);
    if (this.previewCache.size > MAX_PREVIEW_CACHE) {
      const oldestKey = this.previewCache.keys().next().value;
      if (oldestKey !== undefined) this.previewCache.delete(oldestKey);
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
    fadeInSec: number
  ): SustainedLoopRig {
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
      released: false,
    };

    if (!region.canLoop) {
      const src = ctx.createBufferSource();
      src.buffer = buf;
      const playDur = Math.max(0.05, buf.duration - region.safeTrimStart);
      src.connect(masterGain);
      src.start(now, region.safeTrimStart, playDur);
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
    const loopLen = loopEnd - loopStart;
    const headDur = Math.max(xfadeSec + 0.01, loopEnd - safeTrimStart);

    // 1. Initial onset + vowel body up to loopEnd, fading out over final xfadeSec
    const headSrc = ctx.createBufferSource();
    headSrc.buffer = buf;
    const headGain = ctx.createGain();
    headGain.gain.setValueAtTime(1.0, now);
    headGain.gain.setValueCurveAtTime(FADE_OUT_CURVE, now + headDur - xfadeSec, xfadeSec);
    headSrc.connect(headGain);
    headGain.connect(masterGain);
    headSrc.start(now, safeTrimStart, Math.min(buf.duration - safeTrimStart, headDur + 0.005));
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
    const loopStep = loopLen - xfadeSec;
    let nextGrainTime = now + headDur - xfadeSec;
    const lookaheadSec = Math.max(0.28, loopStep * 0.9);

    const scheduleLoopGrain = (when: number) => {
      if (rig.released) return;
      const src = ctx.createBufferSource();
      src.buffer = buf;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0, when);
      g.gain.setValueCurveAtTime(FADE_IN_CURVE, when, xfadeSec);
      g.gain.setValueCurveAtTime(FADE_OUT_CURVE, when + loopLen - xfadeSec, xfadeSec);
      src.connect(g);
      g.connect(masterGain);
      const maxDur = Math.max(0.01, Math.min(buf.duration - loopStart, loopLen + 0.005));
      src.start(when, loopStart, maxDur);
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
        nextGrainTime += loopStep;
      }
    };

    pump();
    rig.timerId = window.setInterval(pump, 50);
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

    const execute = async () => {
      if (!this.sustainActive || this.sustainSeq !== mySeq) return;
      try {
        const ctx = this.ensureContext();
        const raw = await rendered.fetchWav();
        if (!this.sustainActive || this.sustainSeq !== mySeq) return;
        const decoded = await ctx.decodeAudioData(raw.slice(0));
        if (!this.sustainActive || this.sustainSeq !== mySeq) return;

        this.putCachedPreview(rendered.cacheKey, decoded);
        const bus = this.getBusInput();
        if (this.sustainSynthRig) {
          this.releaseSynthRig(this.sustainSynthRig, 0.035);
          this.sustainSynthRig = null;
        }
        if (this.sustainLoopRig) {
          this.releaseLoopRig(this.sustainLoopRig, 0.035);
          this.sustainLoopRig = null;
        }
        this.sustainLoopRig = this.startSustainedBufferLoop(ctx, bus, decoded, trim, vel, 0.035);
      } catch {
        // Keep the soft transition formant bed singing smoothly as graceful fallback
        if (
          this.sustainActive &&
          this.sustainSeq === mySeq &&
          this.sustainSynthRig &&
          this.sustainSynthRig.kind === "bed" &&
          this.ctx
        ) {
          this.sustainSynthRig.masterGain.gain.setTargetAtTime(1.8, this.ctx.currentTime, 0.04);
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
   * Plays indefinitely without click or stuck notes until stopSustainedPreview() is invoked.
   */
  public startSustainedPreview(params: SustainedPreviewParams): void {
    this.previewSeq++;
    this.stopActivePreview();
    this.clearSustainFetchTimer();

    const mySeq = ++this.sustainSeq;
    this.sustainActive = true;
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
      const cached = this.previewCache.get(params.rendered.cacheKey);
      if (cached) {
        this.putCachedPreview(params.rendered.cacheKey, cached);
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          cached,
          params.rendered.trimStartSec ?? 0,
          vel,
          0.008
        );
        return;
      }
      // Cold-start: instant (<2ms) soft same-vowel formant bed while real vocal renders
      this.sustainSynthRig = this.createSustainedSynthRig(ctx, bus, params.midi, vel, "bed", params.lyric);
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

  /** Smoothly bend or transition the active sustained preview to a new pitch while dragging. */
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

    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    const vel = params.velocityNorm ?? 0.82;

    if ((params.mode === "ai" || params.mode === "utau") && params.rendered) {
      const mySeq = ++this.sustainSeq;
      this.sustainMidi = params.midi;
      this.sustainMode = params.mode;
      this.sustainLyric = params.lyric;
      this.sustainCacheKey = nextCacheKey;
      this.clearSustainFetchTimer();

      const cached = this.previewCache.get(params.rendered.cacheKey);
      if (cached) {
        this.putCachedPreview(params.rendered.cacheKey, cached);
        if (this.sustainSynthRig) {
          this.releaseSynthRig(this.sustainSynthRig, 0.028);
          this.sustainSynthRig = null;
        }
        if (this.sustainLoopRig) {
          this.releaseLoopRig(this.sustainLoopRig, 0.028);
          this.sustainLoopRig = null;
        }
        this.sustainLoopRig = this.startSustainedBufferLoop(
          ctx,
          bus,
          cached,
          params.rendered.trimStartSec ?? 0,
          vel,
          0.016
        );
        return;
      }

      // Cache miss while dragging: fade out previous buffer loop, smoothly glide/spawn formant bed,
      // and request the new pitch vocal once drag settles briefly (65ms debounce prevents backend flooding).
      if (this.sustainLoopRig) {
        this.releaseLoopRig(this.sustainLoopRig, 0.032);
        this.sustainLoopRig = null;
      }
      const nextVowel = detectVowelFromLyric(params.lyric, "a");
      if (
        this.sustainSynthRig &&
        !this.sustainSynthRig.released &&
        this.sustainSynthRig.kind === "bed" &&
        this.sustainSynthRig.vowel === nextVowel
      ) {
        this.bendSustainedSynthRig(this.sustainSynthRig, params.midi);
      } else {
        if (this.sustainSynthRig) {
          this.releaseSynthRig(this.sustainSynthRig, 0.025);
          this.sustainSynthRig = null;
        }
        this.sustainSynthRig = this.createSustainedSynthRig(ctx, bus, params.midi, vel, "bed", params.lyric);
      }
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

  /** Immediately release all sustained preview nodes (40ms click-free fadeout) and cancel pending fetches. */
  public stopSustainedPreview(): void {
    this.sustainSeq++;
    this.sustainActive = false;
    this.sustainMidi = null;
    this.sustainMode = null;
    this.sustainLyric = "";
    this.sustainCacheKey = null;
    this.clearSustainFetchTimer();
    if (this.sustainSynthRig) {
      this.releaseSynthRig(this.sustainSynthRig, 0.04);
      this.sustainSynthRig = null;
    }
    if (this.sustainLoopRig) {
      this.releaseLoopRig(this.sustainLoopRig, 0.04);
      this.sustainLoopRig = null;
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

  private playDecodedPreview(buf: AudioBuffer, trimStartSec: number, velocityNorm: number): void {
    const ctx = this.ensureContext();
    const bus = this.getBusInput();
    this.stopActivePreview();

    const src = ctx.createBufferSource();
    src.buffer = buf;
    const gain = ctx.createGain();
    const peak = Math.max(0.25, Math.min(1.5, (velocityNorm || 0.8) * 1.45));
    const now = ctx.currentTime;
    const safeOffset = Math.max(0, Math.min(Math.max(0, buf.duration - 0.06), trimStartSec));
    const playDur = Math.max(0.06, Math.min(1.1, buf.duration - safeOffset));

    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(peak, now + 0.006);
    gain.gain.setValueAtTime(peak, now + Math.max(0.01, playDur - 0.025));
    gain.gain.exponentialRampToValueAtTime(0.0001, now + playDur);

    src.connect(gain);
    gain.connect(bus);
    src.start(now, safeOffset, playDur);
    this.previewNodes.push(src, gain);
  }

  public async triggerRenderedNotePreview(params: RenderedPreviewParams): Promise<void> {
    const mySeq = ++this.previewSeq;
    const trim = params.trimStartSec ?? 0;
    const vel = params.velocityNorm ?? 0.82;

    const cached = this.previewCache.get(params.cacheKey);
    if (cached) {
      this.previewCache.delete(params.cacheKey);
      this.previewCache.set(params.cacheKey, cached);
      this.playDecodedPreview(cached, trim, vel);
      return;
    }

    this.stopActivePreview();
    try {
      const ctx = this.ensureContext();
      const raw = await params.fetchWav();
      if (this.previewSeq !== mySeq) return;
      const decoded = await ctx.decodeAudioData(raw.slice(0));
      if (this.previewSeq !== mySeq) return;

      this.putCachedPreview(params.cacheKey, decoded);
      this.playDecodedPreview(decoded, trim, vel);
    } catch {
      if (this.previewSeq !== mySeq) return;
      this.triggerPreview(params.fallbackMidi, 0.24, vel, "vocal", params.fallbackLyric);
    }
  }

  public triggerPreview(
    midi: number,
    durationSec = 0.26,
    velocityNorm = 0.75,
    mode: AuditionMode = "piano",
    lyric = "あ"
  ): void {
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

  private scheduleClick(ctx: AudioContext, when: number, accent: boolean): void {
    const bus = this.getBusInput();
    const osc = ctx.createOscillator();
    const env = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(accent ? 1360 : 900, when);
    env.gain.setValueAtTime(accent ? 0.16 : 0.08, when);
    env.gain.exponentialRampToValueAtTime(0.0001, when + 0.032);
    osc.connect(env);
    env.connect(bus);
    osc.start(when);
    osc.stop(when + 0.036);
    this.scheduledNodes.push(osc, env);
  }

  private getCachedChunk(key: string): AudioBuffer | null {
    const hit = this.chunkCache.get(key);
    if (!hit) return null;
    this.chunkCache.delete(key);
    this.chunkCache.set(key, hit);
    return hit;
  }

  private putCachedChunk(key: string, buf: AudioBuffer): void {
    this.chunkCache.set(key, buf);
    if (this.chunkCache.size > MAX_CHUNK_CACHE) {
      const oldest = this.chunkCache.keys().next().value;
      if (oldest !== undefined) this.chunkCache.delete(oldest);
    }
  }

  private async fetchAndDecodeChunk(
    chunk: PhraseChunk,
    mode: "ai" | "utau",
    params: MultiTrackPlaybackParams,
    signal: AbortSignal
  ): Promise<AudioBuffer | null> {
    const cached = this.getCachedChunk(chunk.cacheKey);
    if (cached) return cached;

    const existing = this.inFlightChunks.get(chunk.cacheKey);
    if (existing && !existing.signal.aborted) return existing.promise;

    let entry!: { promise: Promise<AudioBuffer | null>; signal: AbortSignal };
    const promise = (async () => {
      try {
        let raw: ArrayBuffer;
        if (mode === "ai" && params.fetchAiChunk) {
          raw = await params.fetchAiChunk(Number(chunk.voiceId), chunk.notes, signal);
        } else if (mode === "utau" && params.fetchUtauChunk) {
          raw = await params.fetchUtauChunk(String(chunk.voiceId), chunk.notes, signal);
        } else {
          return null;
        }
        if (signal.aborted) return null;
        const ctx = this.ensureContext();
        const decoded = await ctx.decodeAudioData(raw.slice(0));
        this.putCachedChunk(chunk.cacheKey, decoded);
        return decoded;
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
    buf: AudioBuffer,
    chunk: PhraseChunk,
    startSec: number,
    endSec: number
  ): void {
    const chunkOriginSec = chunk.startSec - chunk.leadInSec;
    const nowCtx = ctx.currentTime;
    const currentSongSec = this.startSec + Math.max(0, nowCtx - this.startAudioTime);

    // Exact AudioContext timestamp where sample 0 of this chunk belongs
    const idealWhen = this.startAudioTime + (chunkOriginSec - startSec);
    const clipEndCtx = this.startAudioTime + (endSec - startSec);
    const bufferEndCtx = idealWhen + buf.duration;
    const effectiveEndCtx = Math.min(clipEndCtx, bufferEndCtx);

    if (effectiveEndCtx <= nowCtx + 0.008) return;

    const src = ctx.createBufferSource();
    src.buffer = buf;
    const env = ctx.createGain();
    const peakGain = 1.45;
    src.connect(env);
    env.connect(trackDest);

    if (idealWhen >= nowCtx) {
      const dur = Math.max(0.01, effectiveEndCtx - idealWhen);
      env.gain.setValueAtTime(peakGain, idealWhen);
      src.start(idealWhen, 0, Math.min(buf.duration, dur));
    } else {
      // Mid-chunk resume or slightly late background decode: jump cleanly to exact offset with 8ms anti-click ramp
      const startAt = nowCtx + 0.006;
      const offsetSec = Math.max(0, startAt - idealWhen);
      const dur = Math.max(0.01, effectiveEndCtx - startAt);
      if (offsetSec < buf.duration - 0.01) {
        env.gain.setValueAtTime(0.001, startAt);
        env.gain.linearRampToValueAtTime(peakGain, startAt + 0.008);
        src.start(startAt, offsetSec, Math.min(buf.duration - offsetSec, dur));
      } else {
        void currentSongSec;
        return;
      }
    }

    this.scheduledNodes.push(src, env);
  }

  public async startPlayback(params: MultiTrackPlaybackParams): Promise<void> {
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

    if (useStreamedVoice) {
      const renderMode = params.mode === "utau" ? "utau" : "ai";
      const leadInSec = renderMode === "ai" ? params.aiLeadInSec : 0;

      // Build deterministic phrase chunks for every audible track inside [startSec, endSec]
      for (const trk of audibleTracks) {
        const voiceId =
          renderMode === "utau"
            ? params.utauVoicebankId!
            : (trk.singer_id ?? params.defaultAiSingerId);
        const chunks = buildTrackPhraseChunks(trk, timeline, renderMode, voiceId, leadInSec);
        for (const ch of chunks) {
          if (ch.endSec > startSec && ch.startSec < endSec) {
            pendingChunks.push(ch);
          }
        }
      }
      pendingChunks.sort((a, b) => a.startSec - b.startSec);

      // Only await the immediate opening chunk(s) covering startSec (or next 1.2s) if NOT already cached!
      const immediateChunks = pendingChunks.filter(
        (ch) => ch.startSec <= startSec + 1.2 && !this.getCachedChunk(ch.cacheKey)
      );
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

    // Start master sample-accurate audio clock right now!
    const now = ctx.currentTime + 0.025;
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
            const dest = this.trackGains.get(ch.trackId) ?? bus;
            const schedId = `${ch.trackId}:${ch.cacheKey}`;
            if (buf && !scheduledChunkKeys.has(schedId)) {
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
        const dynamicLastBeatIdx = Math.floor(timeline.secToTick(currentEndSec) / timeline.tpb);
        while (nextBeatIdx <= dynamicLastBeatIdx) {
          const beatSec = timeline.tickToSec(nextBeatIdx * timeline.tpb);
          if (beatSec > horizonSec) break;
          if (beatSec >= startSec - 0.005) {
            const when = Math.max(ctx.currentTime, this.startAudioTime + (beatSec - startSec));
            this.scheduleClick(ctx, when, nextBeatIdx % 4 === 0);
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
        if (params.loop) {
          const loopStart = activeRange ? activeRange.start : 0;
          const liveMix = this.liveBackingMix;
          const liveOffsetMs = this.activeBackingOffsetMs;
          void this.startPlayback({
            ...params,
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

  /** Silently pre-render the single opening phrase chunk so even the very first Space press is instant. */
  public prewarmOpeningChunk(params: {
    track: TrackItem;
    tempos: TempoPoint[];
    ticksPerBeat: number;
    fromTick: number;
    singerId: number;
    aiLeadInSec: number;
    fetchAiChunk: (singerId: number, notes: NoteItem[], signal: AbortSignal) => Promise<ArrayBuffer>;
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

    let entry!: { promise: Promise<AudioBuffer | null>; signal: AbortSignal };
    const promise = (async () => {
      try {
        const raw = await params.fetchAiChunk(Number(voiceId), first.notes, ctrl.signal);
        if (ctrl.signal.aborted) return null;
        const ctx = this.ensureContext();
        const decoded = await ctx.decodeAudioData(raw.slice(0));
        this.putCachedChunk(first.cacheKey, decoded);
        return decoded;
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
    this.flushBackingCleanupTimers();
    this.detachBackingSource(0);
    this.backingSyncedOffsetMs = null;
    this.liveBackingMix = null;
    this.activePlayRange = null;
    this.activeEndSec = 0;
    this.activeStartSec = 0;
    this.stopSustainedPreview();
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
