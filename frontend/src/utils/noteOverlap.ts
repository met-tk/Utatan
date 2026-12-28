import type { NoteItem } from "../types";

export const MIN_NOTE_TICKS = 30;

/**
 * Floor-based grid quantization: clicking anywhere inside a quantization cell
 * [k * grid, (k + 1) * grid) lands accurately on that cell's start (k * grid).
 */
export function quantizeFloor(tick: number, grid: number): number {
  if (!Number.isFinite(tick)) return 0;
  if (grid <= 0) return Math.max(0, Math.round(tick));
  return Math.max(0, Math.floor(tick / grid) * grid);
}

interface IndexedNote {
  note: NoteItem;
  order: number;
}

function sortForSweep(items: IndexedNote[]): IndexedNote[] {
  return [...items].sort((a, b) => {
    if (a.note.start_pos !== b.note.start_pos) {
      return a.note.start_pos - b.note.start_pos;
    }
    const aHasLyric = (a.note.custom_lyric || a.note.lyric || "").trim().length > 0 ? 1 : 0;
    const bHasLyric = (b.note.custom_lyric || b.note.lyric || "").trim().length > 0 ? 1 : 0;
    if (aHasLyric !== bHasLyric) return aHasLyric - bHasLyric;
    if (a.note.key_number !== b.note.key_number) return a.note.key_number - b.note.key_number;
    if (a.note.length !== b.note.length) return a.note.length - b.note.length;
    return a.order - b.order;
  });
}

function sweepLeftToRight(items: IndexedNote[]): NoteItem[] {
  const ordered = sortForSweep(items);
  const result: NoteItem[] = [];

  for (const { note } of ordered) {
    const start = Math.max(0, Math.round(note.start_pos));
    const len = Math.round(note.length);
    if (len <= 0) continue;

    const current: NoteItem =
      start === note.start_pos && len === note.length
        ? note
        : { ...note, start_pos: start, length: len, original_length: len };

    if (result.length === 0) {
      result.push(current);
      continue;
    }

    const prev = result[result.length - 1];
    const prevEnd = prev.start_pos + prev.length;
    if (prevEnd <= current.start_pos) {
      result.push(current);
      continue;
    }

    // Truncate preceding note's tail to current note's start; drop if shorter than MIN_NOTE_TICKS.
    const trimmedPrevLen = current.start_pos - prev.start_pos;
    if (trimmedPrevLen >= MIN_NOTE_TICKS) {
      result[result.length - 1] = {
        ...prev,
        length: trimmedPrevLen,
        original_length: trimmedPrevLen,
      };
      result.push(current);
    } else {
      result[result.length - 1] = current;
    }
  }

  return result;
}

/**
 * Enforce strict monophonic vocal-track non-overlap invariant:
 * - Output is sorted by start_pos ascending.
 * - For every adjacent pair (a, b): a.start_pos + a.length <= b.start_pos.
 * - Notes in priorityIds take precedence:
 *   - Preceding overlapped notes have their tail trimmed to priority start (removed if < MIN_NOTE_TICKS).
 *   - Completely covered notes are removed.
 *   - Following notes starting inside a priority note have their head trimmed to priority end (removed if < MIN_NOTE_TICKS).
 * - A final left-to-right sweep guarantees zero overlaps even on dirty input.
 */
export function resolveMonophonicOverlap(
  notes: NoteItem[],
  priorityIds?: Set<string>
): NoteItem[] {
  if (notes.length === 0) return [];

  const validIndexed: IndexedNote[] = [];
  for (let i = 0; i < notes.length; i++) {
    const n = notes[i];
    if (!Number.isFinite(n.start_pos) || !Number.isFinite(n.length)) continue;
    const start = Math.max(0, Math.round(n.start_pos));
    const len = Math.round(n.length);
    if (len <= 0) continue;
    const normalized =
      start === n.start_pos && len === n.length
        ? n
        : { ...n, start_pos: start, length: len, original_length: len };
    validIndexed.push({ note: normalized, order: i });
  }

  if (validIndexed.length <= 1) {
    return validIndexed.map((x) => x.note);
  }

  if (!priorityIds || priorityIds.size === 0) {
    return sweepLeftToRight(validIndexed);
  }

  const priorityRaw: IndexedNote[] = [];
  const regularRaw: IndexedNote[] = [];
  for (const item of validIndexed) {
    if (priorityIds.has(item.note.id)) priorityRaw.push(item);
    else regularRaw.push(item);
  }

  if (priorityRaw.length === 0) {
    return sweepLeftToRight(validIndexed);
  }

  // Step 1: Resolve priority notes among themselves first so they form sorted disjoint intervals.
  const resolvedPriority = sweepLeftToRight(priorityRaw);

  // Step 2: Carve all non-priority notes cleanly around every priority note.
  const carvedRegular: IndexedNote[] = [];
  for (const { note, order } of regularRaw) {
    let eStart = note.start_pos;
    let eEnd = note.start_pos + note.length;
    let removed = false;

    for (let i = 0; i < resolvedPriority.length; i++) {
      const p = resolvedPriority[i];
      const pStart = p.start_pos;
      const pEnd = p.start_pos + p.length;

      if (pEnd <= eStart) continue;
      if (pStart >= eEnd) break;

      if (eStart >= pStart && eEnd <= pEnd) {
        // Completely covered by priority note
        removed = true;
        break;
      }

      if (eStart < pStart && eEnd <= pEnd) {
        // Preceding note overlapped at tail -> trim tail to priority start
        eEnd = pStart;
        if (eEnd - eStart < MIN_NOTE_TICKS) {
          removed = true;
        }
        break;
      }

      if (eStart >= pStart && eStart < pEnd && eEnd > pEnd) {
        // Following note starts inside priority note -> trim head to priority end
        eStart = pEnd;
        if (eEnd - eStart < MIN_NOTE_TICKS) {
          removed = true;
          break;
        }
        continue;
      }

      // Existing note strictly spans across priority note (eStart < pStart && eEnd > pEnd)
      if (pStart - eStart >= MIN_NOTE_TICKS) {
        eEnd = pStart;
        break;
      }
      if (eEnd - pEnd >= MIN_NOTE_TICKS) {
        eStart = pEnd;
        continue;
      }
      removed = true;
      break;
    }

    if (removed) continue;
    const finalLen = eEnd - eStart;
    if (finalLen <= 0) continue;

    const updated =
      eStart === note.start_pos && finalLen === note.length
        ? note
        : { ...note, start_pos: eStart, length: finalLen, original_length: finalLen };
    carvedRegular.push({ note: updated, order });
  }

  // Step 3: Sweep remaining non-priority notes first (eliminates any legacy overlaps without touching priority notes),
  // then merge with priority notes and run a final safety sweep to guarantee zero overlaps unconditionally.
  const sweptRegular = sweepLeftToRight(carvedRegular);
  const merged: IndexedNote[] = [
    ...sweptRegular.map((note, idx) => ({ note, order: idx })),
    ...resolvedPriority.map((note, idx) => ({ note, order: sweptRegular.length + idx })),
  ];

  return sweepLeftToRight(merged);
}
