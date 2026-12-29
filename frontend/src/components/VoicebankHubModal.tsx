import React, { useEffect, useMemo, useState } from "react";
import { isDesktopShell } from "../api";
import {
  formatLangShort,
  normalizeLanguageCode,
  type AuditionMode,
  type DiffSingerCatalogEntry,
  type InstalledDiffSingerBank,
  type LyricLanguage,
  type VoicebankCatalogState,
  type VoicebankDownloadTask,
} from "../types";
import {
  IconCheck,
  IconDownload,
  IconFolder,
  IconRefresh,
  IconTrash,
  IconVoiceWave,
  IconWinClose,
} from "./Icons";

export function formatBytes(bytes: number | undefined | null): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function isDownloadActiveStatus(status: string | undefined | null): boolean {
  const s = (status || "").toLowerCase();
  return s === "queued" || s === "downloading" || s === "extracting" || s === "verifying";
}

export function normalizeDownloadMap(
  state: VoicebankCatalogState | null
): Map<string, VoicebankDownloadTask> {
  const map = new Map<string, VoicebankDownloadTask>();
  if (!state) return map;
  const raw = state.downloads;
  if (Array.isArray(raw)) {
    for (const task of raw) {
      if (task && typeof task.bank_id === "string") {
        map.set(task.bank_id, task);
      }
    }
  } else if (raw && typeof raw === "object") {
    for (const [key, task] of Object.entries(raw)) {
      if (task && typeof task === "object") {
        const bid = typeof task.bank_id === "string" && task.bank_id ? task.bank_id : key;
        map.set(bid, { ...task, bank_id: bid });
      }
    }
  }
  if (state.active_download && typeof state.active_download.bank_id === "string") {
    map.set(state.active_download.bank_id, state.active_download);
  }
  return map;
}

export function hasActiveVoicebankDownloads(state: VoicebankCatalogState | null): boolean {
  if (!state) return false;
  if (state.vocoder && isDownloadActiveStatus(state.vocoder.status)) return true;
  if (state.active_download && isDownloadActiveStatus(state.active_download.status)) return true;
  if (Array.isArray(state.queue) && state.queue.length > 0) return true;
  const tasks = normalizeDownloadMap(state);
  for (const t of tasks.values()) {
    if (isDownloadActiveStatus(t.status)) return true;
  }
  return false;
}

export function bankSupportsLanguage(languages: string[] | undefined, lang: LyricLanguage): boolean {
  const list = languages && languages.length > 0 ? languages : ["ja"];
  return list.some((code) => normalizeLanguageCode(code) === lang);
}

export const LangBadgeGroup: React.FC<{
  languages?: string[];
  compact?: boolean;
  className?: string;
}> = ({ languages, compact = false, className }) => {
  const normalized = useMemo(() => {
    const raw = languages && languages.length > 0 ? languages : ["ja"];
    const seen = new Set<string>();
    const out: string[] = [];
    for (const code of raw) {
      const norm = normalizeLanguageCode(code);
      if (seen.has(norm)) continue;
      seen.add(norm);
      out.push(norm);
    }
    return out;
  }, [languages]);

  return (
    <span className={`lang-pill-group ${compact ? "compact" : ""} ${className ?? ""}`.trim()}>
      {normalized.map((code) => {
        const cls =
          code === "zh"
            ? "lang-zh"
            : code === "ja"
              ? "lang-ja"
              : code === "en"
                ? "lang-en"
                : code === "yue"
                  ? "lang-yue"
                  : "lang-other";
        return (
          <span key={code} className={`lang-pill ${cls} ${compact ? "compact" : ""}`}>
            {formatLangShort(code)}
          </span>
        );
      })}
    </span>
  );
};

const IconArchiveZip: React.FC<{ size?: number }> = ({ size = 14 }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.65}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5L14 3.5Z" />
    <path d="M14 3.5V8.5h5" />
    <path d="M10.5 11h1.5" />
    <path d="M10.5 14h1.5" />
    <path d="M10.5 17h1.5" />
  </svg>
);

export type HubLangFilter = "all" | LyricLanguage;

function resolveHubTargetLanguage(
  filterLang: HubLangFilter,
  primaryLanguage: string | undefined,
  languages: string[]
): LyricLanguage {
  if (filterLang !== "all") return filterLang;
  const normPrimary = normalizeLanguageCode(primaryLanguage || "");
  if (normPrimary === "zh" || normPrimary === "en" || normPrimary === "ja") {
    return normPrimary;
  }
  for (const code of languages) {
    const norm = normalizeLanguageCode(code);
    if (norm === "zh" || norm === "en" || norm === "ja") {
      return norm;
    }
  }
  return "ja";
}

interface VoicebankHubModalProps {
  initialLang?: HubLangFilter;
  catalogState: VoicebankCatalogState | null;
  loading: boolean;
  refreshing: boolean;
  useMirrors: boolean;
  activeDiffsingerBankId: string | null;
  auditionMode: AuditionMode;
  onRefresh: () => void;
  onDownloadBanks: (bankIds: string[]) => void;
  onCancelDownload: (bankId?: string | null) => void;
  onUninstallBank: (bankId: string) => void;
  onImportLocalZip: () => void;
  onImportLocalDir: () => void;
  onSelectBank: (bank: InstalledDiffSingerBank, lang?: LyricLanguage) => void;
  onToggleMirrors: (next: boolean) => void;
  onClose: () => void;
}

interface UnifiedBankCardItem {
  id: string;
  name: string;
  author: string;
  languages: string[];
  primary_language: string;
  voice_style: string;
  size_bytes: number;
  version: string;
  license_summary: string;
  requires_vocoder: boolean;
  installed: boolean;
  is_local: boolean;
  speakers: string[];
  installedBank: InstalledDiffSingerBank | null;
}

const FILTER_TABS: Array<{ id: HubLangFilter; label: string }> = [
  { id: "all", label: "全部" },
  { id: "zh", label: "中文" },
  { id: "en", label: "英语" },
  { id: "ja", label: "日语" },
];

function downloadPhaseLabel(task: VoicebankDownloadTask): string {
  const s = (task.status || "").toLowerCase();
  if (s === "queued") return "排队中";
  if (s === "extracting") return "解压安装中";
  if (s === "verifying") return "校验中";
  if (s === "downloading") {
    if (typeof task.progress_percent === "number" && Number.isFinite(task.progress_percent)) {
      return `下载中 ${Math.max(0, Math.min(100, Math.round(task.progress_percent)))}%`;
    }
    return "下载中";
  }
  if (s === "error") return "下载失败";
  if (s === "cancelled") return "已取消";
  return "";
}

export const VoicebankHubModal: React.FC<VoicebankHubModalProps> = ({
  initialLang = "all",
  catalogState,
  loading,
  refreshing,
  useMirrors,
  activeDiffsingerBankId,
  auditionMode,
  onRefresh,
  onDownloadBanks,
  onCancelDownload,
  onUninstallBank,
  onImportLocalZip,
  onImportLocalDir,
  onSelectBank,
  onToggleMirrors,
  onClose,
}) => {
  const [filterLang, setFilterLang] = useState<HubLangFilter>(initialLang);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  useEffect(() => {
    setFilterLang(initialLang);
  }, [initialLang]);

  const desktop = isDesktopShell();
  const canPickZip = Boolean(window.pywebview?.api?.pick_diffsinger_archive);
  const canPickDir = Boolean(window.pywebview?.api?.pick_voicebank_dir);

  const downloadMap = useMemo(() => normalizeDownloadMap(catalogState), [catalogState]);
  const anyActiveDownload = useMemo(() => hasActiveVoicebankDownloads(catalogState), [catalogState]);

  const installedMap = useMemo(() => {
    const map = new Map<string, InstalledDiffSingerBank>();
    for (const bank of catalogState?.installed_banks ?? []) {
      map.set(bank.id, bank);
    }
    return map;
  }, [catalogState?.installed_banks]);

  const allItems = useMemo<UnifiedBankCardItem[]>(() => {
    const list: UnifiedBankCardItem[] = [];
    const seen = new Set<string>();

    for (const entry of (catalogState?.catalog ?? []) as DiffSingerCatalogEntry[]) {
      const inst = installedMap.get(entry.id) ?? null;
      const mergedLangs =
        inst && inst.languages && inst.languages.length > 0
          ? inst.languages
          : entry.languages && entry.languages.length > 0
            ? entry.languages
            : ["ja"];
      seen.add(entry.id);
      list.push({
        id: entry.id,
        name: entry.name || inst?.name || entry.id,
        author: entry.author || inst?.author || "",
        languages: mergedLangs,
        primary_language: entry.primary_language || inst?.primary_language || mergedLangs[0] || "ja",
        voice_style: entry.voice_style || inst?.voice_style || "",
        size_bytes: entry.size_bytes || inst?.size_bytes || 0,
        version: entry.version || inst?.version || "",
        license_summary: entry.license_summary || inst?.license_summary || "",
        requires_vocoder: entry.requires_vocoder !== false,
        installed: Boolean(inst || entry.installed),
        is_local: Boolean(entry.is_local || inst?.is_local),
        speakers: inst?.speakers ?? entry.speakers ?? [],
        installedBank: inst,
      });
    }

    for (const inst of catalogState?.installed_banks ?? []) {
      if (seen.has(inst.id)) continue;
      const langs = inst.languages && inst.languages.length > 0 ? inst.languages : ["ja"];
      list.push({
        id: inst.id,
        name: inst.name || inst.id,
        author: inst.author || "本地导入",
        languages: langs,
        primary_language: inst.primary_language || langs[0] || "ja",
        voice_style: inst.voice_style || "本地导入的 DiffSinger 声库",
        size_bytes: inst.size_bytes || 0,
        version: inst.version || "",
        license_summary: inst.license_summary || "本地声库",
        requires_vocoder: inst.requires_vocoder !== false,
        installed: true,
        is_local: true,
        speakers: inst.speakers ?? [],
        installedBank: inst,
      });
    }

    return list;
  }, [catalogState?.catalog, catalogState?.installed_banks, installedMap]);

  // Drop already-installed or currently-downloading banks from checkbox selection automatically
  useEffect(() => {
    setSelectedIds((prev) => {
      if (prev.size === 0) return prev;
      let changed = false;
      const next = new Set<string>();
      for (const id of prev) {
        const inst = installedMap.has(id);
        const task = downloadMap.get(id);
        if (inst || (task && isDownloadActiveStatus(task.status))) {
          changed = true;
        } else {
          next.add(id);
        }
      }
      return changed ? next : prev;
    });
  }, [installedMap, downloadMap]);

  const langCounts = useMemo(() => {
    const counts: Record<HubLangFilter, number> = { all: allItems.length, zh: 0, en: 0, ja: 0 };
    for (const item of allItems) {
      if (bankSupportsLanguage(item.languages, "zh")) counts.zh++;
      if (bankSupportsLanguage(item.languages, "en")) counts.en++;
      if (bankSupportsLanguage(item.languages, "ja")) counts.ja++;
    }
    return counts;
  }, [allItems]);

  const filteredItems = useMemo(() => {
    if (filterLang === "all") return allItems;
    return allItems.filter((item) => bankSupportsLanguage(item.languages, filterLang));
  }, [allItems, filterLang]);

  const selectableVisibleIds = useMemo(() => {
    return filteredItems
      .filter((item) => {
        if (item.installed) return false;
        const task = downloadMap.get(item.id);
        return !(task && isDownloadActiveStatus(task.status));
      })
      .map((item) => item.id);
  }, [filteredItems, downloadMap]);

  const allVisibleSelected =
    selectableVisibleIds.length > 0 && selectableVisibleIds.every((id) => selectedIds.has(id));

  const selectedBytes = useMemo(() => {
    let total = 0;
    let needsVocoder = false;
    for (const item of allItems) {
      if (selectedIds.has(item.id)) {
        total += item.size_bytes || 0;
        if (item.requires_vocoder) needsVocoder = true;
      }
    }
    const vocoderExtra =
      needsVocoder && catalogState?.vocoder && !catalogState.vocoder.installed
        ? catalogState.vocoder.size_bytes || 52_600_000
        : 0;
    return { banksBytes: total, vocoderExtra };
  }, [allItems, selectedIds, catalogState?.vocoder]);

  const vocoder = catalogState?.vocoder ?? null;
  const anyVocoderInstalled = Boolean(
    vocoder?.installed || catalogState?.vocoders?.some((v) => v.installed)
  );
  const vocoderTask = vocoder ? downloadMap.get(vocoder.id) ?? null : null;
  const vocoderBusy = Boolean(
    (vocoder && isDownloadActiveStatus(vocoder.status)) ||
      (vocoderTask && isDownloadActiveStatus(vocoderTask.status))
  );
  const vocoderPercent =
    vocoderTask?.progress_percent ?? vocoder?.progress_percent ?? null;

  const toggleSelect = (bankId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(bankId)) next.delete(bankId);
      else next.add(bankId);
      return next;
    });
  };

  const handleToggleSelectAllVisible = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        for (const id of selectableVisibleIds) next.delete(id);
      } else {
        for (const id of selectableVisibleIds) next.add(id);
      }
      return next;
    });
  };

  const handleDownloadSelected = () => {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    onDownloadBanks(ids);
  };

  const onnxReady = Boolean(catalogState?.onnx_ready);
  const providers = (catalogState?.onnx_providers ?? []).filter(
    (p) => typeof p === "string" && p.trim() && !/azure/i.test(p)
  );
  const providerTag = providers.some((p) => p === "DmlExecutionProvider" || /dml/i.test(p))
    ? "DirectML"
    : providers.some((p) => p === "CPUExecutionProvider" || /^cpu/i.test(p))
      ? "CPU"
      : providers[0]
        ? providers[0].replace(/ExecutionProvider$/i, "")
        : "";

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="settings-modal voicebank-hub-modal" onMouseDown={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="settings-header hub-header">
          <div className="hub-title-group">
            <IconVoiceWave size={15} className="hub-title-ico" />
            <span className="hub-title">声库中心</span>
            <span className={`builtin-badge ${onnxReady ? "ready" : ""}`}>
              {onnxReady
                ? `DiffSinger ONNX 就绪${providerTag ? ` · ${providerTag}` : ""}`
                : "ONNX 引擎未就绪"}
            </span>
          </div>

          <div className="hub-header-actions">
            <button
              className="icon-btn"
              aria-label="Import Local Zip"
              data-tip={
                desktop && canPickZip
                  ? "导入本地 DiffSinger 声库压缩包（.zip / .oudep）"
                  : "请在桌面客户端中使用本地压缩包导入"
              }
              disabled={!desktop || !canPickZip}
              onClick={onImportLocalZip}
            >
              <IconArchiveZip size={14} />
            </button>

            <button
              className="icon-btn"
              aria-label="Import Local Folder"
              data-tip={
                desktop && canPickDir
                  ? "导入本地已解压的 DiffSinger 声库文件夹"
                  : "请在桌面客户端中使用本地文件夹导入"
              }
              disabled={!desktop || !canPickDir}
              onClick={onImportLocalDir}
            >
              <IconFolder size={14} />
            </button>

            <button
              className="icon-btn"
              aria-label="Refresh Catalog"
              data-tip="刷新远程官方声库目录"
              disabled={refreshing}
              onClick={onRefresh}
            >
              <IconRefresh size={14} className={refreshing ? "spinning" : ""} />
            </button>

            <span className="micro-sep" />

            <button
              className="icon-btn"
              aria-label="Close Voicebank Hub"
              data-tip="关闭声库中心"
              onClick={onClose}
            >
              <IconWinClose size={14} />
            </button>
          </div>
        </div>

        {/* Language Filter Tabs + Shared Vocoder Status Strip */}
        <div className="hub-toolbar">
          <div className="hub-filter-row">
            <div className="hub-lang-tabs">
              {FILTER_TABS.map((t) => (
                <button
                  key={t.id}
                  className={`hub-lang-tab ${filterLang === t.id ? "active" : ""}`}
                  onClick={() => setFilterLang(t.id)}
                >
                  <span>{t.label}</span>
                  <span className="hub-lang-count">{langCounts[t.id]}</span>
                </button>
              ))}
            </div>

            <span className="hub-installed-summary">
              已安装 {catalogState?.installed_banks?.length ?? 0} 个多语声库
            </span>
          </div>

          {/* Shared pc_nsf_hifigan Vocoder Bar */}
          <div className={`hub-vocoder-bar ${anyVocoderInstalled ? "ready" : ""}`}>
            <div className="hub-vocoder-info">
              <span className="hub-vocoder-name">
                共享声码器 · {vocoder?.name || "pc_nsf_hifigan"}
              </span>
              <span className="hub-vocoder-sub">
                {anyVocoderInstalled
                  ? "已就绪，所有已下载 DiffSinger 歌姬共享复用"
                  : vocoderBusy
                    ? vocoderTask
                      ? downloadPhaseLabel(vocoderTask)
                      : "正在下载并安装共享声码器..."
                    : `首次下载声库时自动随队安装（约 ${formatBytes(vocoder?.size_bytes || 52_600_000)}）`}
              </span>
            </div>

            {vocoderBusy ? (
              <div className="hub-vocoder-progress">
                <div className="hub-progress-track compact">
                  <div
                    className={`hub-progress-fill ${vocoderPercent === null || (vocoderTask?.status === "downloading" && vocoderPercent === 0) ? "indeterminate" : ""}`}
                    style={{
                      width:
                        vocoderTask?.status === "queued"
                          ? "0%"
                          : typeof vocoderPercent === "number" && vocoderPercent > 0
                            ? `${Math.max(4, Math.min(100, vocoderPercent))}%`
                            : "38%",
                    }}
                  />
                </div>
                <span className="hub-progress-pct">
                  {vocoderTask?.status === "queued"
                    ? "排队"
                    : typeof vocoderPercent === "number"
                      ? `${Math.round(vocoderPercent)}%`
                      : "..."}
                </span>
                <button
                  className="track-mini-btn danger"
                  aria-label="Cancel Vocoder Download"
                  data-tip="取消声码器下载"
                  onClick={() => onCancelDownload(vocoder?.id ?? "pc_nsf_hifigan")}
                >
                  <IconWinClose size={11} />
                </button>
              </div>
            ) : anyVocoderInstalled ? (
              <span className="builtin-badge ready">已就绪</span>
            ) : (
              <button
                className="icon-btn"
                aria-label="Download Shared Vocoder"
                data-tip="立即单独下载共享声码器 pc_nsf_hifigan"
                onClick={() => onDownloadBanks([vocoder?.id || "pc_nsf_hifigan"])}
              >
                <IconDownload size={13} />
              </button>
            )}
          </div>
        </div>

        {/* Voicebank Card Grid */}
        <div className="hub-body">
          {loading && allItems.length === 0 ? (
            <div className="hub-empty">正在读取声库目录...</div>
          ) : filteredItems.length === 0 ? (
            <div className="hub-empty">
              <span>当前语言筛选下暂无可用声库条目</span>
              <button className="action-pill" onClick={onRefresh}>
                <IconRefresh size={12} />
                <span>刷新目录</span>
              </button>
            </div>
          ) : (
            <div className="hub-card-grid">
              {filteredItems.map((item) => {
                const task = downloadMap.get(item.id) ?? null;
                const isBusy = Boolean(task && isDownloadActiveStatus(task.status));
                const isError = task?.status === "error";
                const isSelected = selectedIds.has(item.id);
                const isCurrentActive =
                  item.installed &&
                  auditionMode === "diffsinger" &&
                  activeDiffsingerBankId === item.id;
                const isConfirmingDelete = confirmDeleteId === item.id;
                const pct =
                  task && typeof task.progress_percent === "number" && Number.isFinite(task.progress_percent)
                    ? Math.max(0, Math.min(100, task.progress_percent))
                    : null;

                return (
                  <div
                    key={item.id}
                    className={`hub-bank-card ${item.installed ? "installed" : ""} ${isSelected ? "selected" : ""} ${isCurrentActive ? "active-singer" : ""}`}
                  >
                    <div className="hub-card-head">
                      <div className="hub-card-title-row">
                        {!item.installed && !isBusy ? (
                          <label className="hub-check-wrap" data-tip="勾选加入批量下载队列">
                            <input
                              type="checkbox"
                              className="hub-checkbox"
                              checked={isSelected}
                              onChange={() => toggleSelect(item.id)}
                            />
                            <span className={`hub-check-box ${isSelected ? "checked" : ""}`}>
                              {isSelected && <IconCheck size={10} />}
                            </span>
                          </label>
                        ) : item.installed ? (
                          <span
                            className="hub-installed-dot"
                            data-tip={item.is_local ? "本地导入声库（已就绪）" : "已下载安装"}
                          >
                            <IconCheck size={10} />
                          </span>
                        ) : (
                          <span className="hub-busy-dot" />
                        )}

                        <span
                          className="hub-bank-name"
                          onClick={() => {
                            if (!item.installed && !isBusy) toggleSelect(item.id);
                          }}
                        >
                          {item.name}
                        </span>

                        <LangBadgeGroup languages={item.languages} />
                      </div>
                    </div>

                    {item.voice_style && <div className="hub-bank-style">{item.voice_style}</div>}

                    <div className="hub-bank-meta">
                      {item.size_bytes > 0 && (
                        <span className="hub-meta-chip">{formatBytes(item.size_bytes)}</span>
                      )}
                      {item.author && <span className="hub-meta-chip">{item.author}</span>}
                      {item.license_summary && (
                        <span className="hub-meta-chip license" data-tip={`协议 / 署名提示：${item.license_summary}`}>
                          {item.license_summary}
                        </span>
                      )}
                      {item.installed && item.speakers.length > 1 && (
                        <span className="hub-meta-chip">{item.speakers.length} 声线</span>
                      )}
                    </div>

                    {/* Progress / Actions Footer */}
                    <div className="hub-card-foot">
                      {isBusy && task ? (
                        <div className="hub-card-progress">
                          <div className="hub-progress-head">
                            <span className="hub-progress-label">{downloadPhaseLabel(task)}</span>
                            <span className="hub-progress-bytes">
                              {task.total_bytes > 0
                                ? `${formatBytes(task.received_bytes)} / ${formatBytes(task.total_bytes)}`
                                : task.received_bytes > 0
                                  ? formatBytes(task.received_bytes)
                                  : ""}
                            </span>
                          </div>
                          <div className="hub-progress-row">
                            <div className="hub-progress-track">
                              <div
                                className={`hub-progress-fill ${task.status !== "queued" && (pct === null || (task.status === "downloading" && pct === 0)) ? "indeterminate" : ""}`}
                                style={{
                                  width:
                                    task.status === "queued"
                                      ? "0%"
                                      : pct !== null && pct > 0
                                        ? `${Math.max(3, pct)}%`
                                        : "42%",
                                }}
                              />
                            </div>
                            <button
                              className="track-mini-btn danger"
                              aria-label="Cancel Download"
                              data-tip="取消下载"
                              onClick={() => onCancelDownload(item.id)}
                            >
                              <IconWinClose size={11} />
                            </button>
                          </div>
                        </div>
                      ) : item.installed ? (
                        <div className="hub-card-actions">
                          <button
                            className={`action-pill hub-use-btn ${isCurrentActive ? "accent" : ""}`}
                            onClick={() => {
                              const bank: InstalledDiffSingerBank = item.installedBank ?? {
                                id: item.id,
                                name: item.name,
                                languages: item.languages,
                                primary_language: item.primary_language,
                                speakers: item.speakers,
                              };
                              const targetLang: LyricLanguage = resolveHubTargetLanguage(
                                filterLang,
                                item.primary_language,
                                item.languages
                              );
                              onSelectBank(bank, targetLang);
                            }}
                          >
                            {isCurrentActive ? "使用中" : "选用试听"}
                          </button>

                          {isConfirmingDelete ? (
                            <div className="hub-delete-confirm">
                              <button
                                className="track-mini-btn danger"
                                aria-label="Confirm Uninstall"
                                data-tip="确认卸载并删除本地声库文件"
                                onClick={() => {
                                  setConfirmDeleteId(null);
                                  onUninstallBank(item.id);
                                }}
                              >
                                <IconCheck size={12} />
                              </button>
                              <button
                                className="track-mini-btn"
                                aria-label="Cancel Uninstall"
                                data-tip="取消卸载"
                                onClick={() => setConfirmDeleteId(null)}
                              >
                                <IconWinClose size={11} />
                              </button>
                            </div>
                          ) : (
                            <button
                              className="track-mini-btn danger"
                              aria-label="Uninstall Voicebank"
                              data-tip="卸载此声库"
                              onClick={() => setConfirmDeleteId(item.id)}
                            >
                              <IconTrash size={12} />
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="hub-card-actions">
                          {isError && task?.error ? (
                            <span className="hub-card-error" data-tip={task.error}>
                              {task.error}
                            </span>
                          ) : (
                            <span className="hub-status-uninstalled">未安装</span>
                          )}
                          <button
                            className="action-pill"
                            aria-label={`Download ${item.name}`}
                            data-tip={`下载 ${item.name}`}
                            onClick={() => onDownloadBanks([item.id])}
                          >
                            <IconDownload size={12} />
                            <span>{isError ? "重试" : "下载"}</span>
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Bottom Batch Download Bar */}
        <div className="hub-footer">
          <div className="hub-footer-left">
            <button
              className="action-pill"
              disabled={selectableVisibleIds.length === 0}
              onClick={handleToggleSelectAllVisible}
            >
              {allVisibleSelected ? "取消全选" : "全选当前未装"}
            </button>

            <button
              className={`hub-mirror-toggle ${useMirrors ? "on" : ""}`}
              data-tip="直连受阻时自动回退至 GitHub / HuggingFace 镜像源"
              onClick={() => onToggleMirrors(!useMirrors)}
            >
              <span className="hub-mirror-dot" />
              <span>镜像回退</span>
            </button>

            {selectedIds.size > 0 && (
              <span className="hub-select-stat">
                已选 {selectedIds.size} 项 · {formatBytes(selectedBytes.banksBytes)}
                {selectedBytes.vocoderExtra > 0
                  ? ` + 声码器 ${formatBytes(selectedBytes.vocoderExtra)}`
                  : ""}
              </span>
            )}
          </div>

          <div className="hub-footer-right">
            {anyActiveDownload && (
              <button
                className="action-pill"
                onClick={() => onCancelDownload(null)}
              >
                取消全部
              </button>
            )}
            <button
              className="action-pill accent hub-batch-btn"
              disabled={selectedIds.size === 0}
              onClick={handleDownloadSelected}
            >
              <IconDownload size={13} />
              <span>
                下载选中声库{selectedIds.size > 0 ? `（${selectedIds.size}）` : ""}
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
