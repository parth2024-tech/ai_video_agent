"""Stage 1: Tutorial ingestion via yt-dlp/local MP4, FFmpeg 16kHz WAV, and faster-whisper."""

from __future__ import annotations

import gc
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from v2.pipeline.cache import StageCache, sha256_file, sha256_json
from v2.skills_compiler.skill_schema import probe_video_duration

INGEST_SPEC_VERSION = "tutorial-ingest-v1"


class TranscriptWord(BaseModel):
    word: str
    start: float
    end: float


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    words: list[TranscriptWord] = Field(default_factory=list)


class TutorialIngestResult(BaseModel):
    source_url: str
    video_title: str = ""
    video_path: Path
    audio_path: Path
    duration_sec: float
    source_fps: float
    transcript: list[TranscriptSegment]


def resolve_tutorial_title(source_url: str, work_dir: Path) -> str:
    """Resolve human title cleanly from cache, local path stem, or yt-dlp --print title."""
    meta_file = work_dir / "source_meta.json"
    if meta_file.is_file():
        try:
            import json

            cached_title = str(json.loads(meta_file.read_text(encoding="utf-8")).get("title") or "").strip()
            if cached_title:
                return cached_title
        except Exception:
            pass

    local_candidate = Path(source_url)
    if local_candidate.is_file():
        return local_candidate.stem

    yt_dlp = shutil.which("yt-dlp")
    title = ""
    if yt_dlp:
        try:
            proc = subprocess.run(
                [yt_dlp, "--no-playlist", "--no-warnings", "--print", "%(title)s", source_url],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0:
                lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
                if lines:
                    title = lines[-1]
        except Exception:
            title = ""

    if title:
        import json

        meta_file.write_text(json.dumps({"source_url": source_url, "title": title}, indent=2), encoding="utf-8")
    return title


def probe_video_fps(video_path: Path) -> float:
    """Inspect video stream nominal frame rate via ffprobe (defaults to 30.0)."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    raw = proc.stdout.strip()
    if "/" in raw:
        num, den = raw.split("/", 1)
        if float(den) > 0:
            fps = float(num) / float(den)
            if 10.0 <= fps <= 240.0:
                return round(fps, 2)
    try:
        fps = float(raw)
        if 10.0 <= fps <= 240.0:
            return round(fps, 2)
    except ValueError:
        pass
    return 30.0


def download_tutorial_video(source_url: str, out_video: Path) -> Path:
    """Download tutorial MP4 capped at 1080p via yt-dlp, or copy local file."""
    local_candidate = Path(source_url)
    out_video.parent.mkdir(parents=True, exist_ok=True)
    if local_candidate.is_file():
        if local_candidate.resolve() != out_video.resolve():
            shutil.copy2(local_candidate, out_video)
        return out_video

    if out_video.is_file() and out_video.stat().st_size > 10_000:
        return out_video

    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp is required to ingest remote tutorial URLs.")

    subprocess.run(
        [
            yt_dlp,
            "-f",
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
            "--merge-output-format",
            "mp4",
            "--no-playlist",
            "-o",
            str(out_video),
            source_url,
        ],
        check=True,
    )
    if not out_video.is_file():
        raise RuntimeError(f"yt-dlp completed without creating {out_video}.")
    return out_video


def extract_mono_wav(video_path: Path, out_wav: Path, sample_rate: int = 16000) -> Path:
    """Extract 16kHz mono PCM s16le WAV for Whisper and spectral transient analysis."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return out_wav


def transcribe_audio_whisper(
    audio_path: Path,
    model_size: str = "small",
    device: str = "auto",
) -> list[TranscriptSegment]:
    """Run word-level faster-whisper transcription with safe GPU->CPU fallback."""
    from faster_whisper import WhisperModel  # type: ignore[import-untyped]

    attempts: list[tuple[str, str]]
    if device == "auto":
        attempts = [("cuda", "float16"), ("cpu", "int8")]
    elif device == "cuda":
        attempts = [("cuda", "float16"), ("cpu", "int8")]
    else:
        attempts = [(device, "int8")]

    last_exc: Optional[Exception] = None
    for dev, compute in attempts:
        model: Any = None
        try:
            model = WhisperModel(model_size, device=dev, compute_type=compute)
            segments_iter, _ = model.transcribe(str(audio_path), word_timestamps=True)
            out: list[TranscriptSegment] = []
            for seg in segments_iter:
                words = [
                    TranscriptWord(
                        word=str(w.word).strip(),
                        start=round(float(w.start), 2),
                        end=round(float(w.end), 2),
                    )
                    for w in (getattr(seg, "words", None) or [])
                    if str(getattr(w, "word", "")).strip()
                ]
                out.append(
                    TranscriptSegment(
                        start=round(float(seg.start), 2),
                        end=round(float(seg.end), 2),
                        text=str(seg.text).strip(),
                        words=words,
                    )
                )
            return out
        except Exception as exc:
            last_exc = exc
        finally:
            if model is not None:
                del model
                gc.collect()
                try:
                    import torch

                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass

    raise RuntimeError(f"Failed faster-whisper transcription ({model_size}): {last_exc}")


def ingest_tutorial(
    source: str,
    work_dir: Path,
    whisper_model: str = "small",
    device: str = "auto",
    cache: Optional[StageCache] = None,
    transcript_override: Optional[list[TranscriptSegment | dict[str, Any]]] = None,
) -> TutorialIngestResult:
    """Ingest tutorial video/URL, extract 16kHz WAV, and return word-timestamped transcript."""
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / "tutorial.mp4"
    audio_path = work_dir / "audio.wav"

    download_tutorial_video(source, video_path)
    video_title = resolve_tutorial_title(source, work_dir)
    extract_mono_wav(video_path, audio_path)
    duration_sec = probe_video_duration(video_path)
    source_fps = probe_video_fps(video_path)

    if transcript_override is not None:
        transcript = [
            s if isinstance(s, TranscriptSegment) else TranscriptSegment.model_validate(s)
            for s in transcript_override
        ]
    else:
        cache_key = sha256_json(
            {
                "spec": INGEST_SPEC_VERSION,
                "audio_sha256": sha256_file(audio_path),
                "whisper_model": whisper_model,
            }
        )
        if cache is not None and cache.has_files("deconstruct_ingest", cache_key, ["transcript.json"]):
            raw_segs = cache.load_json("deconstruct_ingest", cache_key, "transcript.json")
            transcript = [TranscriptSegment.model_validate(s) for s in raw_segs]
        else:
            transcript = transcribe_audio_whisper(audio_path, model_size=whisper_model, device=device)
            if cache is not None and cache.enabled:
                cache.store_json(
                    "deconstruct_ingest",
                    cache_key,
                    "transcript.json",
                    [s.model_dump() for s in transcript],
                )

    return TutorialIngestResult(
        source_url=source,
        video_title=video_title,
        video_path=video_path,
        audio_path=audio_path,
        duration_sec=duration_sec,
        source_fps=source_fps,
        transcript=transcript,
    )
