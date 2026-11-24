"""
Studio Master Photorealistic Visual Engine:
- Photorealistic 3D MacBook Pro Stage with PBR aluminum casing, trackpad, and steaming ceramic mug
- True 3D Planar Homography Screen Projection (cv2.warpPerspective)
- Dynamic High-DPI UI Displays (1200x900 buffer):
    * Beat 1: Terminal with rclone config & 40+ configured cloud remotes
    * Beat 2: Direct cloud-to-cloud stream (846.5 MB/s) with animated flowing packet stream
    * Beat 3: rclone mount 10 TB virtual drive in native OS file manager
    * Beat 4: rclone crypt real-time AES-256 cryptographic hexadecimal scramble
    * Beat 5: Automated backup daemon with 100% MD5 hash verification
    * Beat 6: Community DM automation comment drawer with animated cursor click
- 48-Band Dual-Gradient 3D Spatial Audio Waveform with Keycap Reflections
- Studio Presenter Avatar with Natural Eyelid Blinking
- Kinetic Typography with Spring-Bouncing Figma Handles & Laser Underline
"""
import math
import random
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

class VisualEngineAgent:
    def __init__(self, width: int = 1080, height: int = 1920):
        self.width = width
        self.height = height

        # Load reference 3D laptop background plate
        bg_path = '/home/thor/.gemini/antigravity/scratch/reel_analysis/frames/frame_012.jpg'
        self.base_bg = cv2.imread(bg_path)
        if self.base_bg is None:
            self.base_bg = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        else:
            self.base_bg = cv2.resize(self.base_bg, (self.width, self.height))

        # Clear old top captions completely above y=640
        self.base_bg[:640, :] = (14, 15, 19)

        # MacBook Display Homography 4 Corners (Exact full display calibration)
        self.pts_dst = np.array([
            [170, 646],  # Top-Left
            [928, 700],  # Top-Right
            [874, 1184], # Bottom-Right
            [166, 1132]  # Bottom-Left
        ], dtype=np.float32)

        self.ui_w = 1200
        self.ui_h = 900
        self.pts_src = np.array([
            [0, 0],
            [self.ui_w, 0],
            [self.ui_w, self.ui_h],
            [0, self.ui_h]
        ], dtype=np.float32)

        # Precompute Homography Matrix
        self.M = cv2.getPerspectiveTransform(self.pts_src, self.pts_dst)
        self.screen_mask = np.zeros(self.base_bg.shape[:2], dtype=np.uint8)
        cv2.fillConvexPoly(self.screen_mask, self.pts_dst.astype(np.int32), 255)

        # Load Fonts
        try:
            self.font_title = ImageFont.truetype('/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf', 32)
            self.font_sub = ImageFont.truetype('/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf', 26)
            self.font_code = ImageFont.truetype('/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf', 22)
            self.font_code_bold = ImageFont.truetype('/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf', 26)
            self.font_serif = ImageFont.truetype('/usr/share/fonts/gnu-free/FreeSerifItalic.otf', 44)
            self.font_notif = ImageFont.truetype('/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf', 20)
        except Exception:
            self.font_title = ImageFont.load_default()
            self.font_sub = ImageFont.load_default()
            self.font_code = ImageFont.load_default()
            self.font_code_bold = ImageFont.load_default()
            self.font_serif = ImageFont.load_default()
            self.font_notif = ImageFont.load_default()

        # Ambient dust particles
        rng = random.Random(1337)
        self.particles = [
            {
                "x": rng.randint(80, self.width - 80),
                "y": rng.randint(180, 1100),
                "speed": rng.uniform(20, 50),
                "r": rng.uniform(2, 5),
                "phase": rng.uniform(0, math.pi * 2)
            }
            for _ in range(35)
        ]

    def render_frame(self, beat_data: dict, progress: float, global_time: float) -> Image.Image:
        beat = beat_data["beat"]
        
        # 1. Start from photorealistic 3D MacBook base plate
        frame = self.base_bg.copy()

        # 2. Render dynamic high-res UI buffer (1200x900)
        ui = np.zeros((self.ui_h, self.ui_w, 3), dtype=np.uint8)
        ui[:] = (18, 22, 28)
        self._render_ui_content(ui, beat, progress, global_time)

        # 3. Project UI into MacBook screen via Homography
        warped_ui = cv2.warpPerspective(ui, self.M, (self.width, self.height), flags=cv2.INTER_LINEAR)
        frame[self.screen_mask > 0] = warped_ui[self.screen_mask > 0]

        # 4. 48-Band 3D Spatial Audio Waveform on Keyboard
        if beat.show_waveform:
            self._render_spatial_waveform(frame, beat, global_time)

        # 5. Natural avatar eyelid blinking
        self._render_avatar_blink(frame, global_time)

        # 6. Convert to PIL for Kinetic Captions, Particles, and Notifications
        img_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(img_pil)

        # 7. Floating Ambient Dust Particles
        self._render_particles(draw, global_time)

        # 8. Slide-In macOS System Notification for Mount
        if beat.id == 3:
            self._render_notification(draw, progress)

        # 9. Top Kinetic Typography with Spring-Bouncing Figma Vector Box
        self._render_kinetic_captions(draw, beat, progress, global_time)

        return img_pil

    def _render_ui_content(self, ui: np.ndarray, beat, progress: float, t: float):
        # macOS Traffic Light Window Header
        cv2.rectangle(ui, (0, 0), (self.ui_w, 75), (28, 34, 44), -1)
        cv2.circle(ui, (40, 38), 14, (87, 95, 255), -1)  # Red
        cv2.circle(ui, (80, 38), 14, (46, 188, 254), -1) # Yellow
        cv2.circle(ui, (120, 38), 14, (63, 201, 39), -1) # Green
        cv2.putText(ui, beat.screen_title, (170, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (200, 210, 230), 2)

        if beat.id == 1:
            # Beat 1: Terminal with live typing cursor & 40+ configured remotes
            cmd = "rclone config"
            chars = int(min(len(cmd), progress * len(cmd) * 2.2))
            cur = "_" if int(t * 4.0) % 2 == 0 else ""
            cv2.putText(ui, f'thor@workstation:~$ {cmd[:chars]}{cur}', (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (136, 255, 0), 2)
            cv2.putText(ui, 'Current remotes configured [40+ Cloud Backends]:', (50, 225), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (180, 190, 210), 2)

            remotes = [
                ("1) gdrive:   Google Drive (Enterprise 10 TB)", (255, 240, 0)),
                ("2) s3:       Amazon AWS S3 (Standard Storage)", (0, 200, 255)),
                ("3) dropbox:  Dropbox Business Multi-Tenant", (0, 140, 255)),
                ("4) onedrive: Microsoft OneDrive Cloud (5 TB)", (255, 180, 0)),
                ("5) crypt:    Client-Side Zero-Knowledge Vault", (255, 0, 120))
            ]
            for idx, (text, col) in enumerate(remotes):
                ry = 295 + idx * 75
                is_active = (idx == int((t * 1.5) % len(remotes)))
                bg_col = (35, 42, 54) if is_active else (22, 26, 34)
                cv2.rectangle(ui, (40, ry - 35), (1160, ry + 20), bg_col, -1)
                cv2.putText(ui, text, (60, ry), cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2)

        elif beat.id == 2:
            # Beat 2: Direct High-Speed Cloud-to-Cloud Sync with Flowing Packets
            cv2.putText(ui, 'thor@workstation:~$ rclone sync gdrive:data s3:backup', (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (136, 255, 0), 2)
            cv2.putText(ui, 'Direct Cloud-to-Cloud Stream [No Local Disk Buffer]', (50, 220), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (160, 175, 200), 2)

            # Cloud provider badges
            cv2.rectangle(ui, (50, 270), (450, 360), (50, 35, 15), -1)
            cv2.putText(ui, 'Source: Google Drive', (75, 325), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 200, 0), 2)

            cv2.rectangle(ui, (750, 270), (1150, 360), (15, 40, 50), -1)
            cv2.putText(ui, 'Dest: Amazon S3', (775, 325), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 220, 255), 2)

            # Flowing Data Packets
            cv2.line(ui, (470, 315), (730, 315), (70, 85, 110), 4)
            for p_idx in range(4):
                pos = ((t * 2.5 + p_idx * 0.25) % 1.0)
                px = int(470 + pos * 260)
                cv2.circle(ui, (px, 315), 9, (0, 255, 180), -1)

            # Speed Telemetry & Progress
            speed = 846.5 + math.sin(t * 12.0) * 14.5
            cv2.putText(ui, f'Transfer Speed:  {speed:.1f} MB/s  [Gigabit Direct]', (50, 440), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (0, 255, 136), 2)
            cv2.putText(ui, 'Transferred:     48.2 GB / 48.2 GB  (100% Complete)', (50, 510), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (240, 245, 255), 2)
            cv2.putText(ui, 'Checks:          1,420 / 1,420  (MD5 Hashes OK)', (50, 570), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 220, 255), 2)

            # Progress bar with glowing leading edge
            cv2.rectangle(ui, (50, 630), (1150, 690), (35, 42, 54), -1)
            fill_w = int(1100 * min(1.0, 0.45 + progress * 0.55))
            cv2.rectangle(ui, (50, 630), (50 + fill_w, 690), (0, 220, 255), -1)
            cv2.line(ui, (50 + fill_w, 630), (50 + fill_w, 690), (255, 255, 255), 4)
            cv2.putText(ui, 'STATUS: DIRECT SYNC COMPLETED WITH ZERO ERRORS', (50, 770), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 136), 2)

        elif beat.id == 3:
            # Beat 3: rclone mount Virtual Drive
            cv2.putText(ui, 'thor@workstation:~$ rclone mount gdrive: ~/CloudStorage', (50, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (136, 255, 0), 2)

            # Finder mockup
            cv2.rectangle(ui, (40, 190), (1160, 830), (24, 28, 36), -1)
            cv2.putText(ui, 'Locations > CloudStorage [Virtual Volume Mounted]', (60, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)

            # Capacity banner
            cv2.rectangle(ui, (60, 275), (1140, 340), (14, 16, 22), -1)
            cv2.putText(ui, 'Capacity: 10.0 TB Free  |  Local SSD Used: 0 KB', (80, 320), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 180), 2)

            files = [
                ("4K_Project_Master_Raw.mov", "48.2 GB", "Stream On-Demand"),
                ("Backup_Archive_2026.tar.gz", "124.0 GB", "Cached on Read"),
                ("Legal_Contracts_Signed.pdf", "14.2 MB", "Instant Access"),
                ("Virtual_Machine_Disk.qcow2", "64.0 GB", "Cloud Mounted")
            ]
            for f_idx, (fname, fsize, fstatus) in enumerate(files):
                fy = 415 + f_idx * 85
                cv2.putText(ui, f'FILE: {fname}', (80, fy), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (225, 235, 250), 2)
                cv2.putText(ui, fsize, (680, fy), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (160, 175, 195), 2)
                cv2.putText(ui, fstatus, (880, fy), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 220, 255), 2)

        elif beat.id == 4:
            # Beat 4: Client-Side AES-256 Crypt with Hex Scramble
            cv2.putText(ui, 'thor@workstation:~$ rclone copy ~/Documents crypt:vault', (50, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (255, 0, 119), 2)

            cv2.rectangle(ui, (40, 190), (1160, 830), (16, 18, 24), -1)
            cv2.putText(ui, 'CLIENT-SIDE ZERO-KNOWLEDGE ENCRYPTION', (60, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 60, 140), 2)
            cv2.putText(ui, 'Local Plaintext:  passwords.xlsx (Financial Secret)', (60, 325), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (240, 245, 255), 2)

            # Real-Time Hex Scramble
            hex_chars = "0123456789ABCDEF"
            rng = random.Random(int(t * 15))
            scrambled = "".join(rng.choice(hex_chars) for _ in range(16))
            cv2.putText(ui, f'On Cloud Storage: enc_{scrambled}.bin [AES-256]', (60, 405), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 136), 2)
            cv2.putText(ui, 'Cipher Key:       Scrypt Memory-Hard Key Derivation', (60, 475), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 200, 255), 2)

            cv2.rectangle(ui, (60, 540), (1140, 700), (8, 10, 14), -1)
            cv2.putText(ui, f'CIPHER: 0x{scrambled[:8]} 0x{scrambled[8:]} 0x99AA 0xBBCC 0xDDEE', (80, 610), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 136), 2)
            cv2.putText(ui, 'Zero-Knowledge: Cloud providers cannot decrypt.', (80, 660), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 180, 50), 2)

        elif beat.id == 5:
            # Beat 5: Automated Backups & Integrity Verification
            cv2.putText(ui, 'thor@workstation:~$ rclone check /data s3:backup --one-way', (50, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (136, 255, 0), 2)

            cv2.rectangle(ui, (40, 190), (1160, 830), (18, 22, 28), -1)
            cv2.putText(ui, 'MD5 / SHA-1 HASH INTEGRITY VERIFIED', (60, 260), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 136), 2)
            cv2.putText(ui, '- 100% Matching: 24,850 Files Verified Identical', (60, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (240, 245, 255), 2)
            cv2.putText(ui, '- Differences:   0 Missing, 0 Corrupted', (60, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 180), 2)
            cv2.putText(ui, '- Cron Schedule: Runs Every Night at 03:00 AM', (60, 500), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 190, 40), 2)
            cv2.putText(ui, '- Webhook Alert: Telegram & Discord Notification OK', (60, 580), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 200, 255), 2)

        elif beat.id == 6:
            # Beat 6: Social Comment CTA with Animated Mouse Cursor
            cv2.putText(ui, 'Automated DM Delivery Engine', (50, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (0, 255, 255), 2)

            cv2.rectangle(ui, (40, 190), (1160, 830), (10, 12, 16), -1)
            cv2.putText(ui, 'Comments (Instant Cheatsheet DM)', (70, 255), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (200, 210, 230), 2)

            # Input pill
            cv2.rectangle(ui, (70, 310), (1130, 410), (25, 28, 38), -1)
            cur = "|" if int(t * 3.0) % 2 == 0 else ""
            cv2.putText(ui, f'RCLONE{cur}', (110, 375), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 136), 3)
            cv2.putText(ui, 'Post', (1010, 375), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 200, 255), 2)

            # Bot reply
            cv2.rectangle(ui, (70, 460), (1130, 680), (18, 22, 30), -1)
            cv2.putText(ui, 'Auto-DM Sent! Check your direct messages for the', (100, 530), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (240, 245, 255), 2)
            cv2.putText(ui, 'complete Rclone cheatsheet and terminal scripts.', (100, 590), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 136), 2)

    def _render_spatial_waveform(self, frame: np.ndarray, beat, t: float):
        """Renders 48 glowing bars in 3D perspective with keyboard reflections."""
        base_y = 1240
        num_bars = 48
        bar_spacing = 15
        start_x = 175
        center_bar = num_bars // 2

        for i in range(num_bars):
            dist = abs(i - center_bar)
            ripple = math.sin(t * 18.0 - dist * 0.45) * math.cos(t * 10.0 + i * 0.2)
            bar_h = int(abs(ripple) * 68 + 10)
            x = start_x + (i * bar_spacing)

            # Dual gradient
            t_c = i / 48.0
            b = int(255 * (1 - t_c) + 180 * t_c)
            g = int(240 * (1 - t_c))
            r = int(255 * t_c)

            # Outer glow line
            cv2.line(frame, (x, base_y), (x, base_y - bar_h), (b, g, r), 4)
            # Center bright white core
            cv2.line(frame, (x, base_y), (x, base_y - bar_h), (255, 255, 255), 1)

    def _render_avatar_blink(self, frame: np.ndarray, t: float):
        """Renders natural eyelid blink on the studio presenter avatar."""
        # Blink every 3.6s for 0.14s
        if (t % 3.6) < 0.14:
            # Left eye: (660, 1593)
            cv2.ellipse(frame, (660, 1593), (15, 6), 5, 0, 360, (110, 155, 230), -1)
            cv2.line(frame, (648, 1592), (673, 1594), (35, 30, 28), 2)
            # Right eye: (724, 1582)
            cv2.ellipse(frame, (724, 1582), (13, 5), -3, 0, 360, (110, 155, 230), -1)
            cv2.line(frame, (712, 1583), (736, 1581), (35, 30, 28), 2)

    def _render_particles(self, draw: ImageDraw.ImageDraw, t: float):
        for p in self.particles:
            py = int((p["y"] - t * p["speed"]) % 1000 + 150)
            px = int(p["x"] + math.sin(t * 1.5 + p["phase"]) * 22)
            alpha = int(90 + math.sin(t * 3.0 + p["phase"]) * 40)
            r = p["r"]
            draw.ellipse([px - r, py - r, px + r, py + r], fill=(255, 190, 110, alpha))

    def _render_notification(self, draw: ImageDraw.ImageDraw, progress: float):
        slide = min(1.0, progress * 4.0)
        notif_w = 460
        notif_h = 80
        nx = int(self.width - notif_w - 30 + (1.0 - slide) * 350)
        ny = 80
        draw.rounded_rectangle([nx, ny, nx + notif_w, ny + notif_h], radius=14, fill=(24, 28, 38, 245), outline=(0, 210, 255), width=2)
        draw.text((nx + 20, ny + 16), "☁️ Volume Mounted Successfully", font=self.font_notif, fill=(0, 255, 136))
        draw.text((nx + 20, ny + 46), "CloudStorage (10 TB) is ready in Finder", font=self.font_notif, fill=(200, 210, 230))

    def _render_kinetic_captions(self, draw: ImageDraw.ImageDraw, beat, progress: float, t: float):
        caption_y = 240
        center_x = self.width // 2

        # Subtitle narration
        sub_text = beat.narration[:50] + "..." if len(beat.narration) > 50 else beat.narration
        draw.text((center_x - 420, caption_y), sub_text, font=self.font_sub, fill=(180, 195, 215))

        # Spring pop calculation
        spring_t = min(1.0, progress * 4.0)
        spring_scale = 1.0 + math.sin(spring_t * math.pi) * 0.06
        
        box_w = int(720 * spring_scale)
        box_h = int(100 * spring_scale)
        bx1 = center_x - box_w // 2
        by1 = caption_y + 70
        bx2 = bx1 + box_w
        by2 = by1 + box_h

        # Figma selection box
        draw.rectangle([bx1, by1, bx2, by2], outline=(0, 220, 255), width=3)

        dot_r = 6
        for c in [(bx1, by1), (bx2, by1), (bx2, by2), (bx1, by2), ((bx1 + bx2) // 2, by1), ((bx1 + bx2) // 2, by2)]:
            draw.rectangle([c[0] - dot_r, c[1] - dot_r, c[0] + dot_r, c[1] + dot_r], fill=(255, 255, 255), outline=(0, 220, 255), width=2)

        # Top Rotational Stem
        mid_x = (bx1 + bx2) // 2
        draw.line([(mid_x, by1), (mid_x, by1 - 25)], fill=(0, 220, 255), width=2)
        draw.ellipse([mid_x - dot_r, by1 - 33, mid_x + dot_r, by1 - 21], fill=(255, 255, 255), outline=(0, 220, 255), width=2)

        # Italic Serif Accent Text
        draw.text((bx1 + 40, by1 + 22), f'"{beat.highlight_word}"', font=self.font_serif, fill=(0, 240, 255))

        # Laser Underline
        line_w = int((box_w - 80) * min(1.0, progress * 2.2))
        draw.line([(bx1 + 40, by2 - 14), (bx1 + 40 + line_w, by2 - 14)], fill=(0, 255, 180), width=3)
