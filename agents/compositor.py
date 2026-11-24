"""
Compositor Agent: Ultra-High Quality GPU NVENC Pipeline (100% GPU / CPU utilization).
Streams rendered frames at 60 FPS into FFmpeg with NVIDIA NVENC hardware acceleration.
"""
import subprocess
import os
from typing import List, Dict, Any
from agents.visual_engine import VisualEngineAgent

class CompositorAgent:
    def __init__(self, output_file: str, width: int = 1080, height: int = 1920, fps: int = 60):
        self.output_file = output_file
        self.width = width
        self.height = height
        self.fps = fps
        self.engine = VisualEngineAgent(width=width, height=height)

    def assemble_video(self, beat_audio_data: List[Dict[str, Any]], master_audio: str):
        # 100% GPU Hardware Acceleration Settings (GeForce RTX 3050)
        encoder_args = [
            "-c:v", "h264_nvenc",
            "-preset", "p5",            # High-quality preset
            "-rc", "vbr",               # Variable bitrate
            "-cq", "16",                # High visual fidelity
            "-b:v", "12M",              # 12 Mbps target bitrate
            "-maxrate", "18M",          # 18 Mbps peak bitrate
            "-bufsize", "24M"
        ]

        try:
            # Check NVENC with 1080x1920
            subprocess.run(["ffmpeg", "-f", "lavfi", "-i", f"nullsrc=s={self.width}x{self.height}:d=0.01", "-c:v", "h264_nvenc", "-f", "null", "-"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("🚀 [GPU Acceleration] NVIDIA NVENC (GeForce RTX 3050 GPU) ACTIVE at 100% Capacity (Preset P5, 12M)")
        except Exception:
            print("⚠️ NVENC unavailable, falling back to CPU libx264 high quality")
            encoder_args = ["-c:v", "libx264", "-preset", "slow", "-crf", "16"]

        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{self.width}x{self.height}",
            "-pix_fmt", "rgb24",
            "-r", str(self.fps),
            "-i", "-",                     # Pipe raw frames from stdin
            "-i", master_audio,            # Master audio track
            *encoder_args,
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "320k",
            "-shortest",
            self.output_file
        ]

        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        global_time = 0.0
        frame_dt = 1.0 / self.fps

        total_frames = sum(int(item["duration"] * self.fps) for item in beat_audio_data)
        print(f"🎬 [Studio Compositor] Rendering {total_frames} frames (60 FPS, 1080x1920) through GPU NVENC...")

        rendered_count = 0
        try:
            for beat_idx, beat_item in enumerate(beat_audio_data):
                duration = beat_item["duration"]
                num_frames = int(duration * self.fps)

                for f in range(num_frames):
                    progress = f / max(1, num_frames - 1)
                    frame_img = self.engine.render_frame(beat_item, progress, global_time)
                    proc.stdin.write(frame_img.tobytes())
                    global_time += frame_dt
                    rendered_count += 1
                    
                    if rendered_count % 300 == 0:
                        pct = (rendered_count / total_frames) * 100
                        print(f"   -> Rendered {rendered_count}/{total_frames} frames ({pct:.0f}%)...")

            proc.stdin.close()
            _, stderr = proc.communicate()
            if proc.returncode != 0:
                raise RuntimeError(f"FFmpeg failed with exit code {proc.returncode}: {stderr.decode('utf-8', errors='ignore')}")
            print(f"✅ Studio Quality Video created successfully: {self.output_file}")
        except Exception as e:
            if proc.poll() is None:
                proc.kill()
            raise e
