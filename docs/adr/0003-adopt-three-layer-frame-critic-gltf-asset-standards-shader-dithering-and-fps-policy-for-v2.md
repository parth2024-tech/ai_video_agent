# 3. Adopt Three-Layer Frame Critic, GlTF Asset Standards, Shader Dithering, and FPS Policy for v2

Date: 2026-11-25

## Status

Accepted

## Context

Phase 1 and Phase 2 proved the end-to-end Remotion + Kokoro-82M + WhisperX + BT.709 NVENC pipeline, but the existing DOM-only safe-zone critic (`SafeZoneAuditor.tsx`) missed visual and framing defects observable in rendered keyframes:

1. **Weak procedural laptop geometry & edge clipping**: Box-primitive keycaps and screen framing clip past the `1080px` horizontal bounds in `SCREEN_FOCUS` beats and do not read convincingly as hardware.
2. **Small projected terminal text & card overlap**: Projected screen text is below `28px` effective height at `1080` width, while `NotificationCard` overlaps the laptop keyboard/trackpad.
3. **Typography & Frame-0 defects**: Inline-block padding around `highlight_phrase` leaves a gap before trailing punctuation, and spring entrance starting at `opacity: 0` leaves Frame 0 empty.
4. **Lighting, floor seam, and 8-bit banding**: Hard-edged floor geometry creates a horizontal seam, flat studio lights lack realistic reflections, and post-render FFmpeg `noise=alls=1` adds unshaped grain rather than eliminating quantization prior to chroma subsampling.
5. **Open-loop timing & reproducibility**: Unmarked hard cuts between beats cause motion spikes, FPS is hard-targeted at 60 even during fast iteration, and browser/GPU differences need explicit golden tolerances.

## Decision

We adopt a measurement-first quality architecture ("build the gate, fail on known defects, then fix against it") with the following invariants:

1. **Three-Layer Frame-Level Critic (Step 0)**:
   - **Layer 1 — Deterministic Geometry & Layout Gate**: Inside React Three Fiber, project the 3D device `Box3` (8 corners) and screen quad (4 corners) through the active camera on sampled frames (`frame 0`, every `5th` frame, beat boundaries, beat midpoints). Enforce:
     - `0` frames with projected device corners outside frame margin (`[16..1064] × [16..1904]`).
     - Projected screen quad width `>= 78%` of `1080px` and effective texture text height `>= 28px` on `SCREEN_FOCUS` beats.
     - `0` bounding-box intersections between `NotificationCard` and projected device rect.
     - Frame `0` hook caption visible (`opacity >= 0.85`).
   - **Layer 2 — Deterministic Pixel Gate (Node + `pngjs`)**:
     - Per-state caption WCAG 2.1 contrast sampled against the local background pixels behind each caption box: active/spoken tokens `>= 4.5:1`, inactive/upcoming karaoke tokens `>= 3.0:1`.
     - Frame `0` luma variance above threshold (`variance >= 120` on 8-bit luma) and hook caption visible (`opacity >= 0.85`).
     - **Low-pass row banding metric ($B_{\max}$)**: Partition unoccluded floor/backdrop rows (`y ∈ [1480..1890]`) into `32px`-wide horizontal strips, compute per-row strip means $\bar{Y}_k(y)$, smooth vertically with a 3-tap binomial filter $\tilde{Y}_k(y) = 0.25\bar{Y}_k(y-1) + 0.5\bar{Y}_k(y) + 0.25\bar{Y}_k(y+1)$, and take peak second difference $B_{\max} = \max_{k,y} |\tilde{Y}_k(y+1) - 2\tilde{Y}_k(y) + \tilde{Y}_k(y-1)|$. Require $B_{\max} \le 0.14$ (undithered 8-bit staircase contours measure `~0.21–0.25`; Interleaved Gradient Noise blue-noise dither drops to `~0.07–0.08`).
     - Horizontal floor-seam edge response across `y ∈ [700..1780]` outside occluded device/card bounds (`<= 1.2`).
     - Inter-frame luma MAD motion budget (`<= 0.008/frame`); any spike above threshold must align with a declared `transition` in `timeline.json`.
   - **Layer 3 — Advisory VLM Critic**: Reports `not_yet_implemented` unless `VLM_ENDPOINT` / `OPENAI_API_KEY` is configured (with pinned prompt version `rubric-v1.0` and SHA-256 disk cache); scores keyframes on device recognizability, composition, and legibility (`1–10`) for human reporting only and never gates CI.

2. **Laptop Asset Standard (Step 3)**:
   - Replace procedural box primitives with a licensed CC0/MIT generic aluminum laptop glTF (avoiding Apple trade-dress), compressed with Draco/meshopt and KTX2 textures.
   - If a sourced glTF fails the geometry gate or visual review, fall back cleanly to a high-craft 2.5D layered device mockup rather than keeping a weak 3D mesh.

3. **Shader Blue-Noise Dithering vs. FFmpeg `noise` Filter (Step 4)**:
   - Perform ordered/blue-noise dithering in the WebGL/screen shader prior to 8-bit/ProRes output instead of relying on FFmpeg's post-render `noise=alls=1` filter.
   - **Reasoning**: Dithering before ProRes `yuv422p10le` → NVENC `yuv420p` conversion breaks up quantization bands at the source in linear/sRGB space, avoiding encoder bitrate waste on temporal random noise.

4. **Configurable FPS Policy (Step 6)**:
   - Keep `fps` strictly driven by `timeline.json` (`30 | 60`):
     - **30 FPS** for fast local iteration, CI golden-frame suites, and low-motion drafts (halves Chromium WebGL frame count and CI wall-clock time).
     - **60 FPS** for final Instagram Reels / YouTube Shorts delivery (`16.67 ms` frame cadence eliminates spring-camera judder during fast `whoosh_in` / `SCREEN_FOCUS` pans).

5. **Single-Source Schema, Sync & Reproducibility (Steps 2 & 6)**:
   - `v2/schema/timeline.ts` (Zod) becomes canonical; `v2/schema/timeline.schema.json` is generated from it and checked in CI.
   - Both `v2/src/` and `v2/pipeline/` (`script_planner.py`, `run_v2.py`) stay synchronized on new `camera`, `transition`, and `hook` fields.
   - Pin Chromium via Remotion browser management, provide a Docker SwiftShader fallback, keep per-backend (`gpu` vs `software`) `pixelmatch` goldens, and enforce an `onProgress` render-time/memory budget.

## Consequences

- **Positive**: Every visual defect becomes an automated, deterministic build failure before full-length 60 FPS encoding; `fps=30` cuts iteration time in half while preserving `fps=60` final quality.
- **Negative / Trade-offs**: Step 0 sampling (every 5th frame + boundaries) adds ~10–15s pre-render check overhead, mitigated by reusing a single bundled serve URL and headless Chrome session.
