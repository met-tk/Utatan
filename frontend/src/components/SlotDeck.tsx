import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  LYRIC_LANGUAGE_LABELS,
  SECTION_COLORS,
  formatLangShort,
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
  IconGlue,
  IconGrip,
  IconLyricClear,
  IconPen,
  IconPlay,
  IconPlus,
  IconTrash,
} from "./Icons";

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
  onReorderSections: (sourceSectionId: string, targetSectionId: string) => void;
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
  onClickMora: (slotId: string, mora: MoraUnit) => void;
  onSelectReading: (slotId: string, tokenId: string, reading: string) => void;
  onChangeSlurSpan: (slotId: string, moraId: string, span: number) => void;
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

const SLOT_LANG_CHOICES: Array<{ value: LyricLanguage | null; short: string; label: string }> = [
  { value: null, short: "轨", label: "跟随轨道" },
  { value: "zh", short: "中", label: "中文" },
  { value: "ja", short: "日", label: "日语" },
  { value: "en", short: "英", label: "英语" },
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
  onClickMora,
  onSelectReading,
  onChangeSlurSpan,
}) => {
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
    badge: string;
    label: string;
    x: number;
    y: number;
    shiftKey: boolean;
    hoverSlotId: string | null;
    hoverSectionId: string | null;
  } | null>(null);
  const justDraggedRef = useRef<boolean>(false);

  const beginPointerDrag = (
    e: React.PointerEvent,
    spec: {
      kind: "slot" | "section";
      sourceId: string;
      sourceSectionId: string | null;
      badge: string;
      label: string;
    }
  ) => {
    if (e.button !== 0) return;
    if ((e.target as HTMLElement).closest("input, textarea, button")) return;

    const startX = e.clientX;
    const startY = e.clientY;
    let active = false;
    let curHoverSlot: string | null = null;
    let curHoverSec: string | null = null;

    const onMove = (ev: PointerEvent) => {
      const dist = Math.hypot(ev.clientX - startX, ev.clientY - startY);
      if (!active) {
        if (dist < 6) return;
        active = true;
        justDraggedRef.current = true;
      }
      ev.preventDefault();

      const el = document.elementFromPoint(ev.clientX, ev.clientY) as HTMLElement | null;
      let nextSlot: string | null = null;
      let nextSec: string | null = null;

      if (spec.kind === "slot") {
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
      } else {
        const secEl = el?.closest<HTMLElement>("[data-section-id]");
        const hitSecId = secEl?.getAttribute("data-section-id") ?? null;
        if (hitSecId && hitSecId !== spec.sourceId) {
          nextSec = hitSecId;
        }
      }

      curHoverSlot = nextSlot;
      curHoverSec = nextSec;
      setPointerDrag({
        ...spec,
        x: ev.clientX,
        y: ev.clientY,
        shiftKey: ev.shiftKey,
        hoverSlotId: nextSlot,
        hoverSectionId: nextSec,
      });
    };

    const finish = (ev: PointerEvent, cancelled: boolean) => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      setPointerDrag(null);

      if (active && !cancelled) {
        if (spec.kind === "slot") {
          if (curHoverSlot) {
            onSwapOrCopySlotLyric(spec.sourceId, curHoverSlot, ev.shiftKey);
          } else if (curHoverSec) {
            onMoveSlotToSection(spec.sourceId, curHoverSec);
          }
        } else if (spec.kind === "section" && curHoverSec) {
          onReorderSections(spec.sourceId, curHoverSec);
        }
      }
      if (active) {
        window.setTimeout(() => {
          justDraggedRef.current = false;
        }, 50);
      }
    };

    const onUp = (ev: PointerEvent) => finish(ev, false);
    const onCancel = (ev: PointerEvent) => finish(ev, true);

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
  };

  const inputRefs = useRef<Map<string, HTMLInputElement>>(new Map());
  const lastFocusSlotInputSeqRef = useRef<number>(-1);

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
  }, [focusSlotInputTrigger, slots]);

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
    onSelectSlot(nextId, true);
    window.setTimeout(() => {
      inputRefs.current.get(nextId)?.focus();
    }, 20);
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
              data-tip="已填音符 / 乐轨总音符"
            >
              {totalAssigned}/{totalNotes}
              {totalOverflow > 0 ? ` +${totalOverflow}` : ""}
            </span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 2 }}>
            <button
              className="icon-btn"
              aria-label="Auto Structure"
              data-tip="按休止符自动重排段落与乐句槽位"
              onClick={onAutoDetectStructure}
            >
              <IconAutoStructure size={14} />
            </button>
            <button
              className="icon-btn"
              aria-label="Add Section"
              data-tip="新增曲式段落"
              onClick={onAddSection}
            >
              <IconPlus size={14} />
            </button>
            <button
              className={`icon-btn ${bulkOpen ? "active" : ""}`}
              aria-label="Bulk Fill Slots"
              data-tip="批量多行歌词一键按句灌入槽位"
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
            每行对应一个预留乐句槽位（Ctrl+Enter 灌入）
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
              aria-label="Apply Bulk Fill"
              data-tip="执行按行灌入"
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
        className="slot-deck-scroll"
        onScroll={() => {
          setLangPopover(null);
          setDeckSectionMenu(null);
          setDeckSlotMenu(null);
        }}
      >
        {groupedSections.map(({ section, slots: secSlots }, secGroupIdx) => {
          const isCollapsed = collapsedSections.has(section.id);
          const isSecDropTarget = pointerDrag?.hoverSectionId === section.id;
          const canMergeSec = secGroupIdx < groupedSections.length - 1;
          const canDeleteSec = groupedSections.length > 1;

          return (
            <div
              key={section.id}
              data-section-id={section.id}
              className={`section-group ${isSecDropTarget ? "drop-target" : ""}`}
              style={{ "--sec-color": section.color } as React.CSSProperties}
            >
              {/* Draggable Section Header Strip */}
              <div
                className="section-header-strip"
                onPointerDown={(e) => {
                  if (editingSecId === section.id || e.button !== 0) return;
                  beginPointerDrag(e, {
                    kind: "section",
                    sourceId: section.id,
                    sourceSectionId: section.id,
                    badge: "段",
                    label: section.label,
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
                  <button
                    className="icon-btn"
                    style={{ height: 18, minWidth: 18, padding: 0 }}
                    aria-label="Toggle Section"
                    data-tip={isCollapsed ? "展开段落" : "折叠段落"}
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
                      data-tip="双击重命名段落 / 拖动重排段落"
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
                </div>

                <div className="section-header-actions">
                  {onPlaySectionLoop && (
                    <button
                      type="button"
                      className="icon-btn sec-hover-act"
                      style={{ height: 20, minWidth: 20 }}
                      aria-label="Loop Section"
                      data-tip="跳转至本段落播放"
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
                      aria-label="Merge With Next Section"
                      disabled={!canMergeSec}
                      data-tip="与下一段落合并"
                      onClick={(e) => {
                        e.stopPropagation();
                        onMergeSectionWithNext(section.id);
                      }}
                    >
                      <IconGlue size={11.5} />
                    </button>
                  )}
                  {onDeleteSection && (
                    <button
                      type="button"
                      className="icon-btn danger sec-hover-act"
                      style={{ height: 20, minWidth: 20 }}
                      aria-label="Delete Section"
                      disabled={!canDeleteSec}
                      data-tip="删除曲式段落（所属乐句归入相邻段落）"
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
                    aria-label="Add Slot"
                    data-tip="在本段追加空白乐句槽位"
                    onClick={() => onAddSlotInSection(section.id)}
                  >
                    <IconPlus size={12} />
                  </button>
                </div>
              </div>

              {!isCollapsed &&
                secSlots.map((sl) => {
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
                  const globalIdx = orderedSlotIds.indexOf(sl.id);
                  const effectiveSlotLang: LyricLanguage = sl.lyric_language || lyricLanguage;
                  const isLangOverride = Boolean(sl.lyric_language);
                  const isLangOpen = langPopover?.slotId === sl.id;
                  const slotPlaceholder =
                    effectiveSlotLang === "zh"
                      ? "汉字 / 拼音"
                      : effectiveSlotLang === "en"
                        ? "English"
                        : "かな / 漢字";

                  return (
                    <div
                      key={sl.id}
                      data-slot-id={sl.id}
                      className={[
                        "slot-card",
                        isAct ? "active" : "",
                        isEmpty ? "empty-slot" : "",
                        isDragging ? "dragging" : "",
                        isDropOver ? "drop-swap" : "",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                      onPointerDown={(e) => {
                        if (e.button !== 0) return;
                        beginPointerDrag(e, {
                          kind: "slot",
                          sourceId: sl.id,
                          sourceSectionId: section.id,
                          badge: String(sl.index + 1).padStart(2, "0"),
                          label: sl.lyric_text.trim() || "空白槽位",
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
                        onSelectSlot(sl.id, true);
                      }}
                    >
                      {/* Top Row: Drag Grip + Index + Language Badge + Rhythm Dot Matrix + Ratio + Quick Actions */}
                      <div className="slot-card-top">
                        <span
                          className="slot-grip"
                          data-tip="拖动交换槽位歌词（按住 Shift 复制；拖到段落标题可跨段移动）"
                        >
                          <IconGrip size={12} />
                        </span>

                        <span className="slot-index-badge">
                          {String(sl.index + 1).padStart(2, "0")}
                        </span>

                        <button
                          type="button"
                          className={`slot-lang-btn ${isLangOverride ? `override lang-${sl.lyric_language}` : "inherited"} ${isLangOpen ? "open" : ""}`}
                          aria-label="Slot Render Language"
                          data-tip={
                            isLangOverride
                              ? `本句独立演唱语言：${LYRIC_LANGUAGE_LABELS[effectiveSlotLang]}（点击切换或恢复跟随轨道）`
                              : `跟随轨道演唱语言：${LYRIC_LANGUAGE_LABELS[effectiveSlotLang]}（点击为本句单独指定语言）`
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
                          {formatLangShort(effectiveSlotLang)}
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
                            aria-label="Loop Phrase"
                            data-tip="跳转至此句播放"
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
                            aria-label="Clone Slot"
                            data-tip="克隆此句槽位"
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
                              aria-label="Merge Next Slot"
                              data-tip="与下一乐句槽位合并"
                              onClick={(e) => {
                                e.stopPropagation();
                                onMergeSlotWithNext(sl.id);
                              }}
                            >
                              <IconGlue size={11} />
                            </button>
                          )}

                          {slots.length > 1 && (
                            <button
                              className="icon-btn"
                              style={{ height: 20, minWidth: 20, padding: 0 }}
                              aria-label="Remove Slot"
                              data-tip="删除此槽位"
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

                      {/* Phrase Slot Lyric Input */}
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
                                data-tip={hasCand ? "点击切换多音字读音 / 滚轮调连音跨度" : "滚轮调整该字连音音符数"}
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
                                onWheel={(e) => {
                                  if (m.kind === "normal") {
                                    e.preventDefault();
                                    const next = Math.max(
                                      0,
                                      Math.min(8, extraSlur + (e.deltaY < 0 ? 1 : -1))
                                    );
                                    onChangeSlurSpan(sl.id, m.id, next);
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
          );
        })}
      </div>

      {/* Per-Slot Render Language Micro Capsule Popover */}
      {langPopover && activePopoverSlot && (
        <div
          className="slot-lang-popover"
          style={{ left: langPopover.x, top: langPopover.y }}
          role="menu"
          aria-label="Choose Slot Language"
          onMouseDown={(e) => e.stopPropagation()}
        >
          {SLOT_LANG_CHOICES.map((opt) => {
            const isSelected = (activePopoverSlot.lyric_language ?? null) === opt.value;
            const langCls = opt.value ? `lang-${opt.value}` : "";
            return (
              <button
                key={opt.short}
                type="button"
                className={`note-lang-btn ${langCls} ${isSelected ? "active" : ""}`}
                data-tip={
                  opt.value === null
                    ? `跟随轨道语言（${LYRIC_LANGUAGE_LABELS[lyricLanguage]}）`
                    : `将本句设为${opt.label}`
                }
                onClick={(e) => {
                  e.stopPropagation();
                  onChangeSlotLanguage(activePopoverSlot.id, opt.value);
                  setLangPopover(null);
                }}
              >
                {opt.short}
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
                aria-label="Loop Section"
                data-tip="跳转至本段落播放"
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
              aria-label="Rename Section"
              data-tip="重命名曲式段落"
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
              aria-label="Add Slot In Section"
              data-tip="在本段追加空白乐句槽位"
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
                    aria-label="Merge With Next Section"
                    disabled={!canMerge}
                    data-tip="与下一段落合并"
                    onClick={() => {
                      onMergeSectionWithNext(deckSectionMenu.section.id);
                      setDeckSectionMenu(null);
                    }}
                  >
                    <IconGlue size={14} />
                  </button>
                );
              })()}
            {onDeleteSection && (
              <button
                type="button"
                className="icon-btn danger"
                aria-label="Delete Section"
                disabled={groupedSections.length <= 1}
                data-tip="删除曲式段落（所属乐句归入相邻段落）"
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
                    aria-label={`Section Color ${color}`}
                    data-tip="切换段落色标"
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
              aria-label="Loop Slot"
              data-tip="跳转至此句播放"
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
                aria-label="Clear Slot Lyrics"
                disabled={!deckSlotMenu.slot.lyric_text.trim()}
                data-tip="清空本句歌词"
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
              aria-label="Duplicate Slot"
              data-tip="克隆此句槽位"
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
              aria-label="Merge Slot"
              data-tip="与下一槽位合并"
              onClick={() => {
                onMergeSlotWithNext(deckSlotMenu.slot.id);
                setDeckSlotMenu(null);
              }}
            >
              <IconGlue size={14} />
            </button>
            <button
              type="button"
              className="icon-btn danger"
              aria-label="Delete Slot"
              disabled={slots.length <= 1}
              data-tip="删除乐句槽位"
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
          className="drag-ghost-pill"
          style={{ left: pointerDrag.x + 14, top: pointerDrag.y - 18 }}
        >
          <span className="drag-ghost-badge">{pointerDrag.badge}</span>
          <span className="drag-ghost-text">{pointerDrag.label}</span>
          {pointerDrag.kind === "slot" && pointerDrag.hoverSlotId && (
            <span className="drag-ghost-action">
              {pointerDrag.shiftKey ? "复制歌词" : "交换歌词"}
            </span>
          )}
          {pointerDrag.kind === "slot" && pointerDrag.hoverSectionId && (
            <span className="drag-ghost-action">移入该段</span>
          )}
          {pointerDrag.kind === "section" && pointerDrag.hoverSectionId && (
            <span className="drag-ghost-action">重排段落</span>
          )}
        </div>
      )}
    </aside>
  );
};
