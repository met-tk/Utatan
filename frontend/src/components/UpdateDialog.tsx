import React from "react";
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

export function modeLabel(mode: UpdateState["mode"]): string {
  if (mode === "installed") return "安装版";
  if (mode === "portable") return "便携版";
  return "开发版";
}

function sanitizeReleaseNotes(notes: string, version: string): string[] {
  const lines = notes
    .split(/\r?\n/)
    .map((line) =>
      line
        .replace(/!?\[([^\]]*)\]\(https?:\/\/[^)]+\)/g, "$1")
        .replace(/\*\*([^*]+)\*\*|`([^`]+)`/g, "$1$2")
        .trim()
    )
    .filter(Boolean);
  return lines.length > 0 ? lines : [`GitHub 已发布 KanaRoll v${version} 正式版本。`];
}

export const UpdateDialog: React.FC<UpdateDialogProps> = ({
  state,
  onStart,
  onCancel,
  onOpenRelease,
  onIgnore,
  onClose,
}) => {
  const info = state.update;
  if (!info) return null;

  const busy = isUpdateBusy(state.phase) || state.phase === "checking";
  const applying =
    state.phase === "verifying" ||
    state.phase === "extracting" ||
    state.phase === "installing";

  const progressText =
    state.phase === "downloading"
      ? `正在下载更新包${state.percent !== null ? ` ${state.percent}%` : ""} · ${formatBytes(state.received_bytes)}${state.total_bytes > 0 ? ` / ${formatBytes(state.total_bytes)}` : ""}`
      : state.phase === "verifying"
        ? "正在校验 SHA-256 完整性与签名身份..."
        : state.phase === "extracting"
          ? "正在安全解压便携版更新包..."
          : state.phase === "installing"
            ? "校验通过，正在应用更新并准备重启..."
            : "";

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
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {applying ? (
              <IconRefresh size={15} className="spinning" />
            ) : (
              <IconDownload size={15} />
            )}
            <span className="settings-label" style={{ fontSize: 13 }}>
              发现新版本 v{state.current_version} → v{info.version}
            </span>
            <span className="builtin-badge ready">{modeLabel(state.mode)}</span>
          </div>

          <button
            className="icon-btn"
            aria-label="Close Update Dialog"
            disabled={busy}
            onClick={onClose}
          >
            <IconWinClose size={14} />
          </button>
        </div>

        <div className="settings-body">
          <div className="settings-hint">
            更新包：{info.asset_name}（{formatBytes(info.size)}）· 自动执行 SHA-256 完整性校验
          </div>

          <div className="update-notes-box">
            {sanitizeReleaseNotes(info.notes, info.version).map((line, i) => (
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
              <span>前往发布页</span>
            </button>

            <div style={{ display: "flex", gap: 6 }}>
              {busy ? (
                <button
                  className="action-pill"
                  disabled={applying}
                  onClick={onCancel}
                >
                  取消下载
                </button>
              ) : (
                <>
                  <button
                    className="action-pill"
                    onClick={() => onIgnore(info.version)}
                  >
                    忽略此版本
                  </button>
                  {state.can_auto_update && (
                    <button className="action-pill accent" onClick={onStart}>
                      <IconDownload size={13} />
                      <span>立即下载并更新</span>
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
