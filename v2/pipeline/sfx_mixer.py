"""Real CC0/MIT Foley SFX mixer + two-pass linear EBU R128 broadcast audio mastering."""

from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import numpy as np
import soundfile as sf

from v2.pipeline.tts_kokoro import SynthesizedBeat


SAMPLE_RATE = 48000
DEFAULT_SFX_DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx"

VOICE_CHAIN_FILTER = (
    "aformat=channel_layouts=stereo:sample_rates=48000,"
    "highpass=f=85,equalizer=f=3200:t=q:w=1.2:g=1.5,"
    "acompressor=threshold=-16dB:ratio=2:attack=5:release=80"
)
FOLEY_CHAIN_FILTER = (
    "aformat=channel_layouts=stereo:sample_rates=48000,"
    "alimiter=limit=0.70:attack=2:release=40"
)
BED_CHAIN_FILTER = (
    "aformat=channel_layouts=stereo:sample_rates=48000,"
    "volume=-11dB"
)
DSP_SPEC_VERSION = f"v7|{VOICE_CHAIN_FILTER}|{FOLEY_CHAIN_FILTER}|{BED_CHAIN_FILTER}|sc_duck|oversample4x_tp0.76_r12|loudnorm_I-14_TP-1.5_LRA7_linear"

FOLEY_BANK_FILES: dict[str, list[str]] = {
    "keystroke": [
        "key_01.wav",
        "key_02.wav",
        "key_03.wav",
        "key_04.wav",
        "key_05.wav",
        "key_06.wav",
    ],
    "ui_pop": ["ui_pop_01.wav", "ui_pop_02.wav"],
    "whoosh_in": ["whoosh_01.wav", "whoosh_02.wav"],
    "sub_drop": ["sub_drop_01.wav"],
    "notify_chime": ["notify_01.wav", "notify_02.wav"],
    "success_tick": ["success_01.wav", "success_02.wav"],
}


@dataclass
class LoudnessMetrics:
    integrated_lufs: float
    lra_lu: float
    true_peak_dbtp: float
    normalization_type: str = "linear"


def _load_foley_bank(sfx_dir: Path) -> dict[str, list[np.ndarray]]:
    """Load real 48 kHz mono PCM .wav foley assets from v2/assets/sfx/."""
    bank: dict[str, list[np.ndarray]] = {}
    for event_type, filenames in FOLEY_BANK_FILES.items():
        stems: list[np.ndarray] = []
        for fname in filenames:
            fpath = sfx_dir / fname
            if not fpath.is_file():
                raise FileNotFoundError(f"Missing real foley stem: {fpath}")
            data, sr = sf.read(str(fpath), dtype="float32", always_2d=False)
            if sr != SAMPLE_RATE:
                raise ValueError(f"Foley stem {fpath} must be {SAMPLE_RATE} Hz (got {sr} Hz)")
            if data.ndim > 1:
                data = np.mean(data, axis=1, dtype=np.float32)
            stems.append(data.astype(np.float32))
        bank[event_type] = stems
    return bank


def _pitch_jitter_resample(stem: np.ndarray, rate_ratio: float) -> np.ndarray:
    """Apply subtle +/-3% pitch/rate variation via linear interpolation (equivalent to asetrate+aresample)."""
    if abs(rate_ratio - 1.0) < 1e-4 or len(stem) < 4:
        return stem
    out_len = max(4, int(round(len(stem) / rate_ratio)))
    x_old = np.arange(len(stem), dtype=np.float64)
    x_new = np.linspace(0.0, len(stem) - 1, out_len, dtype=np.float64)
    return np.interp(x_new, x_old, stem).astype(np.float32)


def _skill_cue_to_sfx_type(sfx_type: str) -> str | None:
    return {
        "whoosh": "whoosh_in",
        "hit": "whoosh_in",
        "pop": "ui_pop",
        "click": "keystroke",
        "riser": "notify_chime",
        "glitch": "notify_chime",
    }.get(sfx_type)


def generate_sfx_events(
    beats: list[SynthesizedBeat],
    words: list[dict[str, Any]],
    skills_by_id: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Derive schema-compliant sfx_events[] deterministically from beat + word timings + skill cues."""
    events: list[dict[str, Any]] = []
    for idx, item in enumerate(beats):
        beat = item.beat
        if idx > 0:
            events.append({"type": "whoosh_in", "at_ms": int(item.start_ms), "gain_db": -12.0})

        # Typing cluster ONLY on terminal/CLI/flow stages (not consumer mobile/card/metric stages)
        if beat.shot_type in ("laptop_3d", "kinetic_hook", "flow_diagram"):
            for k in range(3):
                tap_ms = item.start_ms + 75 + k * 68
                if tap_ms < item.end_ms - 80:
                    events.append({"type": "keystroke", "at_ms": int(tap_ms), "gain_db": -14.0})

        # UI pop on first emphasis word in this beat
        emph = next(
            (w for w in words if w["beat_id"] == beat.id and w.get("emphasis")),
            None,
        )
        if emph is not None:
            events.append({"type": "ui_pop", "at_ms": int(emph["start_ms"]), "gain_db": -11.0})

        # Word-synced micro-cue SFX (-18..-22 dB soft tap / pop / tick, deduplicated >=250ms)
        cue_hint_map = {"soft_tap": "keystroke", "ui_pop": "ui_pop", "tick": "success_tick"}
        existing_transition_times = [int(e["at_ms"]) for e in events if e["type"] == "whoosh_in"]
        beat_micro_cues = getattr(beat, "micro_cues", None) or []
        for cue in beat_micro_cues:
            hint = getattr(cue, "sfx_hint", None) or (cue.get("sfx_hint") if isinstance(cue, dict) else "none")
            cue_ms = getattr(cue, "cue_ms", None) if not isinstance(cue, dict) else cue.get("cue_ms")
            sfx_kind = cue_hint_map.get(str(hint))
            if not sfx_kind or cue_ms is None:
                continue
            target_ms = int(cue_ms)
            if any(abs(t - target_ms) <= 250 for t in existing_transition_times):
                continue
            if any(e["type"] == sfx_kind and abs(int(e["at_ms"]) - target_ms) <= 250 for e in events):
                continue
            events.append({"type": sfx_kind, "at_ms": target_ms, "gain_db": -19.5})

        # Notification chime only when NotificationCard is actually shown (~200 ms into beat)
        if beat.notification is not None and getattr(beat, "show_callout", True):
            chime_ms = min(item.end_ms - 120, item.start_ms + 200)
            events.append({"type": "notify_chime", "at_ms": int(chime_ms), "gain_db": -13.0})

        # Success tick on verification/vault/cta beats
        if beat.screen.mode in ("crypt_vault", "backup_check", "cta_dm"):
            tick_ms = max(item.start_ms + 260, item.speech_end_ms - 200)
            events.append({"type": "success_tick", "at_ms": int(tick_ms), "gain_db": -12.0})

        # Skill audio cues with deterministic +/-200ms transition SFX deduplication
        skill_id = getattr(beat, "skill_id", None)
        if skill_id and skills_by_id and skill_id in skills_by_id:
            skill_obj = skills_by_id[skill_id]
            cues = getattr(skill_obj, "audio_cues", None) or (
                skill_obj.get("audio_cues", []) if isinstance(skill_obj, dict) else []
            )
            transition_times = [int(e["at_ms"]) for e in events if e["type"] == "whoosh_in"]
            for cue in cues:
                raw_sfx = getattr(cue, "sfx_type", None) or (
                    cue.get("sfx_type") if isinstance(cue, dict) else "none"
                )
                offset_ms = int(
                    getattr(cue, "offset_ms", 0)
                    if not isinstance(cue, dict)
                    else cue.get("offset_ms", 0)
                )
                gain_db = float(
                    getattr(cue, "gain_db", -14.0)
                    if not isinstance(cue, dict)
                    else cue.get("gain_db", -14.0)
                )
                if raw_sfx in ("whoosh", "hit"):
                    target_ms = max(0, int(item.start_ms) + offset_ms)
                    if any(abs(t - target_ms) <= 200 for t in transition_times):
                        continue
                mapped_type = _skill_cue_to_sfx_type(str(raw_sfx))
                if mapped_type:
                    target_ms = max(0, int(item.start_ms) + offset_ms)
                    events.append({"type": mapped_type, "at_ms": target_ms, "gain_db": gain_db})
                    if mapped_type == "whoosh_in":
                        transition_times.append(target_ms)

    events.sort(key=lambda e: e["at_ms"])
    return events


def measure_ebur128(wav_path: Path) -> LoudnessMetrics:
    """Measure integrated LUFS, LRA (LU), and True Peak (dBTP) via FFmpeg ebur128."""
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    stderr = res.stderr
    i_match = re.findall(r"Integrated loudness:\s*\n\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr)
    lra_match = re.findall(r"Loudness range:\s*\n\s*LRA:\s*(-?\d+(?:\.\d+)?)\s*LU", stderr)
    tp_match = re.findall(r"True peak:\s*\n\s*Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", stderr)
    if not (i_match and lra_match and tp_match):
        raise RuntimeError(f"Failed to parse ebur128 metrics from FFmpeg output:\n{stderr[-600:]}")
    return LoudnessMetrics(
        integrated_lufs=float(i_match[-1]),
        lra_lu=float(lra_match[-1]),
        true_peak_dbtp=float(tp_match[-1]),
    )


def assert_broadcast_loudness(metrics: LoudnessMetrics) -> None:
    """Enforce natural short-form broadcast VO gates on mastered audio."""
    if metrics.normalization_type != "linear":
        raise RuntimeError(
            f"Expected linear loudnorm Pass 2, got {metrics.normalization_type}"
        )
    if not (-14.5 <= metrics.integrated_lufs <= -13.5):
        raise RuntimeError(
            f"Integrated loudness {metrics.integrated_lufs:.2f} LUFS outside [-14.5, -13.5]"
        )
    if metrics.true_peak_dbtp > -1.5:
        raise RuntimeError(
            f"True peak {metrics.true_peak_dbtp:.2f} dBTP exceeds ceiling -1.5 dBTP"
        )
    # Unpumped 178 WPM Kokoro-82M raw speech measures ~2.0 LU; with -29 LUFS room-tone bed natural LRA sits in [1.2, 6.5]
    if not (1.2 <= metrics.lra_lu <= 6.5):
        raise RuntimeError(
            f"Loudness range {metrics.lra_lu:.2f} LU outside natural VO spec [1.2, 6.5]"
        )


def _extract_loudnorm_json(stderr: str) -> dict[str, str]:
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, flags=re.DOTALL)
    if not blocks:
        raise RuntimeError(f"Failed to parse loudnorm pass-1 JSON:\n{stderr[-600:]}")
    return json.loads(blocks[-1])


def mix_master_audio(
    narration_wav: Path,
    sfx_events: list[dict[str, Any]],
    duration_ms: int,
    out_dir: Path,
    sfx_dir: Path = DEFAULT_SFX_DIR,
) -> tuple[Path, LoudnessMetrics]:
    """Mix voice chain + round-robin real foley SFX, then run two-pass linear loudnorm."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bank = _load_foley_bank(sfx_dir)
    rng = np.random.default_rng(2026)

    n_samples = int(SAMPLE_RATE * duration_ms / 1000.0)
    sfx_bus = np.zeros((n_samples, 2), dtype=np.float32)
    rr_counters: dict[str, int] = {k: 0 for k in bank}

    def place_stem(stem: np.ndarray, at_ms: int, gain_db: float, pan: float = 0.0) -> None:
        gain = math.pow(10.0, gain_db / 20.0)
        start_idx = int(SAMPLE_RATE * at_ms / 1000.0)
        if start_idx >= n_samples:
            return
        end_idx = min(n_samples, start_idx + len(stem))
        chunk = stem[: end_idx - start_idx] * gain
        left_g = math.cos((pan + 1.0) * math.pi / 4.0)
        right_g = math.sin((pan + 1.0) * math.pi / 4.0)
        sfx_bus[start_idx:end_idx, 0] += chunk * left_g
        sfx_bus[start_idx:end_idx, 1] += chunk * right_g

    for ev in sfx_events:
        ev_type = str(ev["type"])
        stems = bank.get(ev_type)
        if not stems:
            continue
        idx = rr_counters[ev_type] % len(stems)
        rr_counters[ev_type] += 1
        base_stem = stems[idx]

        # Deterministic +/-3% pitch jitter & -2 dB..+1 dB velocity variance
        pitch_ratio = float(rng.uniform(0.97, 1.03))
        gain_jitter_db = float(rng.uniform(-2.0, 1.0))
        pan = float(rng.uniform(-0.18, 0.18)) if ev_type == "keystroke" else 0.0
        varied = _pitch_jitter_resample(base_stem, pitch_ratio)
        place_stem(varied, int(ev["at_ms"]), float(ev["gain_db"]) + gain_jitter_db, pan=pan)

        if ev_type == "whoosh_in" and "sub_drop" in bank:
            place_stem(bank["sub_drop"][0], int(ev["at_ms"]), float(ev["gain_db"]) - 4.0, pan=0.0)

    sfx_wav = out_dir / "sfx_bus.wav"
    sf.write(str(sfx_wav), np.clip(sfx_bus, -0.98, 0.98), SAMPLE_RATE, subtype="PCM_24")

    # Gentle 2:1 voice compression + foley-bus-only peak protection + sidechain-ducked CC0 room-tone bed -> pre_master_raw.wav
    ambient_wav = sfx_dir / "ambient_bed.wav"
    if not ambient_wav.is_file():
        raise FileNotFoundError(f"Missing CC0 ambient room-tone bed: {ambient_wav}")

    pre_master_raw = out_dir / "pre_master_raw.wav"
    mix_filter = (
        f"[0:a]{VOICE_CHAIN_FILTER},asplit=2[voice_mix][voice_sc];"
        f"[1:a]{FOLEY_CHAIN_FILTER}[sfx];"
        f"[2:a]{BED_CHAIN_FILTER}[bed_raw];"
        "[bed_raw][voice_sc]sidechaincompress=threshold=0.018:ratio=3:attack=25:release=260:makeup=1[bed_ducked];"
        "[voice_mix][sfx][bed_ducked]amix=inputs=3:duration=first:normalize=0[pre]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(narration_wav),
            "-i",
            str(sfx_wav),
            "-stream_loop",
            "-1",
            "-i",
            str(ambient_wav),
            "-filter_complex",
            mix_filter,
            "-map",
            "[pre]",
            "-c:a",
            "pcm_s24le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(pre_master_raw),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    # Gain-stage to -14 LUFS with 4x oversampled true-peak ceiling (-2.4 dBTP)
    # so two-pass loudnorm operates strictly in linear=true mode without dynamic fallback.
    gain_probe = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(pre_master_raw),
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=7:print_format=json",
            "-f",
            "null",
            "-",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    probe_stats = _extract_loudnorm_json(gain_probe.stderr)
    gain_db = -14.0 - float(probe_stats["input_i"])

    pre_master_wav = out_dir / "pre_master.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(pre_master_raw),
            "-af",
            f"volume={gain_db:.2f}dB,aresample=192000,alimiter=limit=0.76:attack=1:release=12:level=disabled,aresample=48000",
            "-c:a",
            "pcm_s24le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(pre_master_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    # Pass 1: Measure calibrated pre-master loudness parameters
    pass1 = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(pre_master_wav),
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=7:print_format=json",
            "-f",
            "null",
            "-",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    stats = _extract_loudnorm_json(pass1.stderr)

    # Pass 2: True linear gain (preserves natural short-form VO LRA)
    master_audio_wav = out_dir / "master_audio.wav"
    pass2_filter = (
        "loudnorm=I=-14:TP=-1.5:LRA=7:linear=true:"
        f"measured_I={stats['input_i']}:"
        f"measured_TP={stats['input_tp']}:"
        f"measured_LRA={stats['input_lra']}:"
        f"measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}:"
        "print_format=json,"
        "aresample=48000"
    )
    pass2 = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(pre_master_wav),
            "-af",
            pass2_filter,
            "-c:a",
            "pcm_s24le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(master_audio_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    pass2_stats = json.loads(
        re.findall(r"\{[^{}]*\"normalization_type\"[^{}]*\}", pass2.stderr, flags=re.DOTALL)[-1]
    )
    norm_type = str(pass2_stats.get("normalization_type", "unknown"))

    measured = measure_ebur128(master_audio_wav)
    metrics = LoudnessMetrics(
        integrated_lufs=measured.integrated_lufs,
        lra_lu=measured.lra_lu,
        true_peak_dbtp=measured.true_peak_dbtp,
        normalization_type=norm_type,
    )
    assert_broadcast_loudness(metrics)
    return master_audio_wav, metrics
