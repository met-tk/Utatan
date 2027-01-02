import React, { useEffect, useMemo, useState } from "react";
import { isDesktopShell } from "../api";
import { UI_LANGUAGE_LIST, useI18n } from "../i18n";
import {
  SHORTCUT_ACTIONS,
  SHORTCUT_ACTION_MAP,
  SHORTCUT_CATEGORIES_ORDER,
  SHORTCUT_PRESETS,
  eventToShortcutCombo,
  findShortcutConflicts,
  formatShortcutLabel,
  getShortcutActionLabel,
  getShortcutCategoryLabel,
  getShortcutPresetName,
  resolveKeymap,
  type ShortcutActionId,
  type ShortcutOverrides,
} from "../shortcuts";
import {
  SECTION_COLORS,
  THEME_PALETTES,
  formatLangBracket,
  getLyricLanguageLabel,
  getThemeDisplayName,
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

const LYRIC_LANG_OPTIONS: readonly LyricLanguage[] = ["ja", "zh", "en"];

const COMPUTE_MODE_IDS: readonly RenderDeviceMode[] = ["auto", "gpu", "cpu"];

function formatOrtProvider(provider: string, notReadyLabel: string): string {
  if (provider === "DmlExecutionProvider") return "DirectML (GPU)";
  if (provider === "CUDAExecutionProvider") return "CUDA (GPU)";
  if (provider === "ROCMExecutionProvider") return "ROCm (GPU)";
  if (provider === "CoreMLExecutionProvider") return "CoreML (GPU)";
  if (provider === "CPUExecutionProvider") return "CPU";
  return provider || notReadyLabel;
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
  const { lang, setLang, t } = useI18n();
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
  const activeUiLang = settings.uiLanguage ?? lang;

  const filteredShortcutGroups = useMemo(() => {
    const q = shortcutFilter.trim().toLowerCase();
    return SHORTCUT_CATEGORIES_ORDER.map((cat) => {
      const items = SHORTCUT_ACTIONS.filter((a) => {
        if (a.category !== cat) return false;
        if (!q) return true;
        const localizedLabel = getShortcutActionLabel(a.id, lang).toLowerCase();
        const rawCombo = (keymap[a.id] || "").toLowerCase();
        const formattedCombo = formatShortcutLabel(keymap[a.id] || "", lang).toLowerCase();
        return (
          localizedLabel.includes(q) ||
          rawCombo.includes(q) ||
          formattedCombo.includes(q) ||
          a.id.toLowerCase().includes(q)
        );
      });
      return { cat, items };
    }).filter((group) => group.items.length > 0);
  }, [shortcutFilter, keymap, lang]);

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
              {t("settings.tab.appearance")}
            </button>
            <button
              className={`settings-tab ${tab === "audio" ? "active" : ""}`}
              onClick={() => {
                setRecordingId(null);
                setTab("audio");
              }}
            >
              {t("settings.tab.audio")}
            </button>
            <button
              className={`settings-tab ${tab === "shortcuts" ? "active" : ""}`}
              onClick={() => setTab("shortcuts")}
            >
              {t("settings.tab.shortcuts")}
            </button>
            <button
              className={`settings-tab ${tab === "update" ? "active" : ""}`}
              onClick={() => {
                setRecordingId(null);
                setTab("update");
              }}
            >
              {t("settings.tab.update")}
            </button>
          </div>
          <button
            className="icon-btn"
            aria-label={t("settings.close")}
            data-tip={t("settings.close")}
            onClick={onClose}
          >
            <IconWinClose size={14} />
          </button>
        </div>

        {tab === "appearance" ? (
          <div className="settings-body">
            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.uiLanguage.label")}</span>
                <div
                  className="rule-seg settings-ui-lang-seg"
                  role="group"
                  aria-label={t("settings.uiLanguage.label")}
                >
                  {UI_LANGUAGE_LIST.map((item) => {
                    const active = activeUiLang === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className={`rule-seg-btn ${active ? "active" : ""}`}
                        aria-pressed={active}
                        onClick={() => {
                          setLang(item.id);
                          if (settings.uiLanguage !== item.id) {
                            onChange({ ...settings, uiLanguage: item.id });
                          }
                        }}
                      >
                        {item.nativeLabel}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="settings-hint">{t("settings.uiLanguage.hint")}</div>
            </div>

            <div className="settings-section">
              <div className="settings-label">{t("settings.theme.label")}</div>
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
                      <span className="theme-card-name">{getThemeDisplayName(tid, lang)}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.accent.label")}</span>
                <div className="rule-seg settings-accent-seg">
                  <button
                    className={`rule-seg-btn ${settings.accentMode === "engine" ? "active" : ""}`}
                    onClick={() => onChange({ ...settings, accentMode: "engine" })}
                  >
                    {t("settings.accent.engine")}
                  </button>
                  <button
                    className={`rule-seg-btn ${settings.accentMode === "custom" ? "active" : ""}`}
                    onClick={() => onChange({ ...settings, accentMode: "custom" })}
                  >
                    {t("settings.accent.custom")}
                  </button>
                </div>
              </div>
              {settings.accentMode === "custom" && (
                <div className="accent-swatches">
                  {SECTION_COLORS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      aria-label={t("settings.accent.swatchAria", { color: hex })}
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
                <span className="settings-label">{t("settings.gridOpacity")}</span>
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
                <span className="settings-label">{t("settings.spotlightDim")}</span>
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
                <span className="settings-label">{t("settings.noteRadius")}</span>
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
                <span className="settings-label">{t("settings.showTooltips")}</span>
                <button
                  type="button"
                  aria-label={t("settings.showTooltips")}
                  aria-pressed={settings.showTooltips}
                  className={`toggle-pill ${settings.showTooltips ? "on" : ""}`}
                  onClick={() => onChange({ ...settings, showTooltips: !settings.showTooltips })}
                >
                  <span className="toggle-knob" />
                </button>
              </div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.portrait.show")}</span>
                <button
                  type="button"
                  aria-label={t("settings.portrait.toggleAria")}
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
                <span className="settings-label">{t("settings.portrait.opacity")}</span>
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
                <span className="settings-label">{t("settings.audio.lyricLangLabel")}</span>
                <button
                  className="action-pill accent"
                  onClick={() => {
                    onClose();
                    onOpenVoicebankHub("all");
                  }}
                >
                  <IconDownload size={13} />
                  <span>
                    {hasActiveDownloads
                      ? t("settings.audio.hubDownloading")
                      : installedDiffSingers.length > 0
                        ? t("settings.audio.hubInstalled", { count: installedDiffSingers.length })
                        : t("settings.audio.hubBtn")}
                  </span>
                </button>
              </div>
              <div className="audition-lang-grid">
                {LYRIC_LANG_OPTIONS.map((langCode) => (
                  <button
                    key={langCode}
                    className={`mode-chip ${lyricLanguage === langCode ? "active" : ""}`}
                    onClick={() => onSelectLyricLanguage(langCode)}
                  >
                    {getLyricLanguageLabel(langCode, lang)}
                  </button>
                ))}
              </div>
              <div className="settings-hint">{t("settings.audio.lyricLangHint")}</div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.audio.diffsingerTitle")}</span>
                <span className={`builtin-badge ${installedDiffSingers.length > 0 ? "ready" : ""}`}>
                  {installedDiffSingers.length > 0
                    ? t("settings.audio.installedCount", { count: installedDiffSingers.length })
                    : t("settings.audio.notInstalled")}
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
                              aria-label={t("settings.audio.speakerAria", { name: bank.name })}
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
                            {active ? t("settings.audio.inUse") : t("settings.audio.select")}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="settings-hint">{t("settings.audio.diffsingerEmpty")}</div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <div className="settings-label-with-badge">
                  <span className="settings-label">{t("settings.audio.voicevoxTitle")}</span>
                  <LangBadgeGroup languages={selectedAiSinger?.languages ?? ["ja"]} compact />
                </div>
                <span className={`builtin-badge ${builtinStatus?.ready ? "ready" : ""}`}>
                  {builtinStatus?.ready
                    ? t("settings.audio.voicevoxReady", { count: builtinStatus.singers.length })
                    : builtinStatus?.error
                      ? t("settings.audio.voicevoxMissing")
                      : t("settings.audio.voicevoxLoading")}
                </span>
              </div>

              {builtinStatus?.ready && builtinStatus.singers.length > 0 ? (
                <>
                  <div className="settings-singer-select-row">
                    <select
                      className="settings-select"
                      aria-label={t("settings.audio.builtinSingerAria")}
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
                          {s.name} {formatLangBracket(s.languages ?? ["ja"], lang)}
                        </option>
                      ))}
                    </select>
                    {settings.auditionMode !== "ai" && (
                      <button
                        className="action-pill"
                        onClick={() => onChange({ ...settings, auditionMode: "ai" })}
                      >
                        {t("settings.audio.select")}
                      </button>
                    )}
                  </div>
                  <div className="settings-hint">
                    {t("settings.audio.voicevoxCredit", {
                      credit: selectedAiSinger?.credit ?? "VOICEVOX",
                    })}
                  </div>
                </>
              ) : (
                <div className="settings-hint">
                  {builtinStatus?.error
                    ? t("settings.audio.voicevoxError", { error: builtinStatus.error })
                    : t("settings.audio.voicevoxWarming")}
                </div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.audio.utauTitle")}</span>
                <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
                  {loadedUtau && (
                    <button
                      className={`action-pill ${settings.auditionMode === "utau" ? "accent" : ""}`}
                      onClick={() => onChange({ ...settings, auditionMode: "utau" })}
                    >
                      {settings.auditionMode === "utau"
                        ? t("settings.audio.inUse")
                        : t("settings.audio.select")}
                    </button>
                  )}
                  <button
                    className="action-pill"
                    disabled={!desktop}
                    onClick={onPickUtauFolder}
                    data-tip={
                      desktop
                        ? t("settings.audio.pickUtauTip")
                        : t("settings.audio.pickUtauDesktopOnly")
                    }
                  >
                    <IconFolder size={13} />
                    <span>{t("settings.audio.importFolder")}</span>
                  </button>
                </div>
              </div>
              <div className="settings-status-line">
                <IconVoiceWave size={13} />
                <span style={{ flex: 1 }}>
                  {loadedUtau
                    ? t("settings.audio.utauLoaded", {
                        name: loadedUtau.name,
                        count: loadedUtau.entry_count,
                      })
                    : t("settings.audio.utauEmpty")}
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
                ? t("settings.compute.switching")
                : anyGpuActive
                  ? dsInfo?.active_provider === "CUDAExecutionProvider"
                    ? "GPU · CUDA"
                    : "GPU · DirectML"
                  : audioComputeStatus
                    ? "CPU"
                    : t("settings.compute.detecting");
              const dsLabel = dsInfo
                ? dsInfo.onnx_ready
                  ? formatOrtProvider(dsInfo.active_provider, t("settings.compute.notReady"))
                  : t("settings.compute.notReady")
                : t("settings.compute.pendingDetect");
              const vvLabel = vvInfo
                ? vvInfo.ready
                  ? vvInfo.is_gpu_mode
                    ? vvInfo.supported_devices.cuda
                      ? "CUDA (GPU)"
                      : "DirectML (GPU)"
                    : "CPU"
                  : t("settings.compute.warming")
                : t("settings.compute.pendingDetect");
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
                    <span className="settings-label">{t("settings.compute.title")}</span>
                    <span className={`builtin-badge ${anyGpuActive && !computeSwitching ? "ready" : ""}`}>
                      {badgeText}
                    </span>
                  </div>

                  <div className="audition-lang-grid">
                    {COMPUTE_MODE_IDS.map((modeId) => {
                      const active = settings.renderDevice === modeId;
                      const gpuUnavailable =
                        modeId === "gpu" && audioComputeStatus !== null && !anyGpuAvailable;
                      const tip = gpuUnavailable
                        ? t("settings.compute.gpuUnavailableTip")
                        : modeId === "auto"
                          ? t("settings.compute.autoTip")
                          : modeId === "gpu"
                            ? t("settings.compute.gpuTip")
                            : t("settings.compute.cpuTip");
                      return (
                        <button
                          key={modeId}
                          type="button"
                          disabled={computeSwitching || gpuUnavailable}
                          className={`mode-chip ${active ? "active" : ""}`}
                          data-tip={tip}
                          onClick={() => {
                            if (modeId === settings.renderDevice) return;
                            if (onUpdateRenderCompute) {
                              onUpdateRenderCompute(modeId, settings.renderCpuThreads);
                            } else {
                              onChange({ ...settings, renderDevice: modeId });
                            }
                          }}
                        >
                          {t(`settings.compute.mode.${modeId}`)}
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
                    <span className="settings-label">{t("settings.compute.cpuThreads")}</span>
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
                    <span className="slider-val" style={{ minWidth: 80, textAlign: "right" }}>
                      {threadDraft === 0
                        ? t("settings.compute.threadsAuto", { count: effectiveThreads })
                        : t("settings.compute.threadsCount", { count: threadDraft })}
                    </span>
                  </div>

                  <div className="settings-hint">{t("settings.compute.hint")}</div>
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
                placeholder={t("settings.shortcuts.searchPlaceholder")}
                onChange={(e) => setShortcutFilter(e.target.value)}
              />

              <select
                className="settings-select shortcut-preset-select"
                aria-label={t("settings.shortcuts.presetAria")}
                value=""
                onChange={(e) => {
                  const preset = SHORTCUT_PRESETS.find((p) => p.id === e.target.value);
                  if (!preset) return;
                  setRecordingId(null);
                  onChange({ ...settings, shortcutOverrides: { ...preset.overrides } });
                }}
              >
                <option value="" disabled>
                  {t("settings.shortcuts.presetPlaceholder")}
                </option>
                {SHORTCUT_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {getShortcutPresetName(p.id, lang)}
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
                <span>{t("settings.shortcuts.resetAll")}</span>
              </button>
            </div>

            <div className="settings-hint">{t("settings.shortcuts.hint")}</div>

            <div className="shortcut-groups">
              {filteredShortcutGroups.length === 0 ? (
                <div className="settings-hint" style={{ textAlign: "center", padding: "18px 0" }}>
                  {t("settings.shortcuts.emptyFilter")}
                </div>
              ) : (
                filteredShortcutGroups.map(({ cat, items }) => (
                  <div key={cat} className="shortcut-group">
                    <div className="shortcut-group-title">{getShortcutCategoryLabel(cat, lang)}</div>
                    <div className="shortcut-list">
                      {items.map((act) => {
                        const combo = keymap[act.id];
                        const isRec = recordingId === act.id;
                        const isCustom = combo !== act.defaultKey;
                        const conflictPeers = conflicts[act.id] ?? [];
                        const hasConflict = conflictPeers.length > 0;
                        const conflictTip = hasConflict
                          ? t("settings.shortcuts.conflictTip", {
                              peers: conflictPeers
                                .map((cid) => getShortcutActionLabel(cid, lang))
                                .join(t("settings.shortcuts.conflictJoin")),
                            })
                          : undefined;

                        return (
                          <div key={act.id} className={`shortcut-row ${hasConflict ? "conflict" : ""}`}>
                            <div className="shortcut-row-info">
                              <span className="shortcut-row-label">
                                {getShortcutActionLabel(act.id, lang)}
                              </span>
                              {hasConflict && (
                                <span className="shortcut-conflict-tag" data-tip={conflictTip}>
                                  {t("settings.shortcuts.conflictTag")}
                                </span>
                              )}
                            </div>

                            <div className="shortcut-row-controls">
                              <button
                                className={`shortcut-key-pill ${isRec ? "recording" : ""} ${!combo ? "unbound" : ""} ${isCustom ? "custom" : ""}`}
                                onClick={() => setRecordingId(isRec ? null : act.id)}
                              >
                                {isRec
                                  ? t("settings.shortcuts.recording")
                                  : formatShortcutLabel(combo, lang)}
                              </button>

                              <button
                                className="track-mini-btn"
                                aria-label={t("settings.shortcuts.clearTip")}
                                data-tip={t("settings.shortcuts.clearTip")}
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
                                aria-label={t("settings.shortcuts.resetSingleAria")}
                                data-tip={t("settings.shortcuts.resetSingleTip", {
                                  key: formatShortcutLabel(act.defaultKey, lang),
                                })}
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
                ))
              )}
            </div>
          </div>
        ) : (
          <div className="settings-body">
            <div className="settings-section">
              <div className="settings-row-head">
                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                  <span className="settings-label">
                    {t("settings.update.currentVersion", {
                      version: updateState?.current_version ?? "1.0.10",
                    })}
                    {updateState ? ` · ${modeLabel(updateState.mode, lang)}` : ""}
                  </span>
                  <span className="settings-hint">
                    {checking
                      ? t("settings.update.checking")
                      : updateState?.update
                        ? t("settings.update.available", { version: updateState.update.version })
                        : updateState?.phase === "up-to-date"
                          ? t("settings.update.upToDate")
                          : t("settings.update.source", {
                              repo: updateState?.repository ?? "met-tk/Utatan",
                            })}
                  </span>
                </div>

                <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
                  {updateState?.update && (
                    <button className="action-pill accent" onClick={onOpenUpdateDialog}>
                      {t("settings.update.viewRelease")}
                    </button>
                  )}
                  <button
                    className="action-pill"
                    disabled={checking || updating}
                    onClick={onCheckUpdates}
                  >
                    <IconRefresh size={13} className={checking ? "spinning" : ""} />
                    <span>{t("settings.update.checkNow")}</span>
                  </button>
                </div>
              </div>
              {updateState?.error && (
                <div className="settings-hint warn">{updateState.error}</div>
              )}
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.update.autoCheckLabel")}</span>
                <button
                  type="button"
                  aria-label={t("settings.update.autoCheckLabel")}
                  aria-pressed={settings.autoCheckUpdates}
                  className={`toggle-pill ${settings.autoCheckUpdates ? "on" : ""}`}
                  onClick={() =>
                    onChange({ ...settings, autoCheckUpdates: !settings.autoCheckUpdates })
                  }
                >
                  <span className="toggle-knob" />
                </button>
              </div>
              <div className="settings-hint">{t("settings.update.autoCheckHint")}</div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.update.mirrorLabel")}</span>
                <button
                  type="button"
                  aria-label={t("settings.update.mirrorLabel")}
                  aria-pressed={settings.useUpdateMirrors}
                  className={`toggle-pill ${settings.useUpdateMirrors ? "on" : ""}`}
                  onClick={() =>
                    onChange({ ...settings, useUpdateMirrors: !settings.useUpdateMirrors })
                  }
                >
                  <span className="toggle-knob" />
                </button>
              </div>
              <div className="settings-hint">{t("settings.update.mirrorHint")}</div>
            </div>

            <div className="settings-section">
              <div className="settings-row-head">
                <span className="settings-label">{t("settings.update.releasesLabel")}</span>
                <button className="action-pill" onClick={onOpenReleasePage}>
                  <IconExternalLaunch size={13} />
                  <span>{t("settings.update.openReleases")}</span>
                </button>
              </div>
              <div className="settings-hint">
                {t("settings.update.repoHint", {
                  repo: updateState?.repository ?? "met-tk/Utatan",
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
