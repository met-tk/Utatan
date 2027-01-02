"""Local VOICEVOX Engine Singing HTTP API bridge (strictly loopback-only)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from app.core.models import NoteItem, TempoPoint
from app.core.security import assert_loopback_http_url
from app.i18n import t
from app.japanese.phonemes import hiragana_to_katakana, trailing_vowel_hiragana

VOICEVOX_FRAME_RATE = 93.75  # Standard VOICEVOX singing frame rate (Hz)
_MAX_VOICEVOX_RESPONSE_BYTES = 32 * 1024 * 1024


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise ValueError(t("audio.voicevox_bridge.redirect_forbidden"))


def _loopback_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())


def _read_bounded(resp: Any, limit: int) -> bytes:
    data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError(t("audio.voicevox_bridge.response_too_large"))
    return data


def list_voicevox_singers(base_url: str) -> list[dict[str, Any]]:
    """Query available singing characters & style IDs from a running local VOICEVOX engine."""
    safe_url = assert_loopback_http_url(base_url)
    opener = _loopback_opener()
    with opener.open(f"{safe_url}/singers", timeout=3.0) as resp:
        singers = json.loads(_read_bounded(resp, 4 * 1024 * 1024).decode("utf-8"))
    flat: list[dict[str, Any]] = []
    for s in singers:
        name = s.get("name") or t("audio.voicevox_bridge.default_singer_name")
        for st in s.get("styles", []):
            flat.append(
                {
                    "id": int(st["id"]),
                    "name": f"{name} ({st.get('name', '')})".strip(),
                }
            )
    return flat


def render_voicevox_singing_wav(
    notes: list[NoteItem],
    tempos: list[TempoPoint],
    base_url: str,
    singer_style_id: int = 3000,
    ticks_per_beat: int = 480,
) -> bytes:
    """Render notes via local VOICEVOX /sing_frame_audio_query + /frame_synthesis."""
    safe_url = assert_loopback_http_url(base_url)
    sorted_notes = sorted(
        [n for n in notes if not n.is_skipped and n.length > 0],
        key=lambda x: (x.start_pos, x.key_number),
    )
    if not sorted_notes:
        raise ValueError(t("audio.voicevox_bridge.no_notes"))

    bpm = tempos[0].bpm if tempos else 120.0
    sec_per_tick = 60.0 / (bpm * max(1, ticks_per_beat))

    def ticks_to_frames(ticks: int) -> int:
        return max(2, int(round(ticks * sec_per_tick * VOICEVOX_FRAME_RATE)))

    vv_notes: list[dict[str, Any]] = [{"key": None, "frame_length": 15, "lyric": ""}]
    cursor = sorted_notes[0].start_pos
    last_kana = "あ"

    for n in sorted_notes:
        gap = n.start_pos - cursor
        if gap > 20:
            vv_notes.append({"key": None, "frame_length": ticks_to_frames(gap), "lyric": ""})
        raw = (n.custom_lyric or n.lyric or "あ").strip()
        if n.is_slur or raw in ("-", "ー", ""):
            kana = trailing_vowel_hiragana(last_kana)
        else:
            kana = raw
            last_kana = raw
        vv_notes.append(
            {
                "key": int(n.key_number),
                "frame_length": ticks_to_frames(n.length),
                "lyric": hiragana_to_katakana(kana),
            }
        )
        cursor = n.start_pos + n.length

    vv_notes.append({"key": None, "frame_length": 20, "lyric": ""})

    opener = _loopback_opener()
    query_req = urllib.request.Request(
        f"{safe_url}/sing_frame_audio_query?speaker=6000",
        data=json.dumps({"notes": vv_notes}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(query_req, timeout=15.0) as q_resp:
        frame_query = _read_bounded(q_resp, 8 * 1024 * 1024)

    synth_req = urllib.request.Request(
        f"{safe_url}/frame_synthesis?speaker={int(singer_style_id)}",
        data=frame_query,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(synth_req, timeout=25.0) as s_resp:
        return _read_bounded(s_resp, _MAX_VOICEVOX_RESPONSE_BYTES)
