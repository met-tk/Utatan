"""Thread-safe and async-safe live workspace store with transaction history and WebSocket broadcast."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import threading
import time
import uuid
import weakref
from typing import Any, Callable, Optional

from app.ai.schemas import (
    AiEvent,
    AiTransactionRecord,
    RevertMode,
    ToolExecutionContext,
    ToolExecutionRecord,
    TransactionSource,
    UiThemeSnapshot,
    WorkspaceSelection,
)
from app.core.models import KanaProject, TrackItem, TrackParams
from app.i18n import get_current_lang, t as _t

logger = logging.getLogger("utatan.ai.workspace")


class CheckpointRequiredError(ValueError):
    """Raised when single-step revert conflicts with later steps and checkpoint rollback is required."""

MAX_TRANSACTIONS = 100
MAX_ACTIVE_TURNS = 32
ACTIVE_TURN_TTL_SEC = 7200.0
MAX_WS_QUEUE_SIZE = 256

ALLOWED_UI_COMMANDS: frozenset[str] = frozenset(
    {
        "focus_range",
        "play_range",
        "toggle_play",
        "set_transport",
        "set_view",
        "request_save_confirmation",
    }
)

_GLOBAL_PROJECT_FIELDS: tuple[str, ...] = (
    "name",
    "ticks_per_beat",
    "tempos",
    "time_signatures",
    "rules",
    "active_track_index",
    "metadata",
)

_TRACK_META_FIELDS: tuple[str, ...] = (
    "name",
    "track_type",
    "muted",
    "solo",
    "volume",
    "color",
    "singer_id",
    "diffsinger_bank_id",
    "diffsinger_speaker",
    "lyric_language",
    "show_ghost",
)


@dataclass
class _TrackDiff:
    meta_fields: set[str] = field(default_factory=set)
    notes_changed: bool = False
    structure_changed: bool = False
    params_pitch_mode_changed: bool = False
    params_pitch_points_changed: bool = False
    params_curve_channels: set[str] = field(default_factory=set)
    params_morph_speaker_changed: bool = False
    params_phoneme_note_ids: set[str] = field(default_factory=set)
    params_retake_changed: bool = False
    params_seed_changed: bool = False

    def has_any_params_change(self) -> bool:
        return bool(
            self.params_pitch_mode_changed
            or self.params_pitch_points_changed
            or self.params_curve_channels
            or self.params_morph_speaker_changed
            or self.params_phoneme_note_ids
            or self.params_retake_changed
            or self.params_seed_changed
        )

    def has_any_change(self) -> bool:
        return bool(
            self.meta_fields
            or self.notes_changed
            or self.structure_changed
            or self.has_any_params_change()
        )


@dataclass
class _ProjectDiff:
    global_fields: set[str] = field(default_factory=set)
    notepad_changed: bool = False
    tracks_added: set[str] = field(default_factory=set)
    tracks_removed: set[str] = field(default_factory=set)
    tracks_reordered: bool = False
    track_diffs: dict[str, _TrackDiff] = field(default_factory=dict)


def _dump_list(items: list[Any]) -> list[dict[str, Any]]:
    return [item.model_dump() for item in items]


def _compute_track_diff(before: TrackItem, after: TrackItem) -> _TrackDiff:
    td = _TrackDiff()
    for fname in _TRACK_META_FIELDS:
        if getattr(before, fname) != getattr(after, fname):
            td.meta_fields.add(fname)

    if _dump_list(before.notes) != _dump_list(after.notes):
        td.notes_changed = True

    if (
        _dump_list(before.sections) != _dump_list(after.sections)
        or _dump_list(before.slots) != _dump_list(after.slots)
    ):
        td.structure_changed = True

    bp = before.params or TrackParams()
    ap = after.params or TrackParams()
    if bp.pitch_mode != ap.pitch_mode:
        td.params_pitch_mode_changed = True
    if _dump_list(bp.pitch_points) != _dump_list(ap.pitch_points):
        td.params_pitch_points_changed = True

    all_channels = set(bp.curves.keys()) | set(ap.curves.keys())
    for ch in all_channels:
        b_pts = _dump_list(bp.curves.get(ch, []))
        a_pts = _dump_list(ap.curves.get(ch, []))
        if b_pts != a_pts:
            td.params_curve_channels.add(ch)

    if bp.morph_target_speaker != ap.morph_target_speaker:
        td.params_morph_speaker_changed = True

    all_ov_ids = set(bp.phoneme_overrides.keys()) | set(ap.phoneme_overrides.keys())
    for nid in all_ov_ids:
        b_ov = bp.phoneme_overrides.get(nid)
        a_ov = ap.phoneme_overrides.get(nid)
        if (b_ov.model_dump() if b_ov else None) != (a_ov.model_dump() if a_ov else None):
            td.params_phoneme_note_ids.add(nid)

    if _dump_list(bp.retake_regions) != _dump_list(ap.retake_regions):
        td.params_retake_changed = True

    if bp.active_seed != ap.active_seed:
        td.params_seed_changed = True

    return td


def _compute_project_diff(before: KanaProject, after: KanaProject) -> _ProjectDiff:
    diff = _ProjectDiff()
    for fname in _GLOBAL_PROJECT_FIELDS:
        bv = getattr(before, fname)
        av = getattr(after, fname)
        b_cmp = bv.model_dump() if hasattr(bv, "model_dump") else (
            [x.model_dump() if hasattr(x, "model_dump") else x for x in bv]
            if isinstance(bv, list)
            else bv
        )
        a_cmp = av.model_dump() if hasattr(av, "model_dump") else (
            [x.model_dump() if hasattr(x, "model_dump") else x for x in av]
            if isinstance(av, list)
            else av
        )
        if b_cmp != a_cmp:
            diff.global_fields.add(fname)

    if _dump_list(before.notepad_pages) != _dump_list(after.notepad_pages):
        diff.notepad_changed = True

    b_map = {t.id: t for t in before.tracks}
    a_map = {t.id: t for t in after.tracks}
    b_ids = [t.id for t in before.tracks]
    a_ids = [t.id for t in after.tracks]

    diff.tracks_added = set(a_map.keys()) - set(b_map.keys())
    diff.tracks_removed = set(b_map.keys()) - set(a_map.keys())
    common_b = [tid for tid in b_ids if tid in a_map]
    common_a = [tid for tid in a_ids if tid in b_map]
    diff.tracks_reordered = common_b != common_a

    for tid in common_b:
        td = _compute_track_diff(b_map[tid], a_map[tid])
        if td.has_any_change():
            diff.track_diffs[tid] = td

    return diff


def _check_orthogonal_conflict(target_diff: _ProjectDiff, later_diff: _ProjectDiff) -> Optional[str]:
    """Return a localized conflict explanation if target_diff cannot be independently reverted/redone."""
    if target_diff.tracks_reordered and (
        later_diff.tracks_reordered or later_diff.tracks_added or later_diff.tracks_removed
    ):
        return _t("ai_core.tx.conflict.tracks_reordered")

    if target_diff.tracks_removed:
        if later_diff.tracks_reordered or later_diff.tracks_added or later_diff.tracks_removed:
            return _t("ai_core.tx.conflict.tracks_removed_struct")
        if target_diff.tracks_removed & set(later_diff.track_diffs.keys()):
            return _t("ai_core.tx.conflict.tracks_removed_ref")

    if target_diff.tracks_added:
        touched_by_later = set(later_diff.track_diffs.keys()) | later_diff.tracks_removed
        if target_diff.tracks_added & touched_by_later:
            return _t("ai_core.tx.conflict.tracks_added_edited")
        if later_diff.tracks_reordered:
            return _t("ai_core.tx.conflict.tracks_added_reordered")

    if target_diff.global_fields:
        overlap_global = target_diff.global_fields & later_diff.global_fields
        if overlap_global:
            return _t("ai_core.tx.conflict.global_overlap", fields=", ".join(sorted(overlap_global)))
        if (target_diff.global_fields & {"tempos", "ticks_per_beat", "rules"}) and (
            later_diff.track_diffs or later_diff.tracks_added or later_diff.tracks_removed
        ):
            return _t("ai_core.tx.conflict.global_tempo_rules")

    if target_diff.notepad_changed and later_diff.notepad_changed:
        return _t("ai_core.tx.conflict.notepad")

    for tid, td in target_diff.track_diffs.items():
        if tid in later_diff.tracks_removed:
            return _t("ai_core.tx.conflict.track_deleted")
        ltd = later_diff.track_diffs.get(tid)
        if ltd is None:
            continue
        if td.meta_fields & ltd.meta_fields:
            return _t(
                "ai_core.tx.conflict.track_meta",
                fields=", ".join(sorted(td.meta_fields & ltd.meta_fields)),
            )
        if td.notes_changed or td.structure_changed:
            if ltd.notes_changed or ltd.structure_changed or ltd.has_any_params_change():
                return _t("ai_core.tx.conflict.track_notes_dep")
        if td.has_any_params_change():
            if ltd.notes_changed or ltd.structure_changed:
                return _t("ai_core.tx.conflict.track_params_notes_dep")
            if td.params_pitch_mode_changed and (
                ltd.params_pitch_mode_changed
                or ltd.params_pitch_points_changed
                or "pitch_abs" in ltd.params_curve_channels
            ):
                return _t("ai_core.tx.conflict.pitch_mode")
            if td.params_pitch_points_changed and (
                ltd.params_pitch_points_changed or ltd.params_pitch_mode_changed
            ):
                return _t("ai_core.tx.conflict.pitch_points")
            shared_channels = td.params_curve_channels & ltd.params_curve_channels
            if shared_channels:
                return _t(
                    "ai_core.tx.conflict.curve_channels",
                    channels=", ".join(sorted(shared_channels)),
                )
            if td.params_morph_speaker_changed and (
                ltd.params_morph_speaker_changed or "timbre_morph" in ltd.params_curve_channels
            ):
                return _t("ai_core.tx.conflict.morph_speaker")
            if td.params_phoneme_note_ids & ltd.params_phoneme_note_ids:
                return _t("ai_core.tx.conflict.phoneme_overrides")
            if td.params_retake_changed and ltd.params_retake_changed:
                return _t("ai_core.tx.conflict.retake")
            if td.params_seed_changed and ltd.params_seed_changed:
                return _t("ai_core.tx.conflict.seed")

    return None


def _apply_orthogonal_patch(
    current: KanaProject,
    source_project: KanaProject,
    diff: _ProjectDiff,
    *,
    reverse: bool,
) -> KanaProject:
    """Apply changed fields from source_project onto current according to diff."""
    out = current.model_copy(deep=True)
    src = source_project.model_copy(deep=True)

    for fname in diff.global_fields:
        setattr(out, fname, getattr(src, fname))

    if diff.notepad_changed:
        out.notepad_pages = list(src.notepad_pages)

    # Track list additions / removals
    to_remove = diff.tracks_added if reverse else diff.tracks_removed
    to_insert = diff.tracks_removed if reverse else diff.tracks_added
    if to_remove:
        out.tracks = [t for t in out.tracks if t.id not in to_remove]
    if to_insert:
        src_map = {t.id: t for t in src.tracks}
        existing_ids = {t.id for t in out.tracks}
        for tid in [t.id for t in src.tracks if t.id in to_insert]:
            if tid not in existing_ids and tid in src_map:
                out.tracks.append(src_map[tid])

    if diff.tracks_reordered:
        src_order = {t.id: idx for idx, t in enumerate(src.tracks)}
        out.tracks.sort(key=lambda t: src_order.get(t.id, 10**6))

    # Per-track surgical patch
    src_by_id = {t.id: t for t in src.tracks}
    dst_by_id = {t.id: t for t in out.tracks}
    for tid, td in diff.track_diffs.items():
        dst_trk = dst_by_id.get(tid)
        src_trk = src_by_id.get(tid)
        if dst_trk is None or src_trk is None:
            continue
        for fname in td.meta_fields:
            setattr(dst_trk, fname, getattr(src_trk, fname))
        if td.notes_changed:
            dst_trk.notes = list(src_trk.notes)
        if td.structure_changed:
            dst_trk.sections = list(src_trk.sections)
            dst_trk.slots = list(src_trk.slots)
        if td.has_any_params_change():
            dst_p = dst_trk.params.model_copy(deep=True) if dst_trk.params is not None else TrackParams()
            src_p = src_trk.params.model_copy(deep=True) if src_trk.params is not None else TrackParams()
            if td.params_pitch_mode_changed:
                dst_p.pitch_mode = src_p.pitch_mode
            if td.params_pitch_points_changed:
                dst_p.pitch_points = list(src_p.pitch_points)
            for ch in td.params_curve_channels:
                if ch in src_p.curves and src_p.curves[ch]:
                    dst_p.curves[ch] = list(src_p.curves[ch])
                else:
                    dst_p.curves.pop(ch, None)
            if td.params_morph_speaker_changed:
                dst_p.morph_target_speaker = src_p.morph_target_speaker
            for nid in td.params_phoneme_note_ids:
                if nid in src_p.phoneme_overrides:
                    dst_p.phoneme_overrides[nid] = src_p.phoneme_overrides[nid]
                else:
                    dst_p.phoneme_overrides.pop(nid, None)
            if td.params_retake_changed:
                dst_p.retake_regions = list(src_p.retake_regions)
            if td.params_seed_changed:
                dst_p.active_seed = src_p.active_seed
            dst_trk.params = dst_p

    for idx, trk in enumerate(out.tracks):
        trk.index = idx
    if out.tracks:
        out.active_track_index = max(0, min(out.active_track_index, len(out.tracks) - 1))
    else:
        out.active_track_index = 0
    return out


def _merge_tick_ranges(
    a: Optional[tuple[int, int]],
    b: Optional[tuple[int, int]],
) -> Optional[tuple[int, int]]:
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), max(a[1], b[1]))


def _summarize_steps(steps: list[ToolExecutionRecord], explicit_title: str = "") -> tuple[str, str]:
    title_sep = _t("ai_core.tx.title_sep")
    summary_sep = _t("ai_core.tx.summary_sep")
    if explicit_title.strip():
        title = explicit_title.strip()
    elif not steps:
        title = _t("ai_core.tx.default_title")
    elif len(steps) == 1:
        title = steps[0].title or steps[0].tool_name
    else:
        seen_titles: list[str] = []
        for s in steps:
            step_title = s.title or s.tool_name
            if step_title not in seen_titles:
                seen_titles.append(step_title)
        head = title_sep.join(seen_titles[:2])
        title = (
            _t("ai_core.tx.title_many", head=head, count=len(steps))
            if len(seen_titles) > 2
            else _t("ai_core.tx.title_pair", head=head, count=len(steps))
        )

    summaries = [s.summary for s in steps if s.summary]
    if not summaries:
        summary = title
    elif len(summaries) <= 3:
        summary = summary_sep.join(summaries)
    else:
        summary = _t(
            "ai_core.tx.summary_many",
            head=summary_sep.join(summaries[:2]),
            count=len(steps),
        )
    return title, summary


@dataclass
class _WsSubscriber:
    client_id: str
    queue: asyncio.Queue[dict[str, Any]]
    loop: asyncio.AbstractEventLoop
    role: str = "main"


@dataclass
class _ActiveTurnState:
    key: str
    session_id: str
    turn_id: str
    source: TransactionSource
    title: str
    before_snapshot: Optional[dict[str, Any]] = None
    after_snapshot: Optional[dict[str, Any]] = None
    steps: list[ToolExecutionRecord] = field(default_factory=list)
    affected_track_ids: list[str] = field(default_factory=list)
    affected_range_ticks: Optional[tuple[int, int]] = None
    created_at: float = field(default_factory=time.time)
    lang: Optional[str] = None


class LiveWorkspaceStore:
    """Thread-safe and async-safe live project mirror, transaction manager, and WS hub."""

    def __init__(self, max_transactions: int = MAX_TRANSACTIONS) -> None:
        self._lock = threading.RLock()
        self._async_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )
        self._max_transactions = max(10, int(max_transactions))
        self._project: Optional[KanaProject] = None
        self._selection: WorkspaceSelection = WorkspaceSelection()
        self._theme: UiThemeSnapshot = UiThemeSnapshot()
        self._load_epoch: int = 0
        self._revision: int = 0
        self._readonly_mode: bool = False
        self._external_mcp_enabled: bool = True
        self._ws_subscribers: dict[str, _WsSubscriber] = {}
        self._transactions: list[AiTransactionRecord] = []
        self._active_turns: dict[str, _ActiveTurnState] = {}
        self._active_turn_order: list[str] = []
        self._activity_listeners: list[Callable[[AiEvent], Any]] = []
        self._primary_activity_callback: Optional[Callable[[AiEvent], Any]] = None

    def get_async_lock(self) -> asyncio.Lock:
        """Return an asyncio.Lock bound cleanly to the current running event loop."""
        loop = asyncio.get_running_loop()
        with self._lock:
            lock = self._async_locks.get(loop)
            if lock is None:
                lock = asyncio.Lock()
                self._async_locks[loop] = lock
            return lock

    def reset(self) -> None:
        """Reset all in-memory state (primarily for unit tests)."""
        with self._lock:
            self._project = None
            self._selection = WorkspaceSelection()
            self._theme = UiThemeSnapshot()
            self._load_epoch = 0
            self._revision = 0
            self._readonly_mode = False
            self._external_mcp_enabled = True
            self._ws_subscribers.clear()
            self._transactions.clear()
            self._active_turns.clear()
            self._active_turn_order.clear()
            self._activity_listeners.clear()
            self._primary_activity_callback = None

    # ------------------------------------------------------------------
    # Global mode & activity listener hooks
    # ------------------------------------------------------------------

    def set_readonly_mode(self, enabled: bool) -> bool:
        with self._lock:
            self._readonly_mode = bool(enabled)
            return self._readonly_mode

    def is_readonly_mode(self) -> bool:
        with self._lock:
            return self._readonly_mode

    def set_external_mcp_enabled(self, enabled: bool) -> bool:
        with self._lock:
            self._external_mcp_enabled = bool(enabled)
            return self._external_mcp_enabled

    def is_external_mcp_enabled(self) -> bool:
        with self._lock:
            return self._external_mcp_enabled

    def set_activity_callback(self, callback: Optional[Callable[[AiEvent], Any]]) -> None:
        """Register or clear the primary external activity callback (used by session_manager)."""
        with self._lock:
            self._primary_activity_callback = callback

    def add_activity_listener(self, callback: Callable[[AiEvent], Any]) -> None:
        with self._lock:
            if callback not in self._activity_listeners:
                self._activity_listeners.append(callback)

    def remove_activity_listener(self, callback: Callable[[AiEvent], Any]) -> None:
        with self._lock:
            if callback in self._activity_listeners:
                self._activity_listeners.remove(callback)

    def emit_activity(self, event: AiEvent) -> None:
        """Invoke registered activity callbacks without blocking the caller."""
        with self._lock:
            callbacks: list[Callable[[AiEvent], Any]] = []
            if self._primary_activity_callback is not None:
                callbacks.append(self._primary_activity_callback)
            callbacks.extend(self._activity_listeners)

        for cb in callbacks:
            try:
                res = cb(event)
                if asyncio.iscoroutine(res):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(res)
                    except RuntimeError:
                        res.close()
            except Exception as exc:
                logger.debug("Activity listener raised error: %s", exc)

    # ------------------------------------------------------------------
    # Live workspace state synchronization
    # ------------------------------------------------------------------

    def has_project(self) -> bool:
        with self._lock:
            return self._project is not None

    def get_project_copy(self) -> Optional[KanaProject]:
        with self._lock:
            return self._project.model_copy(deep=True) if self._project is not None else None

    def set_project(
        self,
        project: KanaProject | dict[str, Any],
        *,
        selection: Optional[WorkspaceSelection | dict[str, Any]] = None,
        theme: Optional[UiThemeSnapshot | dict[str, Any]] = None,
        load_epoch: Optional[int] = None,
        revision: Optional[int] = None,
        clear_transactions: bool = False,
    ) -> dict[str, Any]:
        """Unconditionally mount or replace the live workspace project."""
        proj = project if isinstance(project, KanaProject) else KanaProject.model_validate(project)
        with self._lock:
            self._project = proj.model_copy(deep=True)
            if selection is not None:
                self._selection = (
                    selection
                    if isinstance(selection, WorkspaceSelection)
                    else WorkspaceSelection.model_validate(selection)
                )
            if theme is not None:
                self._theme = (
                    theme
                    if isinstance(theme, UiThemeSnapshot)
                    else UiThemeSnapshot.model_validate(theme)
                )
            if load_epoch is not None:
                self._load_epoch = max(0, int(load_epoch))
            if revision is not None:
                self._revision = max(0, int(revision))
            else:
                self._revision += 1
            if clear_transactions:
                self._transactions.clear()
                self._active_turns.clear()
                self._active_turn_order.clear()
            return {
                "accepted": True,
                "stale": False,
                "load_epoch": self._load_epoch,
                "revision": self._revision,
                "project_id": self._project.project_id,
            }

    def sync_from_frontend(
        self,
        project: Optional[KanaProject | dict[str, Any]] = None,
        *,
        selection: Optional[WorkspaceSelection | dict[str, Any]] = None,
        theme: Optional[UiThemeSnapshot | dict[str, Any]] = None,
        load_epoch: int = 0,
        revision: int = 0,
        force: bool = False,
    ) -> dict[str, Any]:
        """Ingest debounced live state from the main workbench window with epoch/revision ordering."""
        parsed_proj = (
            None
            if project is None
            else (project if isinstance(project, KanaProject) else KanaProject.model_validate(project))
        )
        parsed_sel = (
            None
            if selection is None
            else (
                selection
                if isinstance(selection, WorkspaceSelection)
                else WorkspaceSelection.model_validate(selection)
            )
        )
        parsed_theme = (
            None
            if theme is None
            else (
                theme
                if isinstance(theme, UiThemeSnapshot)
                else UiThemeSnapshot.model_validate(theme)
            )
        )
        in_epoch = max(0, int(load_epoch))
        in_rev = max(0, int(revision))

        with self._lock:
            if parsed_theme is not None:
                self._theme = parsed_theme
            if parsed_sel is not None:
                self._selection = parsed_sel

            if parsed_proj is None:
                return {
                    "accepted": True,
                    "stale": False,
                    "load_epoch": self._load_epoch,
                    "revision": self._revision,
                    "project_id": self._project.project_id if self._project else None,
                }

            cur_pid = self._project.project_id if self._project is not None else ""
            is_new_project = (
                self._project is None
                or in_epoch > self._load_epoch
                or (bool(parsed_proj.project_id) and parsed_proj.project_id != cur_pid)
            )
            if force or is_new_project or (in_epoch == self._load_epoch and in_rev >= self._revision):
                if is_new_project and self._project is not None and parsed_proj.project_id != cur_pid:
                    self._transactions.clear()
                    self._active_turns.clear()
                    self._active_turn_order.clear()
                self._project = parsed_proj.model_copy(deep=True)
                self._load_epoch = max(self._load_epoch, in_epoch) if not force else in_epoch
                self._revision = in_rev
                return {
                    "accepted": True,
                    "stale": False,
                    "load_epoch": self._load_epoch,
                    "revision": self._revision,
                    "project_id": self._project.project_id,
                }

            return {
                "accepted": False,
                "stale": True,
                "load_epoch": self._load_epoch,
                "revision": self._revision,
                "project_id": self._project.project_id if self._project else None,
            }

    def update_selection(self, selection: WorkspaceSelection | dict[str, Any]) -> WorkspaceSelection:
        parsed = (
            selection
            if isinstance(selection, WorkspaceSelection)
            else WorkspaceSelection.model_validate(selection)
        )
        with self._lock:
            self._selection = parsed
            return self._selection.model_copy(deep=True)

    def update_theme(self, theme: UiThemeSnapshot | dict[str, Any]) -> UiThemeSnapshot:
        parsed = (
            theme if isinstance(theme, UiThemeSnapshot) else UiThemeSnapshot.model_validate(theme)
        )
        with self._lock:
            self._theme = parsed
            return self._theme.model_copy(deep=True)

    def get_state_snapshot(self, *, include_project: bool = True) -> dict[str, Any]:
        """Return a thread-safe snapshot of workspace metadata, selection, theme, and optional project."""
        with self._lock:
            active_track_name: Optional[str] = None
            active_track_id: Optional[str] = None
            if self._project is not None and self._project.tracks:
                idx = max(0, min(self._project.active_track_index, len(self._project.tracks) - 1))
                active_track_name = self._project.tracks[idx].name
                active_track_id = self._project.tracks[idx].id

            main_connected = any(sub.role == "main" for sub in self._ws_subscribers.values())
            snap: dict[str, Any] = {
                "connected": self._project is not None,
                "main_ws_connected": main_connected,
                "ws_subscriber_count": len(self._ws_subscribers),
                "project_id": self._project.project_id if self._project else None,
                "project_name": self._project.name if self._project else None,
                "active_track_index": self._project.active_track_index if self._project else 0,
                "active_track_id": active_track_id,
                "active_track_name": active_track_name,
                "track_count": len(self._project.tracks) if self._project else 0,
                "load_epoch": self._load_epoch,
                "revision": self._revision,
                "readonly_mode": self._readonly_mode,
                "external_mcp_enabled": self._external_mcp_enabled,
                "selection": self._selection.model_dump(),
                "theme": self._theme.model_dump(),
                "transaction_count": len(self._transactions),
            }
            if include_project:
                snap["project"] = self._project.model_dump() if self._project is not None else None
            return snap

    # ------------------------------------------------------------------
    # WebSocket subscriber hub & UI commands
    # ------------------------------------------------------------------

    def register_ws(self, role: str = "main") -> tuple[str, asyncio.Queue[dict[str, Any]]]:
        """Register a WebSocket subscriber on the current event loop."""
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=MAX_WS_QUEUE_SIZE)
        client_id = f"ws_{uuid.uuid4().hex[:10]}"
        sub = _WsSubscriber(client_id=client_id, queue=q, loop=loop, role=role or "main")
        with self._lock:
            self._ws_subscribers[client_id] = sub
        return client_id, q

    def unregister_ws(self, client_id: str) -> None:
        with self._lock:
            self._ws_subscribers.pop(client_id, None)

    def has_main_ws(self) -> bool:
        with self._lock:
            return any(sub.role == "main" for sub in self._ws_subscribers.values())

    def broadcast_ws(
        self,
        message: dict[str, Any],
        *,
        target_role: Optional[str] = None,
    ) -> int:
        """Broadcast a JSON-serializable message to connected WebSocket subscribers."""
        with self._lock:
            subscribers = list(self._ws_subscribers.values())

        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        delivered = 0
        for sub in subscribers:
            if target_role is not None and sub.role != target_role:
                continue
            if sub.loop.is_closed():
                continue

            def _enqueue(q: asyncio.Queue[dict[str, Any]] = sub.queue, msg: dict[str, Any] = message) -> None:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

            if running_loop is sub.loop:
                _enqueue()
                delivered += 1
            else:
                try:
                    sub.loop.call_soon_threadsafe(_enqueue)
                    delivered += 1
                except RuntimeError:
                    continue
        return delivered

    def broadcast_ui_command(
        self,
        command: str,
        payload: Optional[dict[str, Any]] = None,
        *,
        session_id: str = "",
        turn_id: str = "",
    ) -> dict[str, Any]:
        """Broadcast a safe UI control command to the main workbench window."""
        if command not in ALLOWED_UI_COMMANDS:
            raise ValueError(_t("ai_core.ws.unsupported_ui_command", command=command))
        data = dict(payload or {})
        msg = {
            "type": "ui_command",
            "command": command,
            "payload": data,
            "timestamp": time.time(),
        }
        delivered = self.broadcast_ws(msg)
        self.emit_activity(
            AiEvent(
                type="ui_command",
                session_id=session_id,
                turn_id=turn_id,
                payload={"command": command, "payload": data, "delivered": delivered},
            )
        )
        return {"command": command, "payload": data, "delivered": delivered}

    # ------------------------------------------------------------------
    # Transaction session lifecycle (turn aggregation + named steps)
    # ------------------------------------------------------------------

    @staticmethod
    def _turn_key(session_id: str, turn_id: str) -> str:
        return f"{session_id}:{turn_id}"

    def _prune_active_turns_locked(self) -> None:
        now = time.time()
        expired = [
            k
            for k, st in self._active_turns.items()
            if (now - st.created_at) > ACTIVE_TURN_TTL_SEC
        ]
        for k in expired:
            self._active_turns.pop(k, None)
            if k in self._active_turn_order:
                self._active_turn_order.remove(k)
        while len(self._active_turns) >= MAX_ACTIVE_TURNS and self._active_turn_order:
            oldest = self._active_turn_order.pop(0)
            self._active_turns.pop(oldest, None)

    def begin_turn_transaction(
        self,
        session_id: str,
        turn_id: str,
        source: TransactionSource = "api",
        title: str = "",
        *,
        lang: Optional[str] = None,
    ) -> str:
        """Open a trusted internal turn transaction context to aggregate consecutive tool mutations."""
        if not session_id or not turn_id:
            raise ValueError(_t("ai_core.tx.invalid_session_turn"))
        if source == "external_mcp":
            raise ValueError(_t("ai_core.tx.external_mcp_forbidden"))
        key = self._turn_key(session_id, turn_id)
        eff_lang = lang or get_current_lang()
        with self._lock:
            self._prune_active_turns_locked()
            before = self._project.model_dump() if self._project is not None else None
            state = _ActiveTurnState(
                key=key,
                session_id=session_id,
                turn_id=turn_id,
                source=source,
                title=title.strip(),
                before_snapshot=before,
                lang=eff_lang,
            )
            self._active_turns[key] = state
            if key in self._active_turn_order:
                self._active_turn_order.remove(key)
            self._active_turn_order.append(key)
        return key

    def get_active_turn_lang(self, session_id: str, turn_id: str) -> Optional[str]:
        """Return the UI language captured when the given active turn transaction started."""
        if not session_id or not turn_id:
            return None
        key = self._turn_key(session_id, turn_id)
        with self._lock:
            st = self._active_turns.get(key)
            return st.lang if st is not None else None

    def get_active_turn_context(
        self,
        preferred_source: Optional[TransactionSource] = None,
    ) -> Optional[tuple[str, str, TransactionSource]]:
        """Return (session_id, turn_id, source) for the active turn matching preferred_source if any."""
        with self._lock:
            for key in reversed(self._active_turn_order):
                st = self._active_turns.get(key)
                if st is None:
                    continue
                if preferred_source is None or st.source == preferred_source:
                    return st.session_id, st.turn_id, st.source
            return None

    def _append_transaction_locked(self, tx: AiTransactionRecord) -> None:
        self._transactions.append(tx)
        if len(self._transactions) > self._max_transactions:
            self._transactions = self._transactions[-self._max_transactions :]

    def _finalize_turn_state_locked(
        self,
        st: _ActiveTurnState,
        *,
        override_title: Optional[str] = None,
        override_summary: Optional[str] = None,
    ) -> Optional[AiTransactionRecord]:
        if not st.steps or st.before_snapshot is None or st.after_snapshot is None:
            return None
        title, summary = _summarize_steps(st.steps, override_title or st.title)
        if override_summary:
            summary = override_summary
        tx = AiTransactionRecord(
            session_id=st.session_id,
            turn_id=st.turn_id,
            source=st.source,
            title=title,
            summary=summary,
            steps=list(st.steps),
            affected_track_ids=list(st.affected_track_ids),
            affected_range_ticks=st.affected_range_ticks,
            created_at=time.time(),
            reverted=False,
            before_snapshot=st.before_snapshot,
            after_snapshot=st.after_snapshot,
        )
        self._append_transaction_locked(tx)
        return tx

    def _broadcast_applied_tx(self, tx: AiTransactionRecord, *, is_redo: bool = False) -> None:
        with self._lock:
            rev = self._revision
            epoch = self._load_epoch
        self.broadcast_ws(
            {
                "type": "apply_transaction",
                "tx_id": tx.id,
                "title": tx.title,
                "summary": tx.summary,
                "source": tx.source,
                "is_redo": is_redo,
                "transaction": tx.to_public_dict(),
                "before_project": tx.before_snapshot,
                "after_project": tx.after_snapshot,
                "project": tx.after_snapshot,
                "affected_track_ids": list(tx.affected_track_ids),
                "affected_range_ticks": (
                    list(tx.affected_range_ticks) if tx.affected_range_ticks is not None else None
                ),
                "load_epoch": epoch,
                "revision": rev,
                "timestamp": time.time(),
            }
        )
        self.emit_activity(
            AiEvent(
                type="transaction_redone" if is_redo else "transaction_committed",
                session_id=tx.session_id,
                turn_id=tx.turn_id,
                payload={"transaction": tx.to_public_dict(), "revision": rev},
            )
        )
        if tx.source == "external_mcp" and not is_redo:
            self.emit_activity(
                AiEvent(
                    type="external_mcp_activity",
                    session_id=tx.session_id,
                    turn_id=tx.turn_id,
                    payload={"transaction": tx.to_public_dict(), "revision": rev},
                )
            )

    def mark_step(
        self,
        session_id: str,
        turn_id: str,
        title: str,
        *,
        source: TransactionSource = "api",
    ) -> Optional[AiTransactionRecord]:
        """Close the current accumulated sub-step (if dirty) and rename the next step on an existing trusted turn."""
        if not session_id or not turn_id or source == "external_mcp":
            return None
        key = self._turn_key(session_id, turn_id)
        committed: Optional[AiTransactionRecord] = None
        with self._lock:
            st = self._active_turns.get(key)
            if st is None:
                # Never allocate new _active_turns entries outside trusted begin_turn_transaction
                return None

            if st.steps:
                committed = self._finalize_turn_state_locked(st)
                st.steps = []
                st.affected_track_ids = []
                st.affected_range_ticks = None
                st.before_snapshot = self._project.model_dump() if self._project is not None else None
                st.after_snapshot = None
            elif st.before_snapshot is None and self._project is not None:
                st.before_snapshot = self._project.model_dump()
            st.title = title.strip()

        if committed is not None:
            self._broadcast_applied_tx(committed, is_redo=False)
        return committed

    def commit_turn_transaction(
        self,
        session_id: str,
        turn_id: str,
        *,
        title: Optional[str] = None,
        summary: Optional[str] = None,
    ) -> Optional[AiTransactionRecord]:
        """Finalize and commit any pending mutations accumulated during a turn."""
        key = self._turn_key(session_id, turn_id)
        committed: Optional[AiTransactionRecord] = None
        with self._lock:
            st = self._active_turns.pop(key, None)
            if key in self._active_turn_order:
                self._active_turn_order.remove(key)
            if st is not None:
                committed = self._finalize_turn_state_locked(
                    st, override_title=title, override_summary=summary
                )

        if committed is not None:
            self._broadcast_applied_tx(committed, is_redo=False)
        return committed

    def apply_mutation(
        self,
        new_project: KanaProject,
        step: ToolExecutionRecord,
        *,
        ctx: Optional[ToolExecutionContext] = None,
        tx_title: Optional[str] = None,
    ) -> tuple[Optional[AiTransactionRecord], int]:
        """Atomically apply a project mutation, merging into active turn or committing standalone."""
        eff_ctx = ctx or ToolExecutionContext()
        committed_tx: Optional[AiTransactionRecord] = None
        preview_payload: Optional[dict[str, Any]] = None

        with self._lock:
            if self._project is None:
                raise RuntimeError(_t("ai_core.ws.no_project"))
            before_snap = self._project.model_dump()
            after_proj = new_project.model_copy(deep=True)
            after_snap = after_proj.model_dump()
            self._project = after_proj
            self._revision += 1
            cur_rev = self._revision
            cur_epoch = self._load_epoch

            key = (
                self._turn_key(eff_ctx.session_id, eff_ctx.turn_id)
                if eff_ctx.session_id and eff_ctx.turn_id
                else ""
            )
            st = self._active_turns.get(key) if key else None
            if st is not None:
                if st.before_snapshot is None:
                    st.before_snapshot = before_snap
                st.after_snapshot = after_snap
                st.steps.append(step)
                for tid in step.affected_track_ids:
                    if tid not in st.affected_track_ids:
                        st.affected_track_ids.append(tid)
                st.affected_range_ticks = _merge_tick_ranges(
                    st.affected_range_ticks, step.affected_range_ticks
                )
                if eff_ctx.step_label and not st.title:
                    st.title = eff_ctx.step_label
                preview_payload = {
                    "type": "workspace_preview",
                    "session_id": st.session_id,
                    "turn_id": st.turn_id,
                    "step": step.model_dump(),
                    "project": after_snap,
                    "affected_track_ids": list(step.affected_track_ids),
                    "affected_range_ticks": (
                        list(step.affected_range_ticks) if step.affected_range_ticks else None
                    ),
                    "load_epoch": cur_epoch,
                    "revision": cur_rev,
                    "timestamp": time.time(),
                }
            else:
                title, summary = _summarize_steps([step], tx_title or eff_ctx.step_label or "")
                tx = AiTransactionRecord(
                    session_id=eff_ctx.session_id,
                    turn_id=eff_ctx.turn_id,
                    source=eff_ctx.source,
                    title=title,
                    summary=summary,
                    steps=[step],
                    affected_track_ids=list(step.affected_track_ids),
                    affected_range_ticks=step.affected_range_ticks,
                    created_at=time.time(),
                    reverted=False,
                    before_snapshot=before_snap,
                    after_snapshot=after_snap,
                )
                self._append_transaction_locked(tx)
                committed_tx = tx

        if preview_payload is not None:
            self.broadcast_ws(preview_payload)
            self.emit_activity(
                AiEvent(
                    type="tool_step_recorded",
                    session_id=eff_ctx.session_id,
                    turn_id=eff_ctx.turn_id,
                    payload={"step": step.model_dump(), "revision": cur_rev},
                )
            )
        elif committed_tx is not None:
            self._broadcast_applied_tx(committed_tx, is_redo=False)

        return committed_tx, cur_rev

    # ------------------------------------------------------------------
    # Transaction inspection, revert (checkpoint/single), and redo
    # ------------------------------------------------------------------

    def list_transactions(
        self,
        *,
        limit: int = 50,
        include_reverted: bool = True,
        include_snapshots: bool = False,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(self._max_transactions, int(limit)))
        with self._lock:
            items = [
                tx
                for tx in self._transactions
                if include_reverted or not tx.reverted
            ][-lim:]
            if include_snapshots:
                return [tx.model_dump() for tx in items]
            return [tx.to_public_dict() for tx in items]

    def get_transaction(self, tx_id: str) -> Optional[AiTransactionRecord]:
        with self._lock:
            for tx in self._transactions:
                if tx.id == tx_id:
                    return tx.model_copy(deep=True)
            return None

    def revert_transaction(
        self,
        tx_id: str,
        mode: RevertMode = "checkpoint",
    ) -> dict[str, Any]:
        """Revert an AI transaction via full checkpoint rollback or conflict-checked single rollback."""
        if mode not in ("checkpoint", "single"):
            raise ValueError(_t("ai_core.tx.unsupported_revert_mode", mode=mode))

        with self._lock:
            if self._project is None:
                raise RuntimeError(_t("ai_core.tx.no_project_revert"))

            idx = next((i for i, t in enumerate(self._transactions) if t.id == tx_id), -1)
            if idx < 0:
                raise KeyError(_t("ai_core.tx.not_found", tx_id=tx_id))

            target_tx = self._transactions[idx]
            if target_tx.reverted:
                raise ValueError(_t("ai_core.tx.already_reverted"))

            before_proj = KanaProject.model_validate(target_tx.before_snapshot)
            after_proj = KanaProject.model_validate(target_tx.after_snapshot)
            reverted_ids: list[str] = []
            affected_tracks: list[str] = list(target_tx.affected_track_ids)

            if mode == "checkpoint":
                self._project = before_proj
                self._revision += 1
                for j in range(idx, len(self._transactions)):
                    tx_j = self._transactions[j]
                    if not tx_j.reverted:
                        tx_j.reverted = True
                        reverted_ids.append(tx_j.id)
                        for tid in tx_j.affected_track_ids:
                            if tid not in affected_tracks:
                                affected_tracks.append(tid)
            else:
                later_active = [t for t in self._transactions[idx + 1 :] if not t.reverted]
                if not later_active:
                    # Latest active transaction: directly restore its before_snapshot cleanly
                    self._project = before_proj
                else:
                    target_diff = _compute_project_diff(before_proj, after_proj)
                    for later_tx in later_active:
                        lb = KanaProject.model_validate(later_tx.before_snapshot)
                        la = KanaProject.model_validate(later_tx.after_snapshot)
                        later_diff = _compute_project_diff(lb, la)
                        conflict_reason = _check_orthogonal_conflict(target_diff, later_diff)
                        if conflict_reason:
                            raise CheckpointRequiredError(conflict_reason)
                    self._project = _apply_orthogonal_patch(
                        self._project, before_proj, target_diff, reverse=True
                    )
                self._revision += 1
                target_tx.reverted = True
                reverted_ids.append(target_tx.id)

            restored_snap = self._project.model_dump()
            cur_rev = self._revision
            cur_epoch = self._load_epoch
            tx_public = target_tx.to_public_dict()
            session_id = target_tx.session_id
            turn_id = target_tx.turn_id

        self.broadcast_ws(
            {
                "type": "revert_transaction",
                "tx_id": tx_id,
                "mode": mode,
                "reverted_tx_ids": reverted_ids,
                "project": restored_snap,
                "affected_track_ids": affected_tracks,
                "load_epoch": cur_epoch,
                "revision": cur_rev,
                "timestamp": time.time(),
            }
        )
        self.emit_activity(
            AiEvent(
                type="transaction_reverted",
                session_id=session_id,
                turn_id=turn_id,
                payload={
                    "tx_id": tx_id,
                    "mode": mode,
                    "reverted_tx_ids": reverted_ids,
                    "transaction": tx_public,
                    "revision": cur_rev,
                },
            )
        )
        return {
            "ok": True,
            "tx_id": tx_id,
            "mode": mode,
            "reverted_tx_ids": reverted_ids,
            "revision": cur_rev,
            "transaction": tx_public,
        }

    def redo_transaction(self, tx_id: str) -> dict[str, Any]:
        """Restore a previously reverted transaction when safe to do so."""
        with self._lock:
            if self._project is None:
                raise RuntimeError(_t("ai_core.tx.no_project_redo"))

            idx = next((i for i, t in enumerate(self._transactions) if t.id == tx_id), -1)
            if idx < 0:
                raise KeyError(_t("ai_core.tx.not_found", tx_id=tx_id))

            target_tx = self._transactions[idx]
            if not target_tx.reverted:
                raise ValueError(_t("ai_core.tx.not_reverted"))

            before_redo_snap = self._project.model_dump()
            before_proj = KanaProject.model_validate(target_tx.before_snapshot)
            after_proj = KanaProject.model_validate(target_tx.after_snapshot)
            later_active = [t for t in self._transactions[idx + 1 :] if not t.reverted]

            if not later_active:
                # Ensure no non-orthogonal earlier transaction is still reverted
                earlier_reverted = [t for t in self._transactions[:idx] if t.reverted]
                if earlier_reverted:
                    target_diff = _compute_project_diff(before_proj, after_proj)
                    for prev_tx in earlier_reverted:
                        pb = KanaProject.model_validate(prev_tx.before_snapshot)
                        pa = KanaProject.model_validate(prev_tx.after_snapshot)
                        prev_diff = _compute_project_diff(pb, pa)
                        conflict_reason = _check_orthogonal_conflict(target_diff, prev_diff)
                        if conflict_reason:
                            raise ValueError(
                                _t("ai_core.tx.prev_step_reverted", title=prev_tx.title)
                            )
                    self._project = _apply_orthogonal_patch(
                        self._project, after_proj, target_diff, reverse=False
                    )
                else:
                    self._project = after_proj
            else:
                target_diff = _compute_project_diff(before_proj, after_proj)
                for later_tx in later_active:
                    lb = KanaProject.model_validate(later_tx.before_snapshot)
                    la = KanaProject.model_validate(later_tx.after_snapshot)
                    later_diff = _compute_project_diff(lb, la)
                    conflict_reason = _check_orthogonal_conflict(target_diff, later_diff)
                    if conflict_reason:
                        raise ValueError(
                            _t("ai_core.tx.cannot_redo_single", reason=conflict_reason)
                        )
                self._project = _apply_orthogonal_patch(
                    self._project, after_proj, target_diff, reverse=False
                )

            self._revision += 1
            target_tx.reverted = False
            cur_rev = self._revision
            redone_tx = target_tx.model_copy(deep=True)
            redone_tx.before_snapshot = before_redo_snap
            redone_tx.after_snapshot = self._project.model_dump()

        self._broadcast_applied_tx(redone_tx, is_redo=True)
        return {
            "ok": True,
            "tx_id": tx_id,
            "revision": cur_rev,
            "transaction": redone_tx.to_public_dict(),
        }


live_workspace = LiveWorkspaceStore()
