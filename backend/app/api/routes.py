"""FastAPI routes for Utatan workbench with strict file-I/O authorization and sanitization."""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import re
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import quote

import anyio
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.adapters.format_hub import (
    ENGINE_FORMAT_MAP,
    IN_PLACE_PATCHABLE_EXTS,
    create_empty_project,
    export_project_to_bytes,
    get_allowed_export_exts,
    get_allowed_open_exts,
    import_project_from_bytes,
    list_extended_formats,
    list_supported_formats,
)
from app.adapters.in_place_patcher import (
    apply_in_place_patch,
    apply_in_place_patch_tracks,
    atomic_write_bytes,
)
from app.audio.compute_config import (
    apply_preferences_compute_config,
    get_compute_config,
    set_compute_config,
)
from app.audio.diffsinger_catalog import (
    read_safe_portrait_file,
    validate_bank_id,
    validate_portrait_file_quick,
    voicebank_manager,
)
from app.audio.diffsinger_engine import diffsinger_engine
from app.audio.embedded_singer import embedded_singer
from app.audio.utau_voicebank import UtauVoicebank, load_utau_voicebank, render_utau_audition_wav
from app.audio.voicevox_client import list_voicevox_singers, render_voicevox_singing_wav
from app.core.models import (
    MAX_RETAKE_REGIONS,
    AiRetakeRegion,
    AlignmentReport,
    EditorState,
    EngineType,
    KanaProject,
    LyricAnalysisResult,
    LyricLanguage,
    NoteItem,
    NotepadPage,
    PhraseSlot,
    SectionItem,
    StructuredAlignmentReport,
    TempoPoint,
    TrackParams,
    VocalRulesConfig,
)
from app.core.runtime_paths import get_session_data_dir, get_version, get_voicebanks_dir
from app.core.security import (
    INSTANCE_ID,
    MAX_UPLOAD_BYTES,
    assert_loopback_http_url,
    require_authorized_diffsinger_import_path,
    require_authorized_path,
    require_authorized_voicebank_dir,
    sanitize_filename_stem,
)
from app.core.updater import update_manager
from app.i18n import normalize_lang, set_runtime_lang, t
from app.japanese.aligner import (
    align_lyrics_to_notes,
    align_slots_to_notes,
    auto_detect_structure,
    distribute_bulk_lyrics_to_slots,
    format_clipboard_text,
)
from app.japanese.analyzer import analyze_lyrics_by_language

logger = logging.getLogger("utatan.api")
router = APIRouter(prefix="/api")

ALLOWED_OPEN_EXTS = get_allowed_open_exts()
ALLOWED_EXPORT_EXTS = get_allowed_export_exts()
NATIVE_PROJECT_EXTS = {".utatan", ".kroll"}
MAX_PREFERENCES_BYTES = 256 * 1024
MAX_NOTEPAD_SYNC_BYTES = 512 * 1024
MAX_PROJECT_NOTEPADS_BYTES = 4 * 1024 * 1024
MAX_PROJECT_NOTEPAD_ENTRIES = 200
MAX_LYRIC_TEXT_LEN = 100_000
MAX_SLOT_TEXT_LEN = 4_000
MAX_SLOTS_COUNT = 2_000
MAX_ALIGN_SECTIONS = 500
MAX_ALIGN_NOTES = 20_000
MAX_DIFFSINGER_RENDER_NOTES = 600
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_RGBA_COLOR_RE = re.compile(r"^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$")
_AUTOSAVE_LOCK = threading.Lock()
_PREFERENCES_LOCK = threading.Lock()
_PROJECT_NOTEPADS_LOCK = threading.Lock()
_NOTEPAD_STATE_LOCK = threading.Lock()
_NOTEPAD_LIVE_STATE: Optional[dict[str, Any]] = None


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _is_safe_regular_or_absent(path: Path) -> bool:
    if not os.path.lexists(path):
        return True
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISREG(info.st_mode)
        and not stat.S_ISLNK(info.st_mode)
        and not _is_reparse_point(info)
        and info.st_nlink == 1
    )


def _is_safe_dir(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not _is_reparse_point(info)


class _UnsupportedJsonConstantError(ValueError):
    """Raised when incoming JSON contains NaN/Infinity/-Infinity constants."""


def _reject_json_constant(value: str) -> Any:
    raise _UnsupportedJsonConstantError(f"Unsupported JSON constant: {value}")


def _get_autosave_path() -> Optional[Path]:
    session_dir = get_session_data_dir()
    if session_dir is None:
        return None
    target = session_dir / "autosave.utatan"
    if not _is_safe_regular_or_absent(target):
        return None
    return target


def _has_safe_existing_ancestors(path: Path) -> bool:
    """Verify every existing ancestor directory (above filesystem root) is a plain non-reparse directory."""
    cur = path.parent
    while cur != cur.parent:
        if os.path.lexists(cur):
            if not _is_safe_dir(cur):
                return False
        cur = cur.parent
    return True


def _get_preferences_path(*, create_dir: bool = False) -> Optional[Path]:
    session_dir = get_session_data_dir()
    if session_dir is None:
        return None
    if not _has_safe_existing_ancestors(session_dir):
        return None
    if os.path.lexists(session_dir):
        if not _is_safe_dir(session_dir):
            return None
    else:
        if not create_dir:
            return None
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        if not _is_safe_dir(session_dir):
            return None
    target = session_dir / "settings.json"
    if not _is_safe_regular_or_absent(target):
        return None
    return target


def _get_project_notepads_path(*, create_dir: bool = False) -> Optional[Path]:
    session_dir = get_session_data_dir()
    if session_dir is None:
        return None
    if not _has_safe_existing_ancestors(session_dir):
        return None
    if os.path.lexists(session_dir):
        if not _is_safe_dir(session_dir):
            return None
    else:
        if not create_dir:
            return None
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        if not _is_safe_dir(session_dir):
            return None
    target = session_dir / "project_notepads.json"
    if not _is_safe_regular_or_absent(target):
        return None
    return target


def _project_source_key(source_file: Path) -> str:
    """Compute a stable opaque SHA-256 key for a local project file path without leaking raw paths."""
    norm = os.path.normcase(str(source_file.resolve()))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _is_default_empty_notepad(pages: list[NotepadPage]) -> bool:
    if not pages:
        return True
    if len(pages) == 1:
        p = pages[0]
        return (p.content or "") == "" and (p.title or "01") in ("", "01")
    return False


def _read_project_notepads_store_unlocked() -> Optional[dict[str, dict[str, Any]]]:
    """Read companion notepad store. Returns {} if legitimately absent, or None if unsafe/unreadable."""
    session_dir = get_session_data_dir()
    if session_dir is None:
        return None
    if not _has_safe_existing_ancestors(session_dir):
        return None
    if not os.path.lexists(session_dir):
        return {}
    if not _is_safe_dir(session_dir):
        return None
    target = session_dir / "project_notepads.json"
    if not os.path.lexists(target):
        return {}
    try:
        info = target.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or _is_reparse_point(info)
            or info.st_nlink != 1
            or info.st_size > MAX_PROJECT_NOTEPADS_BYTES
        ):
            return None
        with target.open("rb") as fp:
            raw_bytes = fp.read(MAX_PROJECT_NOTEPADS_BYTES + 1)
        if len(raw_bytes) > MAX_PROJECT_NOTEPADS_BYTES:
            return None
        parsed = json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant)
        if not isinstance(parsed, dict):
            return None
        entries = parsed.get("entries")
        if not isinstance(entries, dict):
            return None
        clean: dict[str, dict[str, Any]] = {}
        for k, v in entries.items():
            if isinstance(k, str) and len(k) == 64 and isinstance(v, dict):
                clean[k] = v
        return clean
    except Exception:
        logger.warning("Refusing to treat unreadable project_notepads store as empty")
        return None


def _write_project_notepads_store_unlocked(
    entries: dict[str, dict[str, Any]],
    *,
    allow_empty: bool = False,
) -> bool:
    target = _get_project_notepads_path(create_dir=True)
    if target is None:
        return False
    if not entries and not allow_empty:
        return False

    def _entry_ts(item: tuple[str, dict[str, Any]]) -> float:
        raw_ts = item[1].get("updated_at", 0)
        return float(raw_ts) if isinstance(raw_ts, (int, float)) else 0.0

    # Keep newest entries within both entry-count and total byte limits in O(N log N)
    ordered = sorted(entries.items(), key=_entry_ts, reverse=True)[:MAX_PROJECT_NOTEPAD_ENTRIES]
    kept: dict[str, dict[str, Any]] = {}
    approx_bytes = 64
    for k, v in ordered:
        try:
            item_size = len(json.dumps(v, ensure_ascii=False, allow_nan=False).encode("utf-8")) + len(k) + 12
        except (TypeError, ValueError):
            continue
        if item_size > MAX_NOTEPAD_SYNC_BYTES + 1024:
            continue
        if kept and approx_bytes + item_size > MAX_PROJECT_NOTEPADS_BYTES:
            break
        if approx_bytes + item_size <= MAX_PROJECT_NOTEPADS_BYTES:
            kept[k] = v
            approx_bytes += item_size

    if not kept and not allow_empty:
        return False

    while True:
        payload = {"schema_version": "1", "entries": kept}
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(raw) <= MAX_PROJECT_NOTEPADS_BYTES:
            break
        if len(kept) <= (0 if allow_empty else 1):
            return False
        oldest_key = min(kept.items(), key=_entry_ts)[0]
        kept.pop(oldest_key, None)

    try:
        atomic_write_bytes(target, raw)
        return True
    except OSError as exc:
        logger.warning("Could not write project_notepads store: %s", exc)
        return False


def _load_companion_notepad(source_file: Path) -> Optional[tuple[list[NotepadPage], Optional[str]]]:
    key = _project_source_key(source_file)
    with _PROJECT_NOTEPADS_LOCK:
        entries = _read_project_notepads_store_unlocked()
        entry = entries.get(key) if entries is not None else None
    if not isinstance(entry, dict):
        return None
    raw_pages = entry.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        return None
    pages: list[NotepadPage] = []
    for item in raw_pages[:64]:
        try:
            pages.append(NotepadPage.model_validate(item))
        except ValidationError:
            continue
    if not pages:
        return None
    raw_active = entry.get("active_page_id")
    active_id = str(raw_active) if isinstance(raw_active, str) and any(p.id == raw_active for p in pages) else pages[0].id
    return pages, active_id


def _save_companion_notepad(
    source_file: Path,
    pages: list[NotepadPage],
    active_page_id: Optional[str] = None,
) -> bool:
    key = _project_source_key(source_file)
    clean_pages = pages[:64]
    is_empty = _is_default_empty_notepad(clean_pages)
    entry_obj: Optional[dict[str, Any]] = None
    if not is_empty:
        valid_active = (
            active_page_id
            if isinstance(active_page_id, str) and any(p.id == active_page_id for p in clean_pages)
            else clean_pages[0].id
        )
        entry_obj = {
            "pages": [p.model_dump() for p in clean_pages],
            "active_page_id": valid_active,
            "updated_at": time.time(),
        }
        try:
            entry_bytes = json.dumps(entry_obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            return False
        if len(entry_bytes) > MAX_NOTEPAD_SYNC_BYTES:
            return False

    with _PROJECT_NOTEPADS_LOCK:
        entries = _read_project_notepads_store_unlocked()
        if entries is None:
            return False
        if is_empty:
            if key not in entries:
                return True
            entries.pop(key, None)
            return _write_project_notepads_store_unlocked(entries, allow_empty=True)
        assert entry_obj is not None
        entries[key] = entry_obj
        return _write_project_notepads_store_unlocked(entries, allow_empty=False)

# In-memory cache of the currently mounted UTAU / OpenUtau voicebank
_VOICEBANK_LOCK = threading.Lock()
_LOADED_VOICEBANKS: dict[str, UtauVoicebank] = {}


class UtauLoadRequest(BaseModel):
    dir_path: str


class UtauRenderRequest(BaseModel):
    voicebank_id: str
    notes: list[NoteItem]
    tempos: list[TempoPoint] = Field(default_factory=lambda: [TempoPoint(position=0, bpm=128.0)])
    ticks_per_beat: int = 480


class VoicevoxSingersRequest(BaseModel):
    base_url: str = "http://127.0.0.1:50021"


class VoicevoxRenderRequest(BaseModel):
    base_url: str = "http://127.0.0.1:50021"
    singer_id: int = 3000
    notes: list[NoteItem]
    tempos: list[TempoPoint] = Field(default_factory=lambda: [TempoPoint(position=0, bpm=128.0)])
    ticks_per_beat: int = 480


class BuiltinSingerRenderRequest(BaseModel):
    singer_id: Optional[int] = None
    notes: list[NoteItem] = Field(max_length=MAX_DIFFSINGER_RENDER_NOTES)
    tempos: list[TempoPoint] = Field(
        default_factory=lambda: [TempoPoint(position=0, bpm=128.0)],
        max_length=2000,
    )
    ticks_per_beat: int = Field(default=480, ge=1, le=9600)
    params: Optional[TrackParams] = None


AiRenderRequest = BuiltinSingerRenderRequest


class VoicebankCatalogRefreshRequest(BaseModel):
    use_mirrors: bool = False


class VoicebankDownloadRequest(BaseModel):
    bank_ids: list[str] = Field(default_factory=list, max_length=32)
    use_mirrors: bool = True


class VoicebankDownloadCancelRequest(BaseModel):
    bank_id: Optional[str] = None


class DiffSingerLocalImportRequest(BaseModel):
    path: str = Field(min_length=1, max_length=2048)


def _validate_phrase_slots_budget(slots: list[PhraseSlot]) -> list[PhraseSlot]:
    total_chars = 0
    for sl in slots:
        sl_len = len(sl.lyric_text or "")
        if sl_len > MAX_SLOT_TEXT_LEN:
            raise ValueError(t("common.lyrics.slot_too_long", limit=MAX_SLOT_TEXT_LEN))
        total_chars += sl_len
        if total_chars > MAX_LYRIC_TEXT_LEN:
            raise ValueError(t("common.lyrics.slots_total_too_long", limit=MAX_LYRIC_TEXT_LEN))
    return slots


class DiffSingerRenderRequest(BaseModel):
    bank_id: str = Field(min_length=1, max_length=64)
    speaker: Optional[str] = Field(default=None, max_length=128)
    language: LyricLanguage = "ja"
    notes: list[NoteItem] = Field(max_length=MAX_DIFFSINGER_RENDER_NOTES)
    tempos: list[TempoPoint] = Field(
        default_factory=lambda: [TempoPoint(position=0, bpm=128.0)],
        max_length=2000,
    )
    ticks_per_beat: int = Field(default=480, ge=1, le=9600)
    fast_preview: bool = False
    params: Optional[TrackParams] = None


class ExpressionCurvesRequest(BaseModel):
    engine: Literal["diffsinger", "voicevox"]
    bank_id: Optional[str] = Field(default=None, max_length=64)
    speaker: Optional[str] = Field(default=None, max_length=128)
    singer_id: Optional[int] = None
    language: LyricLanguage = "ja"
    notes: list[NoteItem] = Field(default_factory=list, max_length=MAX_DIFFSINGER_RENDER_NOTES)
    tempos: list[TempoPoint] = Field(default_factory=list, max_length=2000)
    ticks_per_beat: int = Field(default=480, ge=1, le=9600)
    params: Optional[TrackParams] = None


class AiRetakeRequest(BaseModel):
    bank_id: str = Field(min_length=1, max_length=64)
    speaker: Optional[str] = Field(default=None, max_length=128)
    language: LyricLanguage = "ja"
    notes: list[NoteItem] = Field(max_length=MAX_DIFFSINGER_RENDER_NOTES)
    tempos: list[TempoPoint] = Field(default_factory=list, max_length=2000)
    ticks_per_beat: int = Field(default=480, ge=1, le=9600)
    params: Optional[TrackParams] = None
    start_tick: int = Field(ge=0, le=1_000_000_000)
    end_tick: int = Field(ge=0, le=1_000_000_000)
    target: Literal["pitch", "variance", "both"] = "pitch"
    seed: int = Field(default=1, ge=1, le=2147483647)


class AnalyzeRequest(BaseModel):
    raw_text: str = Field(..., max_length=MAX_LYRIC_TEXT_LEN)
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class AlignRequest(BaseModel):
    notes: list[NoteItem] = Field(max_length=MAX_ALIGN_NOTES)
    raw_lyric_text: str = Field(..., max_length=MAX_LYRIC_TEXT_LEN)
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)
    anchor_note_index: int = 0
    slur_spans: dict[str, int] = Field(default_factory=dict)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class AlignSlotsRequest(BaseModel):
    notes: list[NoteItem] = Field(max_length=MAX_ALIGN_NOTES)
    sections: list[SectionItem] = Field(max_length=MAX_ALIGN_SECTIONS)
    slots: list[PhraseSlot] = Field(max_length=MAX_SLOTS_COUNT)
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)

    @field_validator("slots")
    @classmethod
    def _check_slots_text_limits(cls, v: list[PhraseSlot]) -> list[PhraseSlot]:
        return _validate_phrase_slots_budget(v)


class AutoStructureRequest(BaseModel):
    notes: list[NoteItem] = Field(max_length=MAX_ALIGN_NOTES)
    phrase_gap_ticks: int = Field(default=360, ge=60, le=3840)
    section_gap_ticks: int = Field(default=1200, ge=240, le=7680)
    max_phrases_per_section: int = Field(default=4, ge=1, le=16)
    preserve_lyrics: bool = True


class BulkFillSlotsRequest(BaseModel):
    notes: list[NoteItem] = Field(max_length=MAX_ALIGN_NOTES)
    sections: list[SectionItem] = Field(max_length=MAX_ALIGN_SECTIONS)
    slots: list[PhraseSlot] = Field(max_length=MAX_SLOTS_COUNT)
    bulk_text: str = Field(..., max_length=MAX_LYRIC_TEXT_LEN)
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)

    @field_validator("slots")
    @classmethod
    def _check_slots_text_limits(cls, v: list[PhraseSlot]) -> list[PhraseSlot]:
        return _validate_phrase_slots_budget(v)


class ClipboardRequest(BaseModel):
    notes: list[NoteItem]
    engine: EngineType = EngineType.V4
    separator: str = " "


class ExportRequest(BaseModel):
    project: KanaProject
    target_engine: EngineType = EngineType.V4
    target_plugin: Optional[str] = None
    output_path: Optional[str] = None


class OpenPathRequest(BaseModel):
    file_path: str


class InPlaceSaveRequest(BaseModel):
    project: KanaProject
    track_index: int = Field(default=0, ge=0)
    sync_geometry: bool = False
    create_backup: bool = True
    patch_all_tracks: bool = True


class SaveUtatanRequest(BaseModel):
    project: KanaProject
    output_path: Optional[str] = None


class PreferencesSaveRequest(BaseModel):
    preferences: dict[str, Any]


async def _read_upload_limited(file: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 256)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=t("common.upload.exceeds_limit"))
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "utatan-backend", "instance_id": INSTANCE_ID}


@router.get("/formats")
def get_formats() -> dict[str, object]:
    return {
        "formats": list_supported_formats(),
        "extended_formats": list_extended_formats(),
        "open_extensions": sorted(get_allowed_open_exts()),
    }


@router.post("/project/new", response_model=KanaProject)
def new_empty_project() -> KanaProject:
    return create_empty_project()


@router.post("/project/import", response_model=KanaProject)
async def import_uploaded_project(file: UploadFile = File(...)) -> KanaProject:
    if not file.filename:
        raise HTTPException(status_code=400, detail=t("formats.import.missing_filename"))
    content = await _read_upload_limited(file, MAX_UPLOAD_BYTES)
    if not content:
        raise HTTPException(status_code=400, detail=t("formats.import.empty_file"))
    try:
        return import_project_from_bytes(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        logger.error("Project import runtime error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Project import failed")
        raise HTTPException(status_code=500, detail=t("formats.import.parse_failed")) from exc


@router.post("/project/open-path", response_model=KanaProject)
def open_local_project(req: OpenPathRequest) -> KanaProject:
    try:
        target = require_authorized_path(req.file_path, mode="open")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if target.suffix.lower() not in get_allowed_open_exts():
        raise HTTPException(
            status_code=400,
            detail=t("formats.import.unsupported_format", ext=target.suffix or t("formats.no_extension")),
        )
    if not target.is_file():
        raise HTTPException(status_code=404, detail=t("formats.import.file_not_found"))
    if target.stat().st_size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=t("formats.import.file_too_large"))

    try:
        proj = import_project_from_bytes(target.name, target.read_bytes(), source_path=str(target))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        logger.error("Local open runtime error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Local open failed")
        raise HTTPException(status_code=500, detail=t("formats.import.local_parse_failed")) from exc

    # Hydrate project-bound notepad pages for external formats (.vsqx/.vpr/.ccs/.svp/.mid/etc.)
    if target.suffix.lower() not in NATIVE_PROJECT_EXTS:
        saved_np = _load_companion_notepad(target)
        if saved_np is not None:
            saved_pages, saved_active_id = saved_np
            proj.notepad_pages = saved_pages
            if saved_active_id:
                cur_state = proj.editor_state or EditorState()
                proj.editor_state = cur_state.model_copy(
                    update={"active_notepad_page_id": saved_active_id}
                )
    return proj


@router.post("/lyrics/analyze", response_model=LyricAnalysisResult)
def analyze_lyrics(req: AnalyzeRequest) -> LyricAnalysisResult:
    return analyze_lyrics_by_language(
        raw_text=req.raw_text,
        rules=req.rules,
        reading_overrides=req.reading_overrides,
    )


@router.post("/lyrics/align", response_model=AlignmentReport)
def align_lyrics(req: AlignRequest) -> AlignmentReport:
    return align_lyrics_to_notes(
        notes=req.notes,
        raw_lyric_text=req.raw_lyric_text,
        rules=req.rules,
        anchor_note_index=req.anchor_note_index,
        slur_spans=req.slur_spans,
        reading_overrides=req.reading_overrides,
    )


@router.post("/structure/detect")
def detect_structure(req: AutoStructureRequest) -> dict[str, object]:
    sections, slots = auto_detect_structure(
        notes=req.notes,
        phrase_gap_ticks=req.phrase_gap_ticks,
        section_gap_ticks=req.section_gap_ticks,
        max_phrases_per_section=req.max_phrases_per_section,
        preserve_lyrics=req.preserve_lyrics,
    )
    return {
        "sections": [s.model_dump() for s in sections],
        "slots": [sl.model_dump() for sl in slots],
    }


@router.post("/lyrics/align-slots", response_model=StructuredAlignmentReport)
def align_slots(req: AlignSlotsRequest) -> StructuredAlignmentReport:
    return align_slots_to_notes(
        notes=req.notes,
        sections=req.sections,
        slots=req.slots,
        rules=req.rules,
    )


@router.post("/lyrics/bulk-fill-slots", response_model=StructuredAlignmentReport)
def bulk_fill_slots(req: BulkFillSlotsRequest) -> StructuredAlignmentReport:
    filled_slots = distribute_bulk_lyrics_to_slots(req.slots, req.bulk_text, rules=req.rules)
    return align_slots_to_notes(
        notes=req.notes,
        sections=req.sections,
        slots=filled_slots,
        rules=req.rules,
    )


@router.post("/lyrics/clipboard")
def build_clipboard(req: ClipboardRequest) -> dict[str, str]:
    text = format_clipboard_text(req.notes, engine=req.engine, separator=req.separator)
    return {"text": text}


@router.post("/project/export")
def export_project(req: ExportRequest) -> Response:
    dest = None
    if req.output_path is not None:
        try:
            dest = require_authorized_path(req.output_path, mode="save")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if dest.suffix.lower() not in get_allowed_export_exts():
            raise HTTPException(status_code=400, detail=t("formats.export.unsupported_ext", ext=dest.suffix))

    try:
        data, filename = export_project_to_bytes(
            req.project,
            req.target_engine,
            target_plugin=req.target_plugin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        logger.error("Export runtime error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail=t("formats.export.failed")) from exc

    if dest is not None:
        try:
            atomic_write_bytes(dest, data)
        except Exception as exc:
            logger.exception("Atomic export write failed")
            raise HTTPException(status_code=500, detail=t("formats.export.write_failed")) from exc
        if dest.suffix.lower() not in NATIVE_PROJECT_EXTS:
            active_np = req.project.editor_state.active_notepad_page_id if req.project.editor_state else None
            _save_companion_notepad(dest, req.project.notepad_pages, active_np)
        return JSONResponse(
            content={"saved": True, "path": str(dest), "bytes": len(data)},
        )

    encoded_name = quote(filename)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "X-Utatan-Filename": encoded_name,
        },
    )


@router.post("/project/save-in-place")
def save_in_place(req: InPlaceSaveRequest) -> dict[str, object]:
    if not req.project.source_path:
        raise HTTPException(status_code=400, detail=t("formats.patch.no_source_path"))
    if not req.project.tracks or req.track_index < 0 or req.track_index >= len(req.project.tracks):
        raise HTTPException(status_code=400, detail=t("formats.patch.invalid_track_index"))

    try:
        source_file = require_authorized_path(req.project.source_path, mode="save")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if source_file.suffix.lower() not in IN_PLACE_PATCHABLE_EXTS:
        raise HTTPException(status_code=400, detail=t("formats.patch.unsupported_format"))

    raw_pre = req.project.metadata.get("vsqx_pre_measure_ticks") if isinstance(req.project.metadata, dict) else 0
    try:
        pre_measure_ticks = max(0, int(raw_pre or 0))
    except (TypeError, ValueError):
        pre_measure_ticks = 0

    try:
        if req.patch_all_tracks and len(req.project.tracks) > 1:
            patched, backup = apply_in_place_patch_tracks(
                source_path=source_file,
                tracks=req.project.tracks,
                sync_geometry=req.sync_geometry,
                create_backup=req.create_backup,
                pre_measure_ticks=pre_measure_ticks,
            )
        else:
            trk = req.project.tracks[req.track_index]
            patched, backup = apply_in_place_patch(
                source_path=source_file,
                notes=trk.notes,
                track_index=req.track_index,
                sync_geometry=req.sync_geometry,
                create_backup=req.create_backup,
                pre_measure_ticks=pre_measure_ticks,
            )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t("formats.patch.source_not_found")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("In-place patch failed")
        raise HTTPException(status_code=500, detail=t("formats.patch.failed")) from exc

    active_np = req.project.editor_state.active_notepad_page_id if req.project.editor_state else None
    _save_companion_notepad(source_file, req.project.notepad_pages, active_np)

    return {
        "patched": True,
        "path": str(patched),
        "backup_path": str(backup) if backup else None,
        "patched_tracks": len(req.project.tracks) if (req.patch_all_tracks and len(req.project.tracks) > 1) else 1,
    }


@router.post("/project/save-utatan")
def save_utatan_project(req: SaveUtatanRequest) -> Response:
    """Save native .utatan project (schema 2.1 with full multi-track + editor_state) locally or as download."""
    dest: Optional[Path] = None
    if req.output_path is not None:
        try:
            dest = require_authorized_path(req.output_path, mode="save")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if dest.suffix.lower() not in NATIVE_PROJECT_EXTS:
            raise HTTPException(status_code=400, detail=t("formats.save.invalid_native_ext"))

    portable = req.project.model_copy(deep=True)
    portable.schema_version = "2.1"
    portable.source_path = None
    portable.can_in_place_patch = False
    payload = portable.model_dump_json(indent=2).encode("utf-8")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=t("formats.save.payload_too_large"))

    if dest is not None:
        try:
            atomic_write_bytes(dest, payload)
        except Exception as exc:
            logger.exception("Failed to save .utatan project")
            raise HTTPException(status_code=500, detail=t("formats.save.failed")) from exc
        return JSONResponse(content={"saved": True, "path": str(dest), "bytes": len(payload)})

    safe_stem = sanitize_filename_stem(req.project.name, fallback="Untitled")
    safe_name = quote(f"{safe_stem}.utatan")
    return Response(
        content=payload,
        media_type="application/json",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}",
            "X-Utatan-Filename": safe_name,
        },
    )


@router.post("/project/save-draft")
@router.post("/project/save-kroll")
def save_draft(project: KanaProject) -> Response:
    # Strip machine-local paths from exported portable .utatan drafts
    portable = project.model_copy(deep=True)
    portable.schema_version = "2.1"
    portable.source_path = None
    portable.can_in_place_patch = False
    payload = portable.model_dump_json(indent=2).encode("utf-8")
    safe_stem = sanitize_filename_stem(project.name, fallback="Untitled")
    safe_name = quote(f"{safe_stem}.utatan")
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}"},
    )


@router.get("/session/autosave")
def get_session_autosave() -> dict[str, object]:
    with _AUTOSAVE_LOCK:
        target = _get_autosave_path()
        if target is None or not target.is_file():
            return {"has_autosave": False, "project": None}
        try:
            if target.stat().st_size > MAX_UPLOAD_BYTES:
                return {"has_autosave": False, "project": None}
            raw = json.loads(target.read_bytes().decode("utf-8"))
            proj = KanaProject.model_validate(raw)
            proj.source_path = None
            proj.can_in_place_patch = False
            if proj.tracks:
                proj.active_track_index = max(0, min(proj.active_track_index, len(proj.tracks) - 1))
            return {
                "has_autosave": True,
                "project": proj.model_dump(),
                "updated_at": target.stat().st_mtime,
            }
        except Exception:
            logger.warning("Ignoring unreadable session autosave file")
            return {"has_autosave": False, "project": None}


@router.post("/session/autosave")
def save_session_autosave(project: KanaProject) -> dict[str, object]:
    portable = project.model_copy(deep=True)
    portable.schema_version = "2.1"
    portable.source_path = None
    portable.can_in_place_patch = False
    payload = portable.model_dump_json().encode("utf-8")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=t("common.autosave.too_large"))
    with _AUTOSAVE_LOCK:
        target = _get_autosave_path()
        if target is None:
            return {"saved": False}
        try:
            atomic_write_bytes(target, payload)
        except OSError:
            logger.warning("Could not write session autosave")
            return {"saved": False}
    return {"saved": True, "bytes": len(payload)}


@router.delete("/session/autosave")
def delete_session_autosave() -> dict[str, object]:
    with _AUTOSAVE_LOCK:
        target = _get_autosave_path()
        if target is not None and os.path.lexists(target) and _is_safe_regular_or_absent(target):
            try:
                target.unlink()
            except OSError:
                pass
    return {"cleared": True}


def load_saved_preferences_dict() -> dict[str, Any]:
    with _PREFERENCES_LOCK:
        target = _get_preferences_path(create_dir=False)
        if target is None or not os.path.lexists(target):
            return {}
        try:
            info = target.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or stat.S_ISLNK(info.st_mode)
                or _is_reparse_point(info)
                or info.st_nlink != 1
                or info.st_size > MAX_PREFERENCES_BYTES
            ):
                return {}
            with target.open("rb") as fp:
                raw_bytes = fp.read(MAX_PREFERENCES_BYTES + 1)
            if len(raw_bytes) > MAX_PREFERENCES_BYTES:
                return {}
            data = json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant)
            return data if isinstance(data, dict) else {}
        except Exception:
            logger.warning("Ignoring unreadable preferences file")
            return {}


@router.get("/preferences")
def get_preferences() -> dict[str, Any]:
    data = load_saved_preferences_dict()
    if not data:
        return {"has_preferences": False, "preferences": {}}
    saved_lang = normalize_lang(data.get("uiLanguage"))
    if saved_lang is not None:
        set_runtime_lang(saved_lang)
    return {"has_preferences": True, "preferences": data}


@router.post("/preferences")
async def save_preferences(request: Request) -> dict[str, Any]:
    # Enforce hard pre-parse request ceiling before JSON decoding to prevent memory spikes
    preparse_limit = MAX_PREFERENCES_BYTES + 4096
    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > preparse_limit:
            raise HTTPException(status_code=400, detail=t("common.prefs.too_large"))
    try:
        parsed_body = json.loads(buf.decode("utf-8"), parse_constant=_reject_json_constant)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail=t("common.prefs.invalid_encoding")) from exc
    except _UnsupportedJsonConstantError as exc:
        raise HTTPException(status_code=400, detail=t("common.prefs.unsupported_constant")) from exc
    except ValueError as exc:
        msg = str(exc)
        if "Unsupported JSON constant" in msg or "Invalid JSON constant" in msg:
            raise HTTPException(status_code=400, detail=t("common.prefs.unsupported_constant")) from exc
        raise HTTPException(status_code=422, detail=t("common.prefs.invalid_json")) from exc
    try:
        req = PreferencesSaveRequest.model_validate(parsed_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=t("common.prefs.invalid_schema")) from exc

    try:
        raw = json.dumps(
            req.preferences,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=t("common.prefs.unsupported_format")) from exc
    if len(raw) > MAX_PREFERENCES_BYTES:
        raise HTTPException(status_code=400, detail=t("common.prefs.too_large"))
    with _PREFERENCES_LOCK:
        target = _get_preferences_path(create_dir=True)
        if target is None:
            raise HTTPException(status_code=400, detail=t("common.prefs.path_unavailable"))
        try:
            atomic_write_bytes(target, raw)
        except OSError as exc:
            logger.warning("Could not write preferences file: %s", exc)
            raise HTTPException(status_code=500, detail=t("common.prefs.save_failed")) from exc
    if "uiLanguage" in req.preferences:
        norm_lang = normalize_lang(req.preferences.get("uiLanguage"))
        if norm_lang is not None:
            set_runtime_lang(norm_lang)
    if "renderDevice" in req.preferences or "renderCpuThreads" in req.preferences:
        changed = apply_preferences_compute_config(req.preferences)
        if changed:
            await anyio.to_thread.run_sync(diffsinger_engine.reconfigure_compute)
            await anyio.to_thread.run_sync(embedded_singer.reconfigure_compute)
    return {"saved": True, "bytes": len(raw)}


class ProjectNotepadSaveRequest(BaseModel):
    source_path: str = Field(min_length=1, max_length=2048)
    pages: list[NotepadPage] = Field(default_factory=list, max_length=64)
    active_page_id: Optional[str] = Field(default=None, max_length=128)


@router.post("/notepad/project-save")
async def save_project_companion_notepad(request: Request) -> dict[str, Any]:
    """Persist project-bound notepad pages for an authorized locally-opened external project file."""
    preparse_limit = MAX_NOTEPAD_SYNC_BYTES + 4096
    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > preparse_limit:
            raise HTTPException(status_code=400, detail=t("common.notepad.project_too_large"))
    try:
        parsed_body = json.loads(buf.decode("utf-8"), parse_constant=_reject_json_constant)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail=t("common.notepad.project_invalid_encoding")) from exc
    except _UnsupportedJsonConstantError as exc:
        raise HTTPException(status_code=400, detail=t("common.notepad.project_unsupported_constant")) from exc
    except ValueError as exc:
        msg = str(exc)
        if "Unsupported JSON constant" in msg or "Invalid JSON constant" in msg:
            raise HTTPException(status_code=400, detail=t("common.notepad.project_unsupported_constant")) from exc
        raise HTTPException(status_code=422, detail=t("common.notepad.project_invalid_json")) from exc
    try:
        req = ProjectNotepadSaveRequest.model_validate(parsed_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=t("common.notepad.project_invalid_schema")) from exc

    try:
        target = require_authorized_path(req.source_path, mode="open")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if target.suffix.lower() in NATIVE_PROJECT_EXTS:
        # Native .utatan/.kroll projects store notepad_pages directly inside the project file itself
        return {"saved": False, "reason": "native_project"}
    if target.suffix.lower() not in get_allowed_open_exts():
        raise HTTPException(status_code=400, detail=t("common.notepad.project_unsupported_type"))

    ok = await anyio.to_thread.run_sync(
        _save_companion_notepad, target, req.pages, req.active_page_id
    )
    if not ok:
        raise HTTPException(status_code=400, detail=t("common.notepad.project_save_failed"))
    return {"saved": True}


class NotepadSyncStateRequest(BaseModel):
    project_id: str = Field(default="", max_length=128)
    project_name: str = Field(default="", max_length=256)
    pages: list[NotepadPage] = Field(default_factory=list, max_length=64)
    active_page_id: str = Field(default="np_1", max_length=128)
    theme: str = Field(default="obsidian", max_length=32)
    accent: str = Field(default="#2DD4BF", max_length=64)
    accent_soft: str = Field(default="rgba(45, 212, 191, 0.14)", max_length=64)
    accent_glow: str = Field(default="rgba(45, 212, 191, 0.42)", max_length=64)
    is_light: bool = False
    show_tooltips: bool = True
    ui_language: Optional[str] = Field(default=None, max_length=16)
    sticky_prefs: Optional[dict[str, Any]] = None
    load_epoch: int = Field(default=0, ge=0)
    revision: int = Field(default=0, ge=0)


@router.get("/notepad/state")
def get_notepad_live_state() -> dict[str, Any]:
    """Return the live in-memory notepad state mirror shared across desktop windows."""
    with _NOTEPAD_STATE_LOCK:
        if _NOTEPAD_LIVE_STATE is None:
            return {"has_state": False, "state": None}
        return {"has_state": True, "state": json.loads(json.dumps(_NOTEPAD_LIVE_STATE))}


@router.post("/notepad/state")
async def save_notepad_live_state(request: Request) -> dict[str, Any]:
    """Update the in-memory notepad state mirror for standalone desktop window synchronization."""
    global _NOTEPAD_LIVE_STATE
    preparse_limit = MAX_NOTEPAD_SYNC_BYTES + 4096
    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > preparse_limit:
            raise HTTPException(status_code=400, detail=t("common.notepad.sync_too_large"))
    try:
        parsed_body = json.loads(buf.decode("utf-8"), parse_constant=_reject_json_constant)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail=t("common.notepad.sync_invalid_encoding")) from exc
    except _UnsupportedJsonConstantError as exc:
        raise HTTPException(status_code=400, detail=t("common.notepad.sync_unsupported_constant")) from exc
    except ValueError as exc:
        msg = str(exc)
        if "Unsupported JSON constant" in msg or "Invalid JSON constant" in msg:
            raise HTTPException(status_code=400, detail=t("common.notepad.sync_unsupported_constant")) from exc
        raise HTTPException(status_code=422, detail=t("common.notepad.sync_invalid_json")) from exc
    try:
        req = NotepadSyncStateRequest.model_validate(parsed_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=t("common.notepad.sync_invalid_schema")) from exc

    accent = req.accent.strip()
    if not _HEX_COLOR_RE.match(accent):
        accent = "#2DD4BF"
    accent_soft = req.accent_soft.strip()
    if not _RGBA_COLOR_RE.match(accent_soft):
        accent_soft = "rgba(45, 212, 191, 0.14)"
    accent_glow = req.accent_glow.strip()
    if not _RGBA_COLOR_RE.match(accent_glow):
        accent_glow = "rgba(45, 212, 191, 0.42)"

    pages_payload = [p.model_dump() for p in req.pages]
    if not pages_payload:
        pages_payload = [{"id": "np_1", "title": "01", "content": "", "updated_at": None}]
    active_id = req.active_page_id
    if not any(p["id"] == active_id for p in pages_payload):
        active_id = pages_payload[0]["id"]

    next_state: dict[str, Any] = {
        "project_id": req.project_id,
        "project_name": req.project_name,
        "pages": pages_payload,
        "active_page_id": active_id,
        "theme": req.theme,
        "accent": accent,
        "accent_soft": accent_soft,
        "accent_glow": accent_glow,
        "is_light": bool(req.is_light),
        "show_tooltips": bool(req.show_tooltips),
        "sticky_prefs": req.sticky_prefs if isinstance(req.sticky_prefs, dict) else None,
        "load_epoch": int(req.load_epoch),
        "revision": int(req.revision),
    }
    norm_ui_lang = normalize_lang(req.ui_language) if req.ui_language is not None else None
    if norm_ui_lang is not None:
        next_state["ui_language"] = norm_ui_lang
    try:
        encoded = json.dumps(next_state, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=t("common.notepad.sync_unsupported_format")) from exc
    if len(encoded) > MAX_NOTEPAD_SYNC_BYTES:
        raise HTTPException(status_code=400, detail=t("common.notepad.sync_too_large"))

    with _NOTEPAD_STATE_LOCK:
        cur = _NOTEPAD_LIVE_STATE
        cur_pid = str(cur.get("project_id", "")) if cur is not None else ""
        cur_epoch = int(cur.get("load_epoch", 0)) if cur is not None else 0
        cur_rev = int(cur.get("revision", 0)) if cur is not None else 0
        # Never allow an unhydrated empty project_id to overwrite a live project's mirror
        if cur is not None and cur_pid and not req.project_id:
            return {"saved": False, "revision": cur_rev, "load_epoch": cur_epoch, "stale": True}
        if (
            cur is None
            or req.load_epoch > cur_epoch
            or (
                req.load_epoch == cur_epoch
                and (
                    (req.project_id and req.project_id != cur_pid)
                    or req.revision >= cur_rev
                )
            )
        ):
            _NOTEPAD_LIVE_STATE = next_state
            return {
                "saved": True,
                "revision": next_state["revision"],
                "load_epoch": next_state["load_epoch"],
                "stale": False,
            }
        return {"saved": False, "revision": cur_rev, "load_epoch": cur_epoch, "stale": True}


class AudioComputeUpdateRequest(BaseModel):
    mode: Optional[Literal["auto", "gpu", "cpu"]] = None
    cpu_threads: Optional[int] = Field(default=None, ge=0, le=32)


def _build_compute_status() -> dict[str, Any]:
    cfg = get_compute_config()
    return {
        **cfg,
        "diffsinger": diffsinger_engine.get_runtime_info(),
        "voicevox": embedded_singer.get_compute_info(),
    }


@router.get("/audio/compute")
def get_audio_compute_status() -> dict[str, Any]:
    """Return shared GPU/CPU compute config and live execution backends for DiffSinger & VOICEVOX."""
    return _build_compute_status()


@router.post("/audio/compute")
async def update_audio_compute_config(req: AudioComputeUpdateRequest) -> dict[str, Any]:
    """Switch rendering device mode (auto/gpu/cpu) and CPU thread count live across engines."""
    changed, _ = set_compute_config(mode=req.mode, cpu_threads=req.cpu_threads)
    if changed:
        await anyio.to_thread.run_sync(diffsinger_engine.reconfigure_compute)
    # Always await embedded_singer.reconfigure_compute (holds _init_lock & fast-returns if converged)
    # so concurrent requests never return an in-flight stale VOICEVOX backend status.
    await anyio.to_thread.run_sync(embedded_singer.reconfigure_compute)
    return _build_compute_status()


_BUILTIN_PORTRAIT_EXTS: tuple[str, ...] = (".png", ".webp", ".jpg", ".jpeg", ".bmp")


def _portrait_response(content: bytes, media_type: str) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )


def _get_builtin_voicevox_portrait_dirs() -> list[Path]:
    dirs: list[Path] = []
    seen: set[Path] = set()
    candidates: list[Optional[Path]] = []
    vb_root = get_voicebanks_dir(create=False)
    if vb_root is not None:
        candidates.append(vb_root.parent / "portraits" / "voicevox")
    session_dir = get_session_data_dir()
    if session_dir is not None:
        candidates.append(session_dir / "portraits" / "voicevox")
    for cand in candidates:
        if cand is None or not os.path.lexists(cand):
            continue
        if not _has_safe_existing_ancestors(cand) or not _is_safe_dir(cand):
            continue
        try:
            res = cand.resolve()
        except OSError:
            continue
        if res not in seen:
            seen.add(res)
            dirs.append(res)
    return dirs


def _find_builtin_voicevox_portrait(
    singer_id: int,
    vv_dirs: Optional[list[Path]] = None,
) -> Optional[tuple[Path, Path, int]]:
    if type(singer_id) is not int or singer_id < 0 or singer_id > 999_999:
        return None
    dirs = vv_dirs if vv_dirs is not None else _get_builtin_voicevox_portrait_dirs()
    for vv_dir in dirs:
        for ext in _BUILTIN_PORTRAIT_EXTS:
            cand = vv_dir / f"{singer_id}{ext}"
            if not os.path.lexists(cand):
                continue
            quick = validate_portrait_file_quick(cand, vv_dir)
            if quick is not None:
                return quick[0], vv_dir, quick[2]
    return None


@router.get("/voicebank/builtin/status")
def get_builtin_singer_status() -> dict[str, object]:
    """Return embedded in-process AI Japanese singing engine status and available singers."""
    raw_status = embedded_singer.get_status(block_if_unloaded=True)
    if not isinstance(raw_status, dict):
        return raw_status
    status = dict(raw_status)
    raw_singers = status.get("singers")
    if isinstance(raw_singers, list):
        vv_dirs = _get_builtin_voicevox_portrait_dirs()
        enriched: list[object] = []
        for singer in raw_singers:
            if not isinstance(singer, dict):
                enriched.append(singer)
                continue
            item = dict(singer)
            sid = item.get("id")
            hit = _find_builtin_voicevox_portrait(sid, vv_dirs) if (vv_dirs and type(sid) is int) else None
            if hit is not None:
                item["has_portrait"] = True
                item["portrait_url"] = f"/api/voicebank/builtin/{sid}/portrait?v={hit[2]}"
            else:
                item["has_portrait"] = False
                item["portrait_url"] = None
            enriched.append(item)
        status["singers"] = enriched
    return status


@router.get("/voicebank/builtin/{singer_id}/portrait")
async def get_builtin_singer_portrait(singer_id: int) -> Response:
    """Serve optional user-supplied local custom portrait for a built-in VOICEVOX singer."""
    if singer_id < 0 or singer_id > 999_999:
        raise HTTPException(status_code=400, detail=t("common.voicebank.builtin_invalid_id"))

    def _load_custom() -> Optional[tuple[bytes, str]]:
        for vv_dir in _get_builtin_voicevox_portrait_dirs():
            for ext in _BUILTIN_PORTRAIT_EXTS:
                cand = vv_dir / f"{singer_id}{ext}"
                if not os.path.lexists(cand):
                    continue
                loaded = read_safe_portrait_file(cand, vv_dir)
                if loaded is not None:
                    return loaded[0], loaded[1]
        return None

    result = await anyio.to_thread.run_sync(_load_custom)
    if result is None:
        raise HTTPException(status_code=404, detail=t("common.voicebank.builtin_no_portrait"))
    return _portrait_response(result[0], result[1])


@router.post("/voicebank/builtin/render")
@router.post("/audio/render-ai")
async def render_builtin_singer_preview(req: BuiltinSingerRenderRequest) -> Response:
    """Synthesize Japanese singing audio in-process using embedded VOICEVOX Core + s0.vvm."""
    tempos = req.tempos or [TempoPoint(position=0, bpm=128.0)]
    render_kwargs: dict[str, Any] = {
        "notes": req.notes,
        "tempos": tempos,
        "singer_id": req.singer_id,
        "ticks_per_beat": req.ticks_per_beat,
    }
    if req.params is not None:
        render_kwargs["params"] = req.params
    try:
        wav_bytes = await anyio.to_thread.run_sync(
            functools.partial(embedded_singer.render_notes_to_wav, **render_kwargs)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=t("common.voicebank.builtin_unavailable")) from exc
    return Response(content=wav_bytes, media_type="audio/wav")


@router.get("/voicebank/catalog")
async def get_voicebank_catalog() -> dict[str, Any]:
    """Return curated DiffSinger voicebank catalog, vocoder status, installed banks, and downloads."""
    return await anyio.to_thread.run_sync(voicebank_manager.get_catalog_state)


@router.post("/voicebank/catalog/refresh")
async def refresh_voicebank_catalog(req: VoicebankCatalogRefreshRequest) -> dict[str, Any]:
    """Refresh remote voicebank catalog in worker thread, falling back cleanly to built-in catalog."""
    return await anyio.to_thread.run_sync(voicebank_manager.refresh_remote_catalog, req.use_mirrors)


@router.post("/voicebank/download")
async def download_voicebanks(req: VoicebankDownloadRequest) -> dict[str, Any]:
    """Enqueue selected DiffSinger voicebanks (and shared vocoder when required) for download."""
    try:
        return await anyio.to_thread.run_sync(
            functools.partial(
                voicebank_manager.enqueue_downloads,
                req.bank_ids,
                use_mirrors=req.use_mirrors,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/voicebank/download/cancel")
async def cancel_voicebank_download(req: VoicebankDownloadCancelRequest) -> dict[str, Any]:
    """Cancel a specific queued/active voicebank download or all pending downloads."""
    try:
        return await anyio.to_thread.run_sync(voicebank_manager.cancel_download, req.bank_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/voicebank/diffsinger/import-local")
async def import_local_diffsinger_voicebank(req: DiffSingerLocalImportRequest) -> dict[str, Any]:
    """Import a user-authorized local DiffSinger .zip/.oudep archive or extracted directory."""
    try:
        authorized_path = require_authorized_diffsinger_import_path(req.path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        imported = await anyio.to_thread.run_sync(voicebank_manager.import_local_bank, authorized_path)
        state = await anyio.to_thread.run_sync(voicebank_manager.get_catalog_state)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Local DiffSinger voicebank import failed")
        raise HTTPException(status_code=500, detail=t("common.voicebank.diffsinger_import_failed")) from exc

    return {
        **state,
        "imported": imported,
    }


@router.post("/voicebank/diffsinger/render")
@router.post("/audio/render-diffsinger")
async def render_diffsinger_preview(req: DiffSingerRenderRequest) -> Response:
    """Synthesize multilingual singing audio via OpenUtau DiffSinger ONNX in a worker thread."""
    try:
        clean_id = validate_bank_id(req.bank_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tempos = req.tempos or [TempoPoint(position=0, bpm=128.0)]
    render_kwargs: dict[str, Any] = {
        "bank_id": clean_id,
        "notes": req.notes,
        "tempos": tempos,
        "speaker": req.speaker,
        "language": req.language,
        "ticks_per_beat": req.ticks_per_beat,
        "fast_preview": req.fast_preview,
    }
    if req.params is not None:
        render_kwargs["params"] = req.params

    def _render_with_lead() -> tuple[bytes, float]:
        diffsinger_engine.reset_thread_render_meta()
        data = diffsinger_engine.render_notes_to_wav(**render_kwargs)
        return data, diffsinger_engine.get_thread_lead_in_sec()

    try:
        wav_bytes, lead_in_sec = await anyio.to_thread.run_sync(_render_with_lead)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("DiffSinger render failed")
        raise HTTPException(status_code=500, detail=t("common.voicebank.diffsinger_render_failed")) from exc

    lead_in_sec = max(0.0, float(lead_in_sec))
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={"X-Utatan-Lead-In-Sec": f"{lead_in_sec:.6f}"},
    )


@router.post("/audio/expression-curves")
async def predict_expression_curves(req: ExpressionCurvesRequest) -> dict[str, Any]:
    """Predict lightweight AI baseline pitch and variance expression curves without vocoder synthesis."""
    tempos = req.tempos or [TempoPoint(position=0, bpm=128.0)]

    if req.engine == "diffsinger":
        if not req.bank_id:
            raise HTTPException(status_code=400, detail=t("common.audio.curves_missing_bank_id"))
        try:
            clean_id = validate_bank_id(req.bank_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            return await anyio.to_thread.run_sync(
                functools.partial(
                    diffsinger_engine.predict_expression_curves,
                    bank_id=clean_id,
                    notes=req.notes,
                    tempos=tempos,
                    speaker=req.speaker,
                    language=req.language,
                    ticks_per_beat=req.ticks_per_beat,
                    params=req.params,
                )
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("DiffSinger expression curve prediction failed")
            raise HTTPException(status_code=500, detail=t("common.audio.diffsinger_curves_failed")) from exc

    try:
        return await anyio.to_thread.run_sync(
            functools.partial(
                embedded_singer.predict_expression_curves,
                notes=req.notes,
                tempos=tempos,
                singer_id=req.singer_id,
                ticks_per_beat=req.ticks_per_beat,
                params=req.params,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=t("common.voicebank.builtin_engine_unavailable")) from exc
    except Exception as exc:
        logger.exception("Embedded singer expression curve prediction failed")
        raise HTTPException(status_code=500, detail=t("common.audio.builtin_curves_failed")) from exc


@router.post("/audio/ai-retake")
async def trigger_ai_retake(req: AiRetakeRequest) -> dict[str, Any]:
    """Apply a regional AI retake seed to DiffSinger expression curves and return updated curves + region."""
    if req.end_tick <= req.start_tick:
        raise HTTPException(status_code=400, detail=t("common.audio.retake_invalid_range"))
    if not req.notes:
        raise HTTPException(status_code=400, detail=t("common.audio.retake_empty_notes"))

    try:
        clean_id = validate_bank_id(req.bank_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tempos = req.tempos or [TempoPoint(position=0, bpm=128.0)]
    merged_params = req.params.model_copy(deep=True) if req.params is not None else TrackParams()

    hit_idx: Optional[int] = None
    for idx, region in enumerate(merged_params.retake_regions):
        if (
            region.start_tick == req.start_tick
            and region.end_tick == req.end_tick
            and region.target == req.target
        ):
            hit_idx = idx
            break

    if hit_idx is not None:
        prev_region = merged_params.retake_regions[hit_idx]
        applied_region = AiRetakeRegion(
            id=prev_region.id,
            start_tick=req.start_tick,
            end_tick=req.end_tick,
            target=req.target,
            seed=req.seed,
            take_index=min(32, int(prev_region.take_index) + 1),
        )
        merged_params.retake_regions[hit_idx] = applied_region
    else:
        applied_region = AiRetakeRegion(
            id=f"rtk_{uuid.uuid4().hex[:10]}",
            start_tick=req.start_tick,
            end_tick=req.end_tick,
            target=req.target,
            seed=req.seed,
            take_index=0,
        )
        if len(merged_params.retake_regions) >= MAX_RETAKE_REGIONS:
            merged_params.retake_regions = merged_params.retake_regions[-(MAX_RETAKE_REGIONS - 1) :]
        merged_params.retake_regions.append(applied_region)

    try:
        result = await anyio.to_thread.run_sync(
            functools.partial(
                diffsinger_engine.predict_expression_curves,
                bank_id=clean_id,
                notes=req.notes,
                tempos=tempos,
                speaker=req.speaker,
                language=req.language,
                ticks_per_beat=req.ticks_per_beat,
                params=merged_params,
            )
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("DiffSinger AI retake failed")
        raise HTTPException(status_code=500, detail=t("common.audio.retake_failed")) from exc

    return {
        **result,
        "applied_region": applied_region.model_dump(),
    }


@router.get("/voicebank/diffsinger/{bank_id}/portrait")
async def get_diffsinger_portrait(
    bank_id: str,
    speaker: Optional[str] = None,
) -> Response:
    """Serve validated standalone portrait (with optional speaker variant) for an installed DiffSinger bank."""
    try:
        clean_id = validate_bank_id(bank_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_speaker = speaker.strip() if isinstance(speaker, str) and speaker.strip() else None
    if clean_speaker is not None and len(clean_speaker) > 128:
        clean_speaker = None

    result = await anyio.to_thread.run_sync(
        voicebank_manager.load_bank_portrait_bytes,
        clean_id,
        clean_speaker,
    )
    if result is None:
        raise HTTPException(status_code=404, detail=t("common.voicebank.no_portrait"))
    return _portrait_response(result[0], result[1])


@router.delete("/voicebank/{bank_id}")
async def uninstall_voicebank(bank_id: str) -> dict[str, Any]:
    """Validate bank_id, uninstall the DiffSinger voicebank or vocoder, and evict engine caches."""
    try:
        clean_id = validate_bank_id(bank_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        removed = await anyio.to_thread.run_sync(voicebank_manager.uninstall_bank, clean_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("Voicebank uninstall failed")
        raise HTTPException(status_code=500, detail=t("common.voicebank.uninstall_failed")) from exc

    diffsinger_engine.evict_bank(clean_id)
    if not removed:
        raise HTTPException(status_code=404, detail=t("common.voicebank.not_installed", bank_id=clean_id))

    state = await anyio.to_thread.run_sync(voicebank_manager.get_catalog_state)
    return {
        **state,
        "removed": True,
        "bank_id": clean_id,
    }


@router.post("/voicebank/utau/load")
def load_utau_bank(req: UtauLoadRequest) -> dict[str, object]:
    try:
        vb_dir = require_authorized_voicebank_dir(req.dir_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        vb = load_utau_voicebank(vb_dir)
    except OSError as exc:
        logger.exception("UTAU voicebank scan failed")
        raise HTTPException(status_code=500, detail=t("common.voicebank.utau_scan_failed")) from exc
    if vb.entry_count == 0:
        raise HTTPException(status_code=400, detail=t("common.voicebank.utau_no_samples"))
    vb_id = f"vb_{abs(hash(str(vb.root_dir))) % 10**9}"
    with _VOICEBANK_LOCK:
        if len(_LOADED_VOICEBANKS) >= 16 and vb_id not in _LOADED_VOICEBANKS:
            _LOADED_VOICEBANKS.pop(next(iter(_LOADED_VOICEBANKS)))
        _LOADED_VOICEBANKS[vb_id] = vb
    has_portrait = vb.portrait_path is not None and vb.portrait_mtime_ns is not None
    portrait_url = (
        f"/api/voicebank/utau/{vb_id}/portrait?v={vb.portrait_mtime_ns}"
        if has_portrait
        else None
    )
    return {
        "voicebank_id": vb_id,
        "name": vb.name,
        "entry_count": vb.entry_count,
        "has_portrait": has_portrait,
        "portrait_url": portrait_url,
        "portrait_opacity": vb.portrait_opacity,
        "portrait_height": vb.portrait_height,
        "portrait_kind": vb.portrait_kind if has_portrait else None,
    }


@router.get("/voicebank/utau/{voicebank_id}/portrait")
async def get_utau_portrait(voicebank_id: str) -> Response:
    """Serve validated standalone portrait or avatar for a loaded UTAU voicebank."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", voicebank_id or ""):
        raise HTTPException(status_code=400, detail=t("common.voicebank.utau_invalid_id"))
    with _VOICEBANK_LOCK:
        vb = _LOADED_VOICEBANKS.get(voicebank_id)
    if vb is None or vb.portrait_path is None:
        raise HTTPException(status_code=404, detail=t("common.voicebank.utau_no_portrait"))

    loaded = await anyio.to_thread.run_sync(read_safe_portrait_file, vb.portrait_path, vb.root_dir)
    if loaded is None:
        raise HTTPException(status_code=404, detail=t("common.voicebank.utau_portrait_invalid"))
    return _portrait_response(loaded[0], loaded[1])


@router.post("/voicebank/utau/render")
def render_utau_preview(req: UtauRenderRequest) -> Response:
    with _VOICEBANK_LOCK:
        vb = _LOADED_VOICEBANKS.get(req.voicebank_id)
    if vb is None:
        raise HTTPException(status_code=404, detail=t("common.voicebank.utau_not_loaded"))
    try:
        wav_bytes = render_utau_audition_wav(
            vb=vb,
            notes=req.notes,
            tempos=req.tempos,
            ticks_per_beat=req.ticks_per_beat,
        )
    except Exception as exc:
        logger.exception("UTAU render failed")
        raise HTTPException(status_code=500, detail=t("common.voicebank.utau_render_failed")) from exc
    return Response(content=wav_bytes, media_type="audio/wav")


@router.post("/voicebank/voicevox/singers")
def get_voicevox_singers(req: VoicevoxSingersRequest) -> dict[str, object]:
    try:
        safe_url = assert_loopback_http_url(req.base_url)
        singers = list_voicevox_singers(safe_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=t("common.voicebank.voicevox_unreachable")) from exc
    return {"singers": singers}


@router.post("/voicebank/voicevox/render")
def render_voicevox_preview(req: VoicevoxRenderRequest) -> Response:
    try:
        wav_bytes = render_voicevox_singing_wav(
            notes=req.notes,
            tempos=req.tempos,
            base_url=req.base_url,
            singer_style_id=req.singer_id,
            ticks_per_beat=req.ticks_per_beat,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("VOICEVOX render failed")
        raise HTTPException(status_code=503, detail=t("common.voicebank.voicevox_render_failed")) from exc
    return Response(content=wav_bytes, media_type="audio/wav")


class UpdateActionRequest(BaseModel):
    use_mirrors: bool = False


@router.get("/update/status")
def get_update_status() -> dict[str, object]:
    return update_manager.get_status()


@router.post("/update/check")
def check_for_updates(req: UpdateActionRequest) -> dict[str, object]:
    return update_manager.check(use_mirrors=req.use_mirrors)


@router.post("/update/download")
def download_and_install_update(req: UpdateActionRequest) -> dict[str, object]:
    try:
        return update_manager.start_download_and_apply(use_mirrors=req.use_mirrors)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/update/cancel")
def cancel_update() -> dict[str, object]:
    return update_manager.cancel()


@router.post("/update/open-release")
def open_update_release_page() -> dict[str, str]:
    try:
        url = update_manager.open_release_page()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"url": url}
