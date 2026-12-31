import type {
  LyricLanguage,
  LyricToken,
  NoteItem,
  PhraseSlot,
  SectionItem,
  SlotAlignmentDetail,
} from "../types";

export interface CreateSlotForRangeInput {
  sections: SectionItem[];
  slots: PhraseSlot[];
  notes: NoteItem[];
  startTick: number;
  endTick: number;
  slotReports?: Record<string, SlotAlignmentDetail>;
  defaultLyricLanguage?: LyricLanguage | null;
  preserveLyrics?: boolean;
}

export interface CreateSlotForRangeResult {
  sections: SectionItem[];
  slots: PhraseSlot[];
  createdSlotId: string;
  reusedExisting: boolean;
}

export interface ClearLyricsResult {
  notes: NoteItem[];
  slots: PhraseSlot[];
  clearedCount: number;
}

const DEFAULT_SECTION_COLOR = "#2DD4BF";
const MIN_SLOT_SPAN = 120;

function makeId(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
}

function sortNotesByStart(notes: NoteItem[]): NoteItem[] {
  return [...notes].sort((a, b) => a.start_pos - b.start_pos || a.key_number - b.key_number);
}

function isFilledNote(n: NoteItem): boolean {
  return (
    !n.is_skipped &&
    (Boolean((n.lyric || "").trim()) || Boolean((n.custom_lyric || "").trim()) || n.is_slur)
  );
}

function isAsciiWordChar(ch: string): boolean {
  return /[A-Za-z0-9']/.test(ch);
}

function joinLyricParts(parts: string[]): string {
  let out = "";
  for (const raw of parts) {
    const part = raw.trim();
    if (!part) continue;
    if (out.length === 0) {
      out = part;
      continue;
    }
    const prev = out[out.length - 1];
    const curr = part[0];
    const needSpace =
      isAsciiWordChar(prev) ||
      isAsciiWordChar(curr) ||
      prev === "]" ||
      prev === ")" ||
      curr === "[" ||
      curr === "(";
    out += needSpace ? ` ${part}` : part;
  }
  return out;
}

function getReadingOverrideForToken(slot: PhraseSlot, tokenId: string): string | undefined {
  if (tokenId in slot.reading_overrides) return slot.reading_overrides[tokenId];
  const prefix = `${slot.id}_`;
  if (tokenId.startsWith(prefix)) {
    const baseId = tokenId.slice(prefix.length);
    if (baseId in slot.reading_overrides) return slot.reading_overrides[baseId];
  }
  return undefined;
}

function resolveSlotIdForNote(note: NoteItem, orderedSlots: PhraseSlot[]): string | null {
  if (note.slot_id && orderedSlots.some((s) => s.id === note.slot_id)) {
    return note.slot_id;
  }
  for (const sl of orderedSlots) {
    if (
      (sl.start_tick <= note.start_pos && note.start_pos < sl.end_tick) ||
      (sl.start_tick === sl.end_tick && note.start_pos === sl.start_tick)
    ) {
      return sl.id;
    }
  }
  for (const sl of orderedSlots) {
    if (sl.start_tick <= note.start_pos && note.start_pos <= sl.end_tick) {
      return sl.id;
    }
  }
  return null;
}

function clearNoteLyricFields(n: NoteItem): NoteItem {
  return {
    ...n,
    lyric: "",
    phoneme: null,
    custom_lyric: null,
    custom_phoneme: null,
    is_slur: false,
    is_skipped: false,
    locked: false,
    token_id: null,
    mora_id: null,
    surface: null,
    reading_candidates: [],
  };
}

function isProtectedNote(n: NoteItem): boolean {
  return n.locked || n.custom_lyric !== null;
}

function buildReconstructedText(
  slot: PhraseSlot,
  orderedFlowNotes: NoteItem[],
  allSlotFlowTokenCounts: Map<string, number>,
  clearedNoteIds: Set<string>,
  tokenById: Map<string, LyricToken>,
  forceSkipTokenIds?: Set<string>
): string {
  let lastFilledIdx = -1;
  for (let i = 0; i < orderedFlowNotes.length; i++) {
    const n = orderedFlowNotes[i];
    if (
      !clearedNoteIds.has(n.id) &&
      !isProtectedNote(n) &&
      !n.is_skipped &&
      (n.is_slur || Boolean((n.lyric || "").trim()))
    ) {
      lastFilledIdx = i;
    }
  }
  if (lastFilledIdx < 0) return "";

  // Track how many kept notes appear per token in orderedFlowNotes
  const keptCountByToken = new Map<string, number>();
  for (const n of orderedFlowNotes) {
    if (
      !n.token_id ||
      clearedNoteIds.has(n.id) ||
      n.is_skipped ||
      (!n.is_slur && !(n.lyric || "").trim())
    ) {
      continue;
    }
    keptCountByToken.set(n.token_id, (keptCountByToken.get(n.token_id) ?? 0) + 1);
  }

  const parts: string[] = [];
  let i = 0;
  while (i <= lastFilledIdx) {
    const n = orderedFlowNotes[i];
    if (clearedNoteIds.has(n.id) || n.is_skipped || (!n.is_slur && !(n.lyric || "").trim())) {
      parts.push("/");
      i++;
      continue;
    }
    if (n.is_slur) {
      parts.push(isProtectedNote(n) ? "/" : "-");
      i++;
      continue;
    }

    const tid = n.token_id;
    const tok = tid ? tokenById.get(tid) : undefined;
    if (tid && tok && !(forceSkipTokenIds && forceSkipTokenIds.has(tid))) {
      // Find contiguous run of notes sharing this token_id inside orderedFlowNotes
      let runEnd = i;
      let runAllKept = true;
      let trailingSlurs = 0;
      let sawBaseAfterSlur = false;
      while (runEnd + 1 < orderedFlowNotes.length && orderedFlowNotes[runEnd + 1].token_id === tid) {
        const nextNote = orderedFlowNotes[runEnd + 1];
        if (
          clearedNoteIds.has(nextNote.id) ||
          nextNote.is_skipped ||
          (!nextNote.is_slur && !(nextNote.lyric || "").trim())
        ) {
          runAllKept = false;
          break;
        }
        runEnd++;
      }

      const expectedTotal = allSlotFlowTokenCounts.get(tid) ?? 0;
      const keptTotal = keptCountByToken.get(tid) ?? 0;
      const hasOverride = getReadingOverrideForToken(slot, tid) !== undefined;
      const rawSlice =
        tok.char_start >= 0 &&
        tok.char_end > tok.char_start &&
        tok.char_end <= slot.lyric_text.length
          ? slot.lyric_text.slice(tok.char_start, tok.char_end).trim()
          : "";

      if (runAllKept && !hasOverride && rawSlice && expectedTotal > 0 && keptTotal === expectedTotal) {
        // Count trailing non-protected slur notes (stretched slur tails) at the end of the token run
        let scan = runEnd;
        while (scan > i && orderedFlowNotes[scan].is_slur && !isProtectedNote(orderedFlowNotes[scan])) {
          trailingSlurs++;
          scan--;
        }
        for (let k = i; k <= scan; k++) {
          if (orderedFlowNotes[k].is_slur && !isProtectedNote(orderedFlowNotes[k])) {
            sawBaseAfterSlur = true;
            break;
          }
        }
        if (!sawBaseAfterSlur) {
          parts.push(rawSlice);
          for (let s = 0; s < trailingSlurs; s++) {
            parts.push("-");
          }
          i = runEnd + 1;
          continue;
        }
      }
    }

    if (isProtectedNote(n)) {
      parts.push("/");
      i++;
      continue;
    }

    parts.push((n.lyric || "").trim());
    i++;
  }

  return joinLyricParts(parts);
}

function buildTokenLookup(slotReport?: SlotAlignmentDetail): Map<string, LyricToken> {
  const tokenById = new Map<string, LyricToken>();
  if (slotReport?.tokens) {
    for (const tok of slotReport.tokens) {
      tokenById.set(tok.id, tok);
    }
  }
  return tokenById;
}

function countFlowTokens(flowNotes: NoteItem[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const n of flowNotes) {
    if (!n.token_id || n.is_skipped || (!n.is_slur && !(n.lyric || "").trim())) continue;
    counts.set(n.token_id, (counts.get(n.token_id) ?? 0) + 1);
  }
  return counts;
}

/**
 * Rebuild a PhraseSlot's lyric_text after clearing a subset of its notes.
 * Trailing cleared notes truncate cleanly; leading/middle cleared notes emit "/" placeholders
 * so subsequent notes keep their exact alignment.
 */
export function reconstructSlotLyricFromNotes(
  slot: PhraseSlot,
  slotNotes: NoteItem[],
  clearedNoteIds: Set<string>,
  slotReport?: SlotAlignmentDetail
): { lyricText: string; slurSpans: Record<string, number>; readingOverrides: Record<string, string> } {
  const ordered = sortNotesByStart(slotNotes);
  const tokenById = buildTokenLookup(slotReport);
  const allTokenCounts = countFlowTokens(ordered);

  const lyricText = buildReconstructedText(
    slot,
    ordered,
    allTokenCounts,
    clearedNoteIds,
    tokenById
  );

  return { lyricText, slurSpans: {}, readingOverrides: {} };
}

/**
 * Extract lyric_text for a contiguous sub-range of a slot's notes (e.g. when carving out
 * a new lyric block inside a larger slot) without emitting leading "/" for dropped earlier notes.
 */
function extractSubRangeText(
  slot: PhraseSlot,
  allSlotNotes: NoteItem[],
  keepNoteIds: Set<string>,
  slotReport?: SlotAlignmentDetail
): string {
  const ordered = sortNotesByStart(allSlotNotes);
  const keptNotes = ordered.filter((n) => keepNoteIds.has(n.id));
  const tokenById = buildTokenLookup(slotReport);
  const allTokenCounts = countFlowTokens(ordered);

  return buildReconstructedText(
    slot,
    keptNotes,
    allTokenCounts,
    new Set<string>(),
    tokenById
  );
}

/**
 * Clear lyrics on all selected notes and update only the PhraseSlots affected by the selection.
 */
export function clearLyricsForSelectedNotes(
  notes: NoteItem[],
  slots: PhraseSlot[],
  selectedNoteIds: Set<string>,
  slotReports?: Record<string, SlotAlignmentDetail>
): ClearLyricsResult {
  if (selectedNoteIds.size === 0) {
    return { notes, slots, clearedCount: 0 };
  }

  const orderedSlots = [...slots].sort((a, b) => a.start_tick - b.start_tick || a.index - b.index);
  const slotNotesMap = new Map<string, NoteItem[]>();
  const affectedSlotIds = new Set<string>();

  for (const n of notes) {
    const sid = resolveSlotIdForNote(n, orderedSlots);
    if (!sid) continue;
    let bucket = slotNotesMap.get(sid);
    if (!bucket) {
      bucket = [];
      slotNotesMap.set(sid, bucket);
    }
    bucket.push(n);
    if (selectedNoteIds.has(n.id)) {
      affectedSlotIds.add(sid);
    }
  }

  let clearedCount = 0;
  const nextNotes = notes.map((n) => {
    if (!selectedNoteIds.has(n.id)) return n;
    const hadContent =
      Boolean((n.lyric || "").trim()) ||
      n.custom_lyric !== null ||
      n.custom_phoneme !== null ||
      n.is_slur ||
      n.is_skipped;
    if (hadContent) clearedCount++;
    return clearNoteLyricFields(n);
  });

  const nextSlots = slots.map((sl) => {
    if (!affectedSlotIds.has(sl.id)) return sl;
    const bucket = slotNotesMap.get(sl.id) ?? [];
    const rebuilt = reconstructSlotLyricFromNotes(
      sl,
      bucket,
      selectedNoteIds,
      slotReports?.[sl.id]
    );
    return {
      ...sl,
      lyric_text: rebuilt.lyricText,
      slur_spans: rebuilt.slurSpans,
      reading_overrides: rebuilt.readingOverrides,
    };
  });

  return { notes: nextNotes, slots: nextSlots, clearedCount };
}

/**
 * Clear all lyrics, overrides, and locks inside a single PhraseSlot.
 */
export function clearSingleSlotLyrics(
  notes: NoteItem[],
  slots: PhraseSlot[],
  slotId: string
): { notes: NoteItem[]; slots: PhraseSlot[] } {
  const orderedSlots = [...slots].sort((a, b) => a.start_tick - b.start_tick || a.index - b.index);
  const nextSlots = slots.map((sl) =>
    sl.id === slotId
      ? { ...sl, lyric_text: "", slur_spans: {}, reading_overrides: {} }
      : sl
  );
  const nextNotes = notes.map((n) => {
    const sid = resolveSlotIdForNote(n, orderedSlots);
    return sid === slotId ? clearNoteLyricFields(n) : n;
  });
  return { notes: nextNotes, slots: nextSlots };
}

function buildGroupedRangeLyric(
  selStart: number,
  selEnd: number,
  notes: NoteItem[],
  orderedSlots: PhraseSlot[],
  slotReports?: Record<string, SlotAlignmentDetail>
): { lyricText: string; lyricLanguage: LyricLanguage | null; contributingSlots: PhraseSlot[] } {
  const insideNotes = sortNotesByStart(
    notes.filter((n) => n.start_pos >= selStart && n.start_pos < selEnd)
  );
  // Match aligner.py in-place semantics: every note occupies its positional mora slot
  const flowNotes = insideNotes;
  const insideFlowIds = new Set(flowNotes.map((n) => n.id));
  const insideAllIds = new Set(insideNotes.map((n) => n.id));

  let lastFilledIdx = -1;
  for (let i = 0; i < flowNotes.length; i++) {
    const n = flowNotes[i];
    if (
      !isProtectedNote(n) &&
      !n.is_skipped &&
      (n.is_slur || Boolean((n.lyric || "").trim()))
    ) {
      lastFilledIdx = i;
    }
  }

  const slotById = new Map<string, PhraseSlot>();
  for (const sl of orderedSlots) slotById.set(sl.id, sl);

  // Determine exact token -> all positional note IDs within each source slot
  const slotFlowNotesById = new Map<string, NoteItem[]>();
  for (const n of notes) {
    const sid = resolveSlotIdForNote(n, orderedSlots);
    if (!sid) continue;
    let bucket = slotFlowNotesById.get(sid);
    if (!bucket) {
      bucket = [];
      slotFlowNotesById.set(sid, bucket);
    }
    bucket.push(n);
  }

  const contributingSlotSet = new Set<string>();
  const contributingSlots: PhraseSlot[] = [];
  const tokenBySlotAndId = new Map<string, Map<string, LyricToken>>();
  const tokenCountBySlotAndId = new Map<string, Map<string, number>>();
  const tokenInsideCountBySlotAndId = new Map<string, Map<string, number>>();

  for (const n of flowNotes) {
    const sid = resolveSlotIdForNote(n, orderedSlots);
    if (!sid) continue;
    const sl = slotById.get(sid);
    if (!sl) continue;
    if (!contributingSlotSet.has(sid)) {
      contributingSlotSet.add(sid);
      contributingSlots.push(sl);
      tokenBySlotAndId.set(sid, buildTokenLookup(slotReports?.[sid]));
      const allSlotFlow = slotFlowNotesById.get(sid) ?? [];
      tokenCountBySlotAndId.set(sid, countFlowTokens(allSlotFlow));
      tokenInsideCountBySlotAndId.set(
        sid,
        countFlowTokens(allSlotFlow.filter((x) => insideFlowIds.has(x.id)))
      );
    }
  }

  // Inherit uniform explicit lyric_language from contributing slots
  const nonNullLangs = new Set<LyricLanguage>();
  let sawNullLang = false;
  for (const sl of contributingSlots) {
    if (sl.lyric_language) nonNullLangs.add(sl.lyric_language);
    else sawNullLang = true;
  }
  const lyricLanguage: LyricLanguage | null =
    !sawNullLang && nonNullLangs.size === 1 ? [...nonNullLangs][0] : null;

  if (lastFilledIdx < 0) {
    return { lyricText: "", lyricLanguage, contributingSlots };
  }

  const parts: string[] = [];
  let i = 0;
  while (i <= lastFilledIdx) {
    const n = flowNotes[i];
    if (n.is_skipped || (!n.is_slur && !(n.lyric || "").trim())) {
      parts.push("/");
      i++;
      continue;
    }
    if (n.is_slur) {
      parts.push(isProtectedNote(n) ? "/" : "-");
      i++;
      continue;
    }

    const sid = resolveSlotIdForNote(n, orderedSlots);
    const sl = sid ? slotById.get(sid) : undefined;
    const tid = n.token_id;
    const report = sid ? slotReports?.[sid] : undefined;
    const tok = sid && tid ? tokenBySlotAndId.get(sid)?.get(tid) : undefined;

    if (sid && sl && tid && tok) {
      // Check mora_to_note_ids coverage first when provided, plus all flow notes sharing this token_id
      let allTokenNotesInside = true;
      if (report?.mora_to_note_ids && tok.mora_ids.length > 0) {
        let sawMapped = false;
        for (const mid of tok.mora_ids) {
          const mappedIds = report.mora_to_note_ids[mid] ?? [];
          for (const mappedId of mappedIds) {
            sawMapped = true;
            if (!insideAllIds.has(mappedId)) {
              allTokenNotesInside = false;
              break;
            }
          }
          if (!allTokenNotesInside) break;
        }
        if (!sawMapped) {
          const expectedTotal = tokenCountBySlotAndId.get(sid)?.get(tid) ?? 0;
          const insideTotal = tokenInsideCountBySlotAndId.get(sid)?.get(tid) ?? 0;
          allTokenNotesInside = expectedTotal > 0 && insideTotal === expectedTotal;
        }
      } else {
        const expectedTotal = tokenCountBySlotAndId.get(sid)?.get(tid) ?? 0;
        const insideTotal = tokenInsideCountBySlotAndId.get(sid)?.get(tid) ?? 0;
        allTokenNotesInside = expectedTotal > 0 && insideTotal === expectedTotal;
      }

      // Contiguous run inside flowNotes sharing same (sid, tid)
      let runEnd = i;
      while (
        runEnd + 1 < flowNotes.length &&
        resolveSlotIdForNote(flowNotes[runEnd + 1], orderedSlots) === sid &&
        flowNotes[runEnd + 1].token_id === tid
      ) {
        const nxt = flowNotes[runEnd + 1];
        if (nxt.is_skipped || (!nxt.is_slur && !(nxt.lyric || "").trim())) {
          allTokenNotesInside = false;
          break;
        }
        runEnd++;
      }

      const rawSlice =
        tok.char_start >= 0 &&
        tok.char_end > tok.char_start &&
        tok.char_end <= sl.lyric_text.length
          ? sl.lyric_text.slice(tok.char_start, tok.char_end).trim()
          : "";
      const hasOverride = getReadingOverrideForToken(sl, tid) !== undefined;

      if (allTokenNotesInside && !hasOverride && rawSlice) {
        let trailingSlurs = 0;
        let scan = runEnd;
        while (scan > i && flowNotes[scan].is_slur && !isProtectedNote(flowNotes[scan])) {
          trailingSlurs++;
          scan--;
        }
        let sawBaseAfterSlur = false;
        for (let k = i; k <= scan; k++) {
          if (flowNotes[k].is_slur && !isProtectedNote(flowNotes[k])) {
            sawBaseAfterSlur = true;
            break;
          }
        }
        if (!sawBaseAfterSlur) {
          parts.push(rawSlice);
          for (let s = 0; s < trailingSlurs; s++) {
            parts.push("-");
          }
          i = runEnd + 1;
          continue;
        }
      }
    }

    if (isProtectedNote(n)) {
      parts.push("/");
      i++;
      continue;
    }

    parts.push((n.lyric || "").trim());
    i++;
  }

  return { lyricText: joinLyricParts(parts), lyricLanguage, contributingSlots };
}

/**
 * Create a new PhraseSlot spanning [startTick, endTick].
 * When preserveLyrics is false (default), creates an empty lyric block.
 * When preserveLyrics is true, reconstructs and retains existing lyrics for flow notes in range.
 * Overlapping slots are cleanly trimmed or split without losing lyrics on notes outside the range.
 */
export function createSlotForRange(input: CreateSlotForRangeInput): CreateSlotForRangeResult {
  const preserveLyrics = Boolean(input.preserveLyrics);
  const selStart = Math.max(0, Math.round(input.startTick));
  const selEnd = Math.max(selStart + MIN_SLOT_SPAN, Math.round(input.endTick));

  // Ensure target section exists and covers [selStart, selEnd]
  const sortedSections = [...input.sections].sort(
    (a, b) => a.start_tick - b.start_tick || a.index - b.index
  );
  let nextSections: SectionItem[];
  let targetSectionId: string;

  if (sortedSections.length === 0) {
    targetSectionId = makeId("sec");
    nextSections = [
      {
        id: targetSectionId,
        index: 0,
        label: "I",
        color: DEFAULT_SECTION_COLOR,
        start_tick: selStart,
        end_tick: selEnd,
      },
    ];
  } else {
    const covering = sortedSections.find((s) => s.start_tick <= selStart && selStart <= s.end_tick);
    let chosen = covering;
    if (!chosen) {
      let nearest = sortedSections[0];
      for (const s of sortedSections) {
        if (s.start_tick <= selStart) nearest = s;
      }
      chosen = nearest;
    }
    targetSectionId = chosen.id;
    nextSections = sortedSections.map((s) =>
      s.id === targetSectionId
        ? {
            ...s,
            start_tick: Math.min(s.start_tick, selStart),
            end_tick: Math.max(s.end_tick, selEnd),
          }
        : s
    );
  }

  const orderedSlots = [...input.slots].sort(
    (a, b) => a.start_tick - b.start_tick || a.index - b.index
  );

  // Build map from slot id -> assigned notes
  const slotNotesMap = new Map<string, NoteItem[]>();
  for (const n of input.notes) {
    const sid = resolveSlotIdForNote(n, orderedSlots);
    if (!sid) continue;
    let bucket = slotNotesMap.get(sid);
    if (!bucket) {
      bucket = [];
      slotNotesMap.set(sid, bucket);
    }
    bucket.push(n);
  }

  // Reuse an existing matching slot (empty when !preserveLyrics, or filled when preserveLyrics)
  const overlapping = orderedSlots.filter((sl) => sl.end_tick > selStart && sl.start_tick < selEnd);
  if (overlapping.length === 1) {
    const candidate = overlapping[0];
    const hasCandText = Boolean(candidate.lyric_text.trim());
    const canReuse = preserveLyrics ? hasCandText : !hasCandText;
    if (canReuse) {
      const candNotes = slotNotesMap.get(candidate.id) ?? [];
      const insideCount = candNotes.filter(
        (n) => n.start_pos >= selStart && n.start_pos < selEnd
      ).length;
      const exactMatch =
        candNotes.length === 0
          ? candidate.start_tick === selStart && candidate.end_tick === selEnd
          : insideCount > 0 && insideCount === candNotes.length;
      if (exactMatch) {
        const updatedSlots = orderedSlots
          .map((sl) =>
            sl.id === candidate.id
              ? { ...sl, start_tick: selStart, end_tick: selEnd }
              : sl
          )
          .sort((a, b) => a.start_tick - b.start_tick || a.index - b.index)
          .map((sl, idx) => ({ ...sl, index: idx }));
        return {
          sections: nextSections,
          slots: updatedSlots,
          createdSlotId: candidate.id,
          reusedExisting: true,
        };
      }
    }
  }

  // Reconstruct grouped lyric BEFORE trimming/splitting old slots
  const preserved = preserveLyrics
    ? buildGroupedRangeLyric(selStart, selEnd, input.notes, orderedSlots, input.slotReports)
    : null;

  const nextSlotsRaw: PhraseSlot[] = [];

  for (const sl of orderedSlots) {
    const overlaps = sl.end_tick > selStart && sl.start_tick < selEnd;
    if (!overlaps) {
      nextSlotsRaw.push(sl);
      continue;
    }

    const slNotes = sortNotesByStart(slotNotesMap.get(sl.id) ?? []);
    const beforeNotes = slNotes.filter((n) => n.start_pos < selStart);
    const insideNotes = slNotes.filter((n) => n.start_pos >= selStart && n.start_pos < selEnd);
    const afterNotes = slNotes.filter((n) => n.start_pos >= selEnd);
    const hasText = sl.lyric_text.trim().length > 0;
    const report = input.slotReports?.[sl.id];

    const surrounds = sl.start_tick < selStart && sl.end_tick > selEnd;
    const overlapsLeft = sl.start_tick < selStart && sl.end_tick <= selEnd;
    const overlapsRight = sl.start_tick >= selStart && sl.end_tick > selEnd;

    if (surrounds) {
      const keepLeft =
        beforeNotes.length > 0 ||
        (beforeNotes.length === 0 &&
          afterNotes.length === 0 &&
          hasText &&
          selStart - sl.start_tick >= MIN_SLOT_SPAN);
      if (keepLeft) {
        const laterHasFilled = [...insideNotes, ...afterNotes].some(isFilledNote);
        if (beforeNotes.length > 0 && laterHasFilled) {
          const beforeIds = new Set(beforeNotes.map((n) => n.id));
          nextSlotsRaw.push({
            ...sl,
            end_tick: selStart,
            lyric_text: extractSubRangeText(sl, slNotes, beforeIds, report),
            slur_spans: {},
            reading_overrides: {},
          });
        } else {
          nextSlotsRaw.push({ ...sl, end_tick: selStart });
        }
      }

      const keepRight =
        afterNotes.length > 0 ||
        (beforeNotes.length === 0 &&
          afterNotes.length === 0 &&
          hasText &&
          sl.end_tick - selEnd >= MIN_SLOT_SPAN);
      if (keepRight) {
        const rightText =
          afterNotes.length > 0
            ? extractSubRangeText(sl, slNotes, new Set(afterNotes.map((n) => n.id)), report)
            : "";
        nextSlotsRaw.push({
          id: makeId("slot"),
          section_id: sl.section_id,
          index: sl.index + 1,
          start_tick: selEnd,
          end_tick: sl.end_tick,
          lyric_text: rightText,
          lyric_language: sl.lyric_language ?? null,
          slur_spans: {},
          reading_overrides: {},
        });
      }
      continue;
    }

    if (overlapsLeft) {
      const keepLeft = beforeNotes.length > 0 || (hasText && selStart - sl.start_tick >= MIN_SLOT_SPAN);
      if (keepLeft) {
        if (beforeNotes.length > 0 && insideNotes.some(isFilledNote)) {
          nextSlotsRaw.push({
            ...sl,
            end_tick: selStart,
            lyric_text: extractSubRangeText(
              sl,
              slNotes,
              new Set(beforeNotes.map((n) => n.id)),
              report
            ),
            slur_spans: {},
            reading_overrides: {},
          });
        } else {
          nextSlotsRaw.push({ ...sl, end_tick: selStart });
        }
      }
      continue;
    }

    if (overlapsRight) {
      const keepRight = afterNotes.length > 0 || (hasText && sl.end_tick - selEnd >= MIN_SLOT_SPAN);
      if (keepRight) {
        if (afterNotes.length > 0 && insideNotes.length > 0 && hasText) {
          nextSlotsRaw.push({
            ...sl,
            start_tick: selEnd,
            lyric_text: extractSubRangeText(
              sl,
              slNotes,
              new Set(afterNotes.map((n) => n.id)),
              report
            ),
            slur_spans: {},
            reading_overrides: {},
          });
        } else {
          nextSlotsRaw.push({ ...sl, start_tick: selEnd });
        }
      }
    }
    // Fully enclosed slots (sl.start_tick >= selStart && sl.end_tick <= selEnd) are replaced by the new slot.
  }

  const createdSlotId = makeId("slot");
  const newSlot: PhraseSlot = {
    id: createdSlotId,
    section_id: targetSectionId,
    index: nextSlotsRaw.length,
    start_tick: selStart,
    end_tick: selEnd,
    lyric_text: preserved ? preserved.lyricText : "",
    lyric_language: preserved
      ? (preserved.lyricLanguage ?? input.defaultLyricLanguage ?? null)
      : (input.defaultLyricLanguage ?? null),
    slur_spans: {},
    reading_overrides: {},
  };

  nextSlotsRaw.push(newSlot);
  const finalSlots = nextSlotsRaw
    .sort((a, b) => a.start_tick - b.start_tick || a.index - b.index)
    .map((sl, idx) => ({ ...sl, index: idx }));

  return {
    sections: nextSections,
    slots: finalSlots,
    createdSlotId,
    reusedExisting: false,
  };
}

/**
 * Regroup notes inside [startTick, endTick] into a standalone PhraseSlot while preserving
 * their existing lyrics and adapting (splitting/trimming/absorbing) overlapped old slots.
 */
export function regroupNotesIntoSlot(input: CreateSlotForRangeInput): CreateSlotForRangeResult {
  return createSlotForRange({ ...input, preserveLyrics: true });
}

/**
 * Extend selected notes cleanly to eliminate gaps up to the next track note's start
 * (never shrinking existing durations and never causing overlaps).
 */
export function applyLegatoToSelectedNotes(
  notes: NoteItem[],
  selectedNoteIds: Set<string>,
  minTicks = 30
): NoteItem[] {
  if (selectedNoteIds.size === 0 || notes.length < 2) return notes;

  const sorted = sortNotesByStart(notes);
  const selectedIndices: number[] = [];
  for (let i = 0; i < sorted.length; i++) {
    if (selectedNoteIds.has(sorted[i].id)) selectedIndices.push(i);
  }
  if (selectedIndices.length === 0) return notes;

  const extendCount = selectedIndices.length >= 2 ? selectedIndices.length - 1 : 1;
  const newLengthById = new Map<string, number>();

  for (let k = 0; k < extendCount; k++) {
    const idx = selectedIndices[k];
    const nextNote = sorted[idx + 1];
    if (!nextNote) continue;
    const curr = sorted[idx];
    const targetLen = Math.max(minTicks, nextNote.start_pos - curr.start_pos);
    if (targetLen > curr.length) {
      newLengthById.set(curr.id, targetLen);
    }
  }

  if (newLengthById.size === 0) return notes;

  return notes.map((n) => {
    const nextLen = newLengthById.get(n.id);
    if (nextLen === undefined) return n;
    return { ...n, length: nextLen, original_length: nextLen };
  });
}

/**
 * Convert selected notes into explicit slur/sustain notes ("-").
 */
export function setNotesAsSlur(
  notes: NoteItem[],
  selectedNoteIds: Set<string>,
  slurSymbol = "-"
): NoteItem[] {
  if (selectedNoteIds.size === 0) return notes;
  return notes.map((n) =>
    selectedNoteIds.has(n.id)
      ? {
          ...n,
          custom_lyric: slurSymbol,
          lyric: slurSymbol,
          is_slur: true,
          is_skipped: false,
          custom_phoneme: null,
          phoneme: null,
        }
      : n
  );
}
