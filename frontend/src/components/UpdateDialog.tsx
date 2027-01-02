import React from "react";
import { t, useI18n, type UiLanguage } from "../i18n";
import type { UpdatePhase, UpdateState } from "../types";
import { IconDownload, IconExternalLaunch, IconRefresh, IconWinClose } from "./Icons";

interface UpdateDialogProps {
  state: UpdateState;
  onStart: () => void;
  onCancel: () => void;
  onOpenRelease: () => void;
  onIgnore: (version: string) => void;
  onClose: () => void;
}

export function isUpdateBusy(phase?: UpdatePhase): boolean {
  return (
    phase === "downloading" ||
    phase === "verifying" ||
    phase === "extracting" ||
    phase === "installing"
  );
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(0)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function modeLabel(mode: UpdateState["mode"], lang?: UiLanguage): string {
  if (mode === "installed") return t("update.mode.installed", undefined, lang);
  if (mode === "portable") return t("update.mode.portable", undefined, lang);
  return t("update.mode.dev", undefined, lang);
}

function sanitizeReleaseNotes(notes: string, fallbackLine: string): string[] {
  const lines = notes
    .split(/\r?\n/)
    .map((line) =>
      line
        .replace(/!?\[([^\]]*)\]\(https?:\/\/[^)]+\)/g, "$1")
        .replace(/\*\*([^*]+)\*\*|`([^`]+)`/g, "$1$2")
        .trim()
    )
    .filter(Boolean);
  return lines.length > 0 ? lines : [fallbackLine];
}

export const UpdateDialog: React.FC<UpdateDialogProps> = ({
  state,
  onStart,
  onCancel,
  onOpenRelease,
  onIgnore,
  onClose,
}) => {
  const { lang, t: tr } = useI18n();
  const info = state.update;
  if (!info) return null;

  const busy = isUpdateBusy(state.phase) || state.phase === "checking";
  const applying =
    state.phase === "verifying" ||
    state.phase === "extracting" ||
    state.phase === "installing";

  const progressText =
    state.phase === "downloading"
      ? `${tr("update.progress.downloadingLabel")}${state.percent !== null ? ` ${state.percent}%` : ""} · ${formatBytes(state.received_bytes)}${state.total_bytes > 0 ? ` / ${formatBytes(state.total_bytes)}` : ""}`
      : state.phase === "verifying"
        ? tr("update.progress.verifying")
        : state.phase === "extracting"
          ? tr("update.progress.extracting")
          : state.phase === "installing"
            ? tr("update.progress.installing")
            : "";

  const fallbackNote = tr("update.notesFallback", { version: info.version });

  return (
    <div
      className="modal-backdrop"
      onMouseDown={() => {
        if (!busy) onClose();
      }}
    >
      <div
        className="settings-modal update-dialog"
        role="dialog"
        aria-modal="true"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="settings-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
            {applying ? (
              <IconRefresh size={15} className="spinning" />
            ) : (
              <IconDownload size={15} />
            )}
            <span className="settings-label" style={{ fontSize: 13 }}>
              {tr("update.title", { current: state.current_version, next: info.version })}
            </span>
            <span className="builtin-badge ready">{modeLabel(state.mode, lang)}</span>
          </div>

          <button
            className="icon-btn"
            aria-label={tr("update.close")}
            data-tip={tr("update.close")}
            disabled={busy}
            onClick={onClose}
          >
            <IconWinClose size={14} />
          </button>
        </div>

        <div className="settings-body">
          <div className="settings-hint">
            {tr("update.packageMeta", {
              name: info.asset_name,
              size: formatBytes(info.size),
            })}
          </div>

          <div className="update-notes-box">
            {sanitizeReleaseNotes(info.notes, fallbackNote).map((line, i) => (
              <p key={i} className="update-note-line">
                {line}
              </p>
            ))}
          </div>

          {state.error && <div className="settings-hint warn">{state.error}</div>}

          {progressText && (
            <div className="settings-section" style={{ paddingBottom: 0, borderBottom: "none" }}>
              <div className="settings-hint">{progressText}</div>
              <div className="update-progress-track">
                <div
                  className="update-progress-fill"
                  style={{
                    width: `${
                      applying ? 100 : Math.max(4, Math.min(100, state.percent ?? 8))
                    }%`,
                  }}
                />
              </div>
            </div>
          )}

          <div className="update-actions">
            <button
              className="action-pill"
              disabled={applying}
              onClick={onOpenRelease}
            >
              <IconExternalLaunch size={13} />
              <span>{tr("update.openRelease")}</span>
            </button>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
              {busy ? (
                <button
                  className="action-pill"
                  disabled={applying}
                  onClick={onCancel}
                >
                  {tr("update.cancelDownload")}
                </button>
              ) : (
                <>
                  <button
                    className="action-pill"
                    onClick={() => onIgnore(info.version)}
                  >
                    {tr("update.ignoreVersion")}
                  </button>
                  {state.can_auto_update && (
                    <button className="action-pill accent" onClick={onStart}>
                      <IconDownload size={13} />
                      <span>{tr("update.downloadAndInstall")}</span>
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
