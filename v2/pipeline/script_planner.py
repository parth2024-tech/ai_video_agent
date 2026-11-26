"""v2 Script Planner: Produces schema-validated 6-beat visual + spoken choreographies."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from v2.pipeline.pronunciation import normalize_for_tts
from v2.schema.timeline_model import VideoStyleSpec
from v2.skills_compiler.style_schema import VideoStyleProfile


CameraMode = Literal["HERO_ISOMETRIC", "SCREEN_FOCUS", "KEYBOARD_MACRO", "WIDE_DESK"]
ShotType = Literal[
    "laptop_3d",
    "kinetic_hook",
    "flow_diagram",
    "editorial_card",
    "bento_metrics",
    "split_compare",
]
ScreenMode = Literal[
    "terminal_remotes",
    "cloud_transfer",
    "finder_mount",
    "crypt_vault",
    "backup_check",
    "cta_dm",
]
LineTone = Literal["cyan", "emerald", "amber", "rose", "slate"]


def style_profile_to_spec(style: VideoStyleProfile) -> VideoStyleSpec:
    """Convert a learned VideoStyleProfile into the strict timeline.schema.json VideoStyleSpec."""
    return VideoStyleSpec(
        style_id=style.style_id,
        name=style.name,
        surface_polarity=style.surface_polarity,
        background_hex=style.background_hex,
        surface_card_hex=style.surface_card_hex,
        surface_border_hex=style.surface_border_hex,
        text_primary_hex=style.text_primary_hex,
        text_muted_hex=style.text_muted_hex,
        backdrop_texture=style.backdrop_texture,
        font_family_heading=style.font_family_heading,
        caption_style=style.caption_style,
        caption_uppercase=style.caption_uppercase,
        letterbox_bars=style.letterbox_bars,
        default_easing=style.default_easing,
    )


class ScreenLineSpec(BaseModel):
    label: str = Field(..., max_length=48)
    detail: str = Field(..., max_length=72)
    tone: LineTone


class ScreenSpec(BaseModel):
    window_title: str = Field(..., min_length=1, max_length=64)
    mode: ScreenMode
    command: str = Field(..., max_length=96)
    prompt: Optional[str] = Field(default="~ ❯", max_length=24)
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
    eyebrow: str = Field(..., min_length=1, max_length=40)
    shot_type: ShotType = "laptop_3d"
    display_text: str = Field(..., min_length=1, max_length=140)
    spoken_text: str = Field(..., min_length=1, max_length=240)
    highlight_phrase: str = Field(..., min_length=1)
    camera_mode: CameraMode
    accent_color: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    notification: Optional[NotificationSpec] = None
    screen: ScreenSpec
    skill_id: Optional[str] = Field(default=None, pattern=r"^[a-z][a-z0-9_]{2,63}$")


class ScriptPlan(BaseModel):
    topic: str = Field(..., min_length=1)
    product_name: str = Field(..., min_length=1)
    beats: list[BeatPlan] = Field(..., min_length=1)
    style: Optional[VideoStyleSpec] = None


def apply_style_to_script_plan(
    plan: ScriptPlan,
    style: VideoStyleProfile,
    available_skill_ids: Optional[list[str]] = None,
) -> ScriptPlan:
    """Adapt an existing ScriptPlan to a chosen VideoStyleProfile without mutating callers."""
    updated = plan.model_copy(deep=True)
    updated.style = style_profile_to_spec(style)
    shot_cycle = list(style.preferred_shot_mix) or ["editorial_card", "bento_metrics", "split_compare"]
    accents = list(style.accent_palette) or ["#00F0FF", "#10B981", "#FBBF24"]

    for idx, beat in enumerate(updated.beats):
        beat.accent_color = accents[idx % len(accents)]
        if style.style_id != "dark_macbook_studio_v1":
            # Rotate non-classic styles across preferred shot primitives (limit laptop_3d so we showcase cards/bento/split too)
            candidate_shot = shot_cycle[idx % len(shot_cycle)]
            if candidate_shot != "laptop_3d" or (idx == 2):
                beat.shot_type = candidate_shot  # type: ignore[assignment]
            else:
                non_laptop = [s for s in shot_cycle if s != "laptop_3d"]
                if non_laptop:
                    beat.shot_type = non_laptop[idx % len(non_laptop)]  # type: ignore[assignment]
        if available_skill_ids and beat.skill_id is None:
            # Restraint: apply at most on 2 spaced non-opening beats when no explicit skill was set
            if idx in (1, 4):
                beat.skill_id = available_skill_ids[idx % len(available_skill_ids)]
    return updated


def _beat(
    *,
    id: int,
    eyebrow: str,
    shot_type: ShotType,
    display_text: str,
    highlight_phrase: str,
    camera_mode: CameraMode,
    accent_color: str,
    notification: Optional[NotificationSpec],
    screen: ScreenSpec,
    skill_id: Optional[str] = None,
) -> BeatPlan:
    return BeatPlan(
        id=id,
        eyebrow=eyebrow,
        shot_type=shot_type,
        display_text=display_text,
        spoken_text=normalize_for_tts(display_text),
        highlight_phrase=highlight_phrase,
        camera_mode=camera_mode,
        accent_color=accent_color,
        notification=notification,
        screen=screen,
        skill_id=skill_id,
    )


def build_script_plan(topic: str) -> ScriptPlan:
    """Create a deterministic, high-retention 6-beat script plan with varied shot primitives."""
    if "rclone" in topic.lower():
        return ScriptPlan(
            topic="Rclone Cloud Sync Engine",
            product_name="Rclone",
            beats=[
                _beat(
                    id=1,
                    eyebrow="01 / UNIFIED CLI",
                    shot_type="kinetic_hook",
                    display_text="Stop paying for cloud sync apps. Rclone is pure open-source CLI power for your Mac.",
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
                            ScreenLineSpec(label="crypt:", detail="NaCl SecretBox Encrypted Vault", tone="rose"),
                            ScreenLineSpec(label="b2:", detail="Backblaze B2 Immutable Archive", tone="emerald"),
                        ],
                    ),
                ),
                _beat(
                    id=2,
                    eyebrow="02 / ZERO-DISK PIPE",
                    shot_type="flow_diagram",
                    display_text="Stream terabytes from Google Drive straight to AWS S3 with zero local disk used.",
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
                            ScreenLineSpec(label="PIPE", detail="0 KB local SSD • --transfers 32", tone="emerald"),
                            ScreenLineSpec(label="TARGET", detail="s3:dr-cold-mirror (us-east-1)", tone="cyan"),
                            ScreenLineSpec(label="STREAM", detail="Server-side chunks active", tone="slate"),
                        ],
                    ),
                ),
                _beat(
                    id=3,
                    eyebrow="03 / VIRTUAL DRIVE",
                    shot_type="laptop_3d",
                    display_text="Run one command to mount any cloud bucket as a virtual hard drive in Finder.",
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
                _beat(
                    id=4,
                    eyebrow="04 / ZERO-KNOWLEDGE CRYPT",
                    shot_type="laptop_3d",
                    display_text="Rclone Crypt locks all files with NaCl SecretBox before they leave your laptop.",
                    highlight_phrase="NaCl SecretBox",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#FB7185",
                    notification=NotificationSpec(
                        title="Zero-Knowledge Vault Active",
                        body="Encrypted client-side via NaCl (XSalsa20 + Poly1305)",
                    ),
                    screen=ScreenSpec(
                        window_title="rclone crypt — Zero-Knowledge Vault",
                        mode="crypt_vault",
                        command="rclone copy ./contracts crypt:vault --progress",
                        subtitle="Client-side XSalsa20 + Poly1305 • Key: scrypt",
                        metric_label="CIPHER",
                        metric_value="XSalsa20",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="LOCAL", detail="contracts_q4.pdf (Plaintext on SSD)", tone="emerald"),
                            ScreenLineSpec(label="CIPHER", detail="NaCl SecretBox (XSalsa20 + Poly1305)", tone="rose"),
                            ScreenLineSpec(label="KEYS", detail="scrypt key derivation (pass + salt2)", tone="amber"),
                            ScreenLineSpec(label="CLOUD", detail="Provider sees zero readable filenames", tone="slate"),
                        ],
                    ),
                ),
                _beat(
                    id=5,
                    eyebrow="05 / HASH INTEGRITY",
                    shot_type="laptop_3d",
                    display_text="It checks MD5 hashes, resumes dropped syncs, and runs nightly backups fast.",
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
                _beat(
                    id=6,
                    eyebrow="06 / COMMAND CHEATSHEET",
                    shot_type="laptop_3d",
                    display_text="Save this tip now and comment RCLONE to get the full command cheatsheet.",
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
    low_topic = clean_topic.lower()
    if "reverse" in low_topic and ("engin" in low_topic or "engn" in low_topic or "binary" in low_topic):
        return ScriptPlan(
            topic="Reverse Engineering Anything",
            product_name="RE Workflow",
            beats=[
                _beat(
                    id=1,
                    eyebrow="01 / BINARY ANATOMY",
                    shot_type="kinetic_hook",
                    display_text="Take apart any compiled program without seeing source code.",
                    highlight_phrase="without seeing source",
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#00F0FF",
                    notification=NotificationSpec(
                        title="Target ELF Loaded",
                        body="x86_64 stripped binary ready for static + live inspection",
                    ),
                    screen=ScreenSpec(
                        window_title="re-lab — zsh",
                        mode="terminal_remotes",
                        command="file ./target_bin && rabin2 -I ./target_bin",
                        subtitle="Step 0: Identify architecture, linking & protections",
                        metric_label="TARGET",
                        metric_value="ELF x86_64",
                        progress_pct=15,
                        lines=[
                            ScreenLineSpec(label="ARCH", detail="x86-64 little endian executable", tone="cyan"),
                            ScreenLineSpec(label="SYM", detail="Stripped symbol table (static)", tone="amber"),
                            ScreenLineSpec(label="NX", detail="Stack protection enabled", tone="emerald"),
                        ],
                    ),
                ),
                _beat(
                    id=2,
                    eyebrow="02 / STATIC TRIAGE",
                    shot_type="flow_diagram",
                    display_text="Start by dumping readable strings and symbol tables to uncover URLs, errors, and imported hooks.",
                    highlight_phrase="readable strings",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#10B981",
                    skill_id="smooth_zoom_in_v1",
                    notification=NotificationSpec(
                        title="42 Embedded Strings Found",
                        body="Matched API base URL + AES key derivation symbol",
                    ),
                    screen=ScreenSpec(
                        window_title="re-lab — static triage",
                        mode="cloud_transfer",
                        command="strings -n 8 ./target_bin | grep -iE 'http|auth|key'",
                        subtitle="Extract URLs, error literals & imports",
                        metric_label="STAGE",
                        metric_value="Static Pass",
                        progress_pct=28,
                        lines=[
                            ScreenLineSpec(label="URL", detail="https://internal.api/v2/token", tone="cyan"),
                            ScreenLineSpec(label="ERR", detail="Invalid signature at 0x402a10", tone="rose"),
                            ScreenLineSpec(label="LIB", detail="libcrypto.so -> EVP_DecryptInit", tone="emerald"),
                        ],
                    ),
                ),
                _beat(
                    id=3,
                    eyebrow="03 / SYSCALL TRACE",
                    shot_type="laptop_3d",
                    display_text="Next attach strace so you watch every file open, syscall, and network socket live.",
                    highlight_phrase="attach strace",
                    camera_mode="KEYBOARD_MACRO",
                    accent_color="#38BDF8",
                    notification=NotificationSpec(
                        title="Live Syscalls Captured",
                        body="openat(/etc/app.conf) + connect(443) logged",
                    ),
                    screen=ScreenSpec(
                        window_title="re-lab — strace",
                        mode="terminal_remotes",
                        command="strace -f -e trace=file,network ./target_bin",
                        subtitle="Observe kernel I/O boundaries in real time",
                        metric_label="TRACE",
                        metric_value="file + net",
                        progress_pct=42,
                        lines=[
                            ScreenLineSpec(label="OPEN", detail="openat('/tmp/license.dat', O_RDONLY)", tone="cyan"),
                            ScreenLineSpec(label="SOCK", detail="connect(3, 10.0.4.12:443)", tone="amber"),
                            ScreenLineSpec(label="ENV", detail="getenv('APP_SECRET_MODE') -> null", tone="slate"),
                        ],
                    ),
                ),
                _beat(
                    id=4,
                    eyebrow="04 / DISASSEMBLY",
                    shot_type="laptop_3d",
                    display_text="Load the binary in Ghidra or Rizin to map branch paths and spot verify checks.",
                    highlight_phrase="branch paths",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#FBBF24",
                    notification=NotificationSpec(
                        title="Branch Mapped: 0x4018b4",
                        body="jne 0x401920 follows verify_token() return",
                    ),
                    screen=ScreenSpec(
                        window_title="ghidra / rizin — disassembly",
                        mode="crypt_vault",
                        command="objdump -d -M intel ./target_bin | grep -A 6 verify",
                        subtitle="Decompile machine instructions into C logic",
                        metric_label="GRAPH",
                        metric_value="Control Flow",
                        progress_pct=56,
                        lines=[
                            ScreenLineSpec(label="CALL", detail="0x4018a0: call sym.verify_token", tone="cyan"),
                            ScreenLineSpec(label="TEST", detail="0x4018a5: test eax, eax", tone="amber"),
                            ScreenLineSpec(label="JUMP", detail="0x4018a7: jne fail_exit (0x401920)", tone="rose"),
                        ],
                    ),
                ),
                _beat(
                    id=5,
                    eyebrow="05 / LIVE BREAKPOINTS",
                    shot_type="laptop_3d",
                    display_text="Set live GDB breakpoints to inspect CPU registers and dump memory right at verification.",
                    highlight_phrase="live GDB",
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#FB7185",
                    skill_id="punch_in_zoom_v1",
                    notification=NotificationSpec(
                        title="Breakpoint Hit @ 0x4018a0",
                        body="RDI=0x7fffffffe1c0 (decoded buffer in RAM)",
                    ),
                    screen=ScreenSpec(
                        window_title="gdb — dynamic memory",
                        mode="terminal_remotes",
                        command="gdb -q ./target_bin -ex 'b *0x4018a0' -ex r",
                        subtitle="Read heap payloads right before verification",
                        metric_label="DEBUG",
                        metric_value="GDB + RAM",
                        progress_pct=70,
                        lines=[
                            ScreenLineSpec(label="RAX", detail="0x0000000000000001 (expected)", tone="emerald"),
                            ScreenLineSpec(label="RDI", detail="0x7fffffffe1c0 -> 'TOKEN_V2_...'", tone="cyan"),
                            ScreenLineSpec(label="MEM", detail="128-byte heap struct dumped", tone="amber"),
                        ],
                    ),
                ),
                _beat(
                    id=6,
                    eyebrow="06 / RUNTIME HOOKS",
                    shot_type="laptop_3d",
                    display_text="Hook runtime functions with Frida to capture TLS payloads, crypto keys, and hidden parameters cleanly.",
                    highlight_phrase="with Frida",
                    camera_mode="SCREEN_FOCUS",
                    accent_color="#22D3EE",
                    notification=NotificationSpec(
                        title="TLS Hook Active",
                        body="SSL_write() + AES key schedule intercepted",
                    ),
                    screen=ScreenSpec(
                        window_title="frida — runtime hooks",
                        mode="backup_check",
                        command="frida -U -f com.target.app -l hook_crypto.js",
                        subtitle="Intercept SSL & serialization in memory",
                        metric_label="HOOKS",
                        metric_value="Frida JS",
                        progress_pct=84,
                        lines=[
                            ScreenLineSpec(label="SSL", detail="SSL_write() -> plaintext buffer", tone="cyan"),
                            ScreenLineSpec(label="KEY", detail="AES-GCM 32B nonce captured", tone="emerald"),
                            ScreenLineSpec(label="RPC", detail="Hidden auth header logged", tone="amber"),
                        ],
                    ),
                ),
                _beat(
                    id=7,
                    eyebrow="07 / PROTOCOL SPEC",
                    shot_type="laptop_3d",
                    display_text="Rebuild packet headers and JSON schemas so undocumented APIs become clear, repeatable engineering specs.",
                    highlight_phrase="JSON schemas",
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#10B981",
                    notification=NotificationSpec(
                        title="Protocol Spec Exported",
                        body="16-byte binary header + JSON schema verified",
                    ),
                    screen=ScreenSpec(
                        window_title="re-lab — protocol spec",
                        mode="terminal_remotes",
                        command="python3 decode_packets.py --pcap capture.pcapng",
                        subtitle="Turn raw frames into typed contracts",
                        metric_label="SPEC",
                        metric_value="Typed API",
                        progress_pct=94,
                        lines=[
                            ScreenLineSpec(label="HDR", detail="[0x00..0x10] magic + frame_len", tone="cyan"),
                            ScreenLineSpec(label="BODY", detail="zlib + protobuf payload decoded", tone="emerald"),
                            ScreenLineSpec(label="OUT", detail="OpenAPI spec generated cleanly", tone="amber"),
                        ],
                    ),
                ),
                _beat(
                    id=8,
                    eyebrow="08 / START PRACTICING",
                    shot_type="laptop_3d",
                    display_text="Practice legally on crackme labs or your own builds today and follow the data.",
                    highlight_phrase="follow the data",
                    camera_mode="WIDE_DESK",
                    accent_color="#00F0FF",
                    notification=NotificationSpec(
                        title="RE Toolkit Checklist",
                        body="Static triage -> Trace -> Disassemble -> Hook",
                    ),
                    screen=ScreenSpec(
                        window_title="rizin — crackme walkthrough",
                        mode="cta_dm",
                        command="rz -AAA ./crackme_level1 && s main && pdf",
                        subtitle="Authorized labs, CTFs & your own builds",
                        metric_label="TOOLS",
                        metric_value="Ghidra / Rizin",
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="STATIC", detail="strings + rabin2 + Ghidra", tone="cyan"),
                            ScreenLineSpec(label="DYNAMIC", detail="strace + GDB + Frida", tone="emerald"),
                            ScreenLineSpec(label="RULE", detail="Always follow the data flow", tone="amber"),
                        ],
                    ),
                ),
            ],
        )

    short_name = clean_topic.split("/")[-1].replace(".git", "") or clean_topic
    return ScriptPlan(
        topic=short_name,
        product_name=short_name,
        beats=[
            _beat(
                id=1,
                eyebrow="01 / WORKFLOW",
                shot_type="kinetic_hook",
                display_text=f"Stop wasting hours on manual workflows. {short_name} automates everything cleanly.",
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
            _beat(
                id=2,
                eyebrow="02 / VERIFICATION",
                shot_type="laptop_3d",
                display_text=f"Save this breakdown and try {short_name} in your next project.",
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
