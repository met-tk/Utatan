import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n";
import type { NotepadPage, StickyNotePrefs } from "../types";
import {
  IconCheck,
  IconClipboard,
  IconExport,
  IconGrip,
  IconNotebook,
  IconPlus,
  IconTrash,
  IconWinClose,
} from "./Icons";
import "./NotepadDeck.css";

interface NotepadDeckProps {
  pages: NotepadPage[];
  activePageId: string;
  stickyPrefs?: StickyNotePrefs | null;
  onStickyPrefsChange?: (next: StickyNotePrefs) => void;
  onSelectPage: (id: string) => void;
  onAddPage: () => void;
  onRenamePage: (id: string, title: string) => void;
  onChangeContent: (id: string, content: string) => void;
  onDeleteOrClearPage: (id: string) => void;
  onClose: () => void;
}

type StickyNoteState = StickyNotePrefs;

type ResizeAxis = "e" | "s" | "se";

const STORAGE_KEY = "utatan_sticky_note_v1";
const MIN_WIDTH = 240;
const MAX_WIDTH = 680;
const MIN_HEIGHT = 180;
const MAX_HEIGHT = 680;
const DEFAULT_WIDTH = 320;
const DEFAULT_HEIGHT = 380;
const COLLAPSED_HEIGHT = 38;
const VIEWPORT_MARGIN = 12;
const TOP_SAFE_MARGIN = 44;
const MIN_FONT_SIZE = 10;
const MAX_FONT_SIZE = 28;
const DEFAULT_FONT_SIZE = 13;
const FONT_SIZE_STEP = 1;
const FONT_HUD_DURATION_MS = 900;

function clamp(val: number, min: number, max: number): number {
  if (max < min) return min;
  return Math.max(min, Math.min(max, val));
}

function normalizeFontSize(val: unknown, fallback = DEFAULT_FONT_SIZE): number {
  if (typeof val !== "number" || !Number.isFinite(val)) return fallback;
  return clamp(Math.round(val), MIN_FONT_SIZE, MAX_FONT_SIZE);
}

function getViewportSize(): { vw: number; vh: number } {
  if (typeof window === "undefined") return { vw: 1280, vh: 720 };
  return {
    vw: Math.max(320, window.innerWidth || 1280),
    vh: Math.max(240, window.innerHeight || 720),
  };
}

function clampGeometry(state: StickyNoteState, vw: number, vh: number): StickyNoteState {
  const maxAllowedW = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, vw - VIEWPORT_MARGIN * 2));
  const maxAllowedH = Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, vh - TOP_SAFE_MARGIN - VIEWPORT_MARGIN));
  const width = clamp(Math.round(state.width), MIN_WIDTH, maxAllowedW);
  const height = clamp(Math.round(state.height), MIN_HEIGHT, maxAllowedH);
  const visibleH = state.collapsed ? COLLAPSED_HEIGHT : height;

  const minX = VIEWPORT_MARGIN;
  const maxX = Math.max(minX, vw - width - VIEWPORT_MARGIN);
  const minY = Math.min(TOP_SAFE_MARGIN, Math.max(VIEWPORT_MARGIN, vh - visibleH - VIEWPORT_MARGIN));
  const maxY = Math.max(minY, vh - visibleH - VIEWPORT_MARGIN);

  return {
    ...state,
    x: clamp(Math.round(state.x), minX, maxX),
    y: clamp(Math.round(state.y), minY, maxY),
    width,
    height,
  };
}

function computeDefaultState(): StickyNoteState {
  const { vw, vh } = getViewportSize();
  // Position near bottom-right inner area without occluding left piano keyboard or open SlotDeck
  let rightInset = 28;
  if (typeof document !== "undefined") {
    const slotDeck = document.querySelector<HTMLElement>(".slot-deck");
    const deckWidth = slotDeck ? slotDeck.getBoundingClientRect().width : 0;
    if (deckWidth > 0 && vw - deckWidth - DEFAULT_WIDTH >= 160) {
      rightInset = Math.round(deckWidth) + 20;
    }
  }
  const initial: StickyNoteState = {
    x: vw - DEFAULT_WIDTH - rightInset,
    y: vh - DEFAULT_HEIGHT - 24,
    width: DEFAULT_WIDTH,
    height: DEFAULT_HEIGHT,
    collapsed: false,
    translucent: false,
    fontSize: DEFAULT_FONT_SIZE,
  };
  return clampGeometry(initial, vw, vh);
}

function normalizeStickyPrefs(
  raw: Partial<StickyNoteState> | null | undefined,
  fallback: StickyNoteState
): StickyNoteState {
  const merged: StickyNoteState = {
    x: typeof raw?.x === "number" && Number.isFinite(raw.x) ? raw.x : fallback.x,
    y: typeof raw?.y === "number" && Number.isFinite(raw.y) ? raw.y : fallback.y,
    width:
      typeof raw?.width === "number" && Number.isFinite(raw.width)
        ? raw.width
        : fallback.width,
    height:
      typeof raw?.height === "number" && Number.isFinite(raw.height)
        ? raw.height
        : fallback.height,
    collapsed: typeof raw?.collapsed === "boolean" ? raw.collapsed : fallback.collapsed,
    translucent: typeof raw?.translucent === "boolean" ? raw.translucent : fallback.translucent,
    fontSize: normalizeFontSize(
      raw?.fontSize,
      normalizeFontSize(fallback.fontSize, DEFAULT_FONT_SIZE)
    ),
    ...(typeof raw?.onTop === "boolean"
      ? { onTop: raw.onTop }
      : typeof fallback.onTop === "boolean"
        ? { onTop: fallback.onTop }
        : {}),
  };
  const { vw, vh } = getViewportSize();
  return clampGeometry(merged, vw, vh);
}

function loadStickyState(externalPrefs?: StickyNotePrefs | null): StickyNoteState {
  const fallback = computeDefaultState();
  if (externalPrefs) {
    return normalizeStickyPrefs(externalPrefs, fallback);
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<StickyNoteState>;
    return normalizeStickyPrefs(parsed, fallback);
  } catch {
    return fallback;
  }
}

function persistStickyState(state: StickyNoteState): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage quota / privacy errors
  }
}

function isProjectSaveCombo(e: React.KeyboardEvent): boolean {
  return (
    (e.ctrlKey || e.metaKey) &&
    !e.altKey &&
    !e.shiftKey &&
    (e.code === "KeyS" || e.key.toLowerCase() === "s")
  );
}

function isResetFontSizeCombo(e: React.KeyboardEvent | KeyboardEvent): boolean {
  return (
    (e.ctrlKey || e.metaKey) &&
    !e.altKey &&
    !e.shiftKey &&
    (e.key === "0" || e.code === "Digit0" || e.code === "Numpad0")
  );
}

const IconTranslucent: React.FC<{ size?: number; active?: boolean }> = ({
  size = 13.5,
  active = false,
}) => (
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
    <rect
      x="3.8"
      y="3.8"
      width="11.2"
      height="11.2"
      rx="2.2"
      strokeDasharray={active ? undefined : "2.4 2.2"}
      opacity={active ? 0.52 : 0.72}
    />
    <rect
      x="9"
      y="9"
      width="11.2"
      height="11.2"
      rx="2.2"
      fill={active ? "currentColor" : "none"}
      fillOpacity={active ? 0.22 : 0}
    />
  </svg>
);

const IconRollToggle: React.FC<{ size?: number; collapsed?: boolean }> = ({
  size = 13.5,
  collapsed = false,
}) => (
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
    <path d="M5 6.5h14" />
    <path
      d="m8 16 4-4.2L16 16"
      style={{
        transformOrigin: "12px 14px",
        transform: collapsed ? "rotate(180deg)" : "rotate(0deg)",
        transition: "transform 160ms ease",
      }}
    />
  </svg>
);

const IconCornerGrip: React.FC = () => (
  <svg
    width={10}
    height={10}
    viewBox="0 0 10 10"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.35}
    strokeLinecap="round"
  >
    <path d="M8.8 3.2 3.2 8.8" />
    <path d="M8.8 6.8 6.8 8.8" />
  </svg>
);

export const NotepadDeck: React.FC<NotepadDeckProps> = ({
  pages,
  activePageId,
  stickyPrefs,
  onStickyPrefsChange,
  onSelectPage,
  onAddPage,
  onRenamePage,
  onChangeContent,
  onDeleteOrClearPage,
  onClose,
}) => {
  const { t } = useI18n();
  const [winState, setWinState] = useState<StickyNoteState>(() => loadStickyState(stickyPrefs));
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [isResizing, setIsResizing] = useState<boolean>(false);
  const [editingTabId, setEditingTabId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);
  const [fontHudVisible, setFontHudVisible] = useState<boolean>(false);

  const stateRef = useRef<StickyNoteState>(winState);
  stateRef.current = winState;
  const isInteractingRef = useRef<boolean>(false);
  isInteractingRef.current = isDragging || isResizing;
  const onStickyPrefsChangeRef = useRef(onStickyPrefsChange);
  onStickyPrefsChangeRef.current = onStickyPrefsChange;

  const bodyRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const tabsRef = useRef<HTMLDivElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  const fontHudTimerRef = useRef<number | null>(null);
  const activeCleanupRef = useRef<(() => void) | null>(null);

  // Sync external sticky note preferences (e.g. after backend hydration) clamped within viewport
  useEffect(() => {
    if (!stickyPrefs || isInteractingRef.current) return;
    const clamped = normalizeStickyPrefs(stickyPrefs, stateRef.current);
    setWinState((prev) => {
      if (
        prev.x === clamped.x &&
        prev.y === clamped.y &&
        prev.width === clamped.width &&
        prev.height === clamped.height &&
        prev.collapsed === clamped.collapsed &&
        prev.translucent === clamped.translucent &&
        normalizeFontSize(prev.fontSize, DEFAULT_FONT_SIZE) ===
          normalizeFontSize(clamped.fontSize, DEFAULT_FONT_SIZE)
      ) {
        return prev;
      }
      stateRef.current = clamped;
      persistStickyState(clamped);
      return clamped;
    });
  }, [
    stickyPrefs?.x,
    stickyPrefs?.y,
    stickyPrefs?.width,
    stickyPrefs?.height,
    stickyPrefs?.collapsed,
    stickyPrefs?.translucent,
    stickyPrefs?.fontSize,
  ]);

  const activePage = useMemo(
    () => pages.find((p) => p.id === activePageId) ?? pages[0] ?? null,
    [pages, activePageId]
  );

  const activePageIndex = useMemo(
    () => (activePage ? pages.findIndex((p) => p.id === activePage.id) : 0),
    [pages, activePage]
  );

  useEffect(() => {
    return () => {
      activeCleanupRef.current?.();
      activeCleanupRef.current = null;
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (fontHudTimerRef.current !== null) window.clearTimeout(fontHudTimerRef.current);
      persistStickyState(stateRef.current);
    };
  }, []);

  const showFontHud = useCallback(() => {
    setFontHudVisible(true);
    if (fontHudTimerRef.current !== null) {
      window.clearTimeout(fontHudTimerRef.current);
    }
    fontHudTimerRef.current = window.setTimeout(() => {
      fontHudTimerRef.current = null;
      setFontHudVisible(false);
    }, FONT_HUD_DURATION_MS);
  }, []);

  const applyFontSize = useCallback(
    (nextRaw: number) => {
      const nextSize = normalizeFontSize(nextRaw, DEFAULT_FONT_SIZE);
      showFontHud();
      const prev = stateRef.current;
      const prevSize = normalizeFontSize(prev.fontSize, DEFAULT_FONT_SIZE);
      if (nextSize === prevSize && prev.fontSize === nextSize) return;
      const next: StickyNoteState = { ...prev, fontSize: nextSize };
      stateRef.current = next;
      setWinState(next);
      persistStickyState(next);
      onStickyPrefsChangeRef.current?.(next);
    },
    [showFontHud]
  );

  // Non-passive wheel listener to zoom editor font size with Ctrl/Cmd + Wheel without zooming host page
  useEffect(() => {
    if (winState.collapsed) return;
    const bodyEl = bodyRef.current;
    if (!bodyEl) return;
    const handleWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      e.stopPropagation();
      if (e.deltaY === 0) return;
      const step = e.deltaY < 0 ? FONT_SIZE_STEP : -FONT_SIZE_STEP;
      const curSize = normalizeFontSize(stateRef.current.fontSize, DEFAULT_FONT_SIZE);
      applyFontSize(curSize + step);
    };
    const listenerOpts: AddEventListenerOptions = { passive: false, capture: true };
    bodyEl.addEventListener("wheel", handleWheel, listenerOpts);
    return () => {
      bodyEl.removeEventListener("wheel", handleWheel, listenerOpts);
    };
  }, [winState.collapsed, applyFontSize]);

  // Re-clamp floating window inside viewport whenever host window resizes
  useEffect(() => {
    const onResize = () => {
      const { vw, vh } = getViewportSize();
      setWinState((prev) => {
        const clamped = clampGeometry(prev, vw, vh);
        if (
          clamped.x === prev.x &&
          clamped.y === prev.y &&
          clamped.width === prev.width &&
          clamped.height === prev.height
        ) {
          return prev;
        }
        persistStickyState(clamped);
        return clamped;
      });
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const stats = useMemo(() => {
    const text = activePage?.content ?? "";
    const chars = Array.from(text.replace(/\r?\n/g, "")).length;
    const lines = text.length === 0 ? 0 : text.split(/\r?\n/).length;
    return { lines, chars };
  }, [activePage?.content]);

  const toggleCollapsed = useCallback(() => {
    const prev = stateRef.current;
    const { vw, vh } = getViewportSize();
    const next = clampGeometry({ ...prev, collapsed: !prev.collapsed }, vw, vh);
    stateRef.current = next;
    setWinState(next);
    persistStickyState(next);
    onStickyPrefsChangeRef.current?.(next);
  }, []);

  const toggleTranslucent = useCallback(() => {
    const prev = stateRef.current;
    const next: StickyNoteState = { ...prev, translucent: !prev.translucent };
    stateRef.current = next;
    setWinState(next);
    persistStickyState(next);
    onStickyPrefsChangeRef.current?.(next);
  }, []);

  // Drag handlers on topbar (Pointer Events + setPointerCapture + window fallback for WebView2 smoothness)
  const handleDragPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest("button, input, textarea, [data-no-drag='true']")) return;

    activeCleanupRef.current?.();
    const captureEl = e.currentTarget;
    const pointerId = e.pointerId;
    const startX = e.clientX;
    const startY = e.clientY;
    const originX = stateRef.current.x;
    const originY = stateRef.current.y;

    let captured = false;
    try {
      captureEl.setPointerCapture(pointerId);
      captured = true;
    } catch {
      // Ignore synthetic capture failures; window listeners still track pointer smoothly
    }

    setIsDragging(true);

    const onMove = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return;
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      const { vw, vh } = getViewportSize();
      const next = clampGeometry(
        { ...stateRef.current, x: originX + dx, y: originY + dy },
        vw,
        vh
      );
      stateRef.current = next;
      setWinState(next);
    };

    const cleanup = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      window.removeEventListener("blur", onBlur);
      if (captured) {
        captureEl.removeEventListener("lostpointercapture", onLostCapture);
      }
      if (activeCleanupRef.current === cleanup) {
        activeCleanupRef.current = null;
      }
      if (captured) {
        try {
          if (captureEl.hasPointerCapture(pointerId)) {
            captureEl.releasePointerCapture(pointerId);
          }
        } catch {
          // Ignore release errors
        }
      }
      setIsDragging(false);
      persistStickyState(stateRef.current);
      onStickyPrefsChangeRef.current?.(stateRef.current);
    };

    const onEnd = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return;
      cleanup();
    };

    const onLostCapture = (ev: Event) => {
      if ((ev as PointerEvent).pointerId !== pointerId) return;
      cleanup();
    };

    const onBlur = () => cleanup();

    activeCleanupRef.current = cleanup;
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    window.addEventListener("blur", onBlur);
    if (captured) {
      captureEl.addEventListener("lostpointercapture", onLostCapture);
    }
  };

  const handleTopbarDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement | null;
    if (target?.closest("button, input, textarea, [data-no-drag='true']")) return;
    toggleCollapsed();
  };

  // Resize handlers for right edge, bottom edge, and bottom-right corner
  const startResize = (axis: ResizeAxis) => (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();

    activeCleanupRef.current?.();
    const captureEl = e.currentTarget;
    const pointerId = e.pointerId;
    const startX = e.clientX;
    const startY = e.clientY;
    const originWidth = stateRef.current.width;
    const originHeight = stateRef.current.height;

    let captured = false;
    try {
      captureEl.setPointerCapture(pointerId);
      captured = true;
    } catch {
      // Ignore synthetic capture failures; window listeners still track pointer smoothly
    }

    setIsResizing(true);

    const onMove = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return;
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      const { vw, vh } = getViewportSize();
      const prev = stateRef.current;
      const maxW = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, vw - VIEWPORT_MARGIN - prev.x));
      const maxH = Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, vh - VIEWPORT_MARGIN - prev.y));
      const nextWidth =
        axis === "e" || axis === "se"
          ? clamp(Math.round(originWidth + dx), MIN_WIDTH, maxW)
          : prev.width;
      const nextHeight =
        axis === "s" || axis === "se"
          ? clamp(Math.round(originHeight + dy), MIN_HEIGHT, maxH)
          : prev.height;
      if (nextWidth === prev.width && nextHeight === prev.height) return;
      const next: StickyNoteState = { ...prev, width: nextWidth, height: nextHeight };
      stateRef.current = next;
      setWinState(next);
    };

    const cleanup = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      window.removeEventListener("blur", onBlur);
      if (captured) {
        captureEl.removeEventListener("lostpointercapture", onLostCapture);
      }
      if (activeCleanupRef.current === cleanup) {
        activeCleanupRef.current = null;
      }
      if (captured) {
        try {
          if (captureEl.hasPointerCapture(pointerId)) {
            captureEl.releasePointerCapture(pointerId);
          }
        } catch {
          // Ignore release errors
        }
      }
      setIsResizing(false);
      persistStickyState(stateRef.current);
      onStickyPrefsChangeRef.current?.(stateRef.current);
    };

    const onEnd = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return;
      cleanup();
    };

    const onLostCapture = (ev: Event) => {
      if ((ev as PointerEvent).pointerId !== pointerId) return;
      cleanup();
    };

    const onBlur = () => cleanup();

    activeCleanupRef.current = cleanup;
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    window.addEventListener("blur", onBlur);
    if (captured) {
      captureEl.addEventListener("lostpointercapture", onLostCapture);
    }
  };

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
    const safeTitle =
      (activePage.title || "notes").replace(/[\\/:*?"<>|]+/g, "_").trim() || "notes";
    const blob = new Blob([activePage.content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${safeTitle}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const commitRename = (pageId: string) => {
    const trimmed = editingTitle.trim();
    if (trimmed) onRenamePage(pageId, trimmed);
    setEditingTabId(null);
  };

  const handleTextareaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (isResetFontSizeCombo(e)) {
      e.preventDefault();
      e.stopPropagation();
      e.nativeEvent.stopPropagation();
      applyFontSize(DEFAULT_FONT_SIZE);
      return;
    }
    if (!isProjectSaveCombo(e)) {
      e.stopPropagation();
      e.nativeEvent.stopPropagation();
    }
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

  const handleTabsWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    const el = tabsRef.current;
    if (!el || el.scrollWidth <= el.clientWidth) return;
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
      el.scrollLeft += e.deltaY;
    }
  };

  const activeTitleDisplay =
    activePage?.title || String(Math.max(0, activePageIndex) + 1).padStart(2, "0");
  const fontSize = normalizeFontSize(winState.fontSize, DEFAULT_FONT_SIZE);

  const windowClass = [
    "sticky-note-window",
    winState.collapsed ? "is-collapsed" : "",
    winState.translucent ? "is-translucent" : "",
    isDragging ? "is-dragging" : "",
    isResizing ? "is-resizing" : "",
    isDragging || isResizing ? "is-interacting" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <aside
      className={windowClass}
      aria-label={t("notepad.deck.aria")}
      style={{
        left: `${winState.x}px`,
        top: `${winState.y}px`,
        width: `${winState.width}px`,
        height: winState.collapsed ? undefined : `${winState.height}px`,
      }}
    >
      <div className="sticky-note-ribbon" aria-hidden="true" />

      <div
        className="sticky-note-topbar"
        onPointerDown={handleDragPointerDown}
        onDoubleClick={handleTopbarDoubleClick}
      >
        <div
          className="sticky-note-drag-zone"
          data-tip={t("notepad.deck.dragTip")}
        >
          <span className="sticky-note-grip" aria-hidden="true">
            <IconGrip size={12} />
          </span>
          <span className="sticky-note-brand" aria-hidden="true">
            <IconNotebook size={13} />
          </span>
          {winState.collapsed && (
            <span className="sticky-note-collapsed-crumb">
              {activeTitleDisplay}
            </span>
          )}
        </div>

        <div className="sticky-note-actions" data-no-drag="true">
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={t("notepad.deck.addPageAria")}
            data-tip={t("notepad.deck.addPageTip")}
            onClick={() => {
              if (winState.collapsed) toggleCollapsed();
              onAddPage();
            }}
          >
            <IconPlus size={13.5} />
          </button>
          <button
            type="button"
            className={`sticky-note-btn ${copied ? "flash-ok" : ""}`}
            aria-label={t("notepad.deck.copyAria")}
            data-tip={t("notepad.deck.copyTip")}
            disabled={!activePage?.content}
            onClick={() => void handleCopy()}
          >
            {copied ? <IconCheck size={13.5} /> : <IconClipboard size={13.5} />}
          </button>
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={t("notepad.deck.exportAria")}
            data-tip={t("notepad.deck.exportTip")}
            disabled={!activePage?.content}
            onClick={handleExportTxt}
          >
            <IconExport size={13.5} />
          </button>
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={t("notepad.deck.deleteOrClearAria")}
            data-tip={
              pages.length > 1
                ? t("notepad.deck.deletePageTip")
                : t("notepad.deck.clearPageTip")
            }
            disabled={pages.length <= 1 && !activePage?.content}
            onClick={() => activePage && onDeleteOrClearPage(activePage.id)}
          >
            <IconTrash size={13.5} />
          </button>

          <span className="sticky-note-sep" aria-hidden="true" />

          <button
            type="button"
            className={`sticky-note-btn ${winState.translucent ? "active" : ""}`}
            aria-label={t("notepad.deck.translucentAria")}
            aria-pressed={winState.translucent}
            data-tip={
              winState.translucent
                ? t("notepad.deck.disableTranslucentTip")
                : t("notepad.deck.enableTranslucentTip")
            }
            onClick={toggleTranslucent}
          >
            <IconTranslucent size={13.5} active={winState.translucent} />
          </button>
          <button
            type="button"
            className={`sticky-note-btn ${winState.collapsed ? "active" : ""}`}
            aria-label={
              winState.collapsed
                ? t("notepad.deck.expandAria")
                : t("notepad.deck.collapseAria")
            }
            aria-pressed={winState.collapsed}
            data-tip={
              winState.collapsed
                ? t("notepad.deck.expandTip")
                : t("notepad.deck.collapseTip")
            }
            onClick={toggleCollapsed}
          >
            <IconRollToggle size={13.5} collapsed={winState.collapsed} />
          </button>
          <button
            type="button"
            className="sticky-note-btn close"
            aria-label={t("notepad.deck.closeAria")}
            data-tip={t("notepad.deck.closeTip")}
            onClick={onClose}
          >
            <IconWinClose size={12.5} />
          </button>
        </div>
      </div>

      {!winState.collapsed && (
        <>
          <div className="sticky-note-tabstrip">
            <div ref={tabsRef} className="sticky-note-tabs" onWheel={handleTabsWheel}>
              {pages.map((page, idx) => {
                const isActive = activePage?.id === page.id;
                const isEditing = editingTabId === page.id;
                return (
                  <div
                    key={page.id}
                    className={`sticky-note-tab ${isActive ? "active" : ""}`}
                    data-tip={t("notepad.shared.tabTip")}
                    onClick={() => onSelectPage(page.id)}
                    onDoubleClick={(e) => {
                      e.stopPropagation();
                      setEditingTabId(page.id);
                      setEditingTitle(page.title || String(idx + 1).padStart(2, "0"));
                    }}
                  >
                    {isEditing ? (
                      <input
                        className="sticky-note-tab-input"
                        autoFocus
                        value={editingTitle}
                        onClick={(e) => e.stopPropagation()}
                        onPointerDown={(e) => e.stopPropagation()}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onBlur={() => commitRename(page.id)}
                        onKeyDown={(e) => {
                          if (!isProjectSaveCombo(e)) {
                            e.stopPropagation();
                            e.nativeEvent.stopPropagation();
                          }
                          if (e.nativeEvent.isComposing) return;
                          if (e.key === "Enter") {
                            e.preventDefault();
                            commitRename(page.id);
                          } else if (e.key === "Escape") {
                            e.preventDefault();
                            setEditingTabId(null);
                          }
                        }}
                      />
                    ) : (
                      <span className="sticky-note-tab-label">
                        {page.title || String(idx + 1).padStart(2, "0")}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>

            <span
              className="sticky-note-stat"
              data-tip={t("notepad.shared.statsTip", {
                lines: stats.lines,
                chars: stats.chars,
              })}
            >
              {stats.lines}:{stats.chars}
            </span>
          </div>

          <div ref={bodyRef} className="sticky-note-body">
            {activePage && (
              <textarea
                ref={textareaRef}
                className="sticky-note-textarea"
                style={{ fontSize: `${fontSize}px` }}
                spellCheck={false}
                value={activePage.content}
                placeholder="..."
                onChange={(e) => onChangeContent(activePage.id, e.target.value)}
                onKeyDown={handleTextareaKeyDown}
              />
            )}
            <div
              className={`sticky-note-font-hud ${fontHudVisible ? "is-visible" : ""}`}
              aria-live="polite"
              aria-hidden={!fontHudVisible}
            >
              {fontSize}px
            </div>
          </div>

          <div
            className="sticky-note-resize-e"
            aria-hidden="true"
            onPointerDown={startResize("e")}
          />
          <div
            className="sticky-note-resize-s"
            aria-hidden="true"
            onPointerDown={startResize("s")}
          />
          <div
            className="sticky-note-resize-se"
            aria-label={t("notepad.deck.resizeAria")}
            data-tip={t("notepad.deck.resizeTip")}
            onPointerDown={startResize("se")}
          >
            <IconCornerGrip />
          </div>
        </>
      )}
    </aside>
  );
};
