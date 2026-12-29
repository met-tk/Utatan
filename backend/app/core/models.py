"""Core domain models for Utatan: structured sections, phrase slots, notes, and vocal rules."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


LyricLanguage = Literal["ja", "zh", "en"]


class EngineType(str, Enum):
    V4 = "v4"
    V6 = "v6"
    CEVIO = "cevio"
    SYNTHV = "synthv"
    VOISONA = "voisona"
    OPENUTAU = "openutau"
    UTAU = "utau"
    ACE = "ace"
    DIFFSINGER = "diffsinger"
    MIDI = "midi"
    MUSICXML = "musicxml"


class SokuonStrategy(str, Enum):
    NATIVE = "native"              # Keep っ as its own mora/note
    SHORTEN_PREV = "shorten_prev"  # Attach to previous note & trim tail for staccato break
    PHONEME_CL = "phoneme_cl"      # Dedicated note with explicit 'cl' phoneme / っ lyric
    DROP = "drop"                  # Skip っ without consuming a note


class ChoonStrategy(str, Enum):
    SLUR = "slur"                  # Convert ー to engine slur token (- or ー)
    EXPAND_VOWEL = "expand_vowel"  # Expand ー to preceding vowel (あ/い/う/え/お)
    KEEP = "keep"                  # Keep literal ー


class KanaOutputMode(str, Enum):
    HIRAGANA = "hiragana"
    KATAKANA = "katakana"
    ROMAJI = "romaji"


class ParticleRules(BaseModel):
    ha_to_wa: bool = True
    he_to_e: bool = True
    wo_to_o: bool = True


class VocalRulesConfig(BaseModel):
    lyric_language: LyricLanguage = "ja"
    target_engine: EngineType = EngineType.V4
    kana_mode: KanaOutputMode = KanaOutputMode.HIRAGANA
    particles: ParticleRules = Field(default_factory=ParticleRules)
    sokuon_strategy: SokuonStrategy = SokuonStrategy.SHORTEN_PREV
    choon_strategy: ChoonStrategy = ChoonStrategy.SLUR
    newline_align_rest: bool = True
    rest_threshold_ticks: int = 240
    auto_fill_phonemes: bool = True
    shorten_sokuon_ticks: int = 60


class TempoPoint(BaseModel):
    position: int = Field(default=0, ge=0)
    bpm: float = Field(default=120.0, gt=0.0, le=999.0)


class TimeSignaturePoint(BaseModel):
    bar_index: int = Field(default=0, ge=0)
    numerator: int = Field(default=4, ge=1, le=64)
    denominator: int = Field(default=4, ge=1, le=64)


class SectionItem(BaseModel):
    """Musical section marker (e.g. Section I / II / III or Verse / Pre / Chorus)."""
    id: str
    index: int = 0
    label: str = "I"
    color: str = "#2DD4BF"
    start_tick: int = Field(default=0, ge=0)
    end_tick: int = Field(default=1920, ge=0)


class PhraseSlot(BaseModel):
    """Pre-allocated lyric phrase slot mapped onto a tick span of melody notes."""
    id: str
    section_id: Optional[str] = None
    index: int = 0
    start_tick: int = Field(default=0, ge=0)
    end_tick: int = Field(default=1920, ge=0)
    lyric_text: str = ""
    lyric_language: Optional[LyricLanguage] = None
    slur_spans: dict[str, int] = Field(default_factory=dict)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class NoteItem(BaseModel):
    id: str
    start_pos: int
    length: int
    key_number: int
    velocity: int = Field(default=80, ge=1, le=127)
    lyric: str = ""
    phoneme: Optional[str] = None
    custom_lyric: Optional[str] = None
    custom_phoneme: Optional[str] = None
    lyric_language: Optional[LyricLanguage] = None
    is_slur: bool = False
    is_sokuon_trimmed: bool = False
    is_skipped: bool = False
    locked: bool = False
    # Mapping back to slot & lyric flow
    slot_id: Optional[str] = None
    token_id: Optional[str] = None
    mora_id: Optional[str] = None
    surface: Optional[str] = None
    reading_candidates: list[str] = Field(default_factory=list)
    # Original source locator for lossless in-place patching
    source_track_index: Optional[int] = None
    source_part_index: Optional[int] = None
    source_note_index: Optional[int] = None
    original_length: Optional[int] = None


class TrackItem(BaseModel):
    id: str
    index: int
    name: str = "Vocal"
    track_type: Literal["singing", "instrumental"] = "singing"
    muted: bool = False
    solo: bool = False
    volume: float = Field(default=1.0, ge=0.0, le=2.0)
    color: Optional[str] = None
    singer_id: Optional[int] = None
    diffsinger_bank_id: Optional[str] = None
    diffsinger_speaker: Optional[str] = None
    lyric_language: Optional[LyricLanguage] = None
    show_ghost: bool = True
    notes: list[NoteItem] = Field(default_factory=list)
    sections: list[SectionItem] = Field(default_factory=list)
    slots: list[PhraseSlot] = Field(default_factory=list)
    # Legacy / bulk lyric field kept for backwards compatibility
    raw_lyric_text: str = ""
    anchor_note_index: int = 0
    slur_spans: dict[str, int] = Field(default_factory=dict)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class EditorState(BaseModel):
    """Persisted workspace viewport and audition state inside native .utatan projects."""
    active_slot_id: Optional[str] = None
    scroll_x: Optional[float] = None
    scroll_y: Optional[float] = None
    zoom_x: Optional[float] = None
    row_height: Optional[float] = None
    audition_mode: Optional[str] = None
    ai_singer_id: Optional[int] = None
    diffsinger_bank_id: Optional[str] = None
    diffsinger_speaker: Optional[str] = None
    lyric_language: Optional[LyricLanguage] = None
    show_phonemes: Optional[bool] = None
    show_velocity: Optional[bool] = None
    playhead_tick: int = Field(default=0, ge=0)
    saved_at: Optional[str] = None
    backing_offset_ms: float = Field(default=0.0, ge=-600000.0, le=600000.0)
    backing_muted: bool = False
    active_notepad_page_id: Optional[str] = None


class NotepadPage(BaseModel):
    """Free-form plain-text lyric draft or memo page stored inside a Utatan project."""
    id: str
    title: str = "01"
    content: str = ""
    updated_at: Optional[str] = None


class KanaProject(BaseModel):
    schema_version: str = "2.1"
    project_id: str
    name: str = "Untitled"
    source_format: str = "mid"
    source_path: Optional[str] = None
    can_in_place_patch: bool = False
    ticks_per_beat: int = 480
    tempos: list[TempoPoint] = Field(default_factory=lambda: [TempoPoint(position=0, bpm=120.0)])
    time_signatures: list[TimeSignaturePoint] = Field(
        default_factory=lambda: [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)]
    )
    tracks: list[TrackItem] = Field(default_factory=list)
    active_track_index: int = 0
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)
    editor_state: Optional[EditorState] = None
    notepad_pages: list[NotepadPage] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MoraUnit(BaseModel):
    id: str
    token_id: str
    kana: str
    display: str
    kind: Literal["normal", "sokuon", "choon", "slur", "skip", "breath", "newline"] = "normal"
    surface: str = ""
    reading_candidates: list[str] = Field(default_factory=list)
    line_index: int = 0
    char_start: int = 0
    char_end: int = 0


class LyricToken(BaseModel):
    id: str
    surface: str
    reading: str
    candidates: list[str] = Field(default_factory=list)
    pos: str = ""
    is_particle: bool = False
    char_start: int = 0
    char_end: int = 0
    line_index: int = 0
    mora_ids: list[str] = Field(default_factory=list)


class LyricAnalysisResult(BaseModel):
    tokens: list[LyricToken]
    morae: list[MoraUnit]
    total_morae: int


class AlignmentReport(BaseModel):
    notes: list[NoteItem]
    tokens: list[LyricToken]
    morae: list[MoraUnit]
    assigned_count: int
    overflow_morae: list[MoraUnit] = Field(default_factory=list)
    unfilled_note_ids: list[str] = Field(default_factory=list)
    mora_to_note_ids: dict[str, list[str]] = Field(default_factory=dict)


class SlotAlignmentDetail(BaseModel):
    slot_id: str
    note_ids: list[str] = Field(default_factory=list)
    note_count: int = 0
    assigned_count: int = 0
    tokens: list[LyricToken] = Field(default_factory=list)
    morae: list[MoraUnit] = Field(default_factory=list)
    overflow_morae: list[MoraUnit] = Field(default_factory=list)
    unfilled_note_ids: list[str] = Field(default_factory=list)
    mora_to_note_ids: dict[str, list[str]] = Field(default_factory=dict)
    rhythm_weights: list[float] = Field(default_factory=list)


class StructuredAlignmentReport(BaseModel):
    notes: list[NoteItem]
    sections: list[SectionItem]
    slots: list[PhraseSlot]
    slot_reports: dict[str, SlotAlignmentDetail] = Field(default_factory=dict)
    total_notes: int = 0
    total_assigned: int = 0
    total_overflow: int = 0
