import type { Beat } from "../../schema/timeline";

const TONE_COLORS: Record<string, { fg: string; bg: string; border: string }> = {
  cyan: { fg: "#38BDF8", bg: "rgba(56, 189, 248, 0.12)", border: "rgba(56, 189, 248, 0.35)" },
  emerald: { fg: "#34D399", bg: "rgba(52, 211, 153, 0.12)", border: "rgba(52, 211, 153, 0.35)" },
  amber: { fg: "#FBBF24", bg: "rgba(251, 191, 36, 0.12)", border: "rgba(251, 191, 36, 0.35)" },
  rose: { fg: "#FB7185", bg: "rgba(251, 113, 133, 0.12)", border: "rgba(251, 113, 133, 0.35)" },
  slate: { fg: "#94A3B8", bg: "rgba(148, 163, 184, 0.12)", border: "rgba(148, 163, 184, 0.30)" },
};

/**
 * Deterministic UI state key for dirty-state CanvasTexture memoization.
 * Unchanged frames skip Canvas2D re-rasterization and GPU texture uploads.
 */
export function computeScreenStateKey(
  beat: Beat,
  beatProgress: number,
  timeSec: number,
): string {
  const { screen } = beat;
  const typedChars = Math.min(
    screen.command.length,
    Math.floor(beatProgress * screen.command.length * 2.4) + 4,
  );
  const cursorVisible = Math.floor(timeSec * 3.2) % 2 === 0 ? 1 : 0;
  const rowCount = Math.max(1, Math.min(screen.mode === "cloud_transfer" ? 3 : 4, screen.lines.length));
  const activeIdx = Math.floor(timeSec * 1.6) % rowCount;
  const progressBucket =
    typeof screen.progress_pct === "number"
      ? Math.round(
          Math.min(
            100,
            screen.progress_pct * (0.45 + 0.55 * Math.min(1, beatProgress * 1.3)),
          ) * 2,
        )
      : -1;
  const packetStep =
    screen.mode === "cloud_transfer" ? Math.floor((timeSec * 1.4) * 30) % 30 : 0;

  return `${beat.id}|${beat.accent_color}|${screen.mode}|${screen.command}|${typedChars}|${cursorVisible}|${activeIdx}|${progressBucket}|${packetStep}`;
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
): void {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

/**
 * Deterministically draws the 1600x1000 Retina MacBook UI texture for a given beat and local progress.
 */
export function drawMacBookScreen(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  beat: Beat,
  beatProgress: number,
  timeSec: number,
): void {
  const { screen, accent_color } = beat;

  // Base dark studio display surface
  const bgGrad = ctx.createLinearGradient(0, 0, width, height);
  bgGrad.addColorStop(0, "#0B0F17");
  bgGrad.addColorStop(1, "#111827");
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, width, height);

  // Subtle top-right studio radial glow matching beat accent
  const glow = ctx.createRadialGradient(width * 0.82, height * 0.18, 20, width * 0.82, height * 0.18, 620);
  glow.addColorStop(0, `${accent_color}24`);
  glow.addColorStop(1, "rgba(11, 15, 23, 0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  // Outer macOS app window frame
  const pad = 44;
  const winW = width - pad * 2;
  const winH = height - pad * 2;
  drawRoundedRect(ctx, pad, pad, winW, winH, 22);
  ctx.fillStyle = "rgba(15, 20, 30, 0.96)";
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
  ctx.stroke();

  // Window titlebar
  ctx.save();
  drawRoundedRect(ctx, pad, pad, winW, 74, 22);
  ctx.clip();
  ctx.fillStyle = "#161D2B";
  ctx.fillRect(pad, pad, winW, 74);
  ctx.restore();

  ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
  ctx.beginPath();
  ctx.moveTo(pad, pad + 74);
  ctx.lineTo(pad + winW, pad + 74);
  ctx.stroke();

  // Traffic light dots
  const dots = ["#FF5F56", "#FFBD2E", "#27C93F"];
  dots.forEach((color, idx) => {
    ctx.beginPath();
    ctx.arc(pad + 38 + idx * 32, pad + 37, 10, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  });

  // Window title
  ctx.fillStyle = "#CBD5E1";
  ctx.font = "600 24px 'JetBrainsMono Nerd Font', monospace";
  ctx.fillText(screen.window_title, pad + 150, pad + 45);

  // Metric badge in titlebar right
  if (screen.metric_label && screen.metric_value) {
    const badgeW = 380;
    const badgeX = pad + winW - badgeW - 24;
    drawRoundedRect(ctx, badgeX, pad + 14, badgeW, 46, 10);
    ctx.fillStyle = `${accent_color}1A`;
    ctx.fill();
    ctx.strokeStyle = `${accent_color}66`;
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.fillStyle = "#94A3B8";
    ctx.font = "600 15px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(screen.metric_label, badgeX + 16, pad + 42);

    ctx.fillStyle = accent_color;
    ctx.font = "700 19px 'JetBrainsMono Nerd Font', monospace";
    ctx.textAlign = "right";
    ctx.fillText(screen.metric_value, badgeX + badgeW - 16, pad + 43);
    ctx.textAlign = "left";
  }

  // Command bar
  const cmdY = pad + 108;
  drawRoundedRect(ctx, pad + 32, cmdY, winW - 64, 72, 12);
  ctx.fillStyle = "#090D14";
  ctx.fill();
  ctx.strokeStyle = "rgba(56, 189, 248, 0.22)";
  ctx.lineWidth = 1.5;
  ctx.stroke();

  const typedChars = Math.min(
    screen.command.length,
    Math.floor(beatProgress * screen.command.length * 2.4) + 4,
  );
  const cmdShown = screen.command.slice(0, typedChars);
  const cursorVisible = Math.floor(timeSec * 3.2) % 2 === 0;

  ctx.font = "700 26px 'JetBrainsMono Nerd Font', monospace";
  ctx.fillStyle = "#34D399";
  ctx.fillText("thor@studio:~$", pad + 56, cmdY + 45);

  ctx.fillStyle = "#F8FAFC";
  ctx.fillText(`${cmdShown}${cursorVisible ? "▋" : ""}`, pad + 290, cmdY + 45);

  // Subtitle
  if (screen.subtitle) {
    ctx.fillStyle = "#94A3B8";
    ctx.font = "500 22px system-ui, -apple-system, sans-serif";
    ctx.fillText(screen.subtitle, pad + 36, cmdY + 114);
  }

  // Cloud transfer flow diagram when mode === "cloud_transfer"
  let listStartY = cmdY + 148;
  if (screen.mode === "cloud_transfer") {
    const flowY = cmdY + 150;
    const leftBoxX = pad + 36;
    const boxW = 340;
    const boxH = 88;
    const rightBoxX = pad + winW - 36 - boxW;

    // Source node
    drawRoundedRect(ctx, leftBoxX, flowY, boxW, boxH, 14);
    ctx.fillStyle = "rgba(251, 191, 36, 0.10)";
    ctx.fill();
    ctx.strokeStyle = "rgba(251, 191, 36, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#FBBF24";
    ctx.font = "700 22px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText("SOURCE: gdrive:", leftBoxX + 22, flowY + 38);
    ctx.fillStyle = "#CBD5E1";
    ctx.font = "500 18px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText("48.2 GB • EU-WEST", leftBoxX + 22, flowY + 68);

    // Target node
    drawRoundedRect(ctx, rightBoxX, flowY, boxW, boxH, 14);
    ctx.fillStyle = "rgba(56, 189, 248, 0.10)";
    ctx.fill();
    ctx.strokeStyle = "rgba(56, 189, 248, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#38BDF8";
    ctx.font = "700 22px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText("TARGET: s3:", rightBoxX + 22, flowY + 38);
    ctx.fillStyle = "#CBD5E1";
    ctx.font = "500 18px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText("us-east-1 • Direct Pipe", rightBoxX + 22, flowY + 68);

    // Packet stream line & animated dots
    const lineStartX = leftBoxX + boxW + 18;
    const lineEndX = rightBoxX - 18;
    const midY = flowY + boxH / 2;
    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(lineStartX, midY);
    ctx.lineTo(lineEndX, midY);
    ctx.stroke();

    for (let i = 0; i < 6; i++) {
      const p = (timeSec * 1.4 + i / 6) % 1;
      const px = lineStartX + p * (lineEndX - lineStartX);
      ctx.beginPath();
      ctx.arc(px, midY, 8, 0, Math.PI * 2);
      ctx.fillStyle = accent_color;
      ctx.fill();
    }

    listStartY = flowY + boxH + 34;
  }

  // Structured data rows
  const rowH = 86;
  const rowGap = 18;
  const maxRows = screen.mode === "cloud_transfer" ? 3 : 4;
  const rows = screen.lines.slice(0, maxRows);

  rows.forEach((line, idx) => {
    const ry = listStartY + idx * (rowH + rowGap);
    const tone = TONE_COLORS[line.tone] ?? TONE_COLORS.slate;
    const activeIdx = Math.floor(timeSec * 1.6) % rows.length;
    const isActive = idx === activeIdx;

    drawRoundedRect(ctx, pad + 36, ry, winW - 72, rowH, 14);
    ctx.fillStyle = isActive ? "rgba(30, 41, 59, 0.92)" : "rgba(20, 27, 40, 0.78)";
    ctx.fill();
    ctx.strokeStyle = isActive ? tone.border : "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = isActive ? 2 : 1;
    ctx.stroke();

    // Label pill
    drawRoundedRect(ctx, pad + 56, ry + 20, 175, 46, 10);
    ctx.fillStyle = tone.bg;
    ctx.fill();
    ctx.strokeStyle = tone.border;
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.fillStyle = tone.fg;
    ctx.font = "700 21px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(line.label, pad + 72, ry + 50);

    // Detail text
    ctx.fillStyle = "#E2E8F0";
    ctx.font = "500 23px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(line.detail, pad + 256, ry + 51);
  });

  // Bottom progress bar
  if (typeof screen.progress_pct === "number") {
    const barY = pad + winH - 66;
    const barW = winW - 72;
    drawRoundedRect(ctx, pad + 36, barY, barW, 24, 12);
    ctx.fillStyle = "#090D14";
    ctx.fill();

    const animatedPct = Math.min(100, screen.progress_pct * (0.45 + 0.55 * Math.min(1, beatProgress * 1.3)));
    const fillW = Math.max(24, (barW * animatedPct) / 100);
    drawRoundedRect(ctx, pad + 36, barY, fillW, 24, 12);
    ctx.fillStyle = accent_color;
    ctx.fill();
  }
}
