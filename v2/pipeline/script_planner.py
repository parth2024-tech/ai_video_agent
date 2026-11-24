"""v2 Script Planner: Produces schema-validated 6-beat visual + spoken choreographies."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


CameraMode = Literal["HERO_ISOMETRIC", "SCREEN_FOCUS", "KEYBOARD_MACRO", "WIDE_DESK"]
ScreenMode = Literal[
    "terminal_remotes",
    "cloud_transfer",
    "finder_mount",
    "crypt_vault",
    "backup_check",
    "cta_dm",
]
LineTone = Literal["cyan", "emerald", "amber", "rose", "slate"]


class ScreenLineSpec(BaseModel):
    label: str = Field(..., max_length=48)
    detail: str = Field(..., max_length=72)
    tone: LineTone


class ScreenSpec(BaseModel):
    window_title: str = Field(..., min_length=1, max_length=64)
    mode: ScreenMode
    command: str = Field(..., max_length=96)
    subtitle: Optional[str] = Field(default=None, max_length=96)
    metric_label: Optional[str] = Field(default=None, max_length=48)
    metric_value: Optional[str] = Field(default=None, max_length=48)
    progress_pct: Optional[float] = Field(default=None, ge=0, le=100)
    lines: list[ScreenLineSpec]


class NotificationSpec(BaseModel):
    title: str = Field(..., max_length=48)
    body: str = Field(..., max_length=72)


class BeatPlan(BaseModel):
    id: int = Field(..., ge=1)
    narration: str = Field(..., min_length=1, max_length=220)
    headline: str = Field(..., min_length=1, max_length=140)
    highlight_phrase: str = Field(..., min_length=1)
    camera_mode: CameraMode
    accent_color: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    notification: Optional[NotificationSpec] = None
    screen: ScreenSpec


class ScriptPlan(BaseModel):
    topic: str = Field(..., min_length=1)
    product_name: str = Field(..., min_length=1)
    beats: list[BeatPlan] = Field(..., min_length=1)


def build_script_plan(topic: str) -> ScriptPlan:
    """Create a deterministic, high-retention 6-beat script plan for a topic."""
    if "rclone" in topic.lower():
        return ScriptPlan(
            topic="Rclone Cloud Sync Engine",
            product_name="Rclone",
            beats=[
                BeatPlan(
                    id=1,
                    narration="Stop paying for cloud sync apps. Rclone is pure open-source CLI power for your Mac.",
                    headline="Stop paying for cloud sync apps. Rclone is pure open-source CLI power for your Mac.",
                    highlight_phrase="open-source CLI power",
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#00F0FF",
                    notification=NotificationSpec(
                        title="42 Cloud Backends Ready",
                        body="Google Drive, S3, Dropbox & SFTP unified in one binary",
                    ),
                    screen=ScreenSpec(
                        window_title="Terminal — zsh (rclone v1.69)",
                        mode="terminal_remotes",
                        command="rclone config show",
                        subtitle="40+ cloud backends unified in one CLI binary",
                        metric_label="REMOTES READY",
                        metric_value="42 Providers",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="gdrive:", detail="Google Drive Enterprise (10 TB)", tone="amber"),
                            ScreenLineSpec(label="s3:", detail="Amazon S3 Direct Multi-Part", tone="cyan"),
                            ScreenLineSpec(label="crypt:", detail="AES-256 Zero-Knowledge Vault", tone="rose"),
                            ScreenLineSpec(label="b2:", detail="Backblaze B2 Immutable Archive", tone="emerald"),
                        ],
                    ),
                ),
                BeatPlan(
                    id=2,
                    narration="Stream terabytes from Google Drive straight to AWS S3 with zero local disk used.",
                    headline="Stream terabytes from Google Drive straight to AWS S3 with zero local disk used.",
                    highlight_phrase="zero local disk",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#10B981",
                    notification=NotificationSpec(
                        title="Cloud-to-Cloud Pipe Active",
                        body="48.2 GB streamed at 846.5 MB/s with 0 KB local SSD",
                    ),
                    screen=ScreenSpec(
                        window_title="rclone sync gdrive:data s3:backup",
                        mode="cloud_transfer",
                        command="rclone sync gdrive:data s3:backup --transfers 32",
                        subtitle="Direct server-side stream • 0 KB local SSD used",
                        metric_label="THROUGHPUT",
                        metric_value="846.5 MB/s",
                        progress_pct=94,
                        lines=[
                            ScreenLineSpec(label="SOURCE", detail="gdrive:production-assets (48.2 GB)", tone="amber"),
                            ScreenLineSpec(label="TARGET", detail="s3:dr-cold-mirror (us-east-1)", tone="cyan"),
                            ScreenLineSpec(label="VERIFY", detail="1,420 / 1,420 MD5 Hashes Matched", tone="emerald"),
                            ScreenLineSpec(label="DISK I/O", detail="0.0 MB local buffer footprint", tone="slate"),
                        ],
                    ),
                ),
                BeatPlan(
                    id=3,
                    narration="Run one command to mount any cloud bucket as a virtual hard drive in Finder.",
                    headline="Run one command to mount any cloud bucket as a virtual hard drive in Finder.",
                    highlight_phrase="virtual hard drive",
                    camera_mode="KEYBOARD_MACRO",
                    accent_color="#38BDF8",
                    notification=NotificationSpec(
                        title="Finder Volume Mounted",
                        body="/Volumes/CloudDrive online • 10.0 TB virtual capacity",
                    ),
                    screen=ScreenSpec(
                        window_title="Finder — /Volumes/CloudDrive",
                        mode="finder_mount",
                        command="rclone mount gdrive: /Volumes/CloudDrive --vfs-cache-mode full",
                        subtitle="Streamed on-demand via FUSE • Zero disk bloat",
                        metric_label="MOUNTED DRIVE",
                        metric_value="10.0 TB Free",
                        progress_pct=88,
                        lines=[
                            ScreenLineSpec(label="MOUNT", detail="/Volumes/CloudDrive (FUSE-T VFS)", tone="cyan"),
                            ScreenLineSpec(label="CACHE", detail="Streaming read-ahead buffer: 128 MB", tone="emerald"),
                            ScreenLineSpec(label="LATENCY", detail="14 ms metadata lookup (cached)", tone="amber"),
                            ScreenLineSpec(label="FOOTPRINT", detail="0.2% local SSD allocation", tone="slate"),
                        ],
                    ),
                ),
                BeatPlan(
                    id=4,
                    narration="Rclone Crypt locks all files with AES-256 keys before they leave your laptop.",
                    headline="Rclone Crypt locks all files with AES-256 keys before they leave your laptop.",
                    highlight_phrase="AES-256",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#FB7185",
                    notification=NotificationSpec(
                        title="Zero-Knowledge Vault Active",
                        body="Filename + payload encrypted client-side with NaCl/AES",
                    ),
                    screen=ScreenSpec(
                        window_title="rclone crypt — Zero-Knowledge Vault",
                        mode="crypt_vault",
                        command="rclone copy ./contracts crypt:vault --progress",
                        subtitle="Client-side AES-256 + filename obfuscation",
                        metric_label="CIPHER",
                        metric_value="AES-256-GCM",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="LOCAL", detail="contracts_q4.pdf (Plaintext on SSD)", tone="emerald"),
                            ScreenLineSpec(label="CIPHER", detail="0x9F4A...E82C.bin (Encrypted in RAM)", tone="rose"),
                            ScreenLineSpec(label="KEYS", detail="Argon2id local key derivation only", tone="amber"),
                            ScreenLineSpec(label="CLOUD", detail="Provider sees zero readable filenames", tone="slate"),
                        ],
                    ),
                ),
                BeatPlan(
                    id=5,
                    narration="It checks MD5 hashes, resumes dropped syncs, and runs nightly backups fast.",
                    headline="It checks MD5 hashes, resumes dropped syncs, and runs nightly backups fast.",
                    highlight_phrase="MD5 hashes",
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#FBBF24",
                    notification=NotificationSpec(
                        title="Nightly Cron Verified",
                        body="1,420 / 1,420 checksums matched • 0 corrupted blocks",
                    ),
                    screen=ScreenSpec(
                        window_title="systemd / cron — Automated Backup",
                        mode="backup_check",
                        command="rclone check ./prod b2:archive --one-way",
                        subtitle="Automatic retry + hash integrity verification",
                        metric_label="INTEGRITY",
                        metric_value="0 Errors",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="HASHES", detail="1,420 / 1,420 MD5 + SHA-1 verified", tone="emerald"),
                            ScreenLineSpec(label="RESUME", detail="Chunked range resume on network drop", tone="cyan"),
                            ScreenLineSpec(label="CRON", detail="Scheduled 03:00 UTC incremental run", tone="amber"),
                            ScreenLineSpec(label="EXIT", detail="Status 0 • Backup snapshot sealed", tone="slate"),
                        ],
                    ),
                ),
                BeatPlan(
                    id=6,
                    narration="Save this tip now and comment RCLONE to get the full command cheatsheet.",
                    headline="Save this tip now and comment RCLONE to get the full command cheatsheet.",
                    highlight_phrase="comment RCLONE",
                    camera_mode="WIDE_DESK",
                    accent_color="#00F0FF",
                    notification=NotificationSpec(
                        title="Cheatsheet Ready",
                        body="Comment 'RCLONE' for all 6 copy-paste CLI flags",
                    ),
                    screen=ScreenSpec(
                        window_title="rclone — Complete Command Cheatsheet",
                        mode="cta_dm",
                        command="curl -sL rclone.org/install.sh | sudo bash",
                        subtitle="Open-source MIT • macOS, Linux & Windows",
                        metric_label="LICENSE",
                        metric_value="MIT Free",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="SYNC", detail="rclone sync src: dst: --transfers 32", tone="cyan"),
                            ScreenLineSpec(label="MOUNT", detail="rclone mount remote: ~/Cloud --daemon", tone="emerald"),
                            ScreenLineSpec(label="CRYPT", detail="rclone config create vault crypt", tone="rose"),
                            ScreenLineSpec(label="CHECK", detail="rclone check src: dst: --fast-list", tone="amber"),
                        ],
                    ),
                ),
            ],
        )

    clean_topic = topic.strip() or "DevTool CLI"
    short_name = clean_topic.split("/")[-1].replace(".git", "") or clean_topic
    return ScriptPlan(
        topic=short_name,
        product_name=short_name,
        beats=[
            BeatPlan(
                id=1,
                narration=f"Stop wasting hours on manual workflows. {short_name} automates everything cleanly.",
                headline=f"Stop wasting hours on manual workflows. {short_name} automates everything cleanly.",
                highlight_phrase="automates everything",
                camera_mode="HERO_ISOMETRIC",
                accent_color="#00F0FF",
                notification=NotificationSpec(
                    title=f"{short_name} Ready",
                    body="Local-first CLI engine initialized",
                ),
                screen=ScreenSpec(
                    window_title=f"Terminal — {short_name}",
                    mode="terminal_remotes",
                    command=f"{short_name.lower()} init --fast",
                    subtitle="Zero bloat • Deterministic execution",
                    metric_label="STATUS",
                    metric_value="Ready",
                    progress_pct=100,
                    lines=[
                        ScreenLineSpec(label="CORE", detail="Zero-overhead native runtime", tone="cyan"),
                        ScreenLineSpec(label="SPEED", detail="Parallel execution enabled", tone="emerald"),
                        ScreenLineSpec(label="PRIVACY", detail="100% local execution", tone="rose"),
                        ScreenLineSpec(label="CONFIG", detail="Single declarative manifest", tone="amber"),
                    ],
                ),
            ),
            BeatPlan(
                id=2,
                narration=f"Save this breakdown and try {short_name} in your next project.",
                headline=f"Save this breakdown and try {short_name} in your next project.",
                highlight_phrase=f"try {short_name}",
                camera_mode="WIDE_DESK",
                accent_color="#10B981",
                notification=NotificationSpec(
                    title="Workflow Verified",
                    body=f"{short_name} cheatsheet ready",
                ),
                screen=ScreenSpec(
                    window_title=f"{short_name} — Verification",
                    mode="cta_dm",
                    command=f"{short_name.lower()} verify --all",
                    subtitle="Deterministic output validated",
                    metric_label="CHECKS",
                    metric_value="100% Pass",
                    progress_pct=100,
                    lines=[
                        ScreenLineSpec(label="VERIFY", detail="All schema checks passed", tone="emerald"),
                        ScreenLineSpec(label="EXPORT", detail="Production build complete", tone="cyan"),
                    ],
                ),
            ),
        ],
    )
