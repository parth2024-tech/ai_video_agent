"""Word-synced micro-choreography cue binder connecting Director anchor words to WhisperX timings."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from v2.schema.timeline_model import MicroCue

if TYPE_CHECKING:
    from v2.pipeline.tts_kokoro import SynthesizedBeat

MIN_CUE_SPACING_MS = 550

_SHOT_DEFAULT_ACTIONS: dict[str, tuple[str, ...]] = {
    "mobile_device": ("tap_ripple", "scroll_to_item", "tap_ripple"),
    "card_stack": ("card_deal", "card_deal", "card_deal"),
    "bento_metrics": ("tile_spotlight", "tile_spotlight", "tile_spotlight"),
    "hero_metric": ("gauge_sweep", "badge_pop", "tile_spotlight"),
    "kinetic_statement": ("highlight_sweep", "badge_pop", "highlight_sweep"),
    "split_compare": ("highlight_sweep", "badge_pop", "tile_spotlight"),
    "editorial_card": ("highlight_sweep", "tile_spotlight", "badge_pop"),
    "flow_diagram": ("highlight_sweep", "tile_spotlight", "badge_pop"),
    "kinetic_hook": ("highlight_sweep", "badge_pop", "tile_spotlight"),
    "laptop_3d": ("tile_spotlight", "highlight_sweep", "badge_pop"),
}

_ACTION_TO_SFX: dict[str, str] = {
    "tap_ripple": "soft_tap",
    "scroll_to_item": "none",
    "card_deal": "ui_pop",
    "tile_spotlight": "soft_tap",
    "gauge_sweep": "tick",
    "badge_pop": "ui_pop",
    "highlight_sweep": "none",
}


def _clean_word(w: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", w.lower())


def default_cues_for_beat(shot_type: str, display_text: str, max_cues: int = 3) -> list[MicroCue]:
    """Generate clean anchor-word MicroCues from a beat's spoken tokens and shot archetype."""
    words = [w.strip(".,!?;:'\"()") for w in display_text.split() if len(_clean_word(w)) >= 3]
    if not words:
        words = ["focus", "insight", "result"]
    actions = _SHOT_DEFAULT_ACTIONS.get(shot_type, ("tile_spotlight", "highlight_sweep", "badge_pop"))
    anchor_indices = [
        min(len(words) - 1, max(0, int(round(frac * (len(words) - 1)))))
        for frac in (0.22, 0.55, 0.82)
    ]
    cues: list[MicroCue] = []
    for i in range(min(max_cues, len(actions))):
        act = actions[i]
        cues.append(
            MicroCue(
                anchor_word=words[anchor_indices[i]] or "focus",
                action=act,  # type: ignore[arg-type]
                target_index=i,
                sfx_hint=_ACTION_TO_SFX.get(act, "none"),  # type: ignore[arg-type]
                cue_ms=None,
            )
        )
    return cues


def bind_micro_cues_to_words(
    beats_synth: list[SynthesizedBeat],
    words: list[dict[str, Any]],
) -> None:
    """Bind beat.micro_cues[].anchor_word to WhisperX word timestamps, enforcing >=550ms spacing & >=2 cues."""
    for item in beats_synth:
        beat = item.beat
        b_start = int(item.start_ms)
        b_end = int(item.end_ms)
        dur = max(600, b_end - b_start)
        beat_words = [w for w in words if int(w.get("beat_id", -1)) == beat.id]

        planned = list(getattr(beat, "micro_cues", None) or [])
        if not planned:
            planned = default_cues_for_beat(beat.shot_type, beat.display_text)

        raw_resolved: list[MicroCue] = []
        used_word_indices: set[int] = set()

        for idx, cue in enumerate(planned):
            target_clean = _clean_word(cue.anchor_word)
            matched_ms: int | None = None
            if target_clean and beat_words:
                for w_idx, w in enumerate(beat_words):
                    if w_idx in used_word_indices:
                        continue
                    wc = _clean_word(str(w.get("word", "")))
                    if wc == target_clean or (len(target_clean) >= 4 and target_clean in wc):
                        matched_ms = int(w["start_ms"])
                        used_word_indices.add(w_idx)
                        break

            if matched_ms is None:
                fallback_frac = (0.22, 0.52, 0.78, 0.90)[min(3, idx)]
                matched_ms = int(round(b_start + dur * fallback_frac))

            clamped_ms = min(b_end - 160, max(b_start + 80, matched_ms))
            raw_resolved.append(
                cue.model_copy(update={"cue_ms": clamped_ms})
            )

        raw_resolved.sort(key=lambda c: int(c.cue_ms or 0))

        # Enforce >= 550ms spacing between consecutive cues
        spaced: list[MicroCue] = []
        for cue in raw_resolved:
            ms = int(cue.cue_ms or b_start)
            if spaced:
                prev_ms = int(spaced[-1].cue_ms or b_start)
                if ms - prev_ms < MIN_CUE_SPACING_MS:
                    shifted = prev_ms + MIN_CUE_SPACING_MS
                    if shifted <= b_end - 160:
                        ms = shifted
                    else:
                        continue
            spaced.append(cue.model_copy(update={"cue_ms": ms}))

        # Fallback synthesis if fewer than 2 cues survived spacing / matching
        if len(spaced) < 2:
            actions = _SHOT_DEFAULT_ACTIONS.get(
                beat.shot_type, ("tile_spotlight", "highlight_sweep", "badge_pop")
            )
            synth_cues: list[MicroCue] = []
            for idx, frac in enumerate((0.22, 0.52, 0.78)):
                target_ms = int(round(b_start + dur * frac))
                if synth_cues and target_ms - int(synth_cues[-1].cue_ms or 0) < MIN_CUE_SPACING_MS:
                    target_ms = int(synth_cues[-1].cue_ms or 0) + MIN_CUE_SPACING_MS
                if target_ms >= b_end - 120:
                    continue
                act = actions[idx % len(actions)]
                synth_cues.append(
                    MicroCue(
                        anchor_word=f"cue_{idx+1}",
                        action=act,  # type: ignore[arg-type]
                        target_index=idx,
                        sfx_hint=_ACTION_TO_SFX.get(act, "none"),  # type: ignore[arg-type]
                        cue_ms=target_ms,
                    )
                )
            if len(synth_cues) >= 2:
                spaced = synth_cues

        beat.micro_cues = spaced
