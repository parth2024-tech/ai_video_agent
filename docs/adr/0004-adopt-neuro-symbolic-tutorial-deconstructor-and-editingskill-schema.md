# 4. Adopt Neuro-Symbolic Tutorial Deconstructor and EditingSkill Schema

Date: 2026-11-25

## Status

Accepted

## Context

`ai_video_agent` v2 currently generates developer explainer videos from fixed React/Remotion shot archetypes (`EditorialHookShot`, `FlowDiagramShot`, `MacBookStage3D`) driven by authored prompts. Scaling visual craft across arbitrary editing styles (Ali Abdaal-style kinetic typography, punch-in emphasis cuts, speed ramps, J-cuts, 3D card reveals) without hardcoding templates or training an uncontrollable end-to-end pixel generator requires ingesting video-editing tutorials into structured, engine-agnostic skill representations.

Core constraints on this workspace:
- Must run modularly alongside the existing `v2/` pipeline (`Pydantic v2` + `FFmpeg` + `Whisper`).
- Must support both cloud VLMs (`GEMINI_API_KEY`) and compact local Ollama VLMs (`qwen2.5vl:3b` on 4 GB VRAM) using ephemeral on-demand server lifecycles (Arch Linux On-Demand law).
- Must avoid heavyweight or missing optional dependencies (`scenedetect`, `librosa`) when deterministic `FFmpeg` scene-change filters and `numpy`/`scipy` spectral-flux transient detectors suffice.
- Must validate every compiled skill deterministically before saving into the library.

## Decision

We implement **Phase 1: The Tutorial Deconstructor** under `v2/skills_compiler/` as a neuro-symbolic 5-stage compiler:

1. **Ingest (`ingest.py`)**: Accepts YouTube URLs (`yt-dlp`, capped `<= 1080p`) or local `.mp4` files, extracts `16 kHz` mono PCM audio via `ffmpeg`, and generates word-level timestamps via `faster-whisper`.
2. **Fluff Filter (`multimodal_extract.py`)**: Isolates `(before_preview, parameter_setup, after_preview)` timestamp windows from the transcript using an LLM (or deterministic fallback) while stripping intros, sponsors, and filler chatter.
3. **Multimodal Extract (`multimodal_extract.py`)**: Uses `FFmpeg` (`select='gt(scene,0.12)',showinfo`) with static-window fallback sampling to extract UI/parameter keyframes, and `scipy`/`numpy` short-time spectral flux + RMS envelope detection to locate audio transients (`whoosh`, `hit`, `pop`) relative to the `after_preview` window.
4. **Provider-Agnostic VLM Compiler (`vlm_compiler.py`)**: Sends the filtered transcript slice, keyframes, and transient offsets to `Gemini` (`GEMINI_API_KEY`), ephemeral local `Ollama` VLM (`qwen2.5vl:3b`), or an injected test callable, with a retry-repair loop on schema/gate failures.
5. **Deterministic Validation Gate (`skill_schema.py`)**: Enforces Pydantic v2 bounds (`EditingSkill`), valid CSS `cubic-bezier(x1,y1,x2,y2)` / `spring` / `linear` easing, non-noop transforms (`from_val != to_val`), `0.5 <= after_window_sec <= 15.0`, and `FFmpeg` extraction + `ffprobe` verification of `reference_after.mp4` under `v2/skills/<skill_id>/`.

Architecture overview: `docs/tutorial-deconstructor.svg` (compiled from `docs/tutorial-deconstructor.d2`).

## Consequences

- **Positive**: Any tutorial compiles into an inspectable, typed `EditingSkill` JSON + ground-truth `reference_after.mp4`, decoupling craft discovery from proprietary NLEs (`Premiere`, `After Effects`, `DaVinci`) and preparing clean inputs for Phase 2 (Remotion/FFmpeg compiler) and Phase 4 (reference critic).
- **Positive**: Zero extra system daemons or Python C-extension bloat (`scenedetect`/`librosa` replaced by `ffmpeg` + `numpy`/`scipy`).
- **Negative / Trade-offs**: Local 4 GB VRAM inference requires swapping Ollama vision/text models on demand (`_ephemeral_ollama_server`), so CPU `faster-whisper` or sequential execution is preferred on 4 GB GPUs.
