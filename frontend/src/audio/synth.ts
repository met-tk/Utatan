/**
 * Studio-grade multi-engine Web Audio audition synthesizer:
 * 1. Electric Piano (warm harmonic synthesis)
 * 2. Japanese Formant Vocal Preview (real-time F1/F2/F3 vowel formants + vibrato + consonant breath)
 * 3. Hybrid (Vocal formant + gentle piano pitch anchor)
 * 4. External WAV buffer playback (for UTAU oto.ini voicebanks & VOICEVOX Singing renders)
 * 5. Synchronized backing / guide audio track playback (.wav / .mp3 / .ogg)
 */
import type { AuditionMode, NoteItem, TempoPoint } from "../types";

function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

type JapaneseVowel = "a" | "i" | "u" | "e" | "o" | "n";

// Female Japanese singing formant frequencies [F1, F2, F3] Hz and relative gains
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

export interface PlaybackParams {
  notes: NoteItem[];
  tempos: TempoPoint[];
  ticksPerBeat: number;
  fromTick: number;
  playRange?: { start: number; end: number } | null;
  loop: boolean;
  metronome: boolean;
  mode: AuditionMode;
  backingVolume: number;
  renderedWavBuffer?: ArrayBuffer | null;
  renderedStartTick?: number;
  onTick: (tick: number) => void;
  onEnded: () => void;
}

export interface RenderedPreviewParams {
  cacheKey: string;
  fetchWav: () => Promise<ArrayBuffer>;
  trimStartSec?: number;
  velocityNorm?: number;
  fallbackMidi: number;
  fallbackLyric: string;
}

const MAX_PREVIEW_CACHE = 96;

export class StudioAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private noiseBuffer: AudioBuffer | null = null;
  private backingBuffer: AudioBuffer | null = null;
  private backingName: string | null = null;
  private rafId: number | null = null;
  private scheduledNodes: AudioNode[] = [];
  private previewNodes: AudioNode[] = [];
  private previewCache: Map<string, AudioBuffer> = new Map();
  private previewSeq = 0;
  private isPlaying = false;
  private startAudioTime = 0;
  private startTick = 0;
  private currentBpm = 120;
  private tpb = 480;

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = 0.3;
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

  public async loadBackingAudio(file: File): Promise<string> {
    const ctx = this.ensureContext();
    const arr = await file.arrayBuffer();
    this.backingBuffer = await ctx.decodeAudioData(arr.slice(0));
    this.backingName = file.name;
    return file.name;
  }

  public clearBackingAudio(): void {
    this.backingBuffer = null;
    this.backingName = null;
  }

  public getBackingName(): string | null {
    return this.backingName;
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
    if (!this.masterGain) return;
    this.stopActivePreview();

    const src = ctx.createBufferSource();
    src.buffer = buf;
    const gain = ctx.createGain();
    const peak = Math.max(0.25, Math.min(1.5, (velocityNorm || 0.8) * 1.45));
    const now = ctx.currentTime;
    const safeOffset = Math.max(0, Math.min(Math.max(0, buf.duration - 0.06), trimStartSec));
    const playDur = Math.max(0.06, Math.min(1.1, buf.duration - safeOffset));

    // Tiny 4ms de-click fade-in when trimming silent lead-in
    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(peak, now + 0.006);
    gain.gain.setValueAtTime(peak, now + Math.max(0.01, playDur - 0.025));
    gain.gain.exponentialRampToValueAtTime(0.0001, now + playDur);

    src.connect(gain);
    gain.connect(this.masterGain);
    src.start(now, safeOffset, playDur);
    this.previewNodes.push(src, gain);
  }

  /**
   * Sing a single note's real AI / UTAU pronunciation with decoded AudioBuffer LRU caching
   * and silent lead-in trimming for crisp hardware-like click response.
   */
  public async triggerRenderedNotePreview(params: RenderedPreviewParams): Promise<void> {
    const mySeq = ++this.previewSeq;
    const trim = params.trimStartSec ?? 0;
    const vel = params.velocityNorm ?? 0.82;

    const cached = this.previewCache.get(params.cacheKey);
    if (cached) {
      // Refresh LRU position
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

      this.previewCache.set(params.cacheKey, decoded);
      if (this.previewCache.size > MAX_PREVIEW_CACHE) {
        const oldestKey = this.previewCache.keys().next().value;
        if (oldestKey !== undefined) this.previewCache.delete(oldestKey);
      }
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
    const beforeLen = this.scheduledNodes.length;
    if (mode === "vocal") {
      this.scheduleVocalFormant(ctx, midi, ctx.currentTime, durationSec, velocityNorm, detectVowelFromLyric(lyric, "a"), hasConsonantAttack(lyric));
    } else if (mode === "hybrid" || mode === "ai") {
      this.schedulePianoTone(ctx, midi, ctx.currentTime, durationSec, velocityNorm * 0.42);
      this.scheduleVocalFormant(ctx, midi, ctx.currentTime, durationSec, velocityNorm * 0.85, detectVowelFromLyric(lyric, "a"), hasConsonantAttack(lyric));
    } else {
      this.schedulePianoTone(ctx, midi, ctx.currentTime, durationSec, velocityNorm);
    }
    const added = this.scheduledNodes.splice(beforeLen);
    this.previewNodes.push(...added);
  }

  private schedulePianoTone(
    ctx: AudioContext,
    midi: number,
    when: number,
    durationSec: number,
    velocityNorm = 0.7
  ): void {
    if (!this.masterGain) return;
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
    env.connect(this.masterGain);

    oscMain.start(when);
    oscHarm.start(when);
    oscMain.stop(releaseAt + 0.1);
    oscHarm.stop(releaseAt + 0.1);

    this.scheduledNodes.push(oscMain, oscHarm, env);
  }

  /** Real-time 3-formant Japanese vocal preview synthesizer with natural vibrato. */
  private scheduleVocalFormant(
    ctx: AudioContext,
    midi: number,
    when: number,
    durationSec: number,
    velocityNorm: number,
    vowel: JapaneseVowel,
    consonantBurst: boolean
  ): void {
    if (!this.masterGain) return;
    const freq = midiToFreq(midi);
    const releaseAt = when + Math.max(0.06, durationSec);

    // Glottal sawtooth + warm sub-sine oscillator
    const glottal = ctx.createOscillator();
    glottal.type = "sawtooth";
    glottal.frequency.setValueAtTime(freq, when);

    // Subtle singing vibrato on sustained notes (> 0.25s)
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
      this.scheduledNodes.push(vib, vibGain);
    }

    const noteEnv = ctx.createGain();
    const peak = Math.max(0.06, Math.min(1, velocityNorm)) * 0.55;
    noteEnv.gain.setValueAtTime(0.0001, when);
    noteEnv.gain.linearRampToValueAtTime(peak, when + 0.022);
    noteEnv.gain.setValueAtTime(peak * 0.9, releaseAt);
    noteEnv.gain.exponentialRampToValueAtTime(0.0001, releaseAt + 0.08);

    // Soft spectral tilt filter
    const tilt = ctx.createBiquadFilter();
    tilt.type = "lowpass";
    tilt.frequency.setValueAtTime(3600, when);
    glottal.connect(tilt);

    // 3 parallel Japanese vowel formant bandpass resonators
    const formants = VOWEL_FORMANTS[vowel];
    for (const [fHz, qVal, gainWeight] of formants) {
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(fHz, when);
      bp.Q.setValueAtTime(qVal, when);
      const fg = ctx.createGain();
      fg.gain.setValueAtTime(gainWeight, when);
      tilt.connect(bp);
      bp.connect(fg);
      fg.connect(noteEnv);
      this.scheduledNodes.push(bp, fg);
    }

    // Subtle breathy consonant transient for articulation clarity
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
      nGain.connect(this.masterGain);
      nSrc.start(when);
      this.scheduledNodes.push(nSrc, nFilter, nGain);
    }

    noteEnv.connect(this.masterGain);
    glottal.start(when);
    glottal.stop(releaseAt + 0.09);
    this.scheduledNodes.push(glottal, tilt, noteEnv);
  }

  private scheduleClick(ctx: AudioContext, when: number, accent: boolean): void {
    if (!this.masterGain) return;
    const osc = ctx.createOscillator();
    const env = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(accent ? 1360 : 900, when);
    env.gain.setValueAtTime(accent ? 0.16 : 0.08, when);
    env.gain.exponentialRampToValueAtTime(0.0001, when + 0.032);
    osc.connect(env);
    env.connect(this.masterGain);
    osc.start(when);
    osc.stop(when + 0.036);
    this.scheduledNodes.push(osc, env);
  }

  public async startPlayback(params: PlaybackParams): Promise<void> {
    this.stop();
    this.previewSeq++;
    this.stopActivePreview();
    const ctx = this.ensureContext();
    this.tpb = params.ticksPerBeat || 480;
    this.currentBpm = params.tempos[0]?.bpm || 120;
    const secPerTick = 60 / (this.currentBpm * this.tpb);

    const activeRange =
      params.playRange && params.playRange.end > params.playRange.start ? params.playRange : null;
    const startFrom = activeRange
      ? params.fromTick >= activeRange.start && params.fromTick < activeRange.end
        ? params.fromTick
        : activeRange.start
      : params.fromTick;

    const maxNoteEnd = params.notes.reduce(
      (acc, n) => Math.max(acc, n.start_pos + n.length),
      this.tpb * 4
    );
    const endTick = activeRange
      ? activeRange.end
      : Math.max(maxNoteEnd + this.tpb, startFrom + this.tpb);

    // Decode pre-rendered external voicebank WAV (UTAU / VOICEVOX) if supplied
    let decodedExternal: AudioBuffer | null = null;
    if (params.renderedWavBuffer) {
      try {
        decodedExternal = await ctx.decodeAudioData(params.renderedWavBuffer.slice(0));
      } catch {
        decodedExternal = null;
      }
    }

    const now = ctx.currentTime + 0.03;
    this.startAudioTime = now;
    this.startTick = startFrom;
    this.isPlaying = true;

    // 1. Synchronized Backing / Guide Audio Track
    if (this.backingBuffer && params.backingVolume > 0.01 && this.masterGain) {
      const bSrc = ctx.createBufferSource();
      bSrc.buffer = this.backingBuffer;
      const bGain = ctx.createGain();
      bGain.gain.setValueAtTime(params.backingVolume * 1.4, now);
      bSrc.connect(bGain);
      bGain.connect(this.masterGain);
      const offsetSec = Math.max(0, startFrom * secPerTick);
      const playDurSec = Math.max(0.05, (endTick - startFrom) * secPerTick);
      if (offsetSec < this.backingBuffer.duration) {
        bSrc.start(now, offsetSec, Math.min(playDurSec, this.backingBuffer.duration - offsetSec));
        this.scheduledNodes.push(bSrc, bGain);
      }
    }

    // 2. External Rendered Voicebank WAV OR Built-in Vocal/Piano Synthesizer
    if (decodedExternal && this.masterGain) {
      const extSrc = ctx.createBufferSource();
      extSrc.buffer = decodedExternal;
      const extGain = ctx.createGain();
      extGain.gain.setValueAtTime(1.4, now);
      extSrc.connect(extGain);
      extGain.connect(this.masterGain);
      const wavOriginTick = params.renderedStartTick ?? startFrom;
      const deltaSec = (wavOriginTick - startFrom) * secPerTick;
      const windowDurSec = Math.max(0.05, (endTick - startFrom) * secPerTick);
      if (deltaSec >= 0) {
        const maxPlay = Math.max(0.02, windowDurSec - deltaSec);
        extSrc.start(now + deltaSec, 0, Math.min(decodedExternal.duration, maxPlay));
      } else if (-deltaSec < decodedExternal.duration) {
        extSrc.start(now, -deltaSec, Math.min(decodedExternal.duration + deltaSec, windowDurSec));
      }
      this.scheduledNodes.push(extSrc, extGain);
    } else {
      let lastVowel: JapaneseVowel = "a";
      for (const note of params.notes) {
        if (note.is_skipped) continue;
        const noteEnd = note.start_pos + note.length;
        if (noteEnd <= startFrom || note.start_pos >= endTick) continue;
        const effStart = Math.max(note.start_pos, startFrom);
        const effEnd = Math.min(noteEnd, endTick);
        const when = now + (effStart - startFrom) * secPerTick;
        const durSec = Math.max(0.05, (effEnd - effStart) * secPerTick * 0.94);
        const velNorm = Math.max(0.15, Math.min(1, (note.velocity || 80) / 127));
        const lyr = note.custom_lyric || note.lyric || "あ";
        const vowel = detectVowelFromLyric(lyr, lastVowel);
        if (!note.is_slur) lastVowel = vowel;

        if (params.mode === "vocal") {
          this.scheduleVocalFormant(
            ctx,
            note.key_number,
            when,
            durSec,
            note.is_slur ? velNorm * 0.8 : velNorm,
            vowel,
            !note.is_slur && hasConsonantAttack(lyr)
          );
        } else if (params.mode === "hybrid") {
          this.schedulePianoTone(ctx, note.key_number, when, durSec, velNorm * 0.36);
          this.scheduleVocalFormant(
            ctx,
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
            note.key_number,
            when,
            durSec,
            note.is_slur ? velNorm * 0.72 : velNorm
          );
        }
      }
    }

    // 3. Metronome Clicks
    if (params.metronome) {
      const firstBeat = Math.ceil(startFrom / this.tpb);
      const lastBeat = Math.floor(endTick / this.tpb);
      for (let b = firstBeat; b <= lastBeat; b++) {
        const beatTick = b * this.tpb;
        const when = now + (beatTick - startFrom) * secPerTick;
        this.scheduleClick(ctx, when, b % 4 === 0);
      }
    }

    const tickLoop = () => {
      if (!this.isPlaying || !this.ctx) return;
      const elapsed = Math.max(0, this.ctx.currentTime - this.startAudioTime);
      const curTick = this.startTick + elapsed / secPerTick;
      if (curTick >= endTick) {
        if (params.loop) {
          const loopStart = activeRange ? activeRange.start : 0;
          void this.startPlayback({ ...params, fromTick: loopStart });
          return;
        }
        this.stop();
        params.onTick(activeRange ? activeRange.start : startFrom);
        params.onEnded();
        return;
      }
      params.onTick(curTick);
      this.rafId = requestAnimationFrame(tickLoop);
    };
    this.rafId = requestAnimationFrame(tickLoop);
  }

  public stop(): void {
    this.isPlaying = false;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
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
  }
}

export const audioEngine = new StudioAudioEngine();
