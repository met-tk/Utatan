"""Core domain models for Utatan: structured sections, phrase slots, notes, and vocal rules."""

from __future__ import annotations

from enum import Enum
import math
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator


LyricLanguage = Literal["ja", "zh", "en"]

CurveChannelKey = Literal[
    "pitch_dev",
    "pitch_abs",
    "vibrato_depth",
    "vibrato_rate",
    "expr",
    "dynamics",
    "tension",
    "breathiness",
    "voicing",
    "gender",
    "velocity",
    "growl",
    "timbre_morph",
]

MAX_CURVE_POINTS_PER_CHANNEL = 8000
MAX_PITCH_CONTROL_POINTS = 4000
MAX_RETAKE_REGIONS = 64
MAX_PHONEME_OVERRIDES = 2000
MAX_CURVE_CHANNELS = 32


def _ensure_finite_float(v: float) -> float:
    if isinstance(v, bool) or not math.isfinite(float(v)):
        raise ValueError("Value must be a finite number")
    return float(v)


class PitchControlPoint(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    tick: int = Field(ge=0, le=1_000_000_000)
    value: float = Field(ge=-1200.0, le=11500.0)
    interp: Literal["pchip", "linear", "ease"] = "pchip"

    @field_validator("value")
    @classmethod
    def _validate_value_finite(cls, v: float) -> float:
        return _ensure_finite_float(v)


class CurvePoint(BaseModel):
    tick: int = Field(ge=0, le=1_000_000_000)
    value: float

    @field_validator("value")
    @classmethod
    def _validate_value_finite(cls, v: float) -> float:
        return _ensure_finite_float(v)


class PhonemeTimingOverride(BaseModel):
    note_id: str = Field(min_length=1, max_length=128)
    consonant_scale: float = Field(default=1.0, ge=0.3, le=2.5)
    vowel_offset_ms: float = Field(default=0.0, ge=-120.0, le=120.0)

    @field_validator("consonant_scale", "vowel_offset_ms")
    @classmethod
    def _validate_timing_finite(cls, v: float) -> float:
        return _ensure_finite_float(v)


class AiRetakeRegion(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    start_tick: int = Field(ge=0, le=1_000_000_000)
    end_tick: int = Field(ge=0, le=1_000_000_000)
    target: Literal["pitch", "variance", "both"] = "pitch"
    seed: int = Field(default=1, ge=0, le=2147483647)
    take_index: int = Field(default=0, ge=0, le=32)


class TrackParams(BaseModel):
    pitch_mode: Literal["offset", "absolute"] = "offset"
    pitch_points: list[PitchControlPoint] = Field(default_factory=list)
    curves: dict[str, list[CurvePoint]] = Field(default_factory=dict)
    morph_target_speaker: Optional[str] = Field(default=None, max_length=128)
    phoneme_overrides: dict[str, PhonemeTimingOverride] = Field(default_factory=dict)
    retake_regions: list[AiRetakeRegion] = Field(default_factory=list)
    active_seed: int = Field(default=0, ge=0, le=2147483647)

    @field_validator("pitch_points")
    @classmethod
    def _validate_pitch_points_limit(cls, v: list[PitchControlPoint]) -> list[PitchControlPoint]:
        if len(v) > MAX_PITCH_CONTROL_POINTS:
            raise ValueError(f"pitch_points exceeds maximum limit of {MAX_PITCH_CONTROL_POINTS}")
        return v

    @field_validator("curves")
    @classmethod
    def _validate_curves_limit(cls, v: dict[str, list[CurvePoint]]) -> dict[str, list[CurvePoint]]:
        if len(v) > MAX_CURVE_CHANNELS:
            raise ValueError(f"curves exceeds maximum channel count of {MAX_CURVE_CHANNELS}")
        for ch_key, pts in v.items():
            if not isinstance(ch_key, str) or not ch_key or len(ch_key) > 64:
                raise ValueError("Invalid curve channel key")
            if len(pts) > MAX_CURVE_POINTS_PER_CHANNEL:
                raise ValueError(
                    f"Curve channel '{ch_key}' exceeds maximum point limit of {MAX_CURVE_POINTS_PER_CHANNEL}"
                )
        return v

    @field_validator("phoneme_overrides")
    @classmethod
    def _validate_phoneme_overrides_limit(
        cls, v: dict[str, PhonemeTimingOverride]
    ) -> dict[str, PhonemeTimingOverride]:
        if len(v) > MAX_PHONEME_OVERRIDES:
            raise ValueError(f"phoneme_overrides exceeds maximum limit of {MAX_PHONEME_OVERRIDES}")
        return v

    @field_validator("retake_regions")
    @classmethod
    def _validate_retake_regions_limit(cls, v: list[AiRetakeRegion]) -> list[AiRetakeRegion]:
        if len(v) > MAX_RETAKE_REGIONS:
            raise ValueError(f"retake_regions exceeds maximum limit of {MAX_RETAKE_REGIONS}")
        return v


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
    params: Optional[TrackParams] = None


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
    params: Optional[TrackParams] = None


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
