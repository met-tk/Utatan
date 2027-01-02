import React, { useEffect, useState } from "react";
import type { BackingAudioMeta } from "../audio/synth";
import { useI18n } from "../i18n";
import {
  TRACK_COLORS,
  formatLangBracket,
  formatLangShort,
  getLyricLanguageLabel,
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
  const { lang: uiLang, t } = useI18n();
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [draftName, setDraftName] = useState<string>("");
  const [offsetEditing, setOffsetEditing] = useState<boolean>(false);
  const [offsetDraft, setOffsetDraft] = useState<string>("0");

  useEffect(() => {
    if (!offsetEditing) {
      setOffsetDraft(String(Math.round(backingOffsetMs)));
    }
  }, [backingOffsetMs, offsetEditing]);

  const hasSolo = tracks.some((trk) => trk.solo);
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
    <aside className="track-dock" aria-label={t("track.dockAria")}>
      <div className="track-dock-header">
        <span className="track-dock-count">
          {activeTrackIndex + 1}/{tracks.length}
        </span>

        <div className="track-dock-actions">
          <button
            className={`icon-btn ${backingMeta ? "active" : ""}`}
            aria-label={t("track.backing.importAria")}
            data-tip={
              backingMeta
                ? t("track.backing.replaceTip", { name: backingMeta.name })
                : t("track.backing.importTip")
            }
            onClick={onImportBackingClick}
          >
            <IconAudioTrack size={13} />
          </button>

          <button
            className={`icon-btn ${showGhostsGlobal ? "active" : ""}`}
            aria-label={t("track.ghost.globalAria")}
            data-tip={
              showGhostsGlobal
                ? t("track.ghost.hideGlobalTip")
                : t("track.ghost.showGlobalTip")
            }
            onClick={onToggleGhostsGlobal}
          >
            {showGhostsGlobal ? <IconEye size={13} /> : <IconEyeOff size={13} />}
          </button>

          <button
            className="icon-btn"
            aria-label={t("track.add.aria")}
            data-tip={t("track.add.tip")}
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
            aria-label={t("track.backing.cardAria")}
          >
            <div className="track-color-bar backing-bar" />
            <div className="track-card-body">
              <div className="track-card-top">
                <IconWaveform size={12} className="backing-wave-ico" />
                <span
                  className="track-card-name"
                  data-tip={t("track.backing.nameTip", {
                    name: backingMeta.name,
                    duration: formatDuration(backingMeta.durationSec),
                  })}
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
                  aria-label={t("track.backing.muteAria")}
                  data-tip={
                    backingMuted ? t("track.backing.unmuteTip") : t("track.backing.muteTip")
                  }
                  onClick={onToggleBackingMute}
                >
                  M
                </button>

                <input
                  type="range"
                  className="track-vol-slider backing-vol-slider"
                  aria-label={t("track.backing.volumeAria")}
                  min={0}
                  max={1}
                  step={0.02}
                  value={backingVolume}
                  data-tip={t("track.backing.volumeTip", {
                    pct: Math.round(backingVolume * 100),
                  })}
                  onChange={(e) => onChangeBackingVolume(Number(e.target.value))}
                />

                <button
                  className="track-mini-btn"
                  aria-label={t("track.backing.replaceAria")}
                  data-tip={t("track.backing.replaceBtnTip")}
                  onClick={onImportBackingClick}
                >
                  <IconReplace size={11} />
                </button>

                <button
                  className="track-mini-btn danger"
                  aria-label={t("track.backing.removeAria")}
                  data-tip={t("track.backing.removeTip")}
                  onClick={onClearBacking}
                >
                  <IconTrash size={11} />
                </button>
              </div>

              <div
                className="backing-align-row"
                data-tip={t("track.backing.alignRowTip")}
              >
                <button
                  className="align-step-btn"
                  aria-label={t("track.backing.shiftEarlierTip", { ms: 100 })}
                  data-tip={t("track.backing.shiftEarlierTip", { ms: 100 })}
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs - 100)}
                >
                  -100
                </button>
                <button
                  className="align-step-btn"
                  aria-label={t("track.backing.shiftEarlierTip", { ms: 10 })}
                  data-tip={t("track.backing.shiftEarlierTip", { ms: 10 })}
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs - 10)}
                >
                  -10
                </button>

                <input
                  type="text"
                  inputMode="numeric"
                  className={`backing-offset-pill ${offsetEditing ? "editing" : ""} ${Math.round(backingOffsetMs) !== 0 ? "nonzero" : ""}`}
                  aria-label={t("track.backing.offsetAria")}
                  data-tip={t("track.backing.offsetTip")}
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
                  aria-label={t("track.backing.shiftLaterTip", { ms: 10 })}
                  data-tip={t("track.backing.shiftLaterTip", { ms: 10 })}
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs + 10)}
                >
                  +10
                </button>
                <button
                  className="align-step-btn"
                  aria-label={t("track.backing.shiftLaterTip", { ms: 100 })}
                  data-tip={t("track.backing.shiftLaterTip", { ms: 100 })}
                  onClick={() => onChangeBackingOffsetMs(backingOffsetMs + 100)}
                >
                  +100
                </button>

                <button
                  className="align-step-btn snap"
                  aria-label={t("track.backing.snapAria")}
                  data-tip={t("track.backing.snapTip")}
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
            aria-label={t("track.backing.importAria")}
            data-tip={t("track.backing.emptyCardTip")}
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
                aria-label={t("track.color.aria")}
                data-tip={t("track.color.tip")}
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
                      data-tip={t("track.rename.tip")}
                      onDoubleClick={(e) => {
                        e.stopPropagation();
                        setDraftName(trk.name || `Vocal ${idx + 1}`);
                        setEditingIdx(idx);
                      }}
                    >
                      {trk.name || `Vocal ${idx + 1}`}
                    </span>
                  )}
                  <span
                    className="track-card-notes"
                    data-tip={t("track.notesCountTip", {
                      filled: filledCount,
                      total: trk.notes.length,
                    })}
                  >
                    {trk.notes.length}
                  </span>
                </div>

                <div className="track-card-controls" onClick={(e) => e.stopPropagation()}>
                  <button
                    className={`ms-btn mute ${trk.muted ? "on" : ""}`}
                    aria-label={t("track.mute.aria")}
                    data-tip={trk.muted ? t("track.mute.unmuteTip") : t("track.mute.muteTip")}
                    onClick={() => onToggleMute(idx)}
                  >
                    M
                  </button>
                  <button
                    className={`ms-btn solo ${trk.solo ? "on" : ""} ${dimmedBySolo ? "dimmed" : ""}`}
                    aria-label={t("track.solo.aria")}
                    data-tip={trk.solo ? t("track.solo.unsoloTip") : t("track.solo.soloTip")}
                    onClick={() => onToggleSolo(idx)}
                  >
                    S
                  </button>

                  <input
                    type="range"
                    className="track-vol-slider"
                    aria-label={t("track.volume.aria")}
                    min={0}
                    max={1.5}
                    step={0.05}
                    value={vol}
                    data-tip={t("track.volume.tip", { pct: Math.round(vol * 100) })}
                    onChange={(e) => onChangeVolume(idx, Number(e.target.value))}
                  />

                  {!isActive && (
                    <button
                      className={`track-mini-btn ${ghostOn && showGhostsGlobal ? "on" : ""}`}
                      aria-label={t("track.ghost.trackAria")}
                      data-tip={
                        ghostOn ? t("track.ghost.hideTrackTip") : t("track.ghost.showTrackTip")
                      }
                      onClick={() => onToggleTrackGhost(idx)}
                    >
                      {ghostOn ? <IconEye size={11} /> : <IconEyeOff size={11} />}
                    </button>
                  )}

                  <button
                    className="track-mini-btn"
                    aria-label={t("track.duplicate.aria")}
                    data-tip={t("track.duplicate.tip")}
                    onClick={() => onDuplicateTrack(idx)}
                  >
                    <IconDuplicate size={11} />
                  </button>

                  <button
                    className="track-mini-btn danger"
                    aria-label={t("track.delete.aria")}
                    data-tip={t("track.delete.tip")}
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
                    aria-label={t("track.align.leftBeatAria")}
                    data-tip={t("track.align.leftBeatTip", { ticks: beatStep })}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, -beatStep)}
                  >
                    -1B
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label={t("track.align.leftGridAria")}
                    data-tip={t("track.align.leftGridTip", { ticks: gridStep })}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, -gridStep)}
                  >
                    -{gridShort}
                  </button>
                  <button
                    className="align-step-btn snap"
                    aria-label={t("track.align.snapAria")}
                    data-tip={t("track.align.snapTip")}
                    disabled={!hasNotes}
                    onClick={() => onAlignTrackToPlayhead(idx)}
                  >
                    <IconSnapPlayhead size={11} />
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label={t("track.align.rightGridAria")}
                    data-tip={t("track.align.rightGridTip", { ticks: gridStep })}
                    disabled={!hasNotes}
                    onClick={() => onShiftTrackTicks(idx, gridStep)}
                  >
                    +{gridShort}
                  </button>
                  <button
                    className="align-step-btn"
                    aria-label={t("track.align.rightBeatAria")}
                    data-tip={t("track.align.rightBeatTip", { ticks: beatStep })}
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
                      ? `${defaultDsBank.name}${defaultDiffsingerSpeaker ? ` · ${defaultDiffsingerSpeaker}` : ""} ${formatLangBracket(defaultDsBank.languages, uiLang)}`
                      : `${defaultVvSinger?.character ?? t("track.singer.defaultFallback")} ${formatLangBracket(defaultVvSinger?.languages ?? ["ja"], uiLang)}`;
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
                        aria-label={t("track.singer.aria")}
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
                        <option value="">
                          {t("track.singer.globalOption", { label: globalLabel })}
                        </option>
                        {missingBankId && (
                          <option value={`ds:${missingBankId}`}>
                            {t("track.singer.missingOption", { id: missingBankId })}
                          </option>
                        )}
                        {installedDiffSingers.length > 0 && (
                          <optgroup label={t("track.singer.groupDiffSinger")}>
                            {installedDiffSingers.map((bank) => {
                              const tag = formatLangBracket(bank.languages, uiLang);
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
                          <optgroup label={t("track.singer.groupVoicevox")}>
                            {builtinSingers.map((sg) => (
                              <option key={sg.id} value={`vv:${sg.id}`}>
                                {sg.name} {formatLangBracket(sg.languages ?? ["ja"], uiLang)}
                              </option>
                            ))}
                          </optgroup>
                        )}
                      </select>
                      <div
                        className="track-lang-switch"
                        role="group"
                        aria-label={t("track.lang.aria")}
                        onClick={(e) => e.stopPropagation()}
                      >
                        {supportedLangs.map((langCode) => {
                          const isLangActive = langCode === effectiveTrackLang;
                          const langName = getLyricLanguageLabel(langCode, uiLang);
                          return (
                            <button
                              key={langCode}
                              type="button"
                              className={`track-lang-btn lang-${langCode} ${isLangActive ? "active" : ""}`}
                              aria-pressed={isLangActive}
                              data-tip={
                                isLangActive
                                  ? t("track.lang.activeTip", { lang: langName })
                                  : t("track.lang.switchTip", { lang: langName })
                              }
                              onClick={(e) => {
                                e.stopPropagation();
                                onChangeTrackLanguage(idx, langCode);
                              }}
                            >
                              {formatLangShort(langCode, uiLang)}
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
