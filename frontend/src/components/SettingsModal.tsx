import React, { useEffect, useMemo, useState } from "react";
import { isDesktopShell } from "../api";
import {
  SHORTCUT_ACTIONS,
  SHORTCUT_ACTION_MAP,
  SHORTCUT_CATEGORIES_ORDER,
  SHORTCUT_CATEGORY_LABELS,
  SHORTCUT_PRESETS,
  eventToShortcutCombo,
  findShortcutConflicts,
  formatShortcutLabel,
  resolveKeymap,
  type ShortcutActionId,
  type ShortcutOverrides,
} from "../shortcuts";
import {
  SECTION_COLORS,
  THEME_PALETTES,
  formatLangBracket,
  type AudioComputeStatus,
  type BuiltinSingerStatus,
  type InstalledDiffSingerBank,
  type LoadedVoicebankInfo,
  type LyricLanguage,
  type RenderDeviceMode,
  type StudioSettings,
  type ThemePresetId,
  type UpdateState,
} from "../types";
import {
  IconDownload,
  IconExternalLaunch,
  IconFolder,
  IconRefresh,
  IconVoiceWave,
  IconWinClose,
} from "./Icons";
import { isUpdateBusy, modeLabel } from "./UpdateDialog";
import { LangBadgeGroup, type HubLangFilter } from "./VoicebankHubModal";

interface SettingsModalProps {
  settings: StudioSettings;
  lyricLanguage: LyricLanguage;
  builtinStatus: BuiltinSingerStatus | null;
  installedDiffSingers: InstalledDiffSingerBank[];
  hasActiveDownloads: boolean;
  updateState: UpdateState | null;
  loadedUtau: LoadedVoicebankInfo | null;
  audioComputeStatus?: AudioComputeStatus | null;
  computeSwitching?: boolean;
  onChange: (next: StudioSettings) => void;
  onUpdateRenderCompute?: (mode: RenderDeviceMode, cpuThreads: number) => void;
  onSelectLyricLanguage: (lang: LyricLanguage) => void;
  onSelectDiffSinger: (bankId: string, speaker?: string | null) => void;
  onOpenVoicebankHub: (initialLang?: HubLangFilter) => void;
  onPickUtauFolder: () => void;
  onCheckUpdates: () => void;
  onOpenUpdateDialog: () => void;
  onOpenReleasePage: () => void;
  onClose: () => void;
}

const LANG_OPTIONS: Array<{ id: LyricLanguage; label: string }> = [
  { id: "ja", label: "日语" },
  { id: "zh", label: "中文" },
  { id: "en", label: "英语" },
];

const COMPUTE_MODE_OPTIONS: Array<{ id: RenderDeviceMode; label: string }> = [
  { id: "auto", label: "自动优先 GPU" },
  { id: "gpu", label: "仅 GPU" },
  { id: "cpu", label: "仅 CPU" },
];

function formatOrtProvider(provider: string): string {
  if (provider === "DmlExecutionProvider") return "DirectML (GPU)";
  if (provider === "CUDAExecutionProvider") return "CUDA (GPU)";
  if (provider === "ROCMExecutionProvider") return "ROCm (GPU)";
  if (provider === "CoreMLExecutionProvider") return "CoreML (GPU)";
  if (provider === "CPUExecutionProvider") return "CPU";
  return provider || "未就绪";
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  settings,
  lyricLanguage,
  builtinStatus,
  installedDiffSingers,
  hasActiveDownloads,
  updateState,
  loadedUtau,
  audioComputeStatus = null,
  computeSwitching = false,
  onChange,
  onUpdateRenderCompute,
  onSelectLyricLanguage,
  onSelectDiffSinger,
  onOpenVoicebankHub,
  onPickUtauFolder,
  onCheckUpdates,
  onOpenUpdateDialog,
  onOpenReleasePage,
  onClose,
}) => {
  const [tab, setTab] = useState<"appearance" | "audio" | "shortcuts" | "update">("appearance");
  const [recordingId, setRecordingId] = useState<ShortcutActionId | null>(null);
  const [shortcutFilter, setShortcutFilter] = useState<string>("");
  const [threadDraft, setThreadDraft] = useState<number>(settings.renderCpuThreads);

  useEffect(() => {
    setThreadDraft(settings.renderCpuThreads);
  }, [settings.renderCpuThreads]);

  const keymap = useMemo(() => resolveKeymap(settings.shortcutOverrides), [settings.shortcutOverrides]);
  const conflicts = useMemo(() => findShortcutConflicts(keymap), [keymap]);

  const setShortcutBinding = (actionId: ShortcutActionId, nextCombo: string) => {
    const def = SHORTCUT_ACTION_MAP[actionId];
    const nextOverrides: ShortcutOverrides = { ...(settings.shortcutOverrides ?? {}) };
    if (nextCombo === def.defaultKey) {
      delete nextOverrides[actionId];
    } else {
      nextOverrides[actionId] = nextCombo;
    }
    onChange({ ...settings, shortcutOverrides: nextOverrides });
  };

  // Capture-phase key recorder when binding a shortcut
  useEffect(() => {
    if (!recordingId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "Escape" || e.code === "Escape") {
        setRecordingId(null);
        return;
      }
      const combo = eventToShortcutCombo(e);
      if (!combo) return;
      setShortcutBinding(recordingId, combo);
      setRecordingId(null);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [recordingId, settings]);
  const desktop = isDesktopShell();
  const selectedAiSinger =
    builtinStatus?.singers.find((s) => s.id === settings.aiSingerId) ??
    builtinStatus?.singers[0] ??
    null;
  const checking = updateState?.phase === "checking";
  const updating = isUpdateBusy(updateState?.phase);

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="settings-modal" onMouseDown={(e) => e.stopPropagation()}>
        <div className="settings-header">
          <div className="settings-tabs">
            <button
              className={`settings-tab ${tab === "appearance" ? "active" : ""}`}
              onClick={() => {
                setRecordingId(null);
                setTab("appearance");
              }}
            >
              外观与配色
            </button>
            <button
              className={`settings-tab ${tab === "audio" ? "active" : ""}`}
              onClick={() => {
                setRecordingId(null);
                setTab("audio");
              }}
            >
              声库与试听
            </button>
            <button
              className={`settings-tab ${tab === "shortcuts" ? "active" : ""}`}
              onClick={() => setTab("shortcuts")}
            >
              快捷键
            </button>
            <button
              className={`settings-tab ${tab === "update" ? "active" : ""}`}
              onClick={() => {
                setRecordingId(null);
                setTab("update");
              }}
            >
              应用更新
            </button>
          </div>
          <button
            className="icon-btn"
            aria-label="Close Settings"
            data-tip="关闭设置"
            onClick={onClose}
          >
            <IconWinClose size={14} />
          </button>
        </div>

        {tab === "appearance" ? (
          <div className="settings-body">
            <div className="settings-section">
              <div className="settings-label">整体配色主题（暗黑 / 亮色）</div>
              <div className="theme-grid">
                {(Object.keys(THEME_PALETTES) as ThemePresetId[]).map((tid) => {
                  const pal = THEME_PALETTES[tid];
                  const active = settings.theme === tid;
                  return (
                    <button
                      key={tid}
                      className={`theme-card ${active ? "active" : ""}`}
                      onClick={() => onChange({ ...settings, theme: tid })}
                    >
                      <div className="theme-swatches">
                        {pal.previewSwatches.map((hex, i) => (
                          <span key={i} className="theme-swatch" style={{ background: hex }} />
                        ))}
                      </div>
                      <span className="theme-card-name">{pal.name}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">主题强调色</span>
                <div className="rule-seg" style={{ flex: "0 0 auto", width: 170 }}>
                  <button
                    className={`rule-seg-btn ${settings.accentMode === "engine" ? "active" : ""}`}
                    onClick={() => onChange({ ...settings, accentMode: "engine" })}
                  >
                    跟随歌姬
                  </button>
                  <button
                    className={`rule-seg-btn ${settings.accentMode === "custom" ? "active" : ""}`}
                    onClick={() => onChange({ ...settings, accentMode: "custom" })}
                  >
                    固定主色
                  </button>
                </div>
              </div>
              {settings.accentMode === "custom" && (
                <div className="accent-swatches">
                  {SECTION_COLORS.map((hex) => (
                    <button
                      key={hex}
                      className={`accent-dot-btn ${settings.customAccent === hex ? "active" : ""}`}
                      style={{ "--swatch": hex } as React.CSSProperties}
                      onClick={() => onChange({ ...settings, customAccent: hex })}
                    />
                  ))}
                </div>
              )}
            </div>

            <div className="settings-section">
              <div className="slider-row">
                <span className="settings-label">卷帘网格明度</span>
                <input
                  type="range"
                  min={0.5}
                  max={1.8}
                  step={0.1}
                  value={settings.gridOpacity}
                  onChange={(e) => onChange({ ...settings, gridOpacity: Number(e.target.value) })}
                />
                <span className="slider-val">{Math.round(settings.gridOpacity * 100)}%</span>
              </div>

              <div className="slider-row">
                <span className="settings-label">聚光灯非聚焦亮度</span>
                <input
                  type="range"
                  min={0.18}
                  max={0.78}
                  step={0.04}
                  value={settings.spotlightDim}
                  onChange={(e) => onChange({ ...settings, spotlightDim: Number(e.target.value) })}
                />
                <span className="slider-val">{Math.round(settings.spotlightDim * 100)}%</span>
              </div>

              <div className="slider-row">
                <span className="settings-label">音符圆角弧度</span>
                <input
                  type="range"
                  min={2}
                  max={8}
                  step={0.5}
                  value={settings.noteRadius}
                  onChange={(e) => onChange({ ...settings, noteRadius: Number(e.target.value) })}
                />
                <span className="slider-val">{settings.noteRadius}px</span>
              </div>

              <div className="settings-row-head" style={{ marginTop: 4 }}>
                <span className="settings-label">工具栏悬浮微提示</span>
                <button
                  className={`toggle-pill ${settings.showTooltips ? "on" : ""}`}
                  onClick={() => onChange({ ...settings, showTooltips: !settings.showTooltips })}
                >
                  <span className="toggle-knob" />
                </button>
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">编辑器右下角角色立绘</span>
                <button
                  type="button"
                  aria-label="Toggle Voice Portrait"
                  aria-pressed={settings.showVoicePortrait}
                  className={`toggle-pill ${settings.showVoicePortrait ? "on" : ""}`}
                  onClick={() =>
                    onChange({ ...settings, showVoicePortrait: !settings.showVoicePortrait })
                  }
                >
                  <span className="toggle-knob" />
                </button>
              </div>

              <div
                className="slider-row"
                style={{ opacity: settings.showVoicePortrait ? 1 : 0.48 }}
              >
                <span className="settings-label">立绘不透明度</span>
                <input
                  type="range"
                  min={0.15}
                  max={1.0}
                  step={0.05}
                  disabled={!settings.showVoicePortrait}
                  value={settings.voicePortraitOpacity}
                  onChange={(e) =>
                    onChange({ ...settings, voicePortraitOpacity: Number(e.target.value) })
                  }
                />
                <span className="slider-val">
                  {Math.round(settings.voicePortraitOpacity * 100)}%
                </span>
              </div>
            </div>
          </div>
        ) : tab === "audio" ? (
          <div className="settings-body">
            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">当前填词与试听语言</span>
                <button
                  className="action-pill accent"
                  onClick={() => {
                    onClose();
                    onOpenVoicebankHub("all");
                  }}
                >
                  <IconDownload size={13} />
                  <span>
                    声库中心
                    {hasActiveDownloads
                      ? "（下载中）"
                      : installedDiffSingers.length > 0
                        ? `（已装 ${installedDiffSingers.length}）`
                        : ""}
                  </span>
                </button>
              </div>
              <div className="audition-lang-grid">
                {LANG_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    className={`mode-chip ${lyricLanguage === opt.id ? "active" : ""}`}
                    onClick={() => onSelectLyricLanguage(opt.id)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <div className="settings-hint">
                当前填词与演唱语言可独立于多语歌姬随时切换，并支持在轨道、乐句槽与音符上单独指定。
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">DiffSinger 多语 AI 歌姬（中文 / 英语 / 日语）</span>
                <span className={`builtin-badge ${installedDiffSingers.length > 0 ? "ready" : ""}`}>
                  {installedDiffSingers.length > 0
                    ? `已安装 ${installedDiffSingers.length} 款`
                    : "未安装"}
                </span>
              </div>

              {installedDiffSingers.length > 0 ? (
                <div className="settings-ds-list">
                  {installedDiffSingers.map((bank) => {
                    const active =
                      settings.auditionMode === "diffsinger" && settings.diffsingerBankId === bank.id;
                    return (
                      <div key={bank.id} className={`settings-ds-row ${active ? "active" : ""}`}>
                        <div className="settings-ds-main">
                          <span className="settings-ds-name">{bank.name}</span>
                          <LangBadgeGroup languages={bank.languages} compact />
                        </div>
                        <div className="settings-ds-controls">
                          {bank.speakers.length > 1 && (
                            <select
                              className="settings-select settings-ds-spk"
                              aria-label={`${bank.name} Speaker`}
                              value={
                                active
                                  ? settings.diffsingerSpeaker || bank.speakers[0]
                                  : bank.speakers[0]
                              }
                              onChange={(e) => onSelectDiffSinger(bank.id, e.target.value)}
                            >
                              {bank.speakers.map((spk) => (
                                <option key={spk} value={spk}>
                                  {spk}
                                </option>
                              ))}
                            </select>
                          )}
                          <button
                            className={`action-pill ${active ? "accent" : ""}`}
                            onClick={() =>
                              onSelectDiffSinger(
                                bank.id,
                                bank.speakers.length > 0 ? bank.speakers[0] : null
                              )
                            }
                          >
                            {active ? "使用中" : "选用"}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="settings-hint">
                  尚未安装 DiffSinger 声库；可在「声库中心」按需勾选下载绮萱、Alemon、CHiAKi、TIGER 等中/英/日开源歌姬，或导入本地 OpenUtau DiffSinger 声库。
                </div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <div className="settings-label-with-badge">
                  <span className="settings-label">内置 VOICEVOX 日语歌声引擎（离线免外接）</span>
                  <LangBadgeGroup languages={selectedAiSinger?.languages ?? ["ja"]} compact />
                </div>
                <span className={`builtin-badge ${builtinStatus?.ready ? "ready" : ""}`}>
                  {builtinStatus?.ready
                    ? `已就绪 · ${builtinStatus.singers.length} 音色`
                    : builtinStatus?.error
                      ? "未检测到模型"
                      : "模型加载中"}
                </span>
              </div>

              {builtinStatus?.ready && builtinStatus.singers.length > 0 ? (
                <>
                  <div className="settings-singer-select-row">
                    <select
                      className="settings-select"
                      aria-label="Builtin AI Singer"
                      value={settings.aiSingerId}
                      onChange={(e) =>
                        onChange({
                          ...settings,
                          auditionMode: "ai",
                          aiSingerId: Number(e.target.value),
                        })
                      }
                    >
                      {builtinStatus.singers.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name} {formatLangBracket(s.languages ?? ["ja"])}
                        </option>
                      ))}
                    </select>
                    {settings.auditionMode !== "ai" && (
                      <button
                        className="action-pill"
                        onClick={() => onChange({ ...settings, auditionMode: "ai" })}
                      >
                        选用
                      </button>
                    )}
                  </div>
                  <div className="settings-hint">
                    已集成 VOICEVOX Core 与 s0.vvm 离线歌唱模型，无需安装外部软件；公开发布所生成音频请按条款署名：{selectedAiSinger?.credit ?? "VOICEVOX"}。
                  </div>
                </>
              ) : (
                <div className="settings-hint">
                  {builtinStatus?.error
                    ? `内置模型不可用（${builtinStatus.error}），试听将自动静默保底。`
                    : "正在后台预热离线 ONNX 歌声模型，稍候即可使用真实 AI 日语歌姬试听。"}
                </div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">UTAU / OpenUtau 第三方声库（oto.ini）</span>
                <div style={{ display: "flex", gap: 6 }}>
                  {loadedUtau && (
                    <button
                      className={`action-pill ${settings.auditionMode === "utau" ? "accent" : ""}`}
                      onClick={() => onChange({ ...settings, auditionMode: "utau" })}
                    >
                      {settings.auditionMode === "utau" ? "使用中" : "选用"}
                    </button>
                  )}
                  <button
                    className="action-pill"
                    disabled={!desktop}
                    onClick={onPickUtauFolder}
                    data-tip={desktop ? "选择本地 UTAU 日语声库目录" : "请在桌面客户端中使用本地声库目录选择"}
                  >
                    <IconFolder size={13} />
                    <span>导入声库目录</span>
                  </button>
                </div>
              </div>
              <div className="settings-status-line">
                <IconVoiceWave size={13} />
                <span style={{ flex: 1 }}>
                  {loadedUtau
                    ? `已加载：${loadedUtau.name}（${loadedUtau.entry_count} 条音素采样）`
                    : "支持任意日语 CV / VCV 开源声库（如重音テト、波音リツ等）"}
                </span>
                {loadedUtau && <LangBadgeGroup languages={["ja"]} compact />}
              </div>
            </div>

            {(() => {
              const dsInfo = audioComputeStatus?.diffsinger ?? null;
              const vvInfo = audioComputeStatus?.voicevox ?? null;
              const anyGpuAvailable = Boolean(dsInfo?.gpu_available || vvInfo?.gpu_available);
              const anyGpuActive = Boolean(dsInfo?.active_device === "gpu" || vvInfo?.is_gpu_mode);
              const maxThreads = Math.max(1, audioComputeStatus?.max_cpu_threads ?? 16);
              const effectiveThreads = audioComputeStatus?.effective_cpu_threads ?? 4;
              const badgeText = computeSwitching
                ? "切换中..."
                : anyGpuActive
                  ? dsInfo?.active_provider === "CUDAExecutionProvider"
                    ? "GPU · CUDA"
                    : "GPU · DirectML"
                  : audioComputeStatus
                    ? "CPU"
                    : "检测中...";
              const dsLabel = dsInfo
                ? dsInfo.onnx_ready
                  ? formatOrtProvider(dsInfo.active_provider)
                  : "未就绪"
                : "待检测";
              const vvLabel = vvInfo
                ? vvInfo.ready
                  ? vvInfo.is_gpu_mode
                    ? vvInfo.supported_devices.cuda
                      ? "CUDA (GPU)"
                      : "DirectML (GPU)"
                    : "CPU"
                  : "待预热"
                : "待检测";
              const commitThreads = (val: number) => {
                const clamped = Math.max(0, Math.min(maxThreads, Math.round(val)));
                if (clamped === settings.renderCpuThreads) return;
                if (onUpdateRenderCompute) {
                  onUpdateRenderCompute(settings.renderDevice, clamped);
                } else {
                  onChange({ ...settings, renderCpuThreads: clamped });
                }
              };
              return (
                <div className="settings-section">
                  <div className="settings-row-head">
                    <span className="settings-label">声音渲染加速（GPU / CPU）</span>
                    <span className={`builtin-badge ${anyGpuActive && !computeSwitching ? "ready" : ""}`}>
                      {badgeText}
                    </span>
                  </div>

                  <div className="audition-lang-grid">
                    {COMPUTE_MODE_OPTIONS.map((opt) => {
                      const active = settings.renderDevice === opt.id;
                      const gpuUnavailable =
                        opt.id === "gpu" && audioComputeStatus !== null && !anyGpuAvailable;
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          disabled={computeSwitching || gpuUnavailable}
                          className={`mode-chip ${active ? "active" : ""}`}
                          data-tip={
                            gpuUnavailable
                              ? "当前环境未检测到可用 DirectML/CUDA 加速后端"
                              : opt.id === "auto"
                                ? "优先使用 GPU（DirectML），不可用时自动回退 CPU"
                                : opt.id === "gpu"
                                  ? "强制优先 GPU 推理（不支持的算子自动回退 CPU）"
                                  : "强制全部使用 CPU 线程推理"
                          }
                          onClick={() => {
                            if (opt.id === settings.renderDevice) return;
                            if (onUpdateRenderCompute) {
                              onUpdateRenderCompute(opt.id, settings.renderCpuThreads);
                            } else {
                              onChange({ ...settings, renderDevice: opt.id });
                            }
                          }}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>

                  <div className="settings-status-line">
                    <IconVoiceWave size={13} />
                    <span style={{ flex: 1 }}>
                      DiffSinger: {dsLabel} · VOICEVOX: {vvLabel}
                    </span>
                  </div>

                  <div className="slider-row" style={{ marginTop: 2 }}>
                    <span className="settings-label">CPU 线程数</span>
                    <input
                      type="range"
                      min={0}
                      max={maxThreads}
                      step={1}
                      disabled={computeSwitching}
                      value={Math.min(threadDraft, maxThreads)}
                      onChange={(e) => setThreadDraft(Number(e.target.value))}
                      onPointerUp={(e) => commitThreads(Number((e.currentTarget as HTMLInputElement).value))}
                      onKeyUp={(e) => {
                        if (
                          e.key === "ArrowLeft" ||
                          e.key === "ArrowRight" ||
                          e.key === "ArrowUp" ||
                          e.key === "ArrowDown" ||
                          e.key === "Home" ||
                          e.key === "End" ||
                          e.key === "PageUp" ||
                          e.key === "PageDown"
                        ) {
                          commitThreads(Number((e.currentTarget as HTMLInputElement).value));
                        }
                      }}
                      onBlur={(e) => commitThreads(Number((e.currentTarget as HTMLInputElement).value))}
                    />
                    <span className="slider-val" style={{ minWidth: 74, textAlign: "right" }}>
                      {threadDraft === 0 ? `自动 (${effectiveThreads})` : `${threadDraft} 线程`}
                    </span>
                  </div>

                  <div className="settings-hint">
                    DirectML 支持 NVIDIA / AMD / Intel DX12 显卡加速，显卡不可用时自动回退 CPU，切换后下一次渲染即时生效。
                  </div>
                </div>
              );
            })()}
          </div>
        ) : tab === "shortcuts" ? (
          <div className="settings-body">
            <div className="shortcut-toolbar">
              <input
                className="shortcut-search-input"
                type="text"
                value={shortcutFilter}
                placeholder="筛选操作名称或按键..."
                onChange={(e) => setShortcutFilter(e.target.value)}
              />

              <select
                className="settings-select shortcut-preset-select"
                aria-label="Shortcut Preset"
                value=""
                onChange={(e) => {
                  const preset = SHORTCUT_PRESETS.find((p) => p.id === e.target.value);
                  if (!preset) return;
                  setRecordingId(null);
                  onChange({ ...settings, shortcutOverrides: { ...preset.overrides } });
                }}
              >
                <option value="" disabled>
                  切换快捷键预设...
                </option>
                {SHORTCUT_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>

              <button
                className="action-pill"
                onClick={() => {
                  setRecordingId(null);
                  onChange({ ...settings, shortcutOverrides: {} });
                }}
              >
                <IconRefresh size={12} />
                <span>恢复默认</span>
              </button>
            </div>

            <div className="settings-hint">
              点击任意按键胶囊直接按下目标单键或组合键即可绑定（按 Esc 取消；支持在日语/中文输入法开启状态下使用）。
            </div>

            <div className="shortcut-groups">
              {SHORTCUT_CATEGORIES_ORDER.map((cat) => {
                const q = shortcutFilter.trim().toLowerCase();
                const items = SHORTCUT_ACTIONS.filter((a) => {
                  if (a.category !== cat) return false;
                  if (!q) return true;
                  return (
                    a.label.toLowerCase().includes(q) ||
                    (keymap[a.id] || "").toLowerCase().includes(q) ||
                    formatShortcutLabel(keymap[a.id] || "").toLowerCase().includes(q)
                  );
                });
                if (items.length === 0) return null;

                return (
                  <div key={cat} className="shortcut-group">
                    <div className="shortcut-group-title">{SHORTCUT_CATEGORY_LABELS[cat]}</div>
                    <div className="shortcut-list">
                      {items.map((act) => {
                        const combo = keymap[act.id];
                        const isRec = recordingId === act.id;
                        const isCustom = combo !== act.defaultKey;
                        const conflictPeers = conflicts[act.id] ?? [];
                        const hasConflict = conflictPeers.length > 0;
                        const conflictTip = hasConflict
                          ? `与「${conflictPeers.map((cid) => SHORTCUT_ACTION_MAP[cid].label).join("、")}」按键冲突`
                          : undefined;

                        return (
                          <div key={act.id} className={`shortcut-row ${hasConflict ? "conflict" : ""}`}>
                            <div className="shortcut-row-info">
                              <span className="shortcut-row-label">{act.label}</span>
                              {hasConflict && (
                                <span className="shortcut-conflict-tag" data-tip={conflictTip}>
                                  冲突
                                </span>
                              )}
                            </div>

                            <div className="shortcut-row-controls">
                              <button
                                className={`shortcut-key-pill ${isRec ? "recording" : ""} ${!combo ? "unbound" : ""} ${isCustom ? "custom" : ""}`}
                                onClick={() => setRecordingId(isRec ? null : act.id)}
                              >
                                {isRec ? "请按下按键..." : formatShortcutLabel(combo)}
                              </button>

                              <button
                                className="track-mini-btn"
                                aria-label="Clear Shortcut"
                                data-tip="清空此快捷键"
                                disabled={!combo}
                                onClick={() => {
                                  if (isRec) setRecordingId(null);
                                  setShortcutBinding(act.id, "");
                                }}
                              >
                                <IconWinClose size={11} />
                              </button>

                              <button
                                className="track-mini-btn"
                                aria-label="Reset Shortcut"
                                data-tip={`恢复默认（${formatShortcutLabel(act.defaultKey)}）`}
                                disabled={!isCustom}
                                onClick={() => {
                                  if (isRec) setRecordingId(null);
                                  setShortcutBinding(act.id, act.defaultKey);
                                }}
                              >
                                <IconRefresh size={11} />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="settings-body">
            <div className="settings-section">
              <div className="settings-row-head">
                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                  <span className="settings-label">
                    当前版本 v{updateState?.current_version ?? "1.0.10"}
                    {updateState ? ` · ${modeLabel(updateState.mode)}` : ""}
                  </span>
                  <span className="settings-hint">
                    {checking
                      ? "正在向 GitHub Releases 检查更新..."
                      : updateState?.update
                        ? `发现正式新版 v${updateState.update.version}`
                        : updateState?.phase === "up-to-date"
                          ? "当前已是最新版本"
                          : `更新源：${updateState?.repository ?? "met-tk/Utatan"}`}
                  </span>
                </div>

                <div style={{ display: "flex", gap: 6 }}>
                  {updateState?.update && (
                    <button className="action-pill accent" onClick={onOpenUpdateDialog}>
                      查看新版
                    </button>
                  )}
                  <button
                    className="action-pill"
                    disabled={checking || updating}
                    onClick={onCheckUpdates}
                  >
                    <IconRefresh size={13} className={checking ? "spinning" : ""} />
                    <span>检查更新</span>
                  </button>
                </div>
              </div>
              {updateState?.error && (
                <div className="settings-hint warn">{updateState.error}</div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">自动检查更新</span>
                <button
                  className={`toggle-pill ${settings.autoCheckUpdates ? "on" : ""}`}
                  onClick={() =>
                    onChange({ ...settings, autoCheckUpdates: !settings.autoCheckUpdates })
                  }
                >
                  <span className="toggle-knob" />
                </button>
              </div>
              <div className="settings-hint">
                启动时及运行期间每 6 小时静默检查一次 GitHub Releases 正式版本。
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">直连受阻时启用多源镜像交叉校验</span>
                <button
                  className={`toggle-pill ${settings.useUpdateMirrors ? "on" : ""}`}
                  onClick={() =>
                    onChange({ ...settings, useUpdateMirrors: !settings.useUpdateMirrors })
                  }
                >
                  <span className="toggle-knob" />
                </button>
              </div>
              <div className="settings-hint">
                默认仅直连 GitHub 官方源；开启后直连失败时才回退至镜像池，强制要求至少 2 个独立域名交叉一致且仅放行公网地址，并严格校验 SHA-256 与安装包版本签名。
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">GitHub 发布页与校验清单</span>
                <button className="action-pill" onClick={onOpenReleasePage}>
                  <IconExternalLaunch size={13} />
                  <span>打开 Releases</span>
                </button>
              </div>
              <div className="settings-hint">
                仓库：{updateState?.repository ?? "met-tk/Utatan"}（支持安装版 setup-win-x64.exe 与便携版 portable-win-x64.zip 双通道更新）
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
