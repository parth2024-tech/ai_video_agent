# 2. Adopt Remotion, Kokoro-82M, WhisperX, and BT.709 NVENC for v2 Pipeline

Date: 2026-11-25

## Status

Accepted

## Context

The v1 pipeline (`agents/visual_engine.py`, `agents/audio_director.py`, `agents/compositor.py`) suffers from five structural bottlenecks:

1. **Software Rasterization & Aliasing**: Single-threaded CPU OpenCV (`cv2.warpPerspective`) lacks mipmapping, anisotropic filtering, linear-light alpha blending, HarfBuzz text shaping, and motion blur.
2. **RGB24 Pipe & Color-Space Corruption**: Piping uncompressed `1080x1920@60` RGB24 (~373.2 MB/s) into FFmpeg without explicit BT.709 matrix/primaries/transfer tagging defaults `swscale` to BT.601, shifting dark UI colors and causing 8-bit gradient banding.
3. **Cloud TTS Fragility & Coarse Sync**: `edge-tts` relies on Microsoft Edge's private WebSocket endpoint and `ffprobe` beat buckets rather than local synthesis and millisecond word alignment.
4. **Uncanny-Valley Foreground Avatar**: Deterministic modulo blinking (`t % 3.6`) with zero lip-sync degrades viewer retention.
5. **Open-Loop Layout**: No DOM overflow or Instagram Reels safe-zone verification (`y <= 1480`, `x <= 920`) prior to full 3,600-frame rendering.

Hardware target: Linux workstation with NVIDIA GeForce RTX 3050 A Laptop GPU (4094 MiB VRAM), Intel ADL GT2 iGPU, Node.js v26, and Python 3.14.

## Decision

We isolate the v2 architecture under `v2/` (preserving v1 untouched) with a single event-driven contract (`timeline.json`) and the following $0 open-source stack:

1. **Visual & 3D Engine — Remotion + React + Tailwind + React Three Fiber (`@remotion/three`)**:
   - Headless Chromium renders via ANGLE Vulkan (`NVIDIA GeForce RTX 3050 A Laptop GPU` verified in preflight) with hardware mipmapping and 16x anisotropic filtering on 3D MacBook screen textures.
   - All animations are deterministic pure functions of `useCurrentFrame()`.
   - Foreground presenter avatar is removed in favor of pure UI + 3D motion graphics.
2. **Local TTS & Alignment (Phase 2) — Kokoro-82M + WhisperX**:
   - `Kokoro-82M` (Apache-2.0, CPU-only, ~165 MB RAM) preserves the full 4 GB RTX 3050 VRAM budget for GPU WebGL rendering and NVENC encoding.
   - `WhisperX` produces millisecond word timestamps (`words[]`) to drive kinetic typography and SFX triggers (`sfx_events[]`).
3. **Closed-Loop Layout Critic**:
   - Before full video rendering, a headless Chromium DOM validator checks `scrollWidth <= clientWidth`, `scrollHeight <= clientHeight`, and bounding-box containment inside Instagram Reels safe zones (`top >= 180`, `bottom <= 1480`, `right <= 920`) across keyframe samples.
4. **Color-Accurate NVENC Pipeline**:
   - Remotion renders a ProRes master (`rendered_master.mov`), transcoded via system `ffmpeg` (`h264_nvenc -preset p6 -rc vbr -cq 19 -b:v 0 -maxrate 16M -bufsize 32M -spatial-aq 1 -temporal-aq 1 -aq-strength 8`).
   - Preflight verified that `-vf "scale=out_color_matrix=bt709,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709,noise=alls=1:allf=t+u"` is required so `ffprobe` reports `bt709` across all three fields (`color_space`, `color_primaries`, `color_transfer`) while preventing dark-UI banding.

## Consequences

- **Positive**: Hardware-filtered 3D UI, crisp HarfBuzz typography, deterministic frame parallelism, zero cloud TTS dependency, safe-zone compliance before render, and verified BT.709 color fidelity.
- **Negative / Trade-offs**: Adds a Node.js/Remotion toolchain alongside Python; rendering ProRes intermediates requires temporary disk space in `v2/out/` (cleaned/ignored by git).
- **Licensing**: Remotion is free for individuals and teams up to 3 seats; Kokoro-82M and WhisperX are Apache-2.0/BSD-compatible.
