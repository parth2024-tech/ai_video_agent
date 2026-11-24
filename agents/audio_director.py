"""
Audio Director Agent:
Synthesizes neural speech with edge-tts, measures beat timings,
and mixes background ambience + foley effects.
"""
import os
import subprocess
from typing import List, Dict, Any
from agents.contracts import VideoScript

class AudioDirectorAgent:
    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def generate_audio_for_beats(self, script: VideoScript) -> List[Dict[str, Any]]:
        beat_audio_data = []
        voice = script.voice_name

        print("🎙️ Synthesizing beat stems with Edge-TTS...")
        for i, beat in enumerate(script.beats):
            beat_file = os.path.join(self.output_dir, f"beat_{i+1}.mp3")
            vtt_file = os.path.join(self.output_dir, f"beat_{i+1}.vtt")

            # Call edge-tts
            cmd = [
                "edge-tts",
                "--voice", voice,
                "--text", beat.narration,
                "--write-media", beat_file,
                "--write-subtitles", vtt_file
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            # Get duration with ffprobe
            duration_cmd = [
                "ffprobe", "-v", "error", "-show_entries",
                "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
                beat_file
            ]
            res = subprocess.run(duration_cmd, capture_output=True, text=True, check=True)
            duration = float(res.stdout.strip())

            beat_audio_data.append({
                "beat_id": beat.id,
                "audio_path": beat_file,
                "vtt_path": vtt_file,
                "duration": duration,
                "beat": beat
            })

        # Concatenate all beat audio into master narration
        concat_list = os.path.join(self.output_dir, "concat.txt")
        with open(concat_list, "w") as f:
            for item in beat_audio_data:
                f.write(f"file '{os.path.abspath(item['audio_path'])}'\n")

        raw_narration = os.path.join(self.output_dir, "raw_narration.mp3")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", concat_list, "-c", "copy", raw_narration
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Mix with subtle warm ambient bed (ducked under speech)
        master_audio = os.path.join(self.output_dir, "master_narration.mp3")
        mix_cmd = [
            "ffmpeg", "-y",
            "-i", raw_narration,
            "-f", "lavfi", "-i", "anoisesrc=c=pink:r=44100:a=0.002,lowpass=f=350,volume=0.25",
            "-filter_complex",
            "[0:a]volume=1.1,highpass=f=80,lowpass=f=12000[v];[1:a]volume=0.2[b];[v][b]amix=inputs=2:duration=first[out]",
            "-map", "[out]",
            master_audio
        ]
        subprocess.run(mix_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        return beat_audio_data
