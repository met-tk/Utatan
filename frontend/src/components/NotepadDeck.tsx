import React, { useEffect, useMemo, useRef, useState } from "react";
import type { NotepadPage } from "../types";
import {
  IconCheck,
  IconClipboard,
  IconExport,
  IconNotebook,
  IconPlus,
  IconTrash,
  IconWinClose,
} from "./Icons";

interface NotepadDeckProps {
  pages: NotepadPage[];
  activePageId: string;
  onSelectPage: (id: string) => void;
  onAddPage: () => void;
  onRenamePage: (id: string, title: string) => void;
  onChangeContent: (id: string, content: string) => void;
  onDeleteOrClearPage: (id: string) => void;
  onClose: () => void;
}

export const NotepadDeck: React.FC<NotepadDeckProps> = ({
  pages,
  activePageId,
  onSelectPage,
  onAddPage,
  onRenamePage,
  onChangeContent,
  onDeleteOrClearPage,
  onClose,
}) => {
  const [editingTabId, setEditingTabId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const activePage = useMemo(
    () => pages.find((p) => p.id === activePageId) ?? pages[0] ?? null,
    [pages, activePageId]
  );

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const stats = useMemo(() => {
    const text = activePage?.content ?? "";
    const chars = Array.from(text.replace(/\r?\n/g, "")).length;
    const lines = text.length === 0 ? 0 : text.split(/\r?\n/).length;
    return { lines, chars };
  }, [activePage?.content]);

  const handleCopy = async () => {
    if (!activePage || !activePage.content) return;
    try {
      await navigator.clipboard.writeText(activePage.content);
      setCopied(true);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1200);
    } catch {
      // Clipboard denied
    }
  };

  const handleExportTxt = () => {
    if (!activePage) return;
    const safeTitle = (activePage.title || "notes").replace(/[\\/:*?"<>|]+/g, "_").trim() || "notes";
    const blob = new Blob([activePage.content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${safeTitle}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const commitRename = (pageId: string) => {
    const trimmed = editingTitle.trim();
    if (trimmed) onRenamePage(pageId, trimmed);
    setEditingTabId(null);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!activePage) return;
    if (e.key === "Tab") {
      e.preventDefault();
      const el = e.currentTarget;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const next = activePage.content.slice(0, start) + "  " + activePage.content.slice(end);
      onChangeContent(activePage.id, next);
      window.requestAnimationFrame(() => {
        if (textareaRef.current) {
          textareaRef.current.selectionStart = start + 2;
          textareaRef.current.selectionEnd = start + 2;
        }
      });
    }
  };

  return (
    <aside className="notepad-deck" aria-label="Lyrics Notepad">
      {/* 72px Dual-Row Header Aligned with PianoRoll (44px + 28px) & SlotDeck */}
      <div className="notepad-header">
        <div className="notepad-bar">
          <div className="notepad-brand" data-tip="歌词本 / 自由文本笔记（随工程自动保存）">
            <IconNotebook size={14} />
          </div>

          <div className="notepad-actions">
            <button
              className="icon-btn"
              aria-label="New Note Page"
              data-tip="新建笔记页"
              onClick={onAddPage}
            >
              <IconPlus size={14} />
            </button>
            <button
              className={`icon-btn ${copied ? "flash-ok" : ""}`}
              aria-label="Copy Note"
              data-tip="复制当前页全文"
              disabled={!activePage?.content}
              onClick={() => void handleCopy()}
            >
              {copied ? <IconCheck size={14} /> : <IconClipboard size={14} />}
            </button>
            <button
              className="icon-btn"
              aria-label="Export Txt"
              data-tip="导出当前页为 .txt 文本"
              disabled={!activePage?.content}
              onClick={handleExportTxt}
            >
              <IconExport size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label="Delete Or Clear Note"
              data-tip={pages.length > 1 ? "删除当前笔记页" : "清空当前笔记内容"}
              disabled={pages.length <= 1 && !activePage?.content}
              onClick={() => activePage && onDeleteOrClearPage(activePage.id)}
            >
              <IconTrash size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label="Close Notepad"
              data-tip="收起歌词本 / 笔记本"
              onClick={onClose}
            >
              <IconWinClose size={13} />
            </button>
          </div>
        </div>

        <div className="notepad-tab-strip">
          <div className="notepad-tabs">
            {pages.map((page, idx) => {
              const isActive = activePage?.id === page.id;
              const isEditing = editingTabId === page.id;
              return (
                <div
                  key={page.id}
                  className={`notepad-tab ${isActive ? "active" : ""}`}
                  data-tip="单击切换，双击重命名"
                  onClick={() => onSelectPage(page.id)}
                  onDoubleClick={(e) => {
                    e.stopPropagation();
                    setEditingTabId(page.id);
                    setEditingTitle(page.title || String(idx + 1).padStart(2, "0"));
                  }}
                >
                  {isEditing ? (
                    <input
                      className="notepad-tab-input"
                      autoFocus
                      value={editingTitle}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => setEditingTitle(e.target.value)}
                      onBlur={() => commitRename(page.id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") commitRename(page.id);
                        else if (e.key === "Escape") setEditingTabId(null);
                      }}
                    />
                  ) : (
                    <span className="notepad-tab-label">
                      {page.title || String(idx + 1).padStart(2, "0")}
                    </span>
                  )}
                </div>
              );
            })}
          </div>

          <span
            className="notepad-stat-pill"
            data-tip={`行数 ${stats.lines} · 字数 ${stats.chars}`}
          >
            {stats.lines}:{stats.chars}
          </span>
        </div>
      </div>

      {/* Pure Immersive Free-Text Editor Surface */}
      <div className="notepad-body">
        {activePage && (
          <textarea
            ref={textareaRef}
            className="notepad-textarea"
            spellCheck={false}
            value={activePage.content}
            placeholder="..."
            onChange={(e) => onChangeContent(activePage.id, e.target.value)}
            onKeyDown={handleKeyDown}
          />
        )}
      </div>
    </aside>
  );
};
