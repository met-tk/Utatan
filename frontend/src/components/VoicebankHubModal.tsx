import React, { useEffect, useMemo, useState } from "react";
import { isDesktopShell } from "../api";
import { useI18n, type TranslateParams } from "../i18n";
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
  for (const task of tasks.values()) {
    if (isDownloadActiveStatus(task.status)) return true;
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
  const { lang: uiLang } = useI18n();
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
            {formatLangShort(code, uiLang)}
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
type LocalHubFilter = HubLangFilter | "installed";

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

const FILTER_TAB_IDS: readonly LocalHubFilter[] = ["all", "zh", "en", "ja", "installed"];

function downloadPhaseLabel(
  task: VoicebankDownloadTask,
  t: (key: string, params?: TranslateParams) => string
): string {
  const s = (task.status || "").toLowerCase();
  if (s === "queued") return t("voicebank.phase.queued");
  if (s === "extracting") return t("voicebank.phase.extracting");
  if (s === "verifying") return t("voicebank.phase.verifying");
  if (s === "downloading") {
    if (typeof task.progress_percent === "number" && Number.isFinite(task.progress_percent)) {
      return t("voicebank.phase.downloadingPct", {
        pct: Math.max(0, Math.min(100, Math.round(task.progress_percent))),
      });
    }
    return t("voicebank.phase.downloading");
  }
  if (s === "error") return t("voicebank.phase.error");
  if (s === "cancelled") return t("voicebank.phase.cancelled");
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
  const { t } = useI18n();
  const [filterLang, setFilterLang] = useState<LocalHubFilter>(initialLang);
  const [searchQuery, setSearchQuery] = useState<string>("");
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

  const localAuthorFallback = t("voicebank.local.author");
  const localStyleFallback = t("voicebank.local.style");
  const localLicenseFallback = t("voicebank.local.license");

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
        author: inst.author || localAuthorFallback,
        languages: langs,
        primary_language: inst.primary_language || langs[0] || "ja",
        voice_style: inst.voice_style || localStyleFallback,
        size_bytes: inst.size_bytes || 0,
        version: inst.version || "",
        license_summary: inst.license_summary || localLicenseFallback,
        requires_vocoder: inst.requires_vocoder !== false,
        installed: true,
        is_local: true,
        speakers: inst.speakers ?? [],
        installedBank: inst,
      });
    }

    return list;
  }, [
    catalogState?.catalog,
    catalogState?.installed_banks,
    installedMap,
    localAuthorFallback,
    localStyleFallback,
    localLicenseFallback,
  ]);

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
    const counts: Record<LocalHubFilter, number> = {
      all: allItems.length,
      zh: 0,
      en: 0,
      ja: 0,
      installed: 0,
    };
    for (const item of allItems) {
      if (bankSupportsLanguage(item.languages, "zh")) counts.zh++;
      if (bankSupportsLanguage(item.languages, "en")) counts.en++;
      if (bankSupportsLanguage(item.languages, "ja")) counts.ja++;
      if (item.installed) counts.installed++;
    }
    return counts;
  }, [allItems]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return allItems.filter((item) => {
      if (filterLang === "installed") {
        if (!item.installed) return false;
      } else if (filterLang !== "all") {
        if (!bankSupportsLanguage(item.languages, filterLang)) return false;
      }
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.id.toLowerCase().includes(q) ||
        item.author.toLowerCase().includes(q) ||
        item.voice_style.toLowerCase().includes(q) ||
        item.license_summary.toLowerCase().includes(q)
      );
    });
  }, [allItems, filterLang, searchQuery]);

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
            <span className="hub-title">{t("voicebank.title")}</span>
            <span className={`builtin-badge ${onnxReady ? "ready" : ""}`}>
              {onnxReady
                ? providerTag
                  ? t("voicebank.onnxReadyProvider", { provider: providerTag })
                  : t("voicebank.onnxReady")
                : t("voicebank.onnxNotReady")}
            </span>
          </div>

          <div className="hub-header-actions">
            <button
              className="icon-btn"
              aria-label={t("voicebank.importZip.aria")}
              data-tip={
                desktop && canPickZip
                  ? t("voicebank.importZip.tip")
                  : t("voicebank.importZip.desktopOnly")
              }
              disabled={!desktop || !canPickZip}
              onClick={onImportLocalZip}
            >
              <IconArchiveZip size={14} />
            </button>

            <button
              className="icon-btn"
              aria-label={t("voicebank.importDir.aria")}
              data-tip={
                desktop && canPickDir
                  ? t("voicebank.importDir.tip")
                  : t("voicebank.importDir.desktopOnly")
              }
              disabled={!desktop || !canPickDir}
              onClick={onImportLocalDir}
            >
              <IconFolder size={14} />
            </button>

            <button
              className="icon-btn"
              aria-label={t("voicebank.refresh.aria")}
              data-tip={t("voicebank.refresh.tip")}
              disabled={refreshing}
              onClick={onRefresh}
            >
              <IconRefresh size={14} className={refreshing ? "spinning" : ""} />
            </button>

            <span className="micro-sep" />

            <button
              className="icon-btn"
              aria-label={t("voicebank.close.aria")}
              data-tip={t("voicebank.close.tip")}
              onClick={onClose}
            >
              <IconWinClose size={14} />
            </button>
          </div>
        </div>

        {/* Language Filter Tabs + Search + Shared Vocoder Status Strip */}
        <div className="hub-toolbar">
          <div className="hub-filter-row">
            <div className="hub-lang-tabs">
              {FILTER_TAB_IDS.map((tabId) => (
                <button
                  key={tabId}
                  className={`hub-lang-tab ${filterLang === tabId ? "active" : ""}`}
                  onClick={() => setFilterLang(tabId)}
                >
                  <span>{t(`voicebank.filter.${tabId}`)}</span>
                  <span className="hub-lang-count">{langCounts[tabId]}</span>
                </button>
              ))}
            </div>

            <div className="hub-filter-right">
              <input
                type="text"
                className="hub-search-input"
                aria-label={t("voicebank.searchAria")}
                placeholder={t("voicebank.searchPlaceholder")}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              <span className="hub-installed-summary">
                {t("voicebank.installedSummary", {
                  count: catalogState?.installed_banks?.length ?? 0,
                })}
              </span>
            </div>
          </div>

          {catalogState?.refresh_notice && (
            <div className="settings-hint">{catalogState.refresh_notice}</div>
          )}

          {/* Shared pc_nsf_hifigan Vocoder Bar */}
          <div className={`hub-vocoder-bar ${anyVocoderInstalled ? "ready" : ""}`}>
            <div className="hub-vocoder-info">
              <span className="hub-vocoder-name">
                {t("voicebank.vocoder.title", { name: vocoder?.name || "pc_nsf_hifigan" })}
              </span>
              <span className="hub-vocoder-sub">
                {anyVocoderInstalled
                  ? t("voicebank.vocoder.readyDesc")
                  : vocoderBusy
                    ? vocoderTask
                      ? downloadPhaseLabel(vocoderTask, t)
                      : t("voicebank.vocoder.downloadingDesc")
                    : t("voicebank.vocoder.autoDesc", {
                        size: formatBytes(vocoder?.size_bytes || 52_600_000),
                      })}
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
                    ? t("voicebank.phase.queuedShort")
                    : typeof vocoderPercent === "number"
                      ? `${Math.round(vocoderPercent)}%`
                      : "..."}
                </span>
                <button
                  className="track-mini-btn danger"
                  aria-label={t("voicebank.vocoder.cancelTip")}
                  data-tip={t("voicebank.vocoder.cancelTip")}
                  onClick={() => onCancelDownload(vocoder?.id ?? "pc_nsf_hifigan")}
                >
                  <IconWinClose size={11} />
                </button>
              </div>
            ) : anyVocoderInstalled ? (
              <span className="builtin-badge ready">{t("voicebank.vocoder.readyBadge")}</span>
            ) : (
              <button
                className="icon-btn"
                aria-label={t("voicebank.vocoder.downloadTip")}
                data-tip={t("voicebank.vocoder.downloadTip")}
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
            <div className="hub-empty">{t("voicebank.loading")}</div>
          ) : filteredItems.length === 0 ? (
            <div className="hub-empty">
              <span>{t("voicebank.empty")}</span>
              <button className="action-pill" onClick={onRefresh}>
                <IconRefresh size={12} />
                <span>{t("voicebank.refreshBtn")}</span>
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
                          <label className="hub-check-wrap" data-tip={t("voicebank.card.selectTip")}>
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
                            data-tip={
                              item.is_local
                                ? t("voicebank.card.localReadyTip")
                                : t("voicebank.card.installedTip")
                            }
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
                        <span
                          className="hub-meta-chip license"
                          data-tip={t("voicebank.card.licenseTip", {
                            license: item.license_summary,
                          })}
                        >
                          {item.license_summary}
                        </span>
                      )}
                      {item.installed && item.speakers.length > 1 && (
                        <span className="hub-meta-chip">
                          {t("voicebank.card.speakersCount", { count: item.speakers.length })}
                        </span>
                      )}
                    </div>

                    {/* Progress / Actions Footer */}
                    <div className="hub-card-foot">
                      {isBusy && task ? (
                        <div className="hub-card-progress">
                          <div className="hub-progress-head">
                            <span className="hub-progress-label">{downloadPhaseLabel(task, t)}</span>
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
                              aria-label={t("voicebank.card.cancelDownload")}
                              data-tip={t("voicebank.card.cancelDownload")}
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
                              const targetLang: LyricLanguage | undefined =
                                filterLang !== "all" && filterLang !== "installed"
                                  ? filterLang
                                  : undefined;
                              onSelectBank(bank, targetLang);
                            }}
                          >
                            {isCurrentActive
                              ? t("voicebank.card.inUse")
                              : t("voicebank.card.useAudition")}
                          </button>

                          {isConfirmingDelete ? (
                            <div className="hub-delete-confirm">
                              <button
                                className="track-mini-btn danger"
                                aria-label={t("voicebank.card.confirmUninstallTip")}
                                data-tip={t("voicebank.card.confirmUninstallTip")}
                                onClick={() => {
                                  setConfirmDeleteId(null);
                                  onUninstallBank(item.id);
                                }}
                              >
                                <IconCheck size={12} />
                              </button>
                              <button
                                className="track-mini-btn"
                                aria-label={t("voicebank.card.cancelUninstallTip")}
                                data-tip={t("voicebank.card.cancelUninstallTip")}
                                onClick={() => setConfirmDeleteId(null)}
                              >
                                <IconWinClose size={11} />
                              </button>
                            </div>
                          ) : (
                            <button
                              className="track-mini-btn danger"
                              aria-label={t("voicebank.card.uninstallTip")}
                              data-tip={t("voicebank.card.uninstallTip")}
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
                            <span className="hub-status-uninstalled">
                              {t("voicebank.card.uninstalled")}
                            </span>
                          )}
                          <button
                            className="action-pill"
                            aria-label={t("voicebank.card.downloadTip", { name: item.name })}
                            data-tip={t("voicebank.card.downloadTip", { name: item.name })}
                            onClick={() => onDownloadBanks([item.id])}
                          >
                            <IconDownload size={12} />
                            <span>
                              {isError ? t("voicebank.card.retry") : t("voicebank.card.download")}
                            </span>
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
              {allVisibleSelected
                ? t("voicebank.footer.deselectAll")
                : t("voicebank.footer.selectAllVisible")}
            </button>

            <button
              className={`hub-mirror-toggle ${useMirrors ? "on" : ""}`}
              data-tip={t("voicebank.footer.mirrorTip")}
              onClick={() => onToggleMirrors(!useMirrors)}
            >
              <span className="hub-mirror-dot" />
              <span>{t("voicebank.footer.mirrorLabel")}</span>
            </button>

            {selectedIds.size > 0 && (
              <span className="hub-select-stat">
                {t("voicebank.footer.selectedStat", {
                  count: selectedIds.size,
                  size: formatBytes(selectedBytes.banksBytes),
                })}
                {selectedBytes.vocoderExtra > 0
                  ? t("voicebank.footer.vocoderExtra", {
                      size: formatBytes(selectedBytes.vocoderExtra),
                    })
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
                {t("voicebank.footer.cancelAll")}
              </button>
            )}
            <button
              className="action-pill accent hub-batch-btn"
              disabled={selectedIds.size === 0}
              onClick={handleDownloadSelected}
            >
              <IconDownload size={13} />
              <span>
                {selectedIds.size > 0
                  ? t("voicebank.footer.downloadSelectedCount", { count: selectedIds.size })
                  : t("voicebank.footer.downloadSelected")}
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
