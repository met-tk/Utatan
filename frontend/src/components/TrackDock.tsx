import React, { useState } from "react";
import {
  TRACK_COLORS,
  type AuditionMode,
  type BuiltinSingerInfo,
  type TrackItem,
} from "../types";
import {
  IconDuplicate,
  IconEye,
  IconEyeOff,
  IconPlus,
  IconTrash,
  IconVoiceWave,
} from "./Icons";

interface TrackDockProps {
  tracks: TrackItem[];
  activeTrackIndex: number;
  auditionMode: AuditionMode;
  builtinSingers: BuiltinSingerInfo[];
  defaultAiSingerId: number;
  showGhostsGlobal: boolean;
  onSelectTrack: (index: number) => void;
  onAddTrack: () => void;
  onDuplicateTrack: (index: number) => void;
  onDeleteTrack: (index: number) => void;
  onRenameTrack: (index: number, name: string) => void;
  onToggleMute: (index: number) => void;
  onToggleSolo: (index: number) => void;
  onChangeVolume: (index: number, volume: number) => void;
  onCycleColor: (index: number) => void;
  onChangeSinger: (index: number, singerId: number | null) => void;
  onToggleTrackGhost: (index: number) => void;
  onToggleGhostsGlobal: () => void;
}

export const TrackDock: React.FC<TrackDockProps> = ({
  tracks,
  activeTrackIndex,
  auditionMode,
  builtinSingers,
  defaultAiSingerId,
  showGhostsGlobal,
  onSelectTrack,
  onAddTrack,
  onDuplicateTrack,
  onDeleteTrack,
  onRenameTrack,
  onToggleMute,
  onToggleSolo,
  onChangeVolume,
  onCycleColor,
  onChangeSinger,
  onToggleTrackGhost,
  onToggleGhostsGlobal,
}) => {
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [draftName, setDraftName] = useState<string>("");

  const hasSolo = tracks.some((t) => t.solo);

  const commitRename = (idx: number) => {
    const trimmed = draftName.trim();
    if (trimmed) onRenameTrack(idx, trimmed);
    setEditingIdx(null);
  };

  return (
    <aside className="track-dock" aria-label="Multi-Track Mixer">
      <div className="track-dock-header">
        <span className="track-dock-count">
          {activeTrackIndex + 1}/{tracks.length}
        </span>

        <div className="track-dock-actions">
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
        {tracks.map((trk, idx) => {
          const isActive = idx === activeTrackIndex;
          const color = trk.color || TRACK_COLORS[idx % TRACK_COLORS.length];
          const vol = typeof trk.volume === "number" ? trk.volume : 1.0;
          const ghostOn = trk.show_ghost !== false;
          const dimmedBySolo = hasSolo && !trk.solo;
          const isAudible = hasSolo ? trk.solo : !trk.muted;
          const filledCount = trk.notes.filter((n) => Boolean((n.custom_lyric || n.lyric || "").trim())).length;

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

                {auditionMode === "ai" && builtinSingers.length > 0 && (
                  <div className="track-singer-row" onClick={(e) => e.stopPropagation()}>
                    <IconVoiceWave size={11} className="track-singer-ico" />
                    <select
                      className="track-singer-select"
                      aria-label="Track AI Singer"
                      value={trk.singer_id ?? ""}
                      onChange={(e) => {
                        const raw = e.target.value;
                        onChangeSinger(idx, raw === "" ? null : Number(raw));
                      }}
                    >
                      <option value="">
                        {builtinSingers.find((s) => s.id === defaultAiSingerId)?.character ?? "默认歌姬"}（全局）
                      </option>
                      {builtinSingers.map((sg) => (
                        <option key={sg.id} value={sg.id}>
                          {sg.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
};
