"""Studio Foley SFX synthesizer + FFmpeg sidechain-compressed master audio mixer."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any
import numpy as np
import soundfile as sf
from scipy.signal import butter, lfilter

from v2.pipeline.tts_kokoro import SynthesizedBeat


SAMPLE_RATE = 48000


def _fade(sig: np.ndarray, fade_in_ms: float = 4.0, fade_out_ms: float = 12.0) -> np.ndarray:
    out = sig.copy()
    n_in = min(len(out), int(SAMPLE_RATE * fade_in_ms / 1000.0))
    n_out = min(len(out), int(SAMPLE_RATE * fade_out_ms / 1000.0))
    if n_in > 0:
        out[:n_in] *= np.linspace(0.0, 1.0, n_in, dtype=np.float32)
    if n_out > 0:
        out[-n_out:] *= np.linspace(1.0, 0.0, n_out, dtype=np.float32)
    return out


def _synth_sfx_library() -> dict[str, np.ndarray]:
    """Deterministic studio SFX stems (48 kHz mono float32)."""
    rng = np.random.default_rng(42)

    # 1. keystroke: tactile mechanical switch thock + crisp click (~50 ms)
    n_key = int(SAMPLE_RATE * 0.052)
    t_key = np.arange(n_key, dtype=np.float32) / SAMPLE_RATE
    thock = np.sin(2 * np.pi * (190.0 * np.exp(-t_key * 45.0)) * t_key) * np.exp(-t_key * 75.0)
    click = rng.normal(0.0, 1.0, n_key).astype(np.float32) * np.exp(-t_key * 150.0)
    b_hp, a_hp = butter(2, 1800.0 / (SAMPLE_RATE / 2), btype="high")
    click = lfilter(b_hp, a_hp, click).astype(np.float32)
    keystroke = _fade((0.55 * thock + 0.35 * click).astype(np.float32), 1.0, 10.0)

    # 2. ui_pop: clean pitch-bent pop (~90 ms)
    n_pop = int(SAMPLE_RATE * 0.090)
    t_pop = np.arange(n_pop, dtype=np.float32) / SAMPLE_RATE
    freq_pop = 420.0 + 520.0 * np.exp(-t_pop * 35.0)
    phase_pop = 2 * np.pi * np.cumsum(freq_pop) / SAMPLE_RATE
    ui_pop = _fade((np.sin(phase_pop) * np.exp(-t_pop * 36.0) * 0.7).astype(np.float32), 2.0, 18.0)

    # 3. whoosh_in: smooth band-passed air transition (~260 ms)
    n_whoosh = int(SAMPLE_RATE * 0.260)
    t_whoosh = np.arange(n_whoosh, dtype=np.float32) / SAMPLE_RATE
    noise = rng.normal(0.0, 1.0, n_whoosh).astype(np.float32)
    b_bp, a_bp = butter(2, [220.0 / (SAMPLE_RATE / 2), 1600.0 / (SAMPLE_RATE / 2)], btype="band")
    env_whoosh = np.sin(np.pi * (t_whoosh / 0.260)) ** 1.6
    whoosh_in = _fade((lfilter(b_bp, a_bp, noise) * env_whoosh * 0.65).astype(np.float32), 12.0, 35.0)

    # 4. notify_chime: clean two-note harmonic glass chime (~360 ms)
    n_chime = int(SAMPLE_RATE * 0.360)
    t_chime = np.arange(n_chime, dtype=np.float32) / SAMPLE_RATE
    note1 = np.sin(2 * np.pi * 880.0 * t_chime) * np.exp(-t_chime * 12.0)
    t_note2 = np.maximum(0.0, t_chime - 0.075)
    mask2 = (t_chime >= 0.075).astype(np.float32)
    note2 = mask2 * np.sin(2 * np.pi * 1318.5 * t_note2) * np.exp(-t_note2 * 10.0)
    notify_chime = _fade((0.45 * note1 + 0.45 * note2).astype(np.float32), 3.0, 40.0)

    # 5. success_tick: crisp ascending double-tick (~160 ms)
    n_tick = int(SAMPLE_RATE * 0.160)
    t_tick = np.arange(n_tick, dtype=np.float32) / SAMPLE_RATE
    tick1 = np.sin(2 * np.pi * 1046.5 * t_tick) * np.exp(-t_tick * 42.0)
    t_tick2 = np.maximum(0.0, t_tick - 0.065)
    tick2 = (t_tick >= 0.065).astype(np.float32) * np.sin(2 * np.pi * 1567.98 * t_tick2) * np.exp(-t_tick2 * 30.0)
    success_tick = _fade((0.45 * tick1 + 0.50 * tick2).astype(np.float32), 2.0, 25.0)

    return {
        "keystroke": keystroke,
        "ui_pop": ui_pop,
        "whoosh_in": whoosh_in,
        "notify_chime": notify_chime,
        "success_tick": success_tick,
    }


def _synth_ambient_bed(duration_ms: int) -> np.ndarray:
    """Warm, non-fatiguing studio ambient pad (48 kHz stereo) ready for sidechain ducking."""
    n_samples = int(SAMPLE_RATE * duration_ms / 1000.0)
    t = np.arange(n_samples, dtype=np.float32) / SAMPLE_RATE
    # Warm A-minor9 studio pad (110 Hz, 164.81 Hz, 220 Hz, 277.18 Hz, 329.63 Hz)
    pad = (
        0.38 * np.sin(2 * np.pi * 110.0 * t)
        + 0.24 * np.sin(2 * np.pi * 164.81 * t + 0.4)
        + 0.18 * np.sin(2 * np.pi * 220.0 * t + 0.8)
        + 0.10 * np.sin(2 * np.pi * 329.63 * t + 1.2)
    )
    # Slow breathing LFO
    lfo = 0.78 + 0.22 * np.sin(2 * np.pi * 0.18 * t)
    mono = _fade((pad * lfo * 0.14).astype(np.float32), 120.0, 350.0)
    # Subtle stereo width via micro-delay on right channel
    delay_samples = int(SAMPLE_RATE * 0.008)
    right = np.roll(mono, delay_samples)
    right[:delay_samples] = mono[:delay_samples]
    return np.stack([mono, right], axis=1).astype(np.float32)


def generate_sfx_events(
    beats: list[SynthesizedBeat],
    words: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Derive schema-compliant sfx_events[] deterministically from beat + word timings."""
    events: list[dict[str, Any]] = []
    for idx, item in enumerate(beats):
        beat = item.beat
        if idx > 0:
            events.append({"type": "whoosh_in", "at_ms": int(item.start_ms), "gain_db": -10.0})

        # Typing cluster at start of beat terminal command
        for k in range(3):
            tap_ms = item.start_ms + 90 + k * 75
            if tap_ms < item.end_ms - 80:
                events.append({"type": "keystroke", "at_ms": int(tap_ms), "gain_db": -15.0})

        # UI pop on first emphasis word in this beat
        emph = next(
            (w for w in words if w["beat_id"] == beat.id and w.get("emphasis")),
            None,
        )
        if emph is not None:
            events.append({"type": "ui_pop", "at_ms": int(emph["start_ms"]), "gain_db": -9.0})

        # Notification chime when NotificationCard springs in (~200 ms into beat)
        if beat.notification is not None:
            chime_ms = min(item.end_ms - 120, item.start_ms + 210)
            events.append({"type": "notify_chime", "at_ms": int(chime_ms), "gain_db": -11.0})

        # Success tick on verification/vault/cta beats
        if beat.screen.mode in ("crypt_vault", "backup_check", "cta_dm"):
            tick_ms = max(item.start_ms + 300, item.speech_end_ms - 220)
            events.append({"type": "success_tick", "at_ms": int(tick_ms), "gain_db": -10.0})

    events.sort(key=lambda e: e["at_ms"])
    return events


def mix_master_audio(
    narration_wav: Path,
    sfx_events: list[dict[str, Any]],
    duration_ms: int,
    out_dir: Path,
) -> Path:
    """Mix narration + SFX bus + sidechain-ducked ambient bed -> broadcast -14 LUFS master_audio.wav."""
    out_dir.mkdir(parents=True, exist_ok=True)
    n_samples = int(SAMPLE_RATE * duration_ms / 1000.0)
    sfx_bus = np.zeros((n_samples, 2), dtype=np.float32)
    stems = _synth_sfx_library()

    for ev in sfx_events:
        stem = stems.get(ev["type"])
        if stem is None:
            continue
        gain = math.pow(10.0, float(ev["gain_db"]) / 20.0)
        start_idx = int(SAMPLE_RATE * int(ev["at_ms"]) / 1000.0)
        if start_idx >= n_samples:
            continue
        end_idx = min(n_samples, start_idx + len(stem))
        chunk = stem[: end_idx - start_idx] * gain
        sfx_bus[start_idx:end_idx, 0] += chunk
        sfx_bus[start_idx:end_idx, 1] += chunk

    sfx_wav = out_dir / "sfx_bus.wav"
    sf.write(str(sfx_wav), np.clip(sfx_bus, -0.98, 0.98), SAMPLE_RATE, subtype="PCM_24")

    bed_wav = out_dir / "ambient_bed.wav"
    sf.write(str(bed_wav), _synth_ambient_bed(duration_ms), SAMPLE_RATE, subtype="PCM_24")

    master_audio_wav = out_dir / "master_audio.wav"
    filter_complex = (
        "[0:a]aformat=channel_layouts=stereo:sample_rates=48000,"
        "highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=10:release=120,"
        "asplit=2[voice_mix][voice_sc];"
        "[2:a][voice_sc]sidechaincompress=threshold=0.015:ratio=5:attack=20:release=260:makeup=1[bed_ducked];"
        "[1:a]volume=1.0[sfx];"
        "[voice_mix][bed_ducked][sfx]amix=inputs=3:duration=first:normalize=0,"
        "loudnorm=I=-14:TP=-1.5:LRA=7,aresample=48000[out]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(narration_wav),
            "-i",
            str(sfx_wav),
            "-i",
            str(bed_wav),
            "-filter_complex",
            filter_complex,
            "-map",
            "[out]",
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
    )
    return master_audio_wav
