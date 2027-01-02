import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  getNotepadSyncStateApi,
  hasNativeWindowDrag,
  isStandaloneNotepadShell,
  saveNotepadSyncStateApi,
  triggerDownload,
  type NotepadSyncState,
} from "../api";
import {
  applyNotepadThemeToDocument,
  openNotepadSyncChannel,
  type NotepadSyncMessage,
} from "../notepadSync";
import { normalizeUiLanguage, setUiLanguage, useI18n } from "../i18n";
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
import { StudioTooltip } from "./StudioTooltip";
import "./NotepadDeck.css";

const ALL_RESIZE_EDGES = [
  "top",
  "bottom",
  "left",
  "right",
  "top-left",
  "top-right",
  "bottom-left",
  "bottom-right",
] as const;

const COLLAPSED_RESIZE_EDGES = ["left", "right"] as const;

const DEFAULT_EXPANDED_HEIGHT = 420;
const OPACITY_TRANSLUCENT_IDLE = 0.62;
const OPACITY_TRANSLUCENT_FOCUSED = 0.8;
const OPACITY_TRANSLUCENT_HOVER = 0.96;
const STORAGE_KEY = "utatan_sticky_note_v1";
const MIN_FONT_SIZE = 10;
const MAX_FONT_SIZE = 28;
const DEFAULT_FONT_SIZE = 13;
const FONT_SIZE_STEP = 1;
const FONT_HUD_DURATION_MS = 900;

function clampFontSize(val: number): number {
  return Math.max(MIN_FONT_SIZE, Math.min(MAX_FONT_SIZE, Math.round(val)));
}

function normalizeFontSize(val: unknown, fallback = DEFAULT_FONT_SIZE): number {
  if (typeof val !== "number" || !Number.isFinite(val)) return fallback;
  return clampFontSize(val);
}

function loadStoredFontSize(): number {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_FONT_SIZE;
    const parsed = JSON.parse(raw) as Partial<StickyNotePrefs>;
    return normalizeFontSize(parsed?.fontSize, DEFAULT_FONT_SIZE);
  } catch {
    return DEFAULT_FONT_SIZE;
  }
}

function persistLocalFontSize(nextSize: number): void {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ ...parsed, fontSize: nextSize })
      );
    }
  } catch {
    // Ignore storage errors
  }
}

function isProjectSaveCombo(e: React.KeyboardEvent | KeyboardEvent): boolean {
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

const IconPin: React.FC<{ size?: number; active?: boolean }> = ({
  size = 13.5,
  active = false,
}) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill={active ? "currentColor" : "none"}
    fillOpacity={active ? 0.2 : 0}
    stroke="currentColor"
    strokeWidth={1.65}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M9.5 4.5h5l-1 5.5 3 2.5v1.5h-9v-1.5l3-2.5-1-5.5Z" />
    <path d="M12 14v6" />
  </svg>
);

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

const INITIAL_SYNC_STATE: NotepadSyncState = {
  project_id: "",
  project_name: "",
  pages: [{ id: "np_1", title: "01", content: "" }],
  active_page_id: "np_1",
  theme: "obsidian",
  accent: "#2DD4BF",
  accent_soft: "rgba(45, 212, 191, 0.14)",
  accent_glow: "rgba(45, 212, 191, 0.42)",
  is_light: false,
  show_tooltips: true,
  sticky_prefs: null,
  load_epoch: 0,
  revision: 0,
};

export const StandaloneNotepadApp: React.FC = () => {
  const { lang, t } = useI18n();
  const senderIdRef = useRef<string>(
    `np_win_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
  );
  const channelRef = useRef<BroadcastChannel | null>(null);
  const saveTimerRef = useRef<number | null>(null);
  const lastPrefsJsonRef = useRef<string>("");
  const lastChannelActivityRef = useRef<number>(0);

  const [syncState, setSyncState] = useState<NotepadSyncState>(INITIAL_SYNC_STATE);
  const syncStateRef = useRef<NotepadSyncState>(syncState);
  syncStateRef.current = syncState;

  const [onTop, setOnTop] = useState<boolean>(true);
  const [translucent, setTranslucent] = useState<boolean>(false);
  const [collapsed, setCollapsed] = useState<boolean>(false);
  const [fontSize, setFontSize] = useState<number>(() => loadStoredFontSize());
  const [fontHudVisible, setFontHudVisible] = useState<boolean>(false);
  const [isHovered, setIsHovered] = useState<boolean>(false);
  const [isFocused, setIsFocused] = useState<boolean>(true);
  const [nativeShell, setNativeShell] = useState<boolean>(() => isStandaloneNotepadShell());
  const [nativeDrag, setNativeDrag] = useState<boolean>(() => hasNativeWindowDrag());

  const [editingTabId, setEditingTabId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);

  const expandedHeightRef = useRef<number>(DEFAULT_EXPANDED_HEIGHT);
  const hydratedFlagsRef = useRef<boolean>(false);
  const dragSyncPendingRef = useRef<boolean>(false);
  const emitPrefsSeqRef = useRef<number>(0);
  const lastHydratedRemoteFontSizeRef = useRef<number | null>(null);
  const fontHudTimerRef = useRef<number | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  const lastTopbarDownRef = useRef<{
    time: number;
    clientX: number;
    clientY: number;
    screenX: number;
    screenY: number;
  } | null>(null);
  const [isStateHydrated, setIsStateHydrated] = useState<boolean>(false);
  const isStateHydratedRef = useRef<boolean>(false);
  isStateHydratedRef.current = isStateHydrated;
  const onTopRef = useRef<boolean>(onTop);
  onTopRef.current = onTop;
  const translucentRef = useRef<boolean>(translucent);
  translucentRef.current = translucent;
  const collapsedRef = useRef<boolean>(collapsed);
  collapsedRef.current = collapsed;
  const fontSizeRef = useRef<number>(fontSize);
  fontSizeRef.current = fontSize;

  const tabsRef = useRef<HTMLDivElement | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const pages = syncState.pages.length > 0 ? syncState.pages : INITIAL_SYNC_STATE.pages;
  const activePage = useMemo(() => {
    return pages.find((p) => p.id === syncState.active_page_id) ?? pages[0];
  }, [pages, syncState.active_page_id]);

  const stats = useMemo(() => {
    const text = activePage?.content ?? "";
    const chars = text.replace(/\r?\n/g, "").length;
    const lines = text.length === 0 ? 0 : text.split(/\r?\n/).length;
    return { lines, chars };
  }, [activePage?.content]);

  // Apply studio theme variables onto root html element (pass theme fields only so stale ui_language cannot overwrite language)
  useEffect(() => {
    applyNotepadThemeToDocument({
      theme: syncState.theme,
      accent: syncState.accent,
      accent_soft: syncState.accent_soft,
      accent_glow: syncState.accent_glow,
      is_light: syncState.is_light,
    });
  }, [
    syncState.theme,
    syncState.accent,
    syncState.accent_soft,
    syncState.accent_glow,
    syncState.is_light,
  ]);

  // Keep standalone window title in sync with current UI language
  useEffect(() => {
    document.title = t("windows.notepadTitle");
  }, [lang, t]);

  // Detect pywebview ready event
  useEffect(() => {
    const refreshShell = () => {
      setNativeShell(isStandaloneNotepadShell());
      setNativeDrag(hasNativeWindowDrag());
    };
    refreshShell();
    window.addEventListener("pywebviewready", refreshShell);
    return () => window.removeEventListener("pywebviewready", refreshShell);
  }, []);

  // Drive true native OS window opacity via WinForms Form.Opacity when translucent mode is active
  useEffect(() => {
    const api = window.pywebview?.api;
    if (!api?.set_opacity) return;
    if (!translucent) {
      void api.set_opacity(1.0);
      return;
    }
    const target = isHovered
      ? OPACITY_TRANSLUCENT_HOVER
      : isFocused
        ? OPACITY_TRANSLUCENT_FOCUSED
        : OPACITY_TRANSLUCENT_IDLE;
    void api.set_opacity(target);
  }, [translucent, isHovered, isFocused, nativeShell]);

  const emitPrefsToMain = useCallback(async (override?: Partial<StickyNotePrefs>) => {
    if (!hydratedFlagsRef.current && !override) return;
    const seq = ++emitPrefsSeqRef.current;
    let x = override?.x ?? 120;
    let y = override?.y ?? 120;
    let width = override?.width ?? Math.max(240, window.innerWidth || 340);
    let height = override?.height ?? expandedHeightRef.current;

    const getBounds = window.pywebview?.api?.get_bounds;
    if (typeof getBounds === "function") {
      try {
        const b = await getBounds();
        if (b) {
          x = b.x;
          y = b.y;
          width = b.width;
          if (b.height >= 180) {
            expandedHeightRef.current = b.height;
            height = b.height;
          }
        }
      } catch {
        // Fallback to cached values
      }
    } else if (!collapsedRef.current && window.innerHeight >= 180) {
      expandedHeightRef.current = window.innerHeight;
      height = window.innerHeight;
    }

    if (seq !== emitPrefsSeqRef.current) return;

    const nextPrefs: StickyNotePrefs = {
      x: Math.round(override?.x ?? x),
      y: Math.round(override?.y ?? y),
      width: Math.round(override?.width ?? width),
      height: Math.round(override?.height ?? height),
      collapsed: override?.collapsed ?? collapsedRef.current,
      translucent: override?.translucent ?? translucentRef.current,
      onTop: override?.onTop ?? onTopRef.current,
      fontSize: normalizeFontSize(override?.fontSize ?? fontSizeRef.current, DEFAULT_FONT_SIZE),
    };

    const json = JSON.stringify(nextPrefs);
    if (json === lastPrefsJsonRef.current) return;
    lastPrefsJsonRef.current = json;

    channelRef.current?.postMessage({
      type: "prefs_update",
      senderId: senderIdRef.current,
      prefs: nextPrefs,
    } satisfies NotepadSyncMessage);
  }, []);

  const applyIncomingState = useCallback((incoming: NotepadSyncState) => {
    const normalizedPages: NotepadPage[] =
      Array.isArray(incoming.pages) && incoming.pages.length > 0
        ? incoming.pages
        : [{ id: "np_1", title: "01", content: "" }];
    const activeId = normalizedPages.some((p) => p.id === incoming.active_page_id)
      ? incoming.active_page_id
      : normalizedPages[0].id;

    const prevState = syncStateRef.current;
    const prevEpoch = Number(prevState.load_epoch) || 0;
    const incomingEpoch = Number(incoming.load_epoch) || 0;
    // Ignore stale pushes (including unversioned epoch=0) once hydrated on a live project epoch
    if (prevEpoch > 0 && incomingEpoch < prevEpoch) {
      return;
    }

    const epochAdvanced = incomingEpoch > prevEpoch;
    const isStaleRevision =
      !epochAdvanced &&
      incomingEpoch === prevEpoch &&
      Boolean(prevState.project_id) &&
      Boolean(incoming.project_id) &&
      prevState.project_id === incoming.project_id &&
      prevState.revision > incoming.revision;
    if (!isStaleRevision) {
      const incomingLang = normalizeUiLanguage(incoming.ui_language);
      if (incomingLang) {
        setUiLanguage(incomingLang, { broadcast: false, persistStandalone: false });
      }
    }
    const projectChanged =
      epochAdvanced ||
      (Boolean(incoming.project_id) && prevState.project_id !== incoming.project_id);
    if (projectChanged) {
      if (saveTimerRef.current !== null) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
      setEditingTabId(null);
    }

    setSyncState((prev) => {
      const curEpoch = Number(prev.load_epoch) || 0;
      if (curEpoch > 0 && incomingEpoch < curEpoch) {
        return prev;
      }
      const curEpochAdvanced = incomingEpoch > curEpoch;
      if (
        !curEpochAdvanced &&
        incomingEpoch === curEpoch &&
        prev.project_id &&
        incoming.project_id &&
        prev.project_id === incoming.project_id &&
        prev.revision > incoming.revision
      ) {
        return prev;
      }
      if (
        !curEpochAdvanced &&
        incomingEpoch === curEpoch &&
        prev.project_id === incoming.project_id &&
        prev.revision === incoming.revision &&
        prev.active_page_id === activeId &&
        prev.theme === incoming.theme &&
        prev.accent === incoming.accent &&
        prev.is_light === incoming.is_light &&
        prev.show_tooltips === incoming.show_tooltips &&
        prev.ui_language === incoming.ui_language &&
        prev.sticky_prefs?.fontSize === incoming.sticky_prefs?.fontSize &&
        JSON.stringify(prev.pages) === JSON.stringify(normalizedPages)
      ) {
        return prev;
      }
      const merged: NotepadSyncState = {
        ...prev,
        ...incoming,
        load_epoch: incomingEpoch || curEpoch,
        pages: normalizedPages,
        active_page_id: activeId,
      };
      syncStateRef.current = merged;
      return merged;
    });

    if (incoming.project_id) {
      isStateHydratedRef.current = true;
      setIsStateHydrated(true);
    }

    if (!hydratedFlagsRef.current && incoming.sticky_prefs) {
      hydratedFlagsRef.current = true;
      const sp = incoming.sticky_prefs;
      if (typeof sp.height === "number" && sp.height >= 180) {
        expandedHeightRef.current = Math.round(sp.height);
      }
      if (typeof sp.onTop === "boolean") {
        setOnTop(sp.onTop);
      }
      if (typeof sp.translucent === "boolean") {
        setTranslucent(sp.translucent);
      }
      if (typeof sp.collapsed === "boolean") {
        setCollapsed(sp.collapsed);
      }
      if (typeof sp.fontSize === "number" && Number.isFinite(sp.fontSize)) {
        const nextSize = clampFontSize(sp.fontSize);
        lastHydratedRemoteFontSizeRef.current = nextSize;
        fontSizeRef.current = nextSize;
        setFontSize(nextSize);
        persistLocalFontSize(nextSize);
      }
    } else if (
      !isStaleRevision &&
      incoming.sticky_prefs &&
      typeof incoming.sticky_prefs.fontSize === "number" &&
      Number.isFinite(incoming.sticky_prefs.fontSize)
    ) {
      const incomingSize = clampFontSize(incoming.sticky_prefs.fontSize);
      if (incomingSize !== lastHydratedRemoteFontSizeRef.current) {
        lastHydratedRemoteFontSizeRef.current = incomingSize;
        if (incomingSize !== fontSizeRef.current) {
          fontSizeRef.current = incomingSize;
          setFontSize(incomingSize);
          persistLocalFontSize(incomingSize);
        }
      }
    }
  }, []);

  const refreshFromMirror = useCallback(() => {
    void getNotepadSyncStateApi()
      .then((res) => {
        if (res.has_state && res.state) {
          applyIncomingState(res.state);
        }
      })
      .catch(() => {});
  }, [applyIncomingState]);

  const pushLocalState = useCallback((next: NotepadSyncState) => {
    syncStateRef.current = next;
    setSyncState(next);
    // Never publish unhydrated empty project_id state to main window or backend mirror
    if (!next.project_id) return;

    channelRef.current?.postMessage({
      type: "state_push",
      senderId: senderIdRef.current,
      state: next,
    } satisfies NotepadSyncMessage);

    if (saveTimerRef.current !== null) {
      window.clearTimeout(saveTimerRef.current);
    }
    const snapshot = next;
    saveTimerRef.current = window.setTimeout(() => {
      if (
        syncStateRef.current.project_id !== snapshot.project_id ||
        (Number(syncStateRef.current.load_epoch) || 0) !== (Number(snapshot.load_epoch) || 0)
      ) {
        return;
      }
      void saveNotepadSyncStateApi(syncStateRef.current).catch(() => {});
    }, 180);
  }, []);

  const mutateLocalPages = useCallback(
    (
      updater: (pages: NotepadPage[]) => NotepadPage[],
      nextActivePageId?: string
    ) => {
      const cur = syncStateRef.current;
      const base = cur.pages.length > 0 ? cur.pages : [{ id: "np_1", title: "01", content: "" }];
      const updated = updater(base);
      const safePages =
        updated.length > 0 ? updated : [{ id: "np_1", title: "01", content: "" }];
      const nextActive =
        nextActivePageId && safePages.some((p) => p.id === nextActivePageId)
          ? nextActivePageId
          : safePages.some((p) => p.id === cur.active_page_id)
            ? cur.active_page_id
            : safePages[0].id;
      const nextState: NotepadSyncState = {
        ...cur,
        pages: safePages,
        active_page_id: nextActive,
        revision: (cur.revision || 0) + 1,
      };
      pushLocalState(nextState);
    },
    [pushLocalState]
  );

  // Hydrate initial state from backend mirror + open BroadcastChannel for real-time two-way sync
  useEffect(() => {
    let cancelled = false;
    const ch = openNotepadSyncChannel();
    channelRef.current = ch;

    if (ch) {
      ch.onmessage = (ev: MessageEvent<NotepadSyncMessage>) => {
        const msg = ev.data;
        if (!msg || msg.senderId === senderIdRef.current) return;
        lastChannelActivityRef.current = Date.now();
        if (msg.type === "state_push" && msg.state) {
          applyIncomingState(msg.state);
        } else if (
          msg.type === "prefs_update" &&
          msg.prefs &&
          typeof msg.prefs.fontSize === "number" &&
          Number.isFinite(msg.prefs.fontSize)
        ) {
          const incomingSize = clampFontSize(msg.prefs.fontSize);
          lastHydratedRemoteFontSizeRef.current = incomingSize;
          if (incomingSize !== fontSizeRef.current) {
            fontSizeRef.current = incomingSize;
            setFontSize(incomingSize);
            persistLocalFontSize(incomingSize);
          }
        }
      };
      ch.postMessage({
        type: "request_state",
        senderId: senderIdRef.current,
      } satisfies NotepadSyncMessage);
    }

    void getNotepadSyncStateApi()
      .then((res) => {
        if (cancelled) return;
        if (res.has_state && res.state) {
          applyIncomingState(res.state);
        }
        hydratedFlagsRef.current = true;
        isStateHydratedRef.current = true;
        setIsStateHydrated(true);
      })
      .catch(() => {
        if (cancelled) return;
        hydratedFlagsRef.current = true;
        isStateHydratedRef.current = true;
        setIsStateHydrated(true);
      });

    return () => {
      cancelled = true;
      if (saveTimerRef.current !== null) {
        window.clearTimeout(saveTimerRef.current);
      }
      if (fontHudTimerRef.current !== null) {
        window.clearTimeout(fontHudTimerRef.current);
      }
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      if (ch) {
        ch.close();
      }
      channelRef.current = null;
    };
  }, [applyIncomingState]);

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
      if (nextSize === fontSizeRef.current) return;
      fontSizeRef.current = nextSize;
      lastHydratedRemoteFontSizeRef.current = nextSize;
      setFontSize(nextSize);
      persistLocalFontSize(nextSize);
      void emitPrefsToMain({ fontSize: nextSize });

      const cur = syncStateRef.current;
      const nextStickyPrefs: StickyNotePrefs = cur.sticky_prefs
        ? { ...cur.sticky_prefs, fontSize: nextSize }
        : {
            x: 120,
            y: 120,
            width: Math.max(240, Math.round(window.innerWidth || 340)),
            height: Math.round(expandedHeightRef.current),
            collapsed: collapsedRef.current,
            translucent: translucentRef.current,
            onTop: onTopRef.current,
            fontSize: nextSize,
          };
      pushLocalState({
        ...cur,
        sticky_prefs: nextStickyPrefs,
        revision: (cur.revision || 0) + 1,
      });
    },
    [showFontHud, emitPrefsToMain, pushLocalState]
  );

  // Non-passive wheel listener to zoom editor font size with Ctrl/Cmd + Wheel without zooming WebView2 page
  useEffect(() => {
    if (collapsed) return;
    const bodyEl = bodyRef.current;
    if (!bodyEl) return;
    const handleWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      e.stopPropagation();
      if (e.deltaY === 0) return;
      const step = e.deltaY < 0 ? FONT_SIZE_STEP : -FONT_SIZE_STEP;
      applyFontSize(fontSizeRef.current + step);
    };
    const listenerOpts: AddEventListenerOptions = { passive: false, capture: true };
    bodyEl.addEventListener("wheel", handleWheel, listenerOpts);
    return () => {
      bodyEl.removeEventListener("wheel", handleWheel, listenerOpts);
    };
  }, [collapsed, applyFontSize]);

  // Track window focus/blur and persist OS window position & size on move/resize
  useEffect(() => {
    const flushPendingDragBounds = () => {
      if (!dragSyncPendingRef.current) return;
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onFocus = () => {
      setIsFocused(true);
      flushPendingDragBounds();
      channelRef.current?.postMessage({
        type: "request_state",
        senderId: senderIdRef.current,
      } satisfies NotepadSyncMessage);
      refreshFromMirror();
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        channelRef.current?.postMessage({
          type: "request_state",
          senderId: senderIdRef.current,
        } satisfies NotepadSyncMessage);
        refreshFromMirror();
      }
    };
    const onBlur = () => {
      setIsFocused(false);
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onResize = () => {
      if (!collapsedRef.current && window.innerHeight >= 180) {
        expandedHeightRef.current = window.innerHeight;
      }
      void emitPrefsToMain();
    };
    const onPointerUp = () => {
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    // Native Win32 WM_NCLBUTTONDOWN(HTCAPTION) releases WebView2 capture so mouseup may be swallowed;
    // flush persisted coordinates on the first released pointer movement after the modal drag exits.
    const onMouseMoveAfterDrag = (e: MouseEvent) => {
      if (dragSyncPendingRef.current && (e.buttons & 1) === 0) {
        flushPendingDragBounds();
      }
    };
    const onPageHide = () => {
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (isProjectSaveCombo(e)) {
        e.preventDefault();
        channelRef.current?.postMessage({
          type: "request_save",
          senderId: senderIdRef.current,
        } satisfies NotepadSyncMessage);
      }
    };

    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("blur", onBlur);
    window.addEventListener("resize", onResize);
    window.addEventListener("mouseup", onPointerUp);
    window.addEventListener("mousemove", onMouseMoveAfterDrag);
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("keydown", onKeyDown);

    // Gentle periodic sync of OS window coordinates + mirror fallback when BroadcastChannel is quiet/isolated
    const boundsTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        if (isStandaloneNotepadShell()) {
          void emitPrefsToMain();
        }
        if (Date.now() - lastChannelActivityRef.current > 1800) {
          refreshFromMirror();
        }
      }
    }, 1000);

    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("mouseup", onPointerUp);
      window.removeEventListener("mousemove", onMouseMoveAfterDrag);
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("keydown", onKeyDown);
      window.clearInterval(boundsTimer);
    };
  }, [emitPrefsToMain, refreshFromMirror]);

  const handleSelectPage = useCallback(
    (id: string) => {
      const cur = syncStateRef.current;
      if (cur.active_page_id === id) return;
      pushLocalState({
        ...cur,
        active_page_id: id,
        revision: (cur.revision || 0) + 1,
      });
    },
    [pushLocalState]
  );

  const handleAddPage = useCallback(() => {
    const id = `np_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
    const nextNum = String(syncStateRef.current.pages.length + 1).padStart(2, "0");
    mutateLocalPages(
      (list) => [...list, { id, title: nextNum, content: "", updated_at: new Date().toISOString() }],
      id
    );
  }, [mutateLocalPages]);

  const handleRenamePage = useCallback(
    (pageId: string, title: string) => {
      mutateLocalPages((list) =>
        list.map((p) => (p.id === pageId ? { ...p, title, updated_at: new Date().toISOString() } : p))
      );
    },
    [mutateLocalPages]
  );

  const handleChangeContent = useCallback(
    (pageId: string, content: string) => {
      mutateLocalPages((list) =>
        list.map((p) =>
          p.id === pageId ? { ...p, content, updated_at: new Date().toISOString() } : p
        )
      );
    },
    [mutateLocalPages]
  );

  const handleDeleteOrClearPage = useCallback(
    (pageId: string) => {
      const curPages = syncStateRef.current.pages;
      if (curPages.length <= 1) {
        mutateLocalPages((list) =>
          list.map((p) =>
            p.id === pageId ? { ...p, content: "", updated_at: new Date().toISOString() } : p
          )
        );
        return;
      }
      const idx = curPages.findIndex((p) => p.id === pageId);
      const remaining = curPages.filter((p) => p.id !== pageId);
      const nextActive = remaining[Math.max(0, idx - 1)] ?? remaining[0];
      mutateLocalPages(() => remaining, nextActive?.id);
    },
    [mutateLocalPages]
  );

  const commitRename = (pageId: string) => {
    const trimmed = editingTitle.trim();
    if (trimmed) {
      handleRenamePage(pageId, trimmed);
    }
    setEditingTabId(null);
  };

  const handleCopy = useCallback(async () => {
    if (!activePage) return;
    try {
      await navigator.clipboard.writeText(activePage.content);
      setCopied(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        copyTimerRef.current = null;
        setCopied(false);
      }, 1100);
    } catch {
      // Clipboard unavailable
    }
  }, [activePage]);

  const handleExportTxt = useCallback(() => {
    if (!activePage) return;
    const rawName = (activePage.title || "lyrics")
      .replace(/[\\/:*?"<>|]/g, "_")
      .trim();
    const filename = `${rawName || "lyrics"}.txt`;
    const blob = new Blob([activePage.content], { type: "text/plain;charset=utf-8" });
    triggerDownload(blob, filename);
  }, [activePage]);

  const handleToggleOnTop = useCallback(() => {
    const next = !onTopRef.current;
    setOnTop(next);
    void window.pywebview?.api?.set_on_top?.(next);
    void emitPrefsToMain({ onTop: next });
  }, [emitPrefsToMain]);

  const handleToggleTranslucent = useCallback(() => {
    const next = !translucentRef.current;
    setTranslucent(next);
    void emitPrefsToMain({ translucent: next });
  }, [emitPrefsToMain]);

  const handleToggleCollapsed = useCallback(() => {
    const next = !collapsedRef.current;
    if (next && window.innerHeight >= 180) {
      expandedHeightRef.current = window.innerHeight;
    }
    setCollapsed(next);
    void window.pywebview?.api?.set_collapsed?.(next, expandedHeightRef.current);
    void emitPrefsToMain({ collapsed: next, height: expandedHeightRef.current });
  }, [emitPrefsToMain]);

  const handleClose = useCallback(() => {
    void emitPrefsToMain();
    channelRef.current?.postMessage({
      type: "visibility",
      senderId: senderIdRef.current,
      open: false,
    } satisfies NotepadSyncMessage);
    if (window.pywebview?.api?.close_window) {
      void window.pywebview.api.close_window();
    } else {
      window.close();
    }
  }, [emitPrefsToMain]);

  const handleTabsWheel = useCallback((e: React.WheelEvent<HTMLDivElement>) => {
    if (!tabsRef.current) return;
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
      tabsRef.current.scrollLeft += e.deltaY;
    }
  }, []);

  const handleTextareaKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (isResetFontSizeCombo(e)) {
        e.preventDefault();
        e.stopPropagation();
        applyFontSize(DEFAULT_FONT_SIZE);
        return;
      }
      if (isProjectSaveCombo(e)) {
        e.preventDefault();
        channelRef.current?.postMessage({
          type: "request_save",
          senderId: senderIdRef.current,
        } satisfies NotepadSyncMessage);
        return;
      }
      if (e.nativeEvent.isComposing) return;
      if (e.key === "Tab" && activePage) {
        e.preventDefault();
        const el = e.currentTarget;
        const start = el.selectionStart;
        const end = el.selectionEnd;
        const val = activePage.content;
        if (e.shiftKey) {
          const lineStart = val.lastIndexOf("\n", start - 1) + 1;
          if (val.slice(lineStart, lineStart + 2) === "  ") {
            const next = val.slice(0, lineStart) + val.slice(lineStart + 2);
            handleChangeContent(activePage.id, next);
            window.requestAnimationFrame(() => {
              el.selectionStart = Math.max(lineStart, start - 2);
              el.selectionEnd = Math.max(lineStart, end - 2);
            });
          }
        } else {
          const next = val.slice(0, start) + "  " + val.slice(end);
          handleChangeContent(activePage.id, next);
          window.requestAnimationFrame(() => {
            el.selectionStart = el.selectionEnd = start + 2;
          });
        }
      }
    },
    [activePage, handleChangeContent, applyFontSize]
  );

  const handleNativeDragMouseDown = useCallback(
    (e: React.MouseEvent<HTMLElement>, allowDoubleClickCollapse: boolean) => {
      if (e.button !== 0) return;
      const target = e.target as HTMLElement | null;
      if (
        target?.closest("button, input, textarea, .sticky-note-tab, [data-no-drag='true']")
      ) {
        return;
      }
      const startDrag = window.pywebview?.api?.start_drag;
      if (typeof startDrag !== "function") return;

      const now = performance.now();
      const prev = lastTopbarDownRef.current;
      const isSecondClick =
        e.detail >= 2 ||
        (allowDoubleClickCollapse &&
          prev !== null &&
          now - prev.time <= 420 &&
          Math.hypot(e.clientX - prev.clientX, e.clientY - prev.clientY) <= 6 &&
          Math.hypot(e.screenX - prev.screenX, e.screenY - prev.screenY) <= 6);

      if (isSecondClick) {
        lastTopbarDownRef.current = null;
        e.preventDefault();
        if (allowDoubleClickCollapse) {
          handleToggleCollapsed();
        }
        return;
      }

      if (allowDoubleClickCollapse) {
        lastTopbarDownRef.current = {
          time: now,
          clientX: e.clientX,
          clientY: e.clientY,
          screenX: e.screenX,
          screenY: e.screenY,
        };
      } else {
        lastTopbarDownRef.current = null;
      }

      e.preventDefault();
      if (document.activeElement instanceof HTMLInputElement) {
        document.activeElement.blur();
      }
      dragSyncPendingRef.current = true;
      void startDrag()
        .then((started) => {
          if (!started) {
            dragSyncPendingRef.current = false;
          }
        })
        .catch(() => {
          dragSyncPendingRef.current = false;
        });
    },
    [handleToggleCollapsed]
  );

  const resizeEdges = collapsed ? COLLAPSED_RESIZE_EDGES : ALL_RESIZE_EDGES;
  const legacyDragClass = nativeShell && !nativeDrag ? " pywebview-drag-region" : "";

  return (
    <div
      className={[
        "standalone-notepad-shell",
        collapsed ? "is-collapsed" : "",
        translucent && !nativeShell ? "is-translucent-web" : "",
      ]
        .filter(Boolean)
        .join(" ")}
      aria-label={t("notepad.standalone.aria")}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      <div
        className={`sticky-note-ribbon standalone-drag-surface${legacyDragClass}`}
        aria-hidden="true"
        onMouseDown={(e) => handleNativeDragMouseDown(e, true)}
      />

      <div
        className={`sticky-note-topbar standalone-notepad-topbar standalone-drag-surface${legacyDragClass}`}
        onMouseDown={(e) => handleNativeDragMouseDown(e, true)}
        onDoubleClick={(e) => {
          if (hasNativeWindowDrag()) return;
          if (
            (e.target as HTMLElement).closest(
              "button, input, textarea, .sticky-note-tab, [data-no-drag='true']"
            )
          ) {
            return;
          }
          handleToggleCollapsed();
        }}
      >
        <div
          className={`sticky-note-drag-zone standalone-drag-zone${legacyDragClass}`}
          data-tip={t("notepad.standalone.dragTip")}
        >
          <span className="sticky-note-grip" aria-hidden="true">
            <IconGrip size={11} />
          </span>
          <span className="sticky-note-brand" aria-hidden="true">
            <IconNotebook size={12.5} />
          </span>
          {collapsed && activePage && (
            <span className="sticky-note-collapsed-crumb">
              {activePage.title || "01"}
            </span>
          )}
        </div>

        <div className="sticky-note-actions">
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={t("notepad.standalone.addPageAria")}
            data-tip={t("notepad.standalone.addPageTip")}
            disabled={!isStateHydrated}
            onClick={handleAddPage}
          >
            <IconPlus size={13} />
          </button>
          <button
            type="button"
            className={`sticky-note-btn ${copied ? "flash-ok" : ""}`}
            aria-label={t("notepad.standalone.copyAria")}
            data-tip={t("notepad.standalone.copyTip")}
            onClick={() => void handleCopy()}
          >
            {copied ? <IconCheck size={13} /> : <IconClipboard size={13} />}
          </button>
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={t("notepad.standalone.exportAria")}
            data-tip={t("notepad.standalone.exportTip")}
            onClick={handleExportTxt}
          >
            <IconExport size={13} />
          </button>
          <button
            type="button"
            className="sticky-note-btn"
            aria-label={
              pages.length > 1
                ? t("notepad.standalone.deletePageAria")
                : t("notepad.standalone.clearPageAria")
            }
            data-tip={
              pages.length > 1
                ? t("notepad.standalone.deletePageTip")
                : t("notepad.standalone.clearPageTip")
            }
            disabled={!isStateHydrated}
            onClick={() => activePage && handleDeleteOrClearPage(activePage.id)}
          >
            <IconTrash size={12.5} />
          </button>

          <span className="sticky-note-sep" aria-hidden="true" />

          <button
            type="button"
            className={`sticky-note-btn ${onTop ? "active" : ""}`}
            aria-label={
              onTop
                ? t("notepad.standalone.unpinAria")
                : t("notepad.standalone.pinAria")
            }
            aria-pressed={onTop}
            data-tip={
              onTop
                ? t("notepad.standalone.unpinTip")
                : t("notepad.standalone.pinTip")
            }
            onClick={handleToggleOnTop}
          >
            <IconPin size={13.5} active={onTop} />
          </button>
          <button
            type="button"
            className={`sticky-note-btn ${translucent ? "active" : ""}`}
            aria-label={
              translucent
                ? t("notepad.standalone.disableTranslucentAria")
                : t("notepad.standalone.enableTranslucentAria")
            }
            aria-pressed={translucent}
            data-tip={
              translucent
                ? t("notepad.standalone.disableTranslucentTip")
                : t("notepad.standalone.enableTranslucentTip")
            }
            onClick={handleToggleTranslucent}
          >
            <IconTranslucent size={13.5} active={translucent} />
          </button>
          <button
            type="button"
            className={`sticky-note-btn ${collapsed ? "active" : ""}`}
            aria-label={
              collapsed
                ? t("notepad.standalone.expandAria")
                : t("notepad.standalone.collapseAria")
            }
            aria-pressed={collapsed}
            data-tip={
              collapsed
                ? t("notepad.standalone.expandTip")
                : t("notepad.standalone.collapseTip")
            }
            onClick={handleToggleCollapsed}
          >
            <IconRollToggle size={13.5} collapsed={collapsed} />
          </button>
          <button
            type="button"
            className="sticky-note-btn close"
            aria-label={t("notepad.standalone.closeAria")}
            data-tip={t("notepad.standalone.closeTip")}
            onClick={handleClose}
          >
            <IconWinClose size={12.5} />
          </button>
        </div>
      </div>

      {!collapsed && (
        <>
          <div
            className="sticky-note-tabstrip standalone-notepad-tabstrip"
            onMouseDown={(e) => handleNativeDragMouseDown(e, false)}
          >
            <div ref={tabsRef} className="sticky-note-tabs" onWheel={handleTabsWheel}>
              {pages.map((page, idx) => {
                const isActive = activePage?.id === page.id;
                const isEditing = editingTabId === page.id;
                return (
                  <div
                    key={page.id}
                    className={`sticky-note-tab ${isActive ? "active" : ""}`}
                    data-tip={t("notepad.shared.tabTip")}
                    onClick={() => handleSelectPage(page.id)}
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
                readOnly={!isStateHydrated}
                value={activePage.content}
                placeholder="..."
                onChange={(e) => {
                  if (!isStateHydratedRef.current) return;
                  handleChangeContent(activePage.id, e.target.value);
                }}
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
            className="sticky-note-resize-se standalone-corner-grip"
            aria-label={t("notepad.standalone.resizeAria")}
            data-tip={t("notepad.standalone.resizeTip")}
            onMouseDown={(e) => {
              if (e.button !== 0) return;
              e.preventDefault();
              void window.pywebview?.api?.start_resize?.("bottom-right");
            }}
          >
            <IconCornerGrip />
          </div>
        </>
      )}

      {resizeEdges.map((edge) => (
        <div
          key={edge}
          className={`win-resize-edge win-resize-${edge}`}
          data-resize-edge={edge}
          aria-hidden="true"
          onMouseDown={(e) => {
            if (e.button !== 0) return;
            e.preventDefault();
            void window.pywebview?.api?.start_resize?.(edge);
          }}
        />
      ))}

      <StudioTooltip enabled={syncState.show_tooltips !== false} />
    </div>
  );
};
