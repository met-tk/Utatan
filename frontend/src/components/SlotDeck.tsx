import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { t, useI18n } from "../i18n";
import {
  SECTION_COLORS,
  type LyricLanguage,
  type MoraUnit,
  type NoteItem,
  type PhraseSlot,
  type SectionItem,
  type SlotAlignmentDetail,
} from "../types";
import {
  IconAutoStructure,
  IconBulkPour,
  IconCheck,
  IconChevron,
  IconDuplicate,
  IconGrip,
  IconLyricClear,
  IconMergeDown,
  IconPen,
  IconPlay,
  IconPlus,
  IconTrash,
} from "./Icons";
import "./SlotDeck.css";

interface SlotDeckProps {
  sections: SectionItem[];
  slots: PhraseSlot[];
  notes: NoteItem[];
  slotReports: Record<string, SlotAlignmentDetail>;
  totalAssigned: number;
  totalNotes: number;
  totalOverflow: number;
  activeSlotId: string | null;
  focusSlotInputTrigger?: { slotId: string; seq: number } | null;
  hoveredMoraId: string | null;
  lyricLanguage?: LyricLanguage;
  onSelectSlot: (slotId: string, scrollRoll?: boolean) => void;
  onUpdateSlotLyric: (slotId: string, lyricText: string) => void;
  onChangeSlotLanguage: (slotId: string, lang: LyricLanguage | null) => void;
  onPlaySlotLoop: (slot: PhraseSlot) => void;
  onAutoDetectStructure: () => void;
  onAddSection: () => void;
  onRenameSection: (sectionId: string, label: string) => void;
  onReorderSections: (
    sourceSectionId: string,
    targetSectionId: string,
    position?: "before" | "after"
  ) => void;
  onPlaySectionLoop?: (section: SectionItem) => void;
  onChangeSectionColor?: (sectionId: string, color: string) => void;
  onMergeSectionWithNext?: (sectionId: string) => void;
  onDeleteSection?: (sectionId: string) => void;
  onAddSlotInSection: (sectionId: string) => void;
  onClearSlotLyrics?: (slotId: string) => void;
  onDuplicateSlot: (slotId: string) => void;
  onMergeSlotWithNext: (slotId: string) => void;
  onDeleteSlot: (slotId: string) => void;
  onSwapOrCopySlotLyric: (sourceSlotId: string, targetSlotId: string, copyOnly: boolean) => void;
  onMoveSlotToSection: (slotId: string, targetSectionId: string) => void;
  onBulkPour: (bulkText: string) => void;
  onHoverMora: (moraId: string | null) => void;
  onHoverNoteId?: (noteId: string | null) => void;
  onClickMora: (slotId: string, mora: MoraUnit) => void;
  onSelectReading: (slotId: string, tokenId: string, reading: string) => void;
  onChangeSlurSpan?: (slotId: string, moraId: string, span: number) => void;
}

interface PillBubbleState {
  x: number;
  y: number;
  slotId: string;
  mora: MoraUnit;
}

interface SlotLangPopoverState {
  x: number;
  y: number;
  slotId: string;
}

interface DeckSectionMenuState {
  x: number;
  y: number;
  section: SectionItem;
}

interface DeckSlotMenuState {
  x: number;
  y: number;
  slot: PhraseSlot;
}

const SLOT_LANG_CHOICES: ReadonlyArray<{
  value: LyricLanguage | null;
  key: "inherit" | LyricLanguage;
}> = [
  { value: null, key: "inherit" },
  { value: "zh", key: "zh" },
  { value: "ja", key: "ja" },
  { value: "en", key: "en" },
];

export const SlotDeck: React.FC<SlotDeckProps> = ({
  sections,
  slots,
  notes,
  slotReports,
  totalAssigned,
  totalNotes,
  totalOverflow,
  activeSlotId,
  focusSlotInputTrigger = null,
  hoveredMoraId,
  lyricLanguage = "ja",
  onSelectSlot,
  onUpdateSlotLyric,
  onChangeSlotLanguage,
  onPlaySlotLoop,
  onAutoDetectStructure,
  onAddSection,
  onRenameSection,
  onReorderSections,
  onPlaySectionLoop,
  onChangeSectionColor,
  onMergeSectionWithNext,
  onDeleteSection,
  onAddSlotInSection,
  onClearSlotLyrics,
  onDuplicateSlot,
  onMergeSlotWithNext,
  onDeleteSlot,
  onSwapOrCopySlotLyric,
  onMoveSlotToSection,
  onBulkPour,
  onHoverMora,
  onHoverNoteId,
  onClickMora,
  onSelectReading,
}) => {
  useI18n();
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkText, setBulkText] = useState("");
  const [pillBubble, setPillBubble] = useState<PillBubbleState | null>(null);
  const [langPopover, setLangPopover] = useState<SlotLangPopoverState | null>(null);
  const [deckSectionMenu, setDeckSectionMenu] = useState<DeckSectionMenuState | null>(null);
  const [deckSlotMenu, setDeckSlotMenu] = useState<DeckSlotMenuState | null>(null);
  const [collapsedSections, setCollapsedSections] = useState<Set<string>>(new Set());
  const [editingSecId, setEditingSecId] = useState<string | null>(null);
  const [editingSecLabel, setEditingSecLabel] = useState("");
  const [composingDraft, setComposingDraft] = useState<{ slotId: string; value: string } | null>(null);
  const composingSlotRef = useRef<string | null>(null);
  const lastCompositionCommitRef = useRef<{ slotId: string; value: string } | null>(null);

  useEffect(() => {
    const validIds = new Set(slots.map((s) => s.id));
    if (composingSlotRef.current && !validIds.has(composingSlotRef.current)) {
      composingSlotRef.current = null;
    }
    if (
      lastCompositionCommitRef.current &&
      !validIds.has(lastCompositionCommitRef.current.slotId)
    ) {
      lastCompositionCommitRef.current = null;
    }
    setComposingDraft((prev) => (prev && !validIds.has(prev.slotId) ? null : prev));
    setLangPopover((prev) => (prev && !validIds.has(prev.slotId) ? null : prev));
  }, [slots]);

  useEffect(() => {
    if (!langPopover && !deckSectionMenu && !deckSlotMenu) return;
    const closeAll = () => {
      setLangPopover(null);
      setDeckSectionMenu(null);
      setDeckSlotMenu(null);
    };
    const onDown = (e: PointerEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest(".candidate-bubble, .slot-lang-popover")) return;
      closeAll();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeAll();
    };
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("blur", closeAll);
    return () => {
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", closeAll);
    };
  }, [langPopover, deckSectionMenu, deckSlotMenu]);

  // Pointer-event custom Drag-and-Drop (100% reliable in Windows WebView2, zero OS file-drop interference)
  const [pointerDrag, setPointerDrag] = useState<{
    kind: "slot" | "section";
    sourceId: string;
    sourceSectionId: string | null;
    color: string;
    badge: string;
    label: string;
    subCount?: number;
    x: number;
    y: number;
    shiftKey: boolean;
    hoverSlotId: string | null;
    hoverSectionId: string | null;
    hoverSectionEdge: "before" | "after" | null;
  } | null>(null);
  const [justLanded, setJustLanded] = useState<{
    kind: "slot" | "section";
    ids: string[];
  } | null>(null);
  const justDraggedRef = useRef<boolean>(false);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const flipNodesRef = useRef<Map<string, HTMLElement>>(new Map());
  const flipSnapshotRef = useRef<Map<string, number>>(new Map());
  const autoExpandTimerRef = useRef<number | null>(null);
  const autoExpandSecRef = useRef<string | null>(null);
  const landingTimerRef = useRef<number | null>(null);
  const justDraggedTimerRef = useRef<number | null>(null);
  const activeDragCancelRef = useRef<(() => void) | null>(null);
  const onHoverNoteIdRef = useRef(onHoverNoteId);
  onHoverNoteIdRef.current = onHoverNoteId;

  const registerFlipNode = useCallback((key: string, el: HTMLElement | null) => {
    if (el) flipNodesRef.current.set(key, el);
    else flipNodesRef.current.delete(key);
  }, []);

  const captureFlipSnapshot = useCallback(() => {
    const snap = new Map<string, number>();
    for (const [key, el] of flipNodesRef.current.entries()) {
      snap.set(key, el.getBoundingClientRect().top);
    }
    flipSnapshotRef.current = snap;
  }, []);

  const flashLanded = useCallback((kind: "slot" | "section", ids: string[]) => {
    if (landingTimerRef.current !== null) {
      window.clearTimeout(landingTimerRef.current);
    }
    setJustLanded({ kind, ids });
    landingTimerRef.current = window.setTimeout(() => {
      landingTimerRef.current = null;
      setJustLanded(null);
    }, 560);
  }, []);

  useEffect(() => {
    return () => {
      activeDragCancelRef.current?.();
      if (autoExpandTimerRef.current !== null) window.clearTimeout(autoExpandTimerRef.current);
      if (landingTimerRef.current !== null) window.clearTimeout(landingTimerRef.current);
      if (justDraggedTimerRef.current !== null) window.clearTimeout(justDraggedTimerRef.current);
      onHoverNoteIdRef.current?.(null);
    };
  }, []);

  // Native FLIP position animation after section reorder or cross-section slot move
  useLayoutEffect(() => {
    const prev = flipSnapshotRef.current;
    if (prev.size === 0) return;
    flipSnapshotRef.current = new Map();

    const movedEls: HTMLElement[] = [];
    for (const [key, prevTop] of prev.entries()) {
      const el = flipNodesRef.current.get(key);
      if (!el) continue;
      const nextTop = el.getBoundingClientRect().top;
      const deltaY = prevTop - nextTop;
      if (Math.abs(deltaY) < 1.5 || Math.abs(deltaY) > 900) continue;
      el.style.transition = "none";
      el.style.transform = `translateY(${deltaY}px)`;
      movedEls.push(el);
    }
    if (movedEls.length === 0) return;

    // Force single layout reflow so browser commits inverted start positions
    void movedEls[0].offsetHeight;

    let cleanTimer: number | null = null;
    const rafId = window.requestAnimationFrame(() => {
      for (const el of movedEls) {
        el.style.transition = "transform 250ms cubic-bezier(0.22, 1, 0.36, 1)";
        el.style.transform = "";
      }
      cleanTimer = window.setTimeout(() => {
        for (const el of movedEls) {
          el.style.transition = "";
          el.style.transform = "";
        }
      }, 270);
    });
    return () => {
      window.cancelAnimationFrame(rafId);
      if (cleanTimer !== null) window.clearTimeout(cleanTimer);
      for (const el of movedEls) {
        el.style.transition = "";
        el.style.transform = "";
      }
    };
  }, [sections, slots]);

  const beginPointerDrag = (
    e: React.PointerEvent,
    spec: {
      kind: "slot" | "section";
      sourceId: string;
      sourceSectionId: string | null;
      color: string;
      badge: string;
      label: string;
      subCount?: number;
    }
  ) => {
    if (e.button !== 0) return;
    if ((e.target as HTMLElement).closest("input, textarea, button")) return;
    // Cancel any leftover drag session before starting a fresh one
    activeDragCancelRef.current?.();

    const startX = e.clientX;
    const startY = e.clientY;
    let active = false;
    let finished = false;
    let curHoverSlot: string | null = null;
    let curHoverSec: string | null = null;
    let curHoverEdge: "before" | "after" | null = null;
    let lastClientY = startY;
    let autoScrollRaf: number | null = null;

    const clearAutoExpand = () => {
      if (autoExpandTimerRef.current !== null) {
        window.clearTimeout(autoExpandTimerRef.current);
        autoExpandTimerRef.current = null;
      }
      autoExpandSecRef.current = null;
    };

    const scheduleAutoExpand = (secId: string | null) => {
      if (!secId) {
        clearAutoExpand();
        return;
      }
      if (autoExpandSecRef.current === secId) return;
      clearAutoExpand();
      autoExpandSecRef.current = secId;
      autoExpandTimerRef.current = window.setTimeout(() => {
        autoExpandTimerRef.current = null;
        setCollapsedSections((prev) => {
          if (!prev.has(secId)) return prev;
          const next = new Set(prev);
          next.delete(secId);
          return next;
        });
      }, 420);
    };

    const stepAutoScroll = () => {
      if (!active) {
        autoScrollRaf = null;
        return;
      }
      const container = scrollContainerRef.current;
      if (container) {
        const rect = container.getBoundingClientRect();
        const edgeZone = 44;
        if (lastClientY < rect.top + edgeZone) {
          const ratio = Math.max(0.15, (rect.top + edgeZone - lastClientY) / edgeZone);
          container.scrollTop -= Math.round(ratio * 11);
        } else if (lastClientY > rect.bottom - edgeZone) {
          const ratio = Math.max(0.15, (lastClientY - (rect.bottom - edgeZone)) / edgeZone);
          container.scrollTop += Math.round(ratio * 11);
        }
      }
      autoScrollRaf = window.requestAnimationFrame(stepAutoScroll);
    };

    const onMove = (ev: PointerEvent) => {
      lastClientY = ev.clientY;
      const dist = Math.hypot(ev.clientX - startX, ev.clientY - startY);
      if (!active) {
        if (dist < 6) return;
        active = true;
        justDraggedRef.current = true;
        autoScrollRaf = window.requestAnimationFrame(stepAutoScroll);
      }
      ev.preventDefault();

      const el = document.elementFromPoint(ev.clientX, ev.clientY) as HTMLElement | null;
      let nextSlot: string | null = null;
      let nextSec: string | null = null;
      let nextEdge: "before" | "after" | null = null;

      if (spec.kind === "slot") {
        // Explicit section header / empty dropzone / receive-band takes priority for intuitive cross-section moves
        const headerDropEl = el?.closest<HTMLElement>("[data-section-header-drop]");
        const headerDropSecId = headerDropEl?.getAttribute("data-section-header-drop") ?? null;
        if (headerDropSecId && headerDropSecId !== spec.sourceSectionId) {
          nextSec = headerDropSecId;
        } else {
          const slotEl = el?.closest<HTMLElement>("[data-slot-id]");
          const hitSlotId = slotEl?.getAttribute("data-slot-id") ?? null;
          if (hitSlotId && hitSlotId !== spec.sourceId) {
            nextSlot = hitSlotId;
          } else {
            const secEl = el?.closest<HTMLElement>("[data-section-id]");
            const hitSecId = secEl?.getAttribute("data-section-id") ?? null;
            if (hitSecId && hitSecId !== spec.sourceSectionId) {
              nextSec = hitSecId;
            }
          }
        }
        scheduleAutoExpand(nextSec);
      } else {
        const secEl = el?.closest<HTMLElement>("[data-section-id]");
        const hitSecId = secEl?.getAttribute("data-section-id") ?? null;
        if (secEl && hitSecId && hitSecId !== spec.sourceId) {
          const rect = secEl.getBoundingClientRect();
          nextSec = hitSecId;
          nextEdge = ev.clientY < rect.top + rect.height * 0.5 ? "before" : "after";
        }
      }

      curHoverSlot = nextSlot;
      curHoverSec = nextSec;
      curHoverEdge = nextEdge;
      setPointerDrag({
        ...spec,
        x: ev.clientX,
        y: ev.clientY,
        shiftKey: ev.shiftKey,
        hoverSlotId: nextSlot,
        hoverSectionId: nextSec,
        hoverSectionEdge: nextEdge,
      });
    };

    const finish = (ev: PointerEvent | null, cancelled: boolean) => {
      if (finished) return;
      finished = true;
      const wasActive = active;
      active = false;
      activeDragCancelRef.current = null;

      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      window.removeEventListener("blur", onBlur);
      clearAutoExpand();
      if (autoScrollRaf !== null) {
        window.cancelAnimationFrame(autoScrollRaf);
        autoScrollRaf = null;
      }
      setPointerDrag(null);

      if (wasActive && !cancelled && ev) {
        if (spec.kind === "slot") {
          if (curHoverSlot) {
            captureFlipSnapshot();
            onSwapOrCopySlotLyric(spec.sourceId, curHoverSlot, ev.shiftKey);
            flashLanded("slot", [spec.sourceId, curHoverSlot]);
          } else if (curHoverSec) {
            captureFlipSnapshot();
            setCollapsedSections((prev) => {
              if (!prev.has(curHoverSec!)) return prev;
              const next = new Set(prev);
              next.delete(curHoverSec!);
              return next;
            });
            onMoveSlotToSection(spec.sourceId, curHoverSec);
            flashLanded("slot", [spec.sourceId]);
          }
        } else if (spec.kind === "section" && curHoverSec) {
          captureFlipSnapshot();
          onReorderSections(spec.sourceId, curHoverSec, curHoverEdge ?? "before");
          flashLanded("section", [spec.sourceId]);
        }
      }
      if (wasActive) {
        if (justDraggedTimerRef.current !== null) {
          window.clearTimeout(justDraggedTimerRef.current);
        }
        justDraggedTimerRef.current = window.setTimeout(() => {
          justDraggedTimerRef.current = null;
          justDraggedRef.current = false;
        }, 50);
      }
    };

    const onUp = (ev: PointerEvent) => finish(ev, false);
    const onCancel = (ev: PointerEvent) => finish(ev, true);
    const onBlur = () => finish(null, true);
    activeDragCancelRef.current = () => finish(null, true);

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    window.addEventListener("blur", onBlur);
  };

  useEffect(() => {
    if (composingSlotRef.current && composingSlotRef.current !== activeSlotId) {
      composingSlotRef.current = null;
      setComposingDraft(null);
    }
  }, [activeSlotId]);

  const inputRefs = useRef<Map<string, HTMLInputElement>>(new Map());
  const pendingFocusSlotIdRef = useRef<string | null>(null);
  const focusTriggerSelectedSeqRef = useRef<number>(-1);
  const lastFocusSlotInputSeqRef = useRef<number>(-1);

  useEffect(() => {
    const targetId = pendingFocusSlotIdRef.current;
    if (!targetId || activeSlotId !== targetId) return;
    pendingFocusSlotIdRef.current = null;
    const raf = window.requestAnimationFrame(() => {
      const el = inputRefs.current.get(targetId);
      if (el) {
        el.scrollIntoView({ block: "nearest", behavior: "smooth" });
        el.focus();
      }
    });
    return () => window.cancelAnimationFrame(raf);
  }, [activeSlotId, collapsedSections]);

  useEffect(() => {
    if (!focusSlotInputTrigger || focusSlotInputTrigger.seq === lastFocusSlotInputSeqRef.current) {
      return;
    }
    const targetSlot = slots.find((s) => s.id === focusSlotInputTrigger.slotId);
    if (!targetSlot) return;

    if (targetSlot.section_id) {
      setCollapsedSections((prev) => {
        if (!prev.has(targetSlot.section_id!)) return prev;
        const next = new Set(prev);
        next.delete(targetSlot.section_id!);
        return next;
      });
    }

    const seq = focusSlotInputTrigger.seq;
    const slotId = focusSlotInputTrigger.slotId;
    if (activeSlotId !== slotId) {
      if (focusTriggerSelectedSeqRef.current !== seq) {
        focusTriggerSelectedSeqRef.current = seq;
        onSelectSlot(slotId, false);
      }
      return;
    }

    const timer = window.setTimeout(() => {
      const el = inputRefs.current.get(slotId);
      if (el) {
        lastFocusSlotInputSeqRef.current = seq;
        el.scrollIntoView({ block: "nearest", behavior: "smooth" });
        el.focus();
        el.select();
      }
    }, 45);
    return () => window.clearTimeout(timer);
  }, [focusSlotInputTrigger, slots, activeSlotId, onSelectSlot]);

  const noteById = useMemo(() => {
    const map = new Map<string, NoteItem>();
    for (const n of notes) map.set(n.id, n);
    return map;
  }, [notes]);

  const groupedSections = useMemo(() => {
    const sortedSections = [...sections].sort((a, b) => a.index - b.index || a.start_tick - b.start_tick);
    const sortedSlots = [...slots].sort((a, b) => a.start_tick - b.start_tick || a.index - b.index);

    if (sortedSections.length === 0) {
      return [
        {
          section: { id: "default", index: 0, label: "I", color: "#2DD4BF", start_tick: 0, end_tick: 0 },
          slots: sortedSlots,
        },
      ];
    }

    const buckets = new Map<string, PhraseSlot[]>();
    for (const sec of sortedSections) buckets.set(sec.id, []);
    for (const sl of sortedSlots) {
      const targetSec =
        sl.section_id && buckets.has(sl.section_id) ? sl.section_id : sortedSections[0].id;
      buckets.get(targetSec)!.push(sl);
    }

    return sortedSections.map((sec) => ({
      section: sec,
      slots: buckets.get(sec.id) ?? [],
    }));
  }, [sections, slots]);

  const orderedSlotIds = useMemo(
    () => [...slots].sort((a, b) => a.start_tick - b.start_tick || a.index - b.index).map((s) => s.id),
    [slots]
  );

  const focusRelativeSlot = (currentId: string, delta: number) => {
    const idx = orderedSlotIds.indexOf(currentId);
    if (idx < 0) return;
    const nextIdx = Math.max(0, Math.min(orderedSlotIds.length - 1, idx + delta));
    const nextId = orderedSlotIds[nextIdx];
    if (nextId === currentId) {
      inputRefs.current.get(nextId)?.focus();
      return;
    }
    const targetSlot = slots.find((s) => s.id === nextId);
    if (targetSlot?.section_id) {
      setCollapsedSections((prev) => {
        if (!prev.has(targetSlot.section_id!)) return prev;
        const next = new Set(prev);
        next.delete(targetSlot.section_id!);
        return next;
      });
    }
    pendingFocusSlotIdRef.current = nextId;
    onSelectSlot(nextId, true);
  };

  const toggleCollapse = (secId: string) => {
    setCollapsedSections((prev) => {
      const next = new Set(prev);
      if (next.has(secId)) next.delete(secId);
      else next.add(secId);
      return next;
    });
  };

  const activePopoverSlot = useMemo(
    () => (langPopover ? slots.find((s) => s.id === langPopover.slotId) ?? null : null),
    [langPopover, slots]
  );

  const isExact = totalOverflow === 0 && totalNotes > 0 && totalAssigned === totalNotes;

  return (
    <aside
      className="slot-deck"
      onMouseDown={() => {
        setPillBubble(null);
        setLangPopover(null);
      }}
    >
      {/* 72px Dual-Row Header Strictly Aligned to Piano Roll BAR/SEC (44px) + SLT (28px) */}
      <div className="slot-deck-header">
        <div className="slot-deck-bar">
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <span
              className={`deck-counter-pill ${totalOverflow > 0 ? "overflow" : isExact ? "exact" : ""}`}
              data-tip={t("slot.header.counterTip")}
            >
              {totalAssigned}/{totalNotes}
              {totalOverflow > 0 ? ` +${totalOverflow}` : ""}
            </span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 2 }}>
            <button
              className="icon-btn"
              aria-label={t("slot.header.autoStructureAria")}
              data-tip={t("slot.header.autoStructureTip")}
              onClick={onAutoDetectStructure}
            >
              <IconAutoStructure size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label={t("slot.header.addSectionAria")}
              data-tip={t("slot.header.addSectionTip")}
              onClick={onAddSection}
            >
              <IconPlus size={14} />
            </button>
            <button
              className={`icon-btn ${bulkOpen ? "active" : ""}`}
              aria-label={t("slot.header.bulkFillAria")}
              data-tip={t("slot.header.bulkFillTip")}
              onClick={() => setBulkOpen((v) => !v)}
            >
              <IconBulkPour size={14} />
            </button>
          </div>
        </div>

        <div className="slot-deck-subbar">
          <div className="deck-progress-track">
            <div
              className={`deck-progress-fill ${totalOverflow > 0 ? "overflow" : ""}`}
              style={{
                width: `${totalNotes > 0 ? Math.min(100, Math.round((totalAssigned / totalNotes) * 100)) : 0}%`,
              }}
            />
          </div>
          <span className="slot-index-badge" style={{ textAlign: "right" }}>
            {slots.length}
          </span>
        </div>
      </div>

      {/* Collapsible Multi-Line Bulk Pour Drawer */}
      {bulkOpen && (
        <div className="bulk-pour-box">
          <div className="popover-caption" style={{ marginBottom: 0 }}>
            {t("slot.bulk.caption")}
          </div>
          <textarea
            className="bulk-textarea"
            autoFocus
            value={bulkText}
            onChange={(e) => setBulkText(e.target.value)}
            placeholder={"01 ...\n02 ...\n03 ...\n04 ..."}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || e.keyCode === 229) return;
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && bulkText.trim()) {
                onBulkPour(bulkText);
                setBulkOpen(false);
                setBulkText("");
              }
            }}
          />
          <div className="bulk-actions">
            <button
              className="icon-btn active"
              aria-label={t("slot.bulk.applyAria")}
              data-tip={t("slot.bulk.applyTip")}
              disabled={!bulkText.trim()}
              onClick={() => {
                onBulkPour(bulkText);
                setBulkOpen(false);
                setBulkText("");
              }}
            >
              <IconCheck size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Draggable Section Groups & Phrase Slot Cards */}
      <div
        ref={scrollContainerRef}
        className={`slot-deck-scroll ${pointerDrag ? `is-dragging-${pointerDrag.kind}` : ""}`}
        onScroll={() => {
          setLangPopover(null);
          setDeckSectionMenu(null);
          setDeckSlotMenu(null);
        }}
      >
        {groupedSections.map(({ section, slots: secSlots }, secGroupIdx) => {
          const isCollapsed = collapsedSections.has(section.id);
          const isDraggingThisSec =
            pointerDrag?.kind === "section" && pointerDrag.sourceId === section.id;
          const isSecReorderBefore =
            pointerDrag?.kind === "section" &&
            pointerDrag.hoverSectionId === section.id &&
            pointerDrag.hoverSectionEdge === "before";
          const isSecReorderAfter =
            pointerDrag?.kind === "section" &&
            pointerDrag.hoverSectionId === section.id &&
            pointerDrag.hoverSectionEdge === "after";
          const isSecReceiveSlot =
            pointerDrag?.kind === "slot" && pointerDrag.hoverSectionId === section.id;
          const isSecJustLanded =
            justLanded?.kind === "section" && justLanded.ids.includes(section.id);
          const canMergeSec = secGroupIdx < groupedSections.length - 1;
          const canDeleteSec = groupedSections.length > 1;

          return (
            <div
              key={section.id}
              ref={(el) => registerFlipNode(`sec:${section.id}`, el)}
              data-section-id={section.id}
              className={[
                "section-group",
                isDraggingThisSec ? "section-dragging" : "",
                isSecReceiveSlot ? "drop-target" : "",
                isSecJustLanded ? "just-landed" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              style={{ "--sec-color": section.color } as React.CSSProperties}
            >
              {isSecReorderBefore && <div className="section-drop-line before" aria-hidden="true" />}

              {/* Draggable Section Header Strip */}
              <div
                className="section-header-strip"
                data-section-header-drop={section.id}
                onPointerDown={(e) => {
                  if (editingSecId === section.id || e.button !== 0) return;
                  beginPointerDrag(e, {
                    kind: "section",
                    sourceId: section.id,
                    sourceSectionId: section.id,
                    color: section.color,
                    badge: t("slot.section.dragBadge"),
                    label: section.label,
                    subCount: secSlots.length,
                  });
                }}
                onContextMenu={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setLangPopover(null);
                  setPillBubble(null);
                  setDeckSlotMenu(null);
                  setDeckSectionMenu({
                    x: Math.min(window.innerWidth - 210, Math.max(8, e.clientX + 4)),
                    y: Math.min(window.innerHeight - 108, Math.max(8, e.clientY + 4)),
                    section,
                  });
                }}
              >
                <div className="section-tag">
                  <span className="section-grip" aria-hidden="true">
                    <IconGrip size={11} />
                  </span>
                  <button
                    className="icon-btn"
                    style={{ height: 18, minWidth: 18, padding: 0 }}
                    aria-label={t("slot.section.toggleAria")}
                    data-tip={isCollapsed ? t("slot.section.expandTip") : t("slot.section.collapseTip")}
                    onClick={() => toggleCollapse(section.id)}
                  >
                    <IconChevron size={12} collapsed={isCollapsed} />
                  </button>
                  <span className="section-bar-indicator" />
                  {editingSecId === section.id ? (
                    <input
                      className="section-rename-input"
                      autoFocus
                      value={editingSecLabel}
                      onChange={(e) => setEditingSecLabel(e.target.value)}
                      onBlur={() => {
                        if (editingSecLabel.trim()) onRenameSection(section.id, editingSecLabel.trim());
                        setEditingSecId(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                        if (e.key === "Enter") {
                          if (editingSecLabel.trim()) onRenameSection(section.id, editingSecLabel.trim());
                          setEditingSecId(null);
                        } else if (e.key === "Escape") {
                          setEditingSecId(null);
                        }
                      }}
                    />
                  ) : (
                    <span
                      className="section-roman"
                      data-tip={t("slot.section.labelTip")}
                      onDoubleClick={() => {
                        setEditingSecId(section.id);
                        setEditingSecLabel(section.label);
                      }}
                      onClick={() => {
                        if (secSlots[0]) onSelectSlot(secSlots[0].id, true);
                      }}
                    >
                      {section.label}
                    </span>
                  )}
                  <span className="section-count-pill" data-tip={t("slot.section.countTip", { count: secSlots.length })}>
                    {secSlots.length}
                  </span>
                </div>

                <div className="section-header-actions">
                  {onPlaySectionLoop && (
                    <button
                      type="button"
                      className="icon-btn sec-hover-act"
                      style={{ height: 20, minWidth: 20 }}
                      aria-label={t("slot.section.playAria")}
                      data-tip={t("slot.section.playTip")}
                      onClick={(e) => {
                        e.stopPropagation();
                        onPlaySectionLoop(section);
                      }}
                    >
                      <IconPlay size={11} />
                    </button>
                  )}
                  {onMergeSectionWithNext && (
                    <button
                      type="button"
                      className="icon-btn sec-hover-act"
                      style={{ height: 20, minWidth: 20 }}
                      aria-label={t("slot.section.mergeAria")}
                      disabled={!canMergeSec}
                      data-tip={t("slot.section.mergeTip")}
                      onClick={(e) => {
                        e.stopPropagation();
                        onMergeSectionWithNext(section.id);
                      }}
                    >
                      <IconMergeDown size={12} />
                    </button>
                  )}
                  {onDeleteSection && (
                    <button
                      type="button"
                      className="icon-btn danger sec-hover-act"
                      style={{ height: 20, minWidth: 20 }}
                      aria-label={t("slot.section.deleteAria")}
                      disabled={!canDeleteSec}
                      data-tip={t("slot.section.deleteTip")}
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteSection(section.id);
                      }}
                    >
                      <IconTrash size={11.5} />
                    </button>
                  )}
                  <button
                    type="button"
                    className="icon-btn"
                    style={{ height: 20, minWidth: 20 }}
                    aria-label={t("slot.section.addSlotAria")}
                    data-tip={t("slot.section.addSlotTip")}
                    onClick={() => onAddSlotInSection(section.id)}
                  >
                    <IconPlus size={12} />
                  </button>
                </div>
              </div>

              {!isCollapsed && (
                <div className="section-slots-branch">
                  {isSecReceiveSlot && (
                    <div
                      className="section-receive-band"
                      data-section-header-drop={section.id}
                    >
                      <span className="section-receive-dot" />
                      <span>{t("slot.section.receiveBand", { label: section.label })}</span>
                    </div>
                  )}

                  {secSlots.length === 0 && !isSecReceiveSlot && (
                    <div
                      className="section-empty-dropzone"
                      data-section-header-drop={section.id}
                      onClick={() => onAddSlotInSection(section.id)}
                      data-tip={t("slot.section.emptyDropTip")}
                    >
                      <IconPlus size={11} />
                    </div>
                  )}

                  {secSlots.map((sl) => {
                    const rep = slotReports[sl.id];
                    const isAct = sl.id === activeSlotId;
                    const isEmpty = !sl.lyric_text.trim();
                    const overflowCount = rep?.overflow_morae.length ?? 0;
                    const noteCount = rep?.note_count ?? 0;
                    const assignedCount = rep?.assigned_count ?? 0;
                    const slotExact = overflowCount === 0 && noteCount > 0 && assignedCount === noteCount;
                    const overflowIds = new Set((rep?.overflow_morae ?? []).map((m) => m.id));
                    const singableMorae = (rep?.morae ?? []).filter((m) => m.kind !== "newline");
                    const isDragging = pointerDrag?.kind === "slot" && pointerDrag.sourceId === sl.id;
                    const isDropOver = pointerDrag?.hoverSlotId === sl.id;
                    const isDropCopy = isDropOver && Boolean(pointerDrag?.shiftKey);
                    const isSlotJustLanded =
                      justLanded?.kind === "slot" && justLanded.ids.includes(sl.id);
                    const globalIdx = orderedSlotIds.indexOf(sl.id);
                    const effectiveSlotLang: LyricLanguage = sl.lyric_language || lyricLanguage;
                    const isLangOverride = Boolean(sl.lyric_language);
                    const isLangOpen = langPopover?.slotId === sl.id;
                    const slotPlaceholder =
                      effectiveSlotLang === "zh"
                        ? t("slot.placeholder.zh")
                        : effectiveSlotLang === "en"
                          ? t("slot.placeholder.en")
                          : t("slot.placeholder.ja");
                    const effectiveSlotLangLabel = t(`slot.langChoice.${effectiveSlotLang}.label`);

                    return (
                      <div
                        key={sl.id}
                        ref={(el) => registerFlipNode(`slot:${sl.id}`, el)}
                        data-slot-id={sl.id}
                        className={[
                          "slot-card",
                          isAct ? "active" : "",
                          isEmpty ? "empty-slot" : "",
                          isDragging ? "dragging" : "",
                          isDropOver ? (isDropCopy ? "drop-copy" : "drop-swap") : "",
                          isSlotJustLanded ? "just-landed" : "",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                        onPointerDown={(e) => {
                          if (e.button !== 0) return;
                          beginPointerDrag(e, {
                            kind: "slot",
                            sourceId: sl.id,
                            sourceSectionId: section.id,
                            color: section.color,
                            badge: String(sl.index + 1).padStart(2, "0"),
                            label: sl.lyric_text.trim() || t("slot.card.emptyLabel"),
                          });
                        }}
                        onContextMenu={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          setLangPopover(null);
                          setPillBubble(null);
                          setDeckSectionMenu(null);
                          onSelectSlot(sl.id, false);
                          setDeckSlotMenu({
                            x: Math.min(window.innerWidth - 196, Math.max(8, e.clientX + 4)),
                            y: Math.min(window.innerHeight - 64, Math.max(8, e.clientY + 4)),
                            slot: sl,
                          });
                        }}
                        onClick={() => {
                          if (justDraggedRef.current) return;
                          pendingFocusSlotIdRef.current = null;
                          onSelectSlot(sl.id, true);
                        }}
                      >
                        {isDropOver && (
                          <span className={`slot-drop-badge ${isDropCopy ? "copy" : "swap"}`}>
                            {isDropCopy ? t("slot.card.dropCopy") : t("slot.card.dropSwap")}
                          </span>
                        )}
                      {/* Top Row: Drag Grip + Index + Language Badge + Rhythm Dot Matrix + Ratio + Quick Actions */}
                      <div className="slot-card-top">
                        <span
                          className="slot-grip"
                          data-tip={t("slot.card.gripTip")}
                        >
                          <IconGrip size={12} />
                        </span>

                        <span className="slot-index-badge">
                          {String(sl.index + 1).padStart(2, "0")}
                        </span>

                        <button
                          type="button"
                          className={`slot-lang-btn ${isLangOverride ? `override lang-${sl.lyric_language}` : "inherited"} ${isLangOpen ? "open" : ""}`}
                          aria-label={t("slot.card.langAria")}
                          data-tip={
                            isLangOverride
                              ? t("slot.card.langOverrideTip", { lang: effectiveSlotLangLabel })
                              : t("slot.card.langInheritTip", { lang: effectiveSlotLangLabel })
                          }
                          onMouseDown={(e) => e.stopPropagation()}
                          onClick={(e) => {
                            e.stopPropagation();
                            if (isLangOpen) {
                              setLangPopover(null);
                              return;
                            }
                            const rect = e.currentTarget.getBoundingClientRect();
                            const popW = 128;
                            const popH = 34;
                            const left = Math.max(8, Math.min(window.innerWidth - popW - 8, rect.left));
                            const top =
                              window.innerHeight - rect.bottom < popH + 10
                                ? Math.max(44, rect.top - popH - 4)
                                : rect.bottom + 4;
                            setPillBubble(null);
                            setLangPopover({ x: left, y: top, slotId: sl.id });
                          }}
                        >
                          {t(`slot.langChoice.${effectiveSlotLang}.short`)}
                        </button>

                        <div className="rhythm-dots">
                          {(rep?.note_ids ?? []).map((nid, idx) => {
                            const n = noteById.get(nid);
                            const w = Math.max(
                              6,
                              Math.min(20, Math.round((rep?.rhythm_weights[idx] ?? 1) * 9))
                            );
                            const filled = Boolean(n?.lyric) && !n?.is_skipped;
                            return (
                              <span
                                key={nid}
                                className={`rhythm-dot ${filled ? (n?.is_slur ? "slur" : "filled") : ""}`}
                                style={{ width: w }}
                                onMouseEnter={() => onHoverNoteId?.(nid)}
                                onMouseLeave={() => onHoverNoteId?.(null)}
                              />
                            );
                          })}
                          {Array.from({ length: Math.min(4, overflowCount) }).map((_, k) => (
                            <span
                              key={`ov_${k}`}
                              className="rhythm-dot overflow"
                              style={{ width: 6 }}
                            />
                          ))}
                        </div>

                        <span
                          className={`slot-ratio ${overflowCount > 0 ? "overflow" : slotExact ? "exact" : ""}`}
                        >
                          {assignedCount}/{noteCount}
                          {overflowCount > 0 ? ` +${overflowCount}` : ""}
                        </span>

                        <div className="slot-mini-actions">
                          <button
                            className="icon-btn"
                            style={{ height: 20, minWidth: 20, padding: 0 }}
                            aria-label={t("slot.card.playAria")}
                            data-tip={t("slot.card.playTip")}
                            data-kbd="Alt+Space"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectSlot(sl.id, true);
                              onPlaySlotLoop(sl);
                            }}
                          >
                            <IconPlay size={11} />
                          </button>

                          <button
                            className="icon-btn"
                            style={{ height: 20, minWidth: 20, padding: 0 }}
                            aria-label={t("slot.card.cloneAria")}
                            data-tip={t("slot.card.cloneTip")}
                            onClick={(e) => {
                              e.stopPropagation();
                              onDuplicateSlot(sl.id);
                            }}
                          >
                            <IconDuplicate size={11} />
                          </button>

                          {globalIdx < orderedSlotIds.length - 1 && (
                            <button
                              className="icon-btn"
                              style={{ height: 20, minWidth: 20, padding: 0 }}
                              aria-label={t("slot.card.mergeAria")}
                              data-tip={t("slot.card.mergeTip")}
                              onClick={(e) => {
                                e.stopPropagation();
                                onMergeSlotWithNext(sl.id);
                              }}
                            >
                              <IconMergeDown size={12} />
                            </button>
                          )}

                          {slots.length > 1 && (
                            <button
                              className="icon-btn"
                              style={{ height: 20, minWidth: 20, padding: 0 }}
                              aria-label={t("slot.card.removeAria")}
                              data-tip={t("slot.card.removeTip")}
                              onClick={(e) => {
                                e.stopPropagation();
                                onDeleteSlot(sl.id);
                              }}
                            >
                              <IconTrash size={11} />
                            </button>
                          )}
                        </div>
                      </div>

                      {/* Phrase Slot Lyric Area: locked display until active, unlocked input once active */}
                      {isAct ? (
                        <input
                          ref={(el) => {
                            if (el) inputRefs.current.set(sl.id, el);
                            else inputRefs.current.delete(sl.id);
                          }}
                          className="slot-input"
                          value={
                            composingDraft && composingDraft.slotId === sl.id
                              ? composingDraft.value
                              : sl.lyric_text
                          }
                          placeholder={slotPlaceholder}
                          spellCheck={false}
                          onClick={(e) => e.stopPropagation()}
                          onFocus={() => onSelectSlot(sl.id, true)}
                          onCompositionStart={(e) => {
                            composingSlotRef.current = sl.id;
                            lastCompositionCommitRef.current = null;
                            setComposingDraft({ slotId: sl.id, value: e.currentTarget.value });
                          }}
                          onCompositionEnd={(e) => {
                            const finalVal = e.currentTarget.value;
                            composingSlotRef.current = null;
                            setComposingDraft((prev) => (prev?.slotId === sl.id ? null : prev));
                            const commitToken = { slotId: sl.id, value: finalVal };
                            lastCompositionCommitRef.current = commitToken;
                            queueMicrotask(() => {
                              if (lastCompositionCommitRef.current === commitToken) {
                                lastCompositionCommitRef.current = null;
                              }
                            });
                            if (finalVal !== sl.lyric_text) {
                              onUpdateSlotLyric(sl.id, finalVal);
                            }
                          }}
                          onBlur={(e) => {
                            if (composingSlotRef.current === sl.id) {
                              const finalVal = e.currentTarget.value;
                              composingSlotRef.current = null;
                              setComposingDraft((prev) => (prev?.slotId === sl.id ? null : prev));
                              if (finalVal !== sl.lyric_text) {
                                onUpdateSlotLyric(sl.id, finalVal);
                              }
                            }
                          }}
                          onChange={(e) => {
                            const nextVal = e.target.value;
                            const nativeEv = e.nativeEvent as InputEvent;
                            if (composingSlotRef.current === sl.id || nativeEv.isComposing) {
                              composingSlotRef.current = sl.id;
                              setComposingDraft({ slotId: sl.id, value: nextVal });
                              return;
                            }
                            const lastCommit = lastCompositionCommitRef.current;
                            if (
                              lastCommit &&
                              lastCommit.slotId === sl.id &&
                              lastCommit.value === nextVal
                            ) {
                              lastCompositionCommitRef.current = null;
                              return;
                            }
                            lastCompositionCommitRef.current = null;
                            if (nextVal !== sl.lyric_text) {
                              onUpdateSlotLyric(sl.id, nextVal);
                            }
                          }}
                          onKeyDown={(e) => {
                            if (
                              e.nativeEvent.isComposing ||
                              e.keyCode === 229 ||
                              composingSlotRef.current === sl.id
                            ) {
                              return;
                            }
                            if (e.key === "Enter") {
                              e.preventDefault();
                              focusRelativeSlot(sl.id, e.shiftKey ? -1 : 1);
                            } else if (e.altKey && e.code === "Space") {
                              e.preventDefault();
                              onPlaySlotLoop(sl);
                            }
                          }}
                        />
                      ) : (
                        <div
                          className="slot-input slot-input-display"
                          data-slot-input-locked="true"
                        >
                          <span
                            className={`slot-input-text ${sl.lyric_text.length === 0 ? "slot-input-placeholder" : ""}`}
                          >
                            {sl.lyric_text.length === 0 ? slotPlaceholder : sl.lyric_text}
                          </span>
                        </div>
                      )}

                      {/* Active Slot Interactive Mora Keycaps */}
                      {isAct && singableMorae.length > 0 && (
                        <div className="slot-mora-row">
                          {singableMorae.map((m) => {
                            const isOver = overflowIds.has(m.id);
                            const isHov = hoveredMoraId === m.id;
                            const hasCand = m.reading_candidates.length > 1;
                            const extraSlur = sl.slur_spans[m.id] ?? 0;
                            return (
                              <button
                                key={m.id}
                                className={[
                                  "mora-chip",
                                  isHov ? "hovered" : "",
                                  isOver ? "overflow" : "",
                                  m.kind === "slur" || m.kind === "choon" ? "slur" : "",
                                  hasCand ? "has-cand" : "",
                                ]
                                  .filter(Boolean)
                                  .join(" ")}
                                data-tip={
                                  hasCand
                                    ? t("slot.mora.candTip")
                                    : t("slot.mora.normalTip")
                                }
                                onMouseEnter={() => onHoverMora(m.id)}
                                onMouseLeave={() => onHoverMora(null)}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onClickMora(sl.id, m);
                                  if (hasCand) {
                                    const rect = e.currentTarget.getBoundingClientRect();
                                    setPillBubble({
                                      x: Math.min(window.innerWidth - 150, rect.left),
                                      y: Math.max(48, rect.top - 42),
                                      slotId: sl.id,
                                      mora: m,
                                    });
                                  }
                                }}
                              >
                                <span>{m.display}</span>
                                {extraSlur > 0 && <span className="mora-slur-num">+{extraSlur}</span>}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
                </div>
              )}

              {isSecReorderAfter && <div className="section-drop-line after" aria-hidden="true" />}
            </div>
          );
        })}
      </div>

      {/* Per-Slot Render Language Micro Capsule Popover */}
      {langPopover && activePopoverSlot && (
        <div
          className="slot-lang-popover"
          style={{ left: langPopover.x, top: langPopover.y }}
          role="menu"
          aria-label={t("slot.langPopover.aria")}
          onMouseDown={(e) => e.stopPropagation()}
        >
          {SLOT_LANG_CHOICES.map((opt) => {
            const isSelected = (activePopoverSlot.lyric_language ?? null) === opt.value;
            const langCls = opt.value ? `lang-${opt.value}` : "";
            const optShort = t(`slot.langChoice.${opt.key}.short`);
            const optLabel = t(`slot.langChoice.${opt.key}.label`);
            const trackLangLabel = t(`slot.langChoice.${lyricLanguage}.label`);
            return (
              <button
                key={opt.key}
                type="button"
                className={`note-lang-btn ${langCls} ${isSelected ? "active" : ""}`}
                data-tip={
                  opt.value === null
                    ? t("slot.langPopover.inheritTip", { lang: trackLangLabel })
                    : t("slot.langPopover.setTip", { lang: optLabel })
                }
                onClick={(e) => {
                  e.stopPropagation();
                  onChangeSlotLanguage(activePopoverSlot.id, opt.value);
                  setLangPopover(null);
                }}
              >
                {optShort}
              </button>
            );
          })}
        </div>
      )}

      {/* Multi-Reading Pure Kana Candidate Bubble */}
      {pillBubble && pillBubble.mora.reading_candidates.length > 1 && (
        <div
          className="candidate-bubble"
          style={{ left: pillBubble.x, top: pillBubble.y }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="candidate-row">
            {pillBubble.mora.reading_candidates.map((cand) => (
              <button
                key={cand}
                className="candidate-chip"
                onClick={() => {
                  onSelectReading(pillBubble.slotId, pillBubble.mora.token_id, cand);
                  setPillBubble(null);
                }}
              >
                {cand}
              </button>
            ))}
          </div>
        </div>
      )}
      {/* Right-Click Section Header Micro Menu */}
      {deckSectionMenu && (
        <div
          className="candidate-bubble ctx-menu-palette"
          style={{ left: deckSectionMenu.x, top: deckSectionMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
            {onPlaySectionLoop && (
              <button
                type="button"
                className="icon-btn"
                aria-label={t("slot.section.playAria")}
                data-tip={t("slot.section.playTip")}
                onClick={() => {
                  onPlaySectionLoop(deckSectionMenu.section);
                  setDeckSectionMenu(null);
                }}
              >
                <IconPlay size={13} />
              </button>
            )}
            <button
              type="button"
              className="icon-btn"
              aria-label={t("slot.menu.renameSectionAria")}
              data-tip={t("slot.menu.renameSectionTip")}
              onClick={() => {
                setEditingSecId(deckSectionMenu.section.id);
                setEditingSecLabel(deckSectionMenu.section.label);
                setDeckSectionMenu(null);
              }}
            >
              <IconPen size={13} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("slot.section.addSlotAria")}
              data-tip={t("slot.section.addSlotTip")}
              onClick={() => {
                onAddSlotInSection(deckSectionMenu.section.id);
                setDeckSectionMenu(null);
              }}
            >
              <IconPlus size={14} />
            </button>
            {onMergeSectionWithNext &&
              (() => {
                const idx = groupedSections.findIndex(
                  (g) => g.section.id === deckSectionMenu.section.id
                );
                const canMerge = idx >= 0 && idx < groupedSections.length - 1;
                return (
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("slot.section.mergeAria")}
                    disabled={!canMerge}
                    data-tip={t("slot.section.mergeTip")}
                    onClick={() => {
                      onMergeSectionWithNext(deckSectionMenu.section.id);
                      setDeckSectionMenu(null);
                    }}
                  >
                    <IconMergeDown size={14} />
                  </button>
                );
              })()}
            {onDeleteSection && (
              <button
                type="button"
                className="icon-btn danger"
                aria-label={t("slot.section.deleteAria")}
                disabled={groupedSections.length <= 1}
                data-tip={t("slot.section.deleteTip")}
                onClick={() => {
                  onDeleteSection(deckSectionMenu.section.id);
                  setDeckSectionMenu(null);
                }}
              >
                <IconTrash size={14} />
              </button>
            )}
          </div>
          {onChangeSectionColor && (
            <div className="ctx-color-row">
              {SECTION_COLORS.map((color) => {
                const active =
                  deckSectionMenu.section.color?.toLowerCase() === color.toLowerCase();
                return (
                  <button
                    key={color}
                    type="button"
                    className={`ctx-color-dot ${active ? "active" : ""}`}
                    style={{ backgroundColor: color }}
                    aria-label={t("slot.menu.colorAria", { color })}
                    data-tip={t("slot.menu.colorTip")}
                    onClick={() => {
                      onChangeSectionColor(deckSectionMenu.section.id, color);
                      setDeckSectionMenu(null);
                    }}
                  />
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Right-Click Slot Card Micro Menu */}
      {deckSlotMenu && (
        <div
          className="candidate-bubble ctx-menu-palette"
          style={{ left: deckSlotMenu.x, top: deckSlotMenu.y, minWidth: 0 }}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="ctx-row" style={{ borderTop: "none", paddingTop: 0 }}>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("slot.card.playAria")}
              data-tip={t("slot.card.playTip")}
              onClick={() => {
                onPlaySlotLoop(deckSlotMenu.slot);
                setDeckSlotMenu(null);
              }}
            >
              <IconPlay size={13} />
            </button>
            {onClearSlotLyrics && (
              <button
                type="button"
                className="icon-btn"
                aria-label={t("slot.menu.clearSlotAria")}
                disabled={!deckSlotMenu.slot.lyric_text.trim()}
                data-tip={t("slot.menu.clearSlotTip")}
                onClick={() => {
                  onClearSlotLyrics(deckSlotMenu.slot.id);
                  setDeckSlotMenu(null);
                }}
              >
                <IconLyricClear size={14} />
              </button>
            )}
            <button
              type="button"
              className="icon-btn"
              aria-label={t("slot.card.cloneAria")}
              data-tip={t("slot.card.cloneTip")}
              onClick={() => {
                onDuplicateSlot(deckSlotMenu.slot.id);
                setDeckSlotMenu(null);
              }}
            >
              <IconDuplicate size={13} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("slot.card.mergeAria")}
              disabled={
                orderedSlotIds.indexOf(deckSlotMenu.slot.id) < 0 ||
                orderedSlotIds.indexOf(deckSlotMenu.slot.id) >= orderedSlotIds.length - 1
              }
              data-tip={t("slot.card.mergeTip")}
              onClick={() => {
                onMergeSlotWithNext(deckSlotMenu.slot.id);
                setDeckSlotMenu(null);
              }}
            >
              <IconMergeDown size={14} />
            </button>
            <button
              type="button"
              className="icon-btn danger"
              aria-label={t("slot.card.removeAria")}
              disabled={slots.length <= 1}
              data-tip={t("slot.card.removeTip")}
              onClick={() => {
                onDeleteSlot(deckSlotMenu.slot.id);
                setDeckSlotMenu(null);
              }}
            >
              <IconTrash size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Floating Translucent Drag Preview Ghost */}
      {pointerDrag && (
        <div
          className={`drag-ghost-pill ${pointerDrag.kind === "section" ? "is-section" : "is-slot"}`}
          style={
            {
              left: pointerDrag.x + 14,
              top: pointerDrag.y - 18,
              "--ghost-color": pointerDrag.color,
            } as React.CSSProperties
          }
        >
          <span className="drag-ghost-swatch" aria-hidden="true" />
          <span className="drag-ghost-badge">{pointerDrag.badge}</span>
          <span className="drag-ghost-text">{pointerDrag.label}</span>
          {pointerDrag.kind === "section" && typeof pointerDrag.subCount === "number" && (
            <span className="drag-ghost-count">{pointerDrag.subCount}</span>
          )}
          {pointerDrag.kind === "slot" && pointerDrag.hoverSlotId && (
            <span className={`drag-ghost-action ${pointerDrag.shiftKey ? "copy" : "swap"}`}>
              {pointerDrag.shiftKey ? t("slot.card.dropCopy") : t("slot.card.dropSwap")}
            </span>
          )}
          {pointerDrag.kind === "slot" && pointerDrag.hoverSectionId && (
            <span className="drag-ghost-action move">{t("slot.ghost.moveToSection")}</span>
          )}
          {pointerDrag.kind === "section" && pointerDrag.hoverSectionId && (
            <span className="drag-ghost-action move">
              {pointerDrag.hoverSectionEdge === "after"
                ? t("slot.ghost.placeAfter")
                : t("slot.ghost.placeBefore")}
            </span>
          )}
        </div>
      )}
    </aside>
  );
};
