"""
Scriptwriter Agent: Formats research into high-retention 6-beat viral reels with visual choreography.
"""
from typing import Dict, Any
from agents.contracts import VideoScript, Beat

class ScriptwriterAgent:
    def write_script(self, research_data: Dict[str, Any]) -> VideoScript:
        product = research_data.get("product_name", "Rclone")
        
        beats = [
            Beat(
                id=1,
                narration="Stop paying monthly subscriptions for cloud sync tools. Rclone is an open-source superpower for your computer.",
                highlight_word="open-source superpower",
                camera_mode="HERO_ISOMETRIC",
                screen_title="Terminal - zsh",
                screen_subtitle="$ rclone config -> 40+ Cloud Providers Connected",
                avatar_pose="explaining",
                show_waveform=True,
                waveform_color="#00f0ff"
            ),
            Beat(
                id=2,
                narration="It connects to over 40 cloud providers, letting you sync files directly from Google Drive to AWS S3 at gigabit speeds without downloading them first.",
                highlight_word="over 40 cloud providers",
                camera_mode="SCREEN_FOCUS",
                screen_title="rclone sync gdrive:data s3:backup",
                screen_subtitle="Transferred: 48.2 GB / 48.2 GB (850 MB/s, 100%)",
                avatar_pose="pointing",
                show_waveform=True,
                waveform_color="#00ff88"
            ),
            Beat(
                id=3,
                narration="With one command, rclone mount turns any cloud storage into a local virtual hard drive right in your file manager.",
                highlight_word="virtual hard drive",
                camera_mode="KEYBOARD_MACRO",
                screen_title="Finder - Virtual Volume Mounted",
                screen_subtitle="CloudStorage [10.0 TB Available] - Zero Local Disk Used",
                avatar_pose="shrug",
                show_waveform=True,
                waveform_color="#00f0ff"
            ),
            Beat(
                id=4,
                narration="Need privacy? Rclone Crypt encrypts your files on the fly with AES-256 before they ever leave your laptop.",
                highlight_word="encrypts your files",
                camera_mode="SCREEN_FOCUS",
                screen_title="rclone crypt - Zero Knowledge Security",
                screen_subtitle="Local: contract.pdf -> Cloud: [0x8F92...B4] (AES-256)",
                avatar_pose="explaining",
                show_waveform=True,
                waveform_color="#ff0077"
            ),
            Beat(
                id=5,
                narration="It checks MD5 hashes, resumes broken transfers, and automates daily backups with one line of bash.",
                highlight_word="one line of bash",
                camera_mode="HERO_ISOMETRIC",
                screen_title="Automated Backup Daemon",
                screen_subtitle="Integrity: MD5 Checked (0 Errors) - Schedule: 03:00 AM",
                avatar_pose="heart",
                show_waveform=True,
                waveform_color="#ffaa00"
            ),
            Beat(
                id=6,
                narration="Save this for your next project, and comment RCLONE to get the ultimate command cheatsheet.",
                highlight_word="comment RCLONE",
                camera_mode="WIDE_DESK",
                screen_title="Community Direct Messages",
                screen_subtitle="Comment 'RCLONE' -> Automated Cheatsheet Sent",
                avatar_pose="pointing",
                show_waveform=True,
                waveform_color="#00f0ff"
            )
        ]

        return VideoScript(
            topic=product,
            hook=research_data.get("hook", "Stop paying for cloud sync tools..."),
            beats=beats,
            cta=research_data.get("cta", "Comment RCLONE"),
            voice_name="en-US-ChristopherNeural"
        )
