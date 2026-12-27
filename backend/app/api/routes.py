"""FastAPI routes for Utatan workbench with strict file-I/O authorization and sanitization."""

from __future__ import annotations

import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.adapters.format_hub import (
    ENGINE_FORMAT_MAP,
    EXT_TO_PLUGIN,
    IN_PLACE_PATCHABLE_EXTS,
    create_demo_project,
    export_project_to_bytes,
    import_project_from_bytes,
    list_supported_formats,
)
from app.adapters.in_place_patcher import apply_in_place_patch, atomic_write_bytes
from app.audio.embedded_singer import embedded_singer
from app.audio.utau_voicebank import UtauVoicebank, load_utau_voicebank, render_utau_audition_wav
from app.audio.voicevox_client import list_voicevox_singers, render_voicevox_singing_wav
from app.core.models import (
    AlignmentReport,
    EngineType,
    KanaProject,
    LyricAnalysisResult,
    NoteItem,
    PhraseSlot,
    SectionItem,
    StructuredAlignmentReport,
    TempoPoint,
    VocalRulesConfig,
)
from app.core.runtime_paths import get_version
from app.core.security import (
    INSTANCE_ID,
    MAX_UPLOAD_BYTES,
    assert_loopback_http_url,
    require_authorized_path,
    require_authorized_voicebank_dir,
    sanitize_filename_stem,
)
from app.core.updater import update_manager
from app.japanese.aligner import (
    align_lyrics_to_notes,
    align_slots_to_notes,
    auto_detect_structure,
    distribute_bulk_lyrics_to_slots,
    format_clipboard_text,
)
from app.japanese.analyzer import analyze_japanese_lyrics

logger = logging.getLogger("utatan.api")
router = APIRouter(prefix="/api")

ALLOWED_OPEN_EXTS = set(EXT_TO_PLUGIN.keys()) | {".utatan", ".kroll"}
ALLOWED_EXPORT_EXTS = {meta["ext"] for meta in ENGINE_FORMAT_MAP.values()} | {".utatan", ".kroll"}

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
    notes: list[NoteItem]
    tempos: list[TempoPoint] = Field(default_factory=lambda: [TempoPoint(position=0, bpm=128.0)])
    ticks_per_beat: int = 480


class ExternalHandoffRequest(BaseModel):
    project: KanaProject
    target_engine: EngineType
    slot_id: Optional[str] = None
    launch_app: bool = True


class AnalyzeRequest(BaseModel):
    raw_text: str
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class AlignRequest(BaseModel):
    notes: list[NoteItem]
    raw_lyric_text: str
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)
    anchor_note_index: int = 0
    slur_spans: dict[str, int] = Field(default_factory=dict)
    reading_overrides: dict[str, str] = Field(default_factory=dict)


class AlignSlotsRequest(BaseModel):
    notes: list[NoteItem]
    sections: list[SectionItem]
    slots: list[PhraseSlot]
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)


class AutoStructureRequest(BaseModel):
    notes: list[NoteItem]
    phrase_gap_ticks: int = Field(default=360, ge=60, le=3840)
    section_gap_ticks: int = Field(default=1200, ge=240, le=7680)
    max_phrases_per_section: int = Field(default=4, ge=1, le=16)
    preserve_lyrics: bool = True


class BulkFillSlotsRequest(BaseModel):
    notes: list[NoteItem]
    sections: list[SectionItem]
    slots: list[PhraseSlot]
    bulk_text: str
    rules: VocalRulesConfig = Field(default_factory=VocalRulesConfig)


class ClipboardRequest(BaseModel):
    notes: list[NoteItem]
    engine: EngineType = EngineType.V4
    separator: str = " "


class ExportRequest(BaseModel):
    project: KanaProject
    target_engine: EngineType
    output_path: Optional[str] = None


class OpenPathRequest(BaseModel):
    file_path: str


class InPlaceSaveRequest(BaseModel):
    project: KanaProject
    track_index: int = Field(default=0, ge=0)
    sync_geometry: bool = False
    create_backup: bool = True


async def _read_upload_limited(file: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 256)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Uploaded file exceeds size limit")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "utatan-backend", "instance_id": INSTANCE_ID}


@router.get("/formats")
def get_formats() -> dict[str, object]:
    return {"formats": list_supported_formats()}


@router.post("/project/demo", response_model=KanaProject)
def demo_project() -> KanaProject:
    proj = create_demo_project()
    trk = proj.tracks[0]
    report = align_slots_to_notes(
        notes=trk.notes,
        sections=trk.sections,
        slots=trk.slots,
        rules=proj.rules,
    )
    trk.notes = report.notes
    trk.sections = report.sections
    trk.slots = report.slots
    return proj


@router.post("/project/import", response_model=KanaProject)
async def import_uploaded_project(file: UploadFile = File(...)) -> KanaProject:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    content = await _read_upload_limited(file, MAX_UPLOAD_BYTES)
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")
    try:
        return import_project_from_bytes(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Project import failed")
        raise HTTPException(status_code=500, detail="Failed to parse project file") from exc


@router.post("/project/open-path", response_model=KanaProject)
def open_local_project(req: OpenPathRequest) -> KanaProject:
    try:
        target = require_authorized_path(req.file_path, mode="open")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if target.suffix.lower() not in ALLOWED_OPEN_EXTS:
        raise HTTPException(status_code=400, detail="Unsupported project extension")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Project file exceeds size limit")

    try:
        return import_project_from_bytes(target.name, target.read_bytes(), source_path=str(target))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Local open failed")
        raise HTTPException(status_code=500, detail="Failed to open local project") from exc


@router.post("/lyrics/analyze", response_model=LyricAnalysisResult)
def analyze_lyrics(req: AnalyzeRequest) -> LyricAnalysisResult:
    return analyze_japanese_lyrics(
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
    filled_slots = distribute_bulk_lyrics_to_slots(req.slots, req.bulk_text)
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
        if dest.suffix.lower() not in ALLOWED_EXPORT_EXTS:
            raise HTTPException(status_code=400, detail="Unsupported export extension")

    try:
        data, filename = export_project_to_bytes(req.project, req.target_engine)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail="Failed to export project") from exc

    if dest is not None:
        try:
            atomic_write_bytes(dest, data)
        except Exception as exc:
            logger.exception("Atomic export write failed")
            raise HTTPException(status_code=500, detail="Failed to save exported file") from exc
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
        raise HTTPException(status_code=400, detail="Project has no local source_path for in-place patching")
    if req.track_index < 0 or req.track_index >= len(req.project.tracks):
        raise HTTPException(status_code=400, detail="Invalid track_index")

    try:
        source_file = require_authorized_path(req.project.source_path, mode="save")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if source_file.suffix.lower() not in IN_PLACE_PATCHABLE_EXTS:
        raise HTTPException(status_code=400, detail="Only .vsqx, .vpr, .ccs, .svp support in-place patching")

    trk = req.project.tracks[req.track_index]
    try:
        patched, backup = apply_in_place_patch(
            source_path=source_file,
            notes=trk.notes,
            track_index=req.track_index,
            sync_geometry=req.sync_geometry,
            create_backup=req.create_backup,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Source file not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("In-place patch failed")
        raise HTTPException(status_code=500, detail="In-place patch failed") from exc

    return {
        "patched": True,
        "path": str(patched),
        "backup_path": str(backup) if backup else None,
    }


@router.post("/project/save-draft")
@router.post("/project/save-kroll")
def save_draft(project: KanaProject) -> Response:
    # Strip machine-local paths from exported portable .utatan drafts
    portable = project.model_copy(deep=True)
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


@router.get("/voicebank/builtin/status")
def get_builtin_singer_status() -> dict[str, object]:
    """Return embedded in-process AI Japanese singing engine status and available singers."""
    return embedded_singer.get_status(block_if_unloaded=True)


@router.post("/voicebank/builtin/render")
def render_builtin_singer_preview(req: BuiltinSingerRenderRequest) -> Response:
    """Synthesize Japanese singing audio in-process using embedded VOICEVOX Core + s0.vvm."""
    try:
        wav_bytes = embedded_singer.render_notes_to_wav(
            notes=req.notes,
            tempos=req.tempos,
            singer_id=req.singer_id,
            ticks_per_beat=req.ticks_per_beat,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Embedded AI singing synthesis unavailable") from exc
    return Response(content=wav_bytes, media_type="audio/wav")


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
        raise HTTPException(status_code=500, detail="Failed to scan UTAU voicebank directory") from exc
    if vb.entry_count == 0:
        raise HTTPException(status_code=400, detail="No valid oto.ini or WAV samples found in directory")
    vb_id = f"vb_{abs(hash(str(vb.root_dir))) % 10**9}"
    with _VOICEBANK_LOCK:
        if len(_LOADED_VOICEBANKS) >= 16 and vb_id not in _LOADED_VOICEBANKS:
            _LOADED_VOICEBANKS.pop(next(iter(_LOADED_VOICEBANKS)))
        _LOADED_VOICEBANKS[vb_id] = vb
    return {
        "voicebank_id": vb_id,
        "name": vb.name,
        "entry_count": vb.entry_count,
    }


@router.post("/voicebank/utau/render")
def render_utau_preview(req: UtauRenderRequest) -> Response:
    with _VOICEBANK_LOCK:
        vb = _LOADED_VOICEBANKS.get(req.voicebank_id)
    if vb is None:
        raise HTTPException(status_code=404, detail="Voicebank not loaded")
    try:
        wav_bytes = render_utau_audition_wav(
            vb=vb,
            notes=req.notes,
            tempos=req.tempos,
            ticks_per_beat=req.ticks_per_beat,
        )
    except Exception as exc:
        logger.exception("UTAU render failed")
        raise HTTPException(status_code=500, detail="UTAU audition render failed") from exc
    return Response(content=wav_bytes, media_type="audio/wav")


@router.post("/voicebank/voicevox/singers")
def get_voicevox_singers(req: VoicevoxSingersRequest) -> dict[str, object]:
    try:
        safe_url = assert_loopback_http_url(req.base_url)
        singers = list_voicevox_singers(safe_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Local VOICEVOX engine is not reachable") from exc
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
        raise HTTPException(status_code=503, detail="VOICEVOX singing synthesis failed") from exc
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


@router.post("/audition/handoff")
def external_engine_handoff(req: ExternalHandoffRequest) -> dict[str, object]:
    """
    Export active slot or track to a safe temporary preview project file and optionally
    open it with the OS-registered vocal synthesizer (Vocaloid 4/6, CeVIO AI, SynthV).
    Also writes the Synthesizer V live sync TSV payload for Utatan_Sync.lua.
    """
    preview_dir = Path(tempfile.gettempdir()) / "utatan_preview"
    if preview_dir.is_symlink():
        raise HTTPException(status_code=400, detail="Unsafe preview directory symlink")
    preview_dir.mkdir(parents=True, exist_ok=True)
    if preview_dir.is_symlink():
        raise HTTPException(status_code=400, detail="Unsafe preview directory symlink")

    proj_copy = req.project.model_copy(deep=True)
    if not proj_copy.tracks:
        raise HTTPException(status_code=400, detail="Project has no tracks")
    trk_idx = max(0, min(proj_copy.active_track_index, len(proj_copy.tracks) - 1))
    trk = proj_copy.tracks[trk_idx]

    if req.slot_id:
        slot_notes = [n for n in trk.notes if n.slot_id == req.slot_id]
        if slot_notes:
            min_start = min(n.start_pos for n in slot_notes)
            # Shift slot notes cleanly to bar 2 (480 ticks) for immediate audition in host app
            shift = min_start - 480
            trk.notes = [
                n.model_copy(update={"start_pos": max(0, n.start_pos - shift)})
                for n in slot_notes
            ]

    meta = ENGINE_FORMAT_MAP[req.target_engine]
    proj_copy.name = f"Utatan_Preview_{meta['tag']}"
    try:
        data, _ = export_project_to_bytes(proj_copy, req.target_engine)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("External handoff export failed")
        raise HTTPException(status_code=500, detail="Failed to build preview project") from exc

    out_path = preview_dir / f"utatan_preview_{req.target_engine.value}{meta['ext']}"
    tsv_path = preview_dir / "utatan_sync_notes.tsv"
    if out_path.is_symlink() or tsv_path.is_symlink():
        raise HTTPException(status_code=400, detail="Unsafe preview target symlink")

    # Also refresh SynthV TSV bridge file for Utatan_Sync.lua
    tsv_lines = []
    for n in sorted(trk.notes, key=lambda x: (x.start_pos, x.key_number)):
        start_pos = max(0, int(n.start_pos))
        length = max(1, int(n.length))
        key_num = max(0, min(127, int(n.key_number)))
        raw_lyr = "-" if n.is_slur else (n.custom_lyric or n.lyric or "あ")
        lyr = raw_lyr.replace("\t", " ").replace("\r", "").replace("\n", "")
        ph = (n.custom_phoneme or n.phoneme or "").replace("\t", " ").replace("\r", "").replace("\n", "")
        tsv_lines.append(f"{start_pos}\t{length}\t{key_num}\t{lyr}\t{ph}")

    try:
        atomic_write_bytes(out_path, data)
        atomic_write_bytes(tsv_path, "\n".join(tsv_lines).encode("utf-8"))
    except OSError as exc:
        logger.exception("External handoff write failed")
        raise HTTPException(status_code=500, detail="Failed to write preview files") from exc

    launched = False
    if req.launch_app and hasattr(os, "startfile"):
        try:
            os.startfile(str(out_path), "open")  # type: ignore[attr-defined]
            launched = True
        except OSError:
            launched = False

    return {
        "path": str(out_path),
        "launched": launched,
        "engine": req.target_engine.value,
    }
