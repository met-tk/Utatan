import React, { useEffect, useState } from "react";
import type { BackingAudioMeta } from "../audio/synth";
import {
  LYRIC_LANGUAGE_LABELS,
  TRACK_COLORS,
  formatLangBracket,
  formatLangShort,
  getSupportedLyricLanguages,
  type AuditionMode,
  type BuiltinSingerInfo,
  type InstalledDiffSingerBank,
  type LyricLanguage,
  type TrackItem,
} from "../types";
import {
  IconAudioTrack,
  IconDuplicate,
  IconEye,
  IconEyeOff,
  IconOffset,
  IconPlus,
  IconReplace,
  IconSnapPlayhead,
  IconTrash,
  IconVoiceWave,
  IconWaveform,
} from "./Icons";

export interface TrackVoiceSelection {
  singerId: number | null;
  diffsingerBankId: string | null;
  diffsingerSpeaker: string | null;
  lyricLanguage?: LyricLanguage | null;
}

interface TrackDockProps {
  tracks: TrackItem[];
  activeTrackIndex: number;
  projectLanguage: LyricLanguage;
  auditionMode: AuditionMode;
  builtinSingers: BuiltinSingerInfo[];
  installedDiffSingers: InstalledDiffSingerBank[];
  defaultAiSingerId: number;
  defaultDiffsingerBankId: string | null;
  defaultDiffsingerSpeaker: string | null;
  showGhostsGlobal: boolean;
  ticksPerBeat: number;
  gridTicks: number;
  backingMeta: BackingAudioMeta | null;
  backingVolume: number;
  backingMuted: boolean;
  backingOffsetMs: number;
  onImportBackingClick: () => void;
  onClearBacking: () => void;
  onToggleBackingMute: () => void;
  onChangeBackingVolume: (volume: number) => void;
  onChangeBackingOffsetMs: (nextMs: number) => void;
  onAlignBackingToPlayhead: () => void;
  onShiftTrackTicks: (index: number, deltaTicks: number) => void;
  onAlignTrackToPlayhead: (index: number) => void;
  onSelectTrack: (index: number) => void;
  onAddTrack: () => void;
  onDuplicateTrack: (index: number) => void;
  onDeleteTrack: (index: number) => void;
  onRenameTrack: (index: number, name: string) => void;
  onToggleMute: (index: number) => void;
  onToggleSolo: (index: number) => void;
  onChangeVolume: (index: number, volume: number) => void;
  onCycleColor: (index: number) => void;
  onChangeTrackVoice: (index: number, selection: TrackVoiceSelection) => void;
  onChangeTrackLanguage: (trackIndex: number, lang: LyricLanguage) => void;
  onToggleTrackGhost: (index: number) => void;
  onToggleGhostsGlobal: () => void;
}

function formatDuration(sec: number): string {
  const safe = Math.max(0, Math.round(sec));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function formatOffsetMs(ms: number): string {
  const rounded = Math.round(ms);
  return `${rounded >= 0 ? "+" : ""}${rounded}ms`;
}

function gridStepLabel(gridTicks: number): string {
  if (gridTicks >= 480) return "1/4";
  if (gridTicks >= 240) return "1/8";
  if (gridTicks >= 120) return "1/16";
  return "1/32";
}

export const TrackDock: React.FC<TrackDockProps> = ({
  tracks,
  activeTrackIndex,
  projectLanguage,
  auditionMode,
  builtinSingers,
  installedDiffSingers,
  defaultAiSingerId,
  defaultDiffsingerBankId,
  defaultDiffsingerSpeaker,
  showGhostsGlobal,
  ticksPerBeat,
  gridTicks,
  backingMeta,
  backingVolume,
  backingMuted,
  backingOffsetMs,
  onImportBackingClick,
  onClearBacking,
  onToggleBackingMute,
  onChangeBackingVolume,
  onChangeBackingOffsetMs,
  onAlignBackingToPlayhead,
  onShiftTrackTicks,
  onAlignTrackToPlayhead,
  onSelectTrack,
  onAddTrack,
  onDuplicateTrack,
  onDeleteTrack,
  onRenameTrack,
  onToggleMute,
  onToggleSolo,
  onChangeVolume,
  onCycleColor,
  onChangeTrackVoice,
  onChangeTrackLanguage,
  onToggleTrackGhost,
  onToggleGhostsGlobal,
}) => {
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [draftName, setDraftName] = useState<string>("");
  const [offsetEditing, setOffsetEditing] = useState<boolean>(false);
  const [offsetDraft, setOffsetDraft] = useState<string>("0");

  useEffect(() => {
    if (!offsetEditing) {
      setOffsetDraft(String(Math.round(backingOffsetMs)));
    }
  }, [backingOffsetMs, offsetEditing]);

  const hasSolo = tracks.some((t) => t.solo);
  const beatStep = Math.max(60, Math.round(ticksPerBeat || 480));
  const gridStep = gridTicks > 0 ? gridTicks : 60;
  const gridShort = gridStepLabel(gridStep);

  const commitRename = (idx: number) => {
    const trimmed = draftName.trim();
    if (trimmed) onRenameTrack(idx, trimmed);
    setEditingIdx(null);
  };

  const commitOffsetDraft = () => {
    setOffsetEditing(false);
    const cleaned = offsetDraft.trim().replace(/ms$/i, "");
    if (!cleaned) {
      onChangeBackingOffsetMs(0);
      return;
    }
    const parsed = Number(cleaned);
    if (Number.isFinite(parsed)) {
      onChangeBackingOffsetMs(Math.round(parsed));
    }
  };

  return (
    <aside className="track-dock" aria-label="Multi-Track Mixer">
      <div className="track-dock-header">
        <span className="track-dock-count">
          {activeTrackIndex + 1}/{tracks.length}
        </span>

        <div className="track-dock-actions">
          <button
            className={`icon-btn ${backingMeta ? "active" : ""}`}
            aria-label="Import Backing Audio"
            data-tip={backingMeta ? `替换伴奏：${backingMeta.name}` : "导入伴奏音频"}
            onClick={onImportBackingClick}
          >
            <IconAudioTrack size={13} />
          </button>

          <button
            className={`icon-btn ${showGhostsGlobal ? "active" : ""}`}
            aria-label="Toggle Ghost Notes"
            data-tip={showGhostsGlobal ? "隐藏卷帘中的他轨参考音符" : "在卷帘中叠加显示他轨半透明参考音符"}
            onClick={onToggleGhostsGlobal}
          >
            {showGhostsGlobal ? <IconEye size={13} /> : <IconEyeOff size={13} />}
          </button>

          <button
            className="icon-btn"
            aria-label="Add Vocal Track"
            data-tip="新建人声轨道"
            onClick={onAddTrack}
          >
            <IconPlus size={13} />
          </button>
        </div>
      </div>

      <div className="track-dock-list">
        {/* Independent Top Backing / Instrumental Track Card */}
        {backingMeta ? (
          <div
            className={`track-card backing-card ${backingMuted ? "muted-state" : ""}`}
            aria-label="Backing Track"
          >
            <div className="track-color-bar backing-bar" />
            <div className="track-card-body">
              <div className="track-card-top">
                <IconWaveform size={12} className="backing-wave-ico" />
                <span
                  className="track-card-name"
                  data-tip={`${backingMeta.name}（${formatDuration(backingMeta.durationSec)}，卷帘波形轨可直接拖动吸附，按住 Ctrl 自由放置）`}
                >
                  {backingMeta.name}
                </span>
                <span className="track-card-notes">
                  {formatDuration(backingMeta.durationSec)}
                </span>
              </div>

              <div className="track-card-controls">
                <button
                  className={`ms-btn mute ${backingMuted ? "on" : ""}`}
                  aria-label="Mute Backing"
                  data-tip={backingMuted ? "取消伴奏静音" : "静音伴奏轨"}
                  onClick={onToggleBackingMute}
                >
                  M
                </button>

                <input
                  type="range"
                  className="track-vol-slider backing-vol-slider"
                  aria-label="Backing Volume"
                  min={0}
                  max={1}
                  step={0.02}
                  value={backingVolume}
                  data-tip={`伴奏音量 ${Math.round(backingVolume * 100)}%`}
                  onChange={(e) => onChangeBackingVolume(Number(e.target.value))}
                />

                <button
                  className="track-mini-btn"
                  aria-label="Replace Backing Audio"
                  data-tip="替换伴奏音频"
                  onClick={onImportBackingClick}
                >
                  <IconReplace size={11} />
                </button>

                <button
                  className="track-mini-btn danger"
                  aria-label="Remove Backing Audio"
                  data-tip="移除伴奏轨"
                  onClick={onClearBacking}
                >
                  <IconTrash size={11} />
                </button>
              </div>

              <div
                className="backing-align-row"
                data-tip="毫秒级伴奏时间轴对齐（也可直接在卷帘顶部波形轨上左右拖动）"
              >
                <button
                  className="align-step-btn"
                  aria-label="Shift Backing -100ms"
                  data-tip="伴奏提前 100ms"
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs - 100)}
                >
                  -100
                </button>
                <button
                  className="align-step-btn"
                  aria-label="Shift Backing -10ms"
                  data-tip="伴奏提前 10ms"
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs - 10)}
                >
                  -10
                </button>

                <input
                  type="text"
                  inputMode="numeric"
                  className={`backing-offset-pill ${offsetEditing ? "editing" : ""} ${Math.round(backingOffsetMs) !== 0 ? "nonzero" : ""}`}
                  aria-label="Backing Offset Milliseconds"
                  data-tip="单击输入毫秒偏移（方向键微调）/ 双击或右键归零 0ms（也可直接拖动卷帘波形轨）"
                  value={offsetEditing ? offsetDraft : formatOffsetMs(backingOffsetMs)}
                  onFocus={(e) => {
                    const raw = String(Math.round(backingOffsetMs));
                    setOffsetDraft(raw);
                    setOffsetEditing(true);
                    const el = e.currentTarget;
                    window.requestAnimationFrame(() => el.select());
                  }}
                  onChange={(e) => setOffsetDraft(e.target.value)}
                  onBlur={commitOffsetDraft}
                  onDoubleClick={(e) => {
                    e.preventDefault();
                    setOffsetEditing(false);
                    setOffsetDraft("0");
                    onChangeBackingOffsetMs(0);
                    e.currentTarget.blur();
                  }}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setOffsetEditing(false);
                    setOffsetDraft("0");
                    onChangeBackingOffsetMs(0);
                    e.currentTarget.blur();
                  }}
                  onKeyDown={(e) => {
                    e.stopPropagation();
                    if (e.key === "Enter") {
                      commitOffsetDraft();
                      e.currentTarget.blur();
                    } else if (e.key === "Escape") {
                      setOffsetEditing(false);
                      setOffsetDraft(String(Math.round(backingOffsetMs)));
                      e.currentTarget.blur();
                    } else if (e.key === "ArrowUp") {
                      e.preventDefault();
                      const step = e.shiftKey ? 10 : 1;
                      const next = Math.round((Number(offsetDraft) || 0) + step);
                      setOffsetDraft(String(next));
                      onChangeBackingOffsetMs(next);
                    } else if (e.key === "ArrowDown") {
                      e.preventDefault();
                      const step = e.shiftKey ? 10 : 1;
                      const next = Math.round((Number(offsetDraft) || 0) - step);
                      setOffsetDraft(String(next));
                      onChangeBackingOffsetMs(next);
                    }
                  }}
                />

                <button
                  className="align-step-btn"
                  aria-label="Shift Backing +10ms"
                  data-tip="伴奏延后 10ms"
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs + 10)}
                >
                  +10
                </button>
                <button
                  className="align-step-btn"
                  aria-label="Shift Backing +100ms"
                  data-tip="伴奏延后 100ms"
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs + 100)}
                >
                  +100
                </button>

                <button
                  className="align-step-btn snap"
                  aria-label="Align Backing to Playhead"
                  data-tip="将伴奏起点对齐至当前播放头"
                  onClick={onAlignBackingToPlayhead}
                >
                  <IconSnapPlayhead size={11} />
                </button>
              </div>
            </div>
          </div>
        ) : (
          <button
            className="backing-empty-card"
            aria-label="Import Backing Audio"
            data-tip="点击导入伴奏 / 参考音频（支持 .wav / .mp3 / .ogg / .flac / .m4a，亦可直接拖入窗口）"
            onClick={onImportBackingClick}
          >
            <IconWaveform size={15} className="backing-wave-ico" />
            <IconPlus size={12} />
          </button>
        )}

        {/* Vocal Tracks */}
        {tracks.map((trk, idx) => {
          const isActive = idx === activeTrackIndex;
          const color = trk.color || TRACK_COLORS[idx % TRACK_COLORS.length];
          const vol = typeof trk.volume === "number" ? trk.volume : 1.0;
          const ghostOn = trk.show_ghost !== false;
          const dimmedBySolo = hasSolo && !trk.solo;
          const isAudible = hasSolo ? trk.solo : !trk.muted;
          const filledCount = trk.notes.filter((n) => Boolean((n.custom_lyric || n.lyric || "").trim())).length;
          const hasNotes = trk.notes.length > 0;

          return (
            <div
              key={trk.id}
              className={`track-card ${isActive ? "active" : ""} ${!isAudible ? "muted-state" : ""}`}
              style={{ "--trk-color": color } as React.CSSProperties}
              onClick={() => onSelectTrack(idx)}
            >
              <button
                className="track-color-bar"
                aria-label="Cycle Track Color"
                data-tip="点击切换音轨色标"
                onClick={(e) => {
                  e.stopPropagation();
                  onCycleColor(idx);
                }}
              />

              <div className="track-card-body">
                <div className="track-card-top">
                  <span className="track-card-idx">T{idx + 1}</span>
                  {editingIdx === idx ? (
                    <input
                      className="track-rename-input"
                      autoFocus
                      value={draftName}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => setDraftName(e.target.value)}
                      onBlur={() => commitRename(idx)}
                      onKeyDown={(e) => {
                        if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                        if (e.key === "Enter") commitRename(idx);
                        if (e.key === "Escape") setEditingIdx(null);
                      }}
                    />
                  ) : (
                    <span
                      className="track-card-name"
                      data-tip="双击重命名音轨"
                      onDoubleClick={(e) => {
                        e.stopPropagation();
                        setDraftName(trk.name || `Vocal ${idx + 1}`);
                        setEditingIdx(idx);
                      }}
                    >
                      {trk.name || `Vocal ${idx + 1}`}
                    </span>
                  )}
                  <span className="track-card-notes" data-tip={`已填词 ${filledCount} / 共 ${trk.notes.length} 音符`}>
                    {trk.notes.length}
                  </span>
                </div>

                <div className="track-card-controls" onClick={(e) => e.stopPropagation()}>
                  <button
                    className={`ms-btn mute ${trk.muted ? "on" : ""}`}
                    aria-label="Mute Track"
                    data-tip={trk.muted ? "取消静音" : "静音此轨"}
                    onClick={() => onToggleMute(idx)}
                  >
                    M
                  </button>
                  <button
                    className={`ms-btn solo ${trk.solo ? "on" : ""} ${dimmedBySolo ? "dimmed" : ""}`}
                    aria-label="Solo Track"
                    data-tip={trk.solo ? "取消独奏" : "独奏此轨"}
                    onClick={() => onToggleSolo(idx)}
                  >
                    S
                  </button>

                  <input
                    type="range"
                    className="track-vol-slider"
                    aria-label="Track Volume"
                    min={0}
                    max={1.5}
                    step={0.05}
                    value={vol}
                    data-tip={`轨音量 ${Math.round(vol * 100)}%`}
                    onChange={(e) => onChangeVolume(idx, Number(e.target.value))}
                  />

                  {!isActive && (
                    <button
                      className={`track-mini-btn ${ghostOn && showGhostsGlobal ? "on" : ""}`}
                      aria-label="Toggle Track Ghost"
                      data-tip={ghostOn ? "隐藏此轨幽灵音符" : "显示此轨幽灵音符"}
                      onClick={() => onToggleTrackGhost(idx)}
                    >
                      {ghostOn ? <IconEye size={11} /> : <IconEyeOff size={11} />}
                    </button>
                  )}

                  <button
                    className="track-mini-btn"
                    aria-label="Duplicate Track"
                    data-tip="复制轨道"
                    onClick={() => onDuplicateTrack(idx)}
                  >
                    <IconDuplicate size={11} />
                  </button>

                  <button
                    className="track-mini-btn danger"
                    aria-label="Delete Track"
                    data-tip="删除轨道"
                    disabled={tracks.length <= 1}
                    onClick={() => onDeleteTrack(idx)}
                  >
                    <IconTrash size={11} />
                  </button>
                </div>

                {/* Manual Multi-Track Timeline Alignment Micro-Strip */}
                <div className="track-align-row" onClick={(e) => e.stopPropagation()}>
                  <IconOffset size={11} className="track-align-ico" />
                  <button
                    className="align-step-btn"
                    aria-label="Shift Track Left 1 Beat"
                    data-tip={`整轨音符与槽位左移 1 拍（-${beatStep}t）`}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, -beatStep)}
                  >
                    -1B
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label="Shift Track Left 1 Grid"
                    data-tip={`整轨音符与槽位左移 1 格（-${gridStep}t）`}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, -gridStep)}
                  >
                    -{gridShort}
                  </button>
                  <button
                    className="align-step-btn snap"
                    aria-label="Align Track to Playhead"
                    data-tip="将本轨首音符对齐至当前播放头"
                    disabled={!hasNotes}
                    onClick={() => onAlignTrackToPlayhead(idx)}
                  >
                    <IconSnapPlayhead size={11} />
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label="Shift Track Right 1 Grid"
                    data-tip={`整轨音符与槽位右移 1 格（+${gridStep}t）`}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, gridStep)}
                  >
                    +{gridShort}
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label="Shift Track Right 1 Beat"
                    data-tip={`整轨音符与槽位右移 1 拍（+${beatStep}t）`}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, beatStep)}
                  >
                    +1B
                  </button>
                </div>

                {(builtinSingers.length > 0 || installedDiffSingers.length > 0) && (() => {
                  const defaultDsBank = defaultDiffsingerBankId
                    ? installedDiffSingers.find((b) => b.id === defaultDiffsingerBankId) ?? null
                    : null;
                  const defaultVvSinger =
                    builtinSingers.find((s) => s.id === defaultAiSingerId) ?? builtinSingers[0] ?? null;

                  const globalLabel =
                    auditionMode === "diffsinger" && defaultDsBank
                      ? `${defaultDsBank.name}${defaultDiffsingerSpeaker ? ` · ${defaultDiffsingerSpeaker}` : ""} ${formatLangBracket(defaultDsBank.languages)}`
                      : `${defaultVvSinger?.character ?? "默认歌姬"} ${formatLangBracket(defaultVvSinger?.languages ?? ["ja"])}`;
                  const globalLangs =
                    auditionMode === "diffsinger" && defaultDsBank
                      ? defaultDsBank.languages
                      : defaultVvSinger?.languages ?? ["ja"];

                  let selectValue = "";
                  let resolvedLangs: string[] = globalLangs;
                  let missingBankId: string | null = null;

                  if (trk.diffsinger_bank_id) {
                    const matchedBank = installedDiffSingers.find(
                      (b) => b.id === trk.diffsinger_bank_id
                    );
                    if (matchedBank) {
                      const spk =
                        trk.diffsinger_speaker && matchedBank.speakers.includes(trk.diffsinger_speaker)
                          ? trk.diffsinger_speaker
                          : null;
                      selectValue = spk
                        ? `ds:${matchedBank.id}::${spk}`
                        : `ds:${matchedBank.id}`;
                      resolvedLangs = matchedBank.languages;
                    } else {
                      missingBankId = trk.diffsinger_bank_id;
                      selectValue = `ds:${trk.diffsinger_bank_id}`;
                      resolvedLangs = trk.lyric_language ? [trk.lyric_language] : ["ja"];
                    }
                  } else if (typeof trk.singer_id === "number") {
                    selectValue = `vv:${trk.singer_id}`;
                    const matchedVv = builtinSingers.find((s) => s.id === trk.singer_id);
                    resolvedLangs = matchedVv?.languages ?? ["ja"];
                  }

                  const supportedLangs = getSupportedLyricLanguages(resolvedLangs);
                  const rawTrackLang = trk.lyric_language || projectLanguage;
                  const effectiveTrackLang: LyricLanguage = supportedLangs.includes(rawTrackLang)
                    ? rawTrackLang
                    : supportedLangs[0];

                  return (
                    <div className="track-singer-row" onClick={(e) => e.stopPropagation()}>
                      <IconVoiceWave size={11} className="track-singer-ico" />
                      <select
                        className="track-singer-select"
                        aria-label="Track AI Singer"
                        value={selectValue}
                        onChange={(e) => {
                          const raw = e.target.value;
                          if (!raw) {
                            onChangeTrackVoice(idx, {
                              singerId: null,
                              diffsingerBankId: null,
                              diffsingerSpeaker: null,
                              lyricLanguage: null,
                            });
                            return;
                          }
                          if (raw.startsWith("ds:")) {
                            const body = raw.slice(3);
                            const sepIdx = body.indexOf("::");
                            const bankId = sepIdx >= 0 ? body.slice(0, sepIdx) : body;
                            const speaker = sepIdx >= 0 ? body.slice(sepIdx + 2) : null;
                            onChangeTrackVoice(idx, {
                              singerId: null,
                              diffsingerBankId: bankId,
                              diffsingerSpeaker: speaker,
                              lyricLanguage: undefined,
                            });
                            return;
                          }
                          if (raw.startsWith("vv:")) {
                            const parsedId = Number(raw.slice(3));
                            if (Number.isFinite(parsedId)) {
                              onChangeTrackVoice(idx, {
                                singerId: parsedId,
                                diffsingerBankId: null,
                                diffsingerSpeaker: null,
                                lyricLanguage: "ja",
                              });
                            }
                          }
                        }}
                      >
                        <option value="">全局 · {globalLabel}</option>
                        {missingBankId && (
                          <option value={`ds:${missingBankId}`}>
                            未下载 · {missingBankId}
                          </option>
                        )}
                        {installedDiffSingers.length > 0 && (
                          <optgroup label="DiffSinger 多语歌姬">
                            {installedDiffSingers.map((bank) => {
                              const tag = formatLangBracket(bank.languages);
                              if (bank.speakers.length > 1) {
                                return bank.speakers.map((spk) => (
                                  <option
                                    key={`${bank.id}::${spk}`}
                                    value={`ds:${bank.id}::${spk}`}
                                  >
                                    {bank.name} · {spk} {tag}
                                  </option>
                                ));
                              }
                              return (
                                <option key={bank.id} value={`ds:${bank.id}`}>
                                  {bank.name} {tag}
                                </option>
                              );
                            })}
                          </optgroup>
                        )}
                        {builtinSingers.length > 0 && (
                          <optgroup label="VOICEVOX 内置歌姬">
                            {builtinSingers.map((sg) => (
                              <option key={sg.id} value={`vv:${sg.id}`}>
                                {sg.name} {formatLangBracket(sg.languages ?? ["ja"])}
                              </option>
                            ))}
                          </optgroup>
                        )}
                      </select>
                      <div
                        className="track-lang-switch"
                        role="group"
                        aria-label="Track Render Language"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {supportedLangs.map((lang) => {
                          const isLangActive = lang === effectiveTrackLang;
                          return (
                            <button
                              key={lang}
                              type="button"
                              className={`track-lang-btn lang-${lang} ${isLangActive ? "active" : ""}`}
                              aria-pressed={isLangActive}
                              data-tip={
                                isLangActive
                                  ? `本轨演唱语言：${LYRIC_LANGUAGE_LABELS[lang]}`
                                  : `切换本轨演唱语言为${LYRIC_LANGUAGE_LABELS[lang]}`
                              }
                              onClick={(e) => {
                                e.stopPropagation();
                                onChangeTrackLanguage(idx, lang);
                              }}
                            >
                              {formatLangShort(lang)}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })()}
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
};
