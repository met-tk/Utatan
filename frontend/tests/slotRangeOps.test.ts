import assert from "node:assert/strict";
import test from "node:test";
import type {
  LyricToken,
  NoteItem,
  PhraseSlot,
  SectionItem,
  SlotAlignmentDetail,
} from "../src/types.ts";
import {
  applyLegatoToSelectedNotes,
  clearLyricsForSelectedNotes,
  clearSingleSlotLyrics,
  createSlotForRange,
  regroupNotesIntoSlot,
  setNotesAsSlur,
} from "../src/utils/slotRangeOps.ts";

function makeNote(
  id: string,
  start_pos: number,
  length: number,
  overrides: Partial<NoteItem> = {}
): NoteItem {
  return {
    id,
    start_pos,
    length,
    key_number: 60,
    velocity: 88,
    lyric: "",
    phoneme: null,
    custom_lyric: null,
    custom_phoneme: null,
    lyric_language: null,
    is_slur: false,
    is_sokuon_trimmed: false,
    is_skipped: false,
    locked: false,
    slot_id: null,
    token_id: null,
    mora_id: null,
    surface: null,
    reading_candidates: [],
    source_track_index: null,
    source_part_index: null,
    source_note_index: null,
    original_length: length,
    ...overrides,
  };
}

function makeSlot(
  id: string,
  start_tick: number,
  end_tick: number,
  lyric_text = "",
  overrides: Partial<PhraseSlot> = {}
): PhraseSlot {
  return {
    id,
    section_id: "sec_1",
    index: 0,
    start_tick,
    end_tick,
    lyric_text,
    lyric_language: null,
    slur_spans: {},
    reading_overrides: {},
    ...overrides,
  };
}

function makeSection(
  id: string,
  start_tick: number,
  end_tick: number,
  index = 0,
  label = "I"
): SectionItem {
  return { id, index, label, color: "#2DD4BF", start_tick, end_tick };
}

function makeToken(
  id: string,
  surface: string,
  char_start: number,
  char_end: number
): LyricToken {
  return {
    id,
    surface,
    reading: surface,
    candidates: [surface],
    pos: "名詞",
    is_particle: false,
    char_start,
    char_end,
    line_index: 0,
    mora_ids: [],
  };
}

test("createSlotForRange creates Section I and slot for orphan notes", () => {
  const notes = [makeNote("n1", 480, 240), makeNote("n2", 720, 240)];
  const res = createSlotForRange({
    sections: [],
    slots: [],
    notes,
    startTick: 480,
    endTick: 960,
    defaultLyricLanguage: "ja",
  });
  assert.equal(res.reusedExisting, false);
  assert.equal(res.sections.length, 1);
  assert.equal(res.sections[0].label, "I");
  assert.equal(res.sections[0].start_tick, 480);
  assert.equal(res.sections[0].end_tick, 960);
  assert.equal(res.slots.length, 1);
  assert.equal(res.slots[0].id, res.createdSlotId);
  assert.equal(res.slots[0].start_tick, 480);
  assert.equal(res.slots[0].end_tick, 960);
  assert.equal(res.slots[0].lyric_text, "");
  assert.equal(res.slots[0].lyric_language, "ja");
});

test("createSlotForRange trims old slot cleanly when carving trailing unfilled notes", () => {
  const sec = makeSection("sec_1", 0, 2400);
  const sl = makeSlot("sl_1", 0, 2400, "さくら", {
    slur_spans: { m1: 1 },
    reading_overrides: { t1: "さくら" },
  });
  const notes = [
    makeNote("n1", 0, 240, { slot_id: "sl_1", lyric: "さ" }),
    makeNote("n2", 240, 240, { slot_id: "sl_1", lyric: "く" }),
    makeNote("n3", 480, 240, { slot_id: "sl_1", lyric: "ら" }),
    makeNote("n4", 1200, 240, { slot_id: "sl_1", lyric: "" }),
    makeNote("n5", 1440, 240, { slot_id: "sl_1", lyric: "" }),
  ];

  const res = createSlotForRange({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 1200,
    endTick: 1680,
  });

  assert.equal(res.reusedExisting, false);
  assert.equal(res.slots.length, 2);
  assert.equal(res.slots[0].id, "sl_1");
  assert.equal(res.slots[0].end_tick, 1200);
  assert.equal(res.slots[0].lyric_text, "さくら");
  assert.deepEqual(res.slots[0].slur_spans, { m1: 1 });
  assert.equal(res.slots[1].id, res.createdSlotId);
  assert.equal(res.slots[1].start_tick, 1200);
  assert.equal(res.slots[1].end_tick, 1680);
  assert.equal(res.slots[1].lyric_text, "");
});

test("createSlotForRange splits surrounding filled slot without losing left or right lyrics", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const sl = makeSlot("sl_1", 0, 1680, "あいうえおかき");
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "あ" }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "い" }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "う" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "え" }),
    makeNote("n4", 960, 240, { slot_id: "sl_1", lyric: "お" }),
    makeNote("n5", 1200, 240, { slot_id: "sl_1", lyric: "か" }),
    makeNote("n6", 1440, 240, { slot_id: "sl_1", lyric: "き" }),
  ];

  const res = createSlotForRange({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 480,
    endTick: 960,
  });

  assert.equal(res.reusedExisting, false);
  assert.equal(res.slots.length, 3);
  assert.equal(res.slots[0].lyric_text, "あい");
  assert.equal(res.slots[0].end_tick, 480);
  assert.equal(res.slots[1].id, res.createdSlotId);
  assert.equal(res.slots[1].start_tick, 480);
  assert.equal(res.slots[1].end_tick, 960);
  assert.equal(res.slots[1].lyric_text, "");
  assert.equal(res.slots[2].start_tick, 960);
  assert.equal(res.slots[2].end_tick, 1680);
  assert.equal(res.slots[2].lyric_text, "おかき");
});

test("createSlotForRange reuses existing empty slot matching exact note set", () => {
  const sec = makeSection("sec_1", 0, 1200);
  const sl = makeSlot("sl_empty", 240, 1200, "   ");
  const notes = [
    makeNote("n1", 480, 240, { slot_id: "sl_empty" }),
    makeNote("n2", 720, 240, { slot_id: "sl_empty" }),
  ];

  const res = createSlotForRange({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 480,
    endTick: 960,
  });

  assert.equal(res.reusedExisting, true);
  assert.equal(res.slots.length, 1);
  assert.equal(res.createdSlotId, "sl_empty");
  assert.equal(res.slots[0].start_tick, 480);
  assert.equal(res.slots[0].end_tick, 960);
});

test("clearLyricsForSelectedNotes clears entire slot and resets custom overrides & locks", () => {
  const sl = makeSlot("sl_1", 0, 960, "あい", {
    slur_spans: { m1: 1 },
    reading_overrides: { t1: "あい" },
  });
  const notes = [
    makeNote("n1", 0, 240, {
      slot_id: "sl_1",
      lyric: "あ",
      custom_lyric: "あ",
      custom_phoneme: "a",
      locked: true,
    }),
    makeNote("n2", 240, 240, { slot_id: "sl_1", lyric: "い" }),
  ];

  const res = clearLyricsForSelectedNotes(notes, [sl], new Set(["n1", "n2"]));
  assert.equal(res.clearedCount, 2);
  assert.equal(res.slots[0].lyric_text, "");
  assert.deepEqual(res.slots[0].slur_spans, {});
  assert.deepEqual(res.slots[0].reading_overrides, {});
  for (const n of res.notes) {
    assert.equal(n.lyric, "");
    assert.equal(n.custom_lyric, null);
    assert.equal(n.custom_phoneme, null);
    assert.equal(n.locked, false);
  }
});

test("clearLyricsForSelectedNotes truncates trailing cleared notes with no trailing slash", () => {
  const sl = makeSlot("sl_1", 0, 1200, "あいうえ");
  const notes = [
    makeNote("n1", 0, 240, { slot_id: "sl_1", lyric: "あ" }),
    makeNote("n2", 240, 240, { slot_id: "sl_1", lyric: "い" }),
    makeNote("n3", 480, 240, { slot_id: "sl_1", lyric: "う" }),
    makeNote("n4", 720, 240, { slot_id: "sl_1", lyric: "え" }),
  ];

  const res = clearLyricsForSelectedNotes(notes, [sl], new Set(["n3", "n4"]));
  assert.equal(res.clearedCount, 2);
  assert.equal(res.slots[0].lyric_text, "あい");
  assert.equal(res.notes[2].lyric, "");
  assert.equal(res.notes[3].lyric, "");
});

test("clearLyricsForSelectedNotes preserves multi-mora Kanji token and emits slash on partial clear", () => {
  const sl = makeSlot("sl_1", 0, 1680, "運命の扉");
  const report: SlotAlignmentDetail = {
    slot_id: "sl_1",
    note_ids: ["n0", "n1", "n2", "n3", "n4", "n5", "n6"],
    note_count: 7,
    assigned_count: 7,
    tokens: [
      makeToken("sl_1_t0", "運命", 0, 2),
      makeToken("sl_1_t1", "の", 2, 3),
      makeToken("sl_1_t2", "扉", 3, 4),
    ],
    morae: [],
    overflow_morae: [],
    unfilled_note_ids: [],
    mora_to_note_ids: {},
    rhythm_weights: [],
  };
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "う", token_id: "sl_1_t0" }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "ん", token_id: "sl_1_t0" }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "め", token_id: "sl_1_t0" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "の", token_id: "sl_1_t1" }),
    makeNote("n4", 960, 240, { slot_id: "sl_1", lyric: "と", token_id: "sl_1_t2" }),
    makeNote("n5", 1200, 240, { slot_id: "sl_1", lyric: "び", token_id: "sl_1_t2" }),
    makeNote("n6", 1440, 240, { slot_id: "sl_1", lyric: "ら", token_id: "sl_1_t2" }),
  ];

  // Clear middle mora of multi-mora token 運命 -> emits per-mora with / while preserving 扉 verbatim
  const res = clearLyricsForSelectedNotes(notes, [sl], new Set(["n1"]), { sl_1: report });
  assert.equal(res.clearedCount, 1);
  assert.equal(res.slots[0].lyric_text, "う/めの扉");
});

test("clearLyricsForSelectedNotes clears orphan custom/locked notes cleanly", () => {
  const notes = [
    makeNote("n1", 480, 240, {
      slot_id: null,
      lyric: "ら",
      custom_lyric: "ら",
      custom_phoneme: "r a",
      locked: true,
    }),
  ];
  const res = clearLyricsForSelectedNotes(notes, [], new Set(["n1"]));
  assert.equal(res.clearedCount, 1);
  assert.equal(res.notes[0].lyric, "");
  assert.equal(res.notes[0].custom_lyric, null);
  assert.equal(res.notes[0].custom_phoneme, null);
  assert.equal(res.notes[0].locked, false);
});

test("clearSingleSlotLyrics clears target slot and its notes only", () => {
  const s1 = makeSlot("s1", 0, 480, "あい");
  const s2 = makeSlot("s2", 480, 960, "うえ");
  const notes = [
    makeNote("n1", 0, 240, { slot_id: "s1", lyric: "あ", locked: true }),
    makeNote("n2", 480, 240, { slot_id: "s2", lyric: "う", locked: true }),
  ];
  const res = clearSingleSlotLyrics(notes, [s1, s2], "s1");
  assert.equal(res.slots[0].lyric_text, "");
  assert.equal(res.slots[1].lyric_text, "うえ");
  assert.equal(res.notes[0].lyric, "");
  assert.equal(res.notes[0].locked, false);
  assert.equal(res.notes[1].lyric, "う");
  assert.equal(res.notes[1].locked, true);
});

test("applyLegatoToSelectedNotes closes gaps without overlapping next unselected note", () => {
  const notes = [
    makeNote("n1", 0, 240),
    makeNote("n2", 480, 240),
    makeNote("n3", 960, 240),
    makeNote("n4", 1200, 240),
  ];
  const res = applyLegatoToSelectedNotes(notes, new Set(["n1", "n2"]));
  assert.equal(res[0].length, 480); // n1 extended to n2.start_pos
  assert.equal(res[0].original_length, 480);
  assert.equal(res[1].length, 240); // last selected note untouched when >= 2 selected
  assert.equal(res[2].length, 240);

  // Single selected note extends cleanly to the next note start
  const single = applyLegatoToSelectedNotes(notes, new Set(["n2"]));
  assert.equal(single[1].length, 480);
  assert.equal(single[1].start_pos + single[1].length, notes[2].start_pos);
});

test("setNotesAsSlur converts selected notes to explicit slur notes", () => {
  const notes = [
    makeNote("n1", 0, 240, { lyric: "あ", phoneme: "a", is_skipped: true }),
    makeNote("n2", 240, 240, { lyric: "い", phoneme: "i" }),
  ];
  const res = setNotesAsSlur(notes, new Set(["n1"]), "-");
  assert.equal(res[0].custom_lyric, "-");
  assert.equal(res[0].lyric, "-");
  assert.equal(res[0].is_slur, true);
  assert.equal(res[0].is_skipped, false);
  assert.equal(res[0].phoneme, null);
  assert.equal(res[1].lyric, "い");
  assert.equal(res[1].is_slur, false);
});

test("createSlotForRange strips leading slash skip placeholders when carving left part of right-overlapping slot", () => {
  const sec = makeSection("sec_1", 0, 1440);
  const sl = makeSlot("sl_1", 0, 1200, "//うえ");
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "", is_skipped: true }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "", is_skipped: true }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "う" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "え" }),
  ];

  const res = createSlotForRange({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 0,
    endTick: 480,
  });

  assert.equal(res.slots.length, 2);
  assert.equal(res.slots[0].id, res.createdSlotId);
  assert.equal(res.slots[0].lyric_text, "");
  assert.equal(res.slots[1].start_tick, 480);
  assert.equal(res.slots[1].lyric_text, "うえ");
});

test("createSlotForRange does not duplicate lyrics when splitting a surrounding empty-note slot", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const sl = makeSlot("sl_1", 0, 1680, "あいう");

  const res = createSlotForRange({
    sections: [sec],
    slots: [sl],
    notes: [],
    startTick: 480,
    endTick: 960,
  });

  assert.equal(res.slots.length, 3);
  assert.equal(res.slots[0].lyric_text, "あいう");
  assert.equal(res.slots[1].lyric_text, "");
  assert.equal(res.slots[2].lyric_text, "");
});

test("regroupNotesIntoSlot splits single filled slot into 3 slots preserving all lyrics", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const sl = makeSlot("sl_1", 0, 1680, "あいうえおかき", { lyric_language: "ja" });
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "あ" }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "い" }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "う" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "え" }),
    makeNote("n4", 960, 240, { slot_id: "sl_1", lyric: "お" }),
    makeNote("n5", 1200, 240, { slot_id: "sl_1", lyric: "か" }),
    makeNote("n6", 1440, 240, { slot_id: "sl_1", lyric: "き" }),
  ];

  const res = regroupNotesIntoSlot({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 480,
    endTick: 960,
  });

  assert.equal(res.reusedExisting, false);
  assert.equal(res.slots.length, 3);
  assert.equal(res.slots[0].lyric_text, "あい");
  assert.equal(res.slots[1].id, res.createdSlotId);
  assert.equal(res.slots[1].lyric_text, "うえ");
  assert.equal(res.slots[1].lyric_language, "ja");
  assert.equal(res.slots[2].lyric_text, "おかき");
});

test("regroupNotesIntoSlot combines notes across two slots and preserves romaji spacing", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const s1 = makeSlot("s1", 0, 720, "ra ra ra", { lyric_language: "ja" });
  const s2 = makeSlot("s2", 720, 1440, "la la la", { lyric_language: "ja" });
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "s1", lyric: "ra" }),
    makeNote("n1", 240, 240, { slot_id: "s1", lyric: "ra" }),
    makeNote("n2", 480, 240, { slot_id: "s1", lyric: "ra" }),
    makeNote("n3", 720, 240, { slot_id: "s2", lyric: "la" }),
    makeNote("n4", 960, 240, { slot_id: "s2", lyric: "la" }),
    makeNote("n5", 1200, 240, { slot_id: "s2", lyric: "la" }),
  ];

  const res = regroupNotesIntoSlot({
    sections: [sec],
    slots: [s1, s2],
    notes,
    startTick: 240,
    endTick: 1200,
  });

  assert.equal(res.slots.length, 3);
  assert.equal(res.slots[0].lyric_text, "ra");
  assert.equal(res.slots[1].id, res.createdSlotId);
  assert.equal(res.slots[1].lyric_text, "ra ra la la");
  assert.equal(res.slots[2].lyric_text, "la");
});

test("regroupNotesIntoSlot preserves full Kanji token and falls back to kana when split mid-token", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const sl = makeSlot("sl_1", 0, 1680, "運命の扉");
  const report: SlotAlignmentDetail = {
    slot_id: "sl_1",
    note_ids: ["n0", "n1", "n2", "n3", "n4", "n5", "n6"],
    note_count: 7,
    assigned_count: 7,
    tokens: [
      { ...makeToken("sl_1_t0", "運命", 0, 2), mora_ids: ["m0", "m1", "m2"] },
      { ...makeToken("sl_1_t1", "の", 2, 3), mora_ids: ["m3"] },
      { ...makeToken("sl_1_t2", "扉", 3, 4), mora_ids: ["m4", "m5", "m6"] },
    ],
    morae: [],
    overflow_morae: [],
    unfilled_note_ids: [],
    mora_to_note_ids: {
      m0: ["n0"],
      m1: ["n1"],
      m2: ["n2"],
      m3: ["n3"],
      m4: ["n4"],
      m5: ["n5"],
      m6: ["n6"],
    },
    rhythm_weights: [],
  };
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "う", token_id: "sl_1_t0" }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "ん", token_id: "sl_1_t0" }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "め", token_id: "sl_1_t0" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "の", token_id: "sl_1_t1" }),
    makeNote("n4", 960, 240, { slot_id: "sl_1", lyric: "と", token_id: "sl_1_t2" }),
    makeNote("n5", 1200, 240, { slot_id: "sl_1", lyric: "び", token_id: "sl_1_t2" }),
    makeNote("n6", 1440, 240, { slot_id: "sl_1", lyric: "ら", token_id: "sl_1_t2" }),
  ];

  // Selecting only 'め' from '運命' + full 'の' + full '扉'
  const res = regroupNotesIntoSlot({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 480,
    endTick: 1680,
    slotReports: { sl_1: report },
  });

  assert.equal(res.slots.length, 2);
  assert.equal(res.slots[0].lyric_text, "うん");
  assert.equal(res.slots[1].id, res.createdSlotId);
  assert.equal(res.slots[1].lyric_text, "めの扉");
});

test("regroupNotesIntoSlot keeps leading slash for skipped notes, reserves positional slash for locked/custom notes, and absorbs fully enclosed slots", () => {
  const sec = makeSection("sec_1", 0, 2000);
  const s1 = makeSlot("s1", 0, 720, "/あ/");
  const s2 = makeSlot("s2", 720, 1440, "いう");
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "s1", lyric: "", is_skipped: true }),
    makeNote("n1", 240, 240, { slot_id: "s1", lyric: "あ" }),
    makeNote("n2", 480, 240, { slot_id: "s1", lyric: "x", custom_lyric: "x", locked: true }),
    makeNote("n3", 720, 240, { slot_id: "s2", lyric: "い" }),
    makeNote("n4", 960, 240, { slot_id: "s2", lyric: "う" }),
  ];

  const res = regroupNotesIntoSlot({
    sections: [sec],
    slots: [s1, s2],
    notes,
    startTick: 0,
    endTick: 1440,
  });

  assert.equal(res.slots.length, 1);
  assert.equal(res.slots[0].id, res.createdSlotId);
  assert.equal(res.slots[0].lyric_text, "/あ/いう");
});

test("regroupNotesIntoSlot reuses existing filled slot when wrapping exact note set", () => {
  const sec = makeSection("sec_1", 0, 1200);
  const sl = makeSlot("sl_filled", 240, 1200, "さくら");
  const notes = [
    makeNote("n1", 480, 240, { slot_id: "sl_filled", lyric: "さ" }),
    makeNote("n2", 720, 240, { slot_id: "sl_filled", lyric: "く" }),
    makeNote("n3", 960, 240, { slot_id: "sl_filled", lyric: "ら" }),
  ];

  const res = regroupNotesIntoSlot({
    sections: [sec],
    slots: [sl],
    notes,
    startTick: 480,
    endTick: 1200,
  });

  assert.equal(res.reusedExisting, true);
  assert.equal(res.createdSlotId, "sl_filled");
  assert.equal(res.slots[0].start_tick, 480);
  assert.equal(res.slots[0].lyric_text, "さくら");
});

test("clearLyricsForSelectedNotes keeps positional alignment with inline custom_lyric notes", () => {
  const sl = makeSlot("sl_1", 0, 1200, "あいうえ");
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "あ" }),
    makeNote("n1", 240, 240, { slot_id: "sl_1", lyric: "え", custom_lyric: "え" }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "う" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "え" }),
  ];

  // Clear n2 in the middle -> n1 emits positional '/' placeholder so n3 stays aligned
  const midCleared = clearLyricsForSelectedNotes(notes, [sl], new Set(["n2"]));
  assert.equal(midCleared.slots[0].lyric_text, "あ//え");

  // Clear n3 at the tail -> keeps placeholder before n2 without trailing slash
  const tailCleared = clearLyricsForSelectedNotes(notes, [sl], new Set(["n3"]));
  assert.equal(tailCleared.slots[0].lyric_text, "あ/う");

  // Clear n2 and n3 -> trailing protected n1 does not leave trailing slashes
  const tailBothCleared = clearLyricsForSelectedNotes(notes, [sl], new Set(["n2", "n3"]));
  assert.equal(tailBothCleared.slots[0].lyric_text, "あ");
});

test("clearLyricsForSelectedNotes preserves multi-mora Kanji token when an inner note has custom_lyric", () => {
  const sl = makeSlot("sl_1", 0, 1200, "運命の");
  const report: SlotAlignmentDetail = {
    slot_id: "sl_1",
    note_ids: ["n0", "n1", "n2", "n3"],
    note_count: 4,
    assigned_count: 4,
    tokens: [
      makeToken("sl_1_t0", "運命", 0, 2),
      makeToken("sl_1_t1", "の", 2, 3),
    ],
    morae: [],
    overflow_morae: [],
    unfilled_note_ids: [],
    mora_to_note_ids: {},
    rhythm_weights: [],
  };
  const notes = [
    makeNote("n0", 0, 240, { slot_id: "sl_1", lyric: "う", token_id: "sl_1_t0" }),
    makeNote("n1", 240, 240, {
      slot_id: "sl_1",
      lyric: "X",
      custom_lyric: "X",
      token_id: "sl_1_t0",
    }),
    makeNote("n2", 480, 240, { slot_id: "sl_1", lyric: "め", token_id: "sl_1_t0" }),
    makeNote("n3", 720, 240, { slot_id: "sl_1", lyric: "の", token_id: "sl_1_t1" }),
  ];

  // Clear trailing 'の' -> intact 運命 run (including custom inner note) preserves raw Kanji slice
  const res = clearLyricsForSelectedNotes(notes, [sl], new Set(["n3"]), { sl_1: report });
  assert.equal(res.slots[0].lyric_text, "運命");
});
