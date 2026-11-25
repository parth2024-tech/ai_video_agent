import type { Beat } from "../../schema/timeline";

const TONE_COLORS: Record<string, { fg: string; bg: string; border: string }> = {
  cyan: { fg: "#38BDF8", bg: "rgba(56, 189, 248, 0.12)", border: "rgba(56, 189, 248, 0.35)" },
  emerald: { fg: "#34D399", bg: "rgba(52, 211, 153, 0.12)", border: "rgba(52, 211, 153, 0.35)" },
  amber: { fg: "#FBBF24", bg: "rgba(251, 191, 36, 0.12)", border: "rgba(251, 191, 36, 0.35)" },
  rose: { fg: "#FB7185", bg: "rgba(251, 113, 133, 0.12)", border: "rgba(251, 113, 133, 0.35)" },
  slate: { fg: "#94A3B8", bg: "rgba(148, 163, 184, 0.12)", border: "rgba(148, 163, 184, 0.30)" },
};

const TYPE_DURATION_SEC = 0.72;
const ENTER_FLASH_END_SEC = 0.90;
const ROW_STAGGER_SEC = 0.14;

/**
 * Deterministic UI state key for dirty-state CanvasTexture memoization.
 * Models causal terminal execution: fast typing -> Enter flash -> staggered output rows -> progress bar.
 */
export function computeScreenStateKey(
  beat: Beat,
  beatElapsedSec: number,
  timeSec: number,
): string {
  const { screen } = beat;
  const typedChars = Math.min(
    screen.command.length,
    Math.floor((beatElapsedSec / TYPE_DURATION_SEC) * screen.command.length) + 1,
  );
  const enterFlash =
    beatElapsedSec >= TYPE_DURATION_SEC && beatElapsedSec < ENTER_FLASH_END_SEC ? 1 : 0;
  const execElapsed = Math.max(0, beatElapsedSec - ENTER_FLASH_END_SEC);
  const rowCount = Math.max(
    1,
    Math.min(screen.mode === "cloud_transfer" ? 3 : 4, screen.lines.length),
  );
  const revealedRows =
    beatElapsedSec < ENTER_FLASH_END_SEC
      ? 0
      : Math.min(rowCount, Math.floor(execElapsed / ROW_STAGGER_SEC) + 1);
  const rowFadeBucket =
    beatElapsedSec >= ENTER_FLASH_END_SEC
      ? Math.min(20, Math.floor(execElapsed / 0.05))
      : 0;
  const cursorVisible = Math.floor(timeSec * 3.2) % 2 === 0 ? 1 : 0;
  const activeIdx =
    revealedRows > 0 ? Math.floor(execElapsed * 1.6) % revealedRows : -1;
  const progressBucket =
    typeof screen.progress_pct === "number" && beatElapsedSec >= ENTER_FLASH_END_SEC
      ? Math.round(
          Math.min(100, screen.progress_pct * Math.min(1, execElapsed / 1.4)) * 2,
        )
      : -1;
  const packetStep =
    screen.mode === "cloud_transfer" && beatElapsedSec >= ENTER_FLASH_END_SEC
      ? Math.floor(execElapsed * 1.4 * 30) % 30
      : 0;

  return `${beat.id}|${beat.accent_color}|${screen.mode}|${screen.prompt ?? "~ ❯"}|${screen.command}|${typedChars}|${enterFlash}|${revealedRows}|${rowFadeBucket}|${cursorVisible}|${activeIdx}|${progressBucket}|${packetStep}`;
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
 * Deterministically draws the 1600x1000 Retina MacBook UI texture with causal CLI execution:
 * 1) 0.00-0.72s: fast command typing
 * 2) 0.72-0.90s: Enter flash
 * 3) 0.90s+: staggered output rows & animated progress bar
 */
export function drawMacBookScreen(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  beat: Beat,
  beatElapsedSec: number,
  timeSec: number,
): void {
  const { screen, accent_color } = beat;

  const bgGrad = ctx.createLinearGradient(0, 0, width, height);
  bgGrad.addColorStop(0, "#090D15");
  bgGrad.addColorStop(1, "#0F1623");
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, width, height);

  const glow = ctx.createRadialGradient(width * 0.82, height * 0.18, 20, width * 0.82, height * 0.18, 620);
  glow.addColorStop(0, `${accent_color}26`);
  glow.addColorStop(1, "rgba(11, 15, 23, 0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  // Outer macOS app window frame
  const pad = 42;
  const winW = width - pad * 2;
  const winH = height - pad * 2;
  drawRoundedRect(ctx, pad, pad, winW, winH, 22);
  ctx.fillStyle = "rgba(13, 18, 28, 0.97)";
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
  ctx.stroke();

  // Window titlebar
  ctx.save();
  drawRoundedRect(ctx, pad, pad, winW, 74, 22);
  ctx.clip();
  ctx.fillStyle = "#151C2B";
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

  ctx.fillStyle = "#CBD5E1";
  ctx.font = "600 24px 'JetBrainsMono Nerd Font', monospace";
  ctx.fillText(screen.window_title, pad + 150, pad + 45);

  // Metric badge (high-luminance #F8FAFC text on translucent accent tint for mobile legibility)
  const executed = beatElapsedSec >= ENTER_FLASH_END_SEC;
  if (screen.metric_label && screen.metric_value) {
    const badgeW = 390;
    const badgeX = pad + winW - badgeW - 24;
    ctx.save();
    ctx.globalAlpha = executed ? 1.0 : 0.45;
    drawRoundedRect(ctx, badgeX, pad + 14, badgeW, 46, 10);
    ctx.fillStyle = "rgba(15, 23, 42, 0.90)";
    ctx.fill();
    ctx.fillStyle = `${accent_color}30`;
    ctx.fill();
    ctx.strokeStyle = `${accent_color}B8`;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = "#CBD5E1";
    ctx.font = "600 15px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(screen.metric_label, badgeX + 16, pad + 42);

    ctx.fillStyle = "#F8FAFC";
    ctx.font = "700 20px 'JetBrainsMono Nerd Font', monospace";
    ctx.textAlign = "right";
    ctx.fillText(executed ? screen.metric_value : "RUNNING", badgeX + badgeW - 16, pad + 43);
    ctx.textAlign = "left";
    ctx.restore();
  }

  // Command bar with causal typing + Enter highlight flash
  const cmdY = pad + 106;
  const enterFlash =
    beatElapsedSec >= TYPE_DURATION_SEC && beatElapsedSec < ENTER_FLASH_END_SEC;
  drawRoundedRect(ctx, pad + 32, cmdY, winW - 64, 76, 12);
  ctx.fillStyle = enterFlash ? `${accent_color}1C` : "#070B12";
  ctx.fill();
  ctx.strokeStyle = enterFlash ? accent_color : "rgba(56, 189, 248, 0.25)";
  ctx.lineWidth = enterFlash ? 2.5 : 1.5;
  ctx.stroke();

  const typedChars = Math.min(
    screen.command.length,
    Math.floor((beatElapsedSec / TYPE_DURATION_SEC) * screen.command.length) + 1,
  );
  const cmdShown = screen.command.slice(0, typedChars);
  const cursorVisible = Math.floor(timeSec * 3.2) % 2 === 0;

  const promptStr = screen.prompt ?? "~ ❯";
  ctx.font = "700 27px 'JetBrainsMono Nerd Font', monospace";
  const promptWidth = Math.ceil(ctx.measureText(promptStr).width);
  ctx.fillStyle = "#34D399";
  ctx.fillText(promptStr, pad + 54, cmdY + 47);

  ctx.fillStyle = "#F8FAFC";
  ctx.fillText(`${cmdShown}${!executed && cursorVisible ? "▋" : ""}`, pad + 54 + promptWidth + 18, cmdY + 47);

  if (enterFlash) {
    drawRoundedRect(ctx, pad + winW - 180, cmdY + 18, 124, 40, 8);
    ctx.fillStyle = accent_color;
    ctx.fill();
    ctx.fillStyle = "#090D15";
    ctx.font = "800 18px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText("↵ ENTER", pad + winW - 160, cmdY + 44);
  }

  // Before command execution finishes, show crisp pending status instead of premature output
  if (!executed) {
    ctx.fillStyle = "#64748B";
    ctx.font = "500 24px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(
      enterFlash ? "▸ Executing pipeline..." : "▸ Awaiting command input...",
      pad + 42,
      cmdY + 130,
    );
    return;
  }

  const execElapsed = Math.max(0, beatElapsedSec - ENTER_FLASH_END_SEC);

  // Subtitle
  if (screen.subtitle) {
    ctx.fillStyle = "#94A3B8";
    ctx.font = "500 23px system-ui, -apple-system, sans-serif";
    ctx.fillText(screen.subtitle, pad + 36, cmdY + 116);
  }

  // Data-driven transfer/pipeline diagram when mode === "cloud_transfer"
  let listStartY = cmdY + 150;
  if (screen.mode === "cloud_transfer") {
    const flowY = cmdY + 152;
    const leftBoxX = pad + 36;
    const boxW = 350;
    const boxH = 88;
    const rightBoxX = pad + winW - 36 - boxW;
    const leftNode = screen.lines[0] ?? { label: "INPUT", detail: "Source stream", tone: "amber" };
    const rightNode = screen.lines[2] ?? screen.lines[1] ?? { label: "OUTPUT", detail: "Target sink", tone: "cyan" };

    drawRoundedRect(ctx, leftBoxX, flowY, boxW, boxH, 14);
    ctx.fillStyle = "rgba(251, 191, 36, 0.10)";
    ctx.fill();
    ctx.strokeStyle = "rgba(251, 191, 36, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#FBBF24";
    ctx.font = "700 22px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(leftNode.label.slice(0, 22), leftBoxX + 20, flowY + 38);
    ctx.fillStyle = "#CBD5E1";
    ctx.font = "500 17px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(leftNode.detail.slice(0, 30), leftBoxX + 20, flowY + 68);

    drawRoundedRect(ctx, rightBoxX, flowY, boxW, boxH, 14);
    ctx.fillStyle = "rgba(56, 189, 248, 0.10)";
    ctx.fill();
    ctx.strokeStyle = "rgba(56, 189, 248, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#38BDF8";
    ctx.font = "700 22px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(rightNode.label.slice(0, 22), rightBoxX + 20, flowY + 38);
    ctx.fillStyle = "#CBD5E1";
    ctx.font = "500 17px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(rightNode.detail.slice(0, 30), rightBoxX + 20, flowY + 68);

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
      const p = (execElapsed * 1.4 + i / 6) % 1;
      const px = lineStartX + p * (lineEndX - lineStartX);
      ctx.beginPath();
      ctx.arc(px, midY, 8, 0, Math.PI * 2);
      ctx.fillStyle = accent_color;
      ctx.fill();
    }

    listStartY = flowY + boxH + 34;
  }

  // Stagger-revealed data rows (larger readable type scale)
  const rowH = 92;
  const rowGap = 18;
  const maxRows = screen.mode === "cloud_transfer" ? 3 : 4;
  const rows = screen.lines.slice(0, maxRows);
  const revealedCount = Math.min(rows.length, Math.floor(execElapsed / ROW_STAGGER_SEC) + 1);
  const activeIdx = revealedCount > 0 ? Math.floor(execElapsed * 1.6) % revealedCount : -1;

  rows.forEach((line, idx) => {
    const rowStart = idx * ROW_STAGGER_SEC;
    if (execElapsed < rowStart) return;

    const localAlpha = Math.min(1, (execElapsed - rowStart) / 0.14);
    const slideOffset = (1 - localAlpha) * 12;
    const ry = listStartY + idx * (rowH + rowGap) + slideOffset;
    const tone = TONE_COLORS[line.tone] ?? TONE_COLORS.slate;
    const isActive = idx === activeIdx;

    ctx.save();
    ctx.globalAlpha = localAlpha;

    drawRoundedRect(ctx, pad + 36, ry, winW - 72, rowH, 14);
    ctx.fillStyle = isActive ? "rgba(30, 41, 59, 0.94)" : "rgba(20, 27, 40, 0.80)";
    ctx.fill();
    ctx.strokeStyle = isActive ? tone.border : "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = isActive ? 2 : 1;
    ctx.stroke();

    drawRoundedRect(ctx, pad + 56, ry + 22, 185, 48, 10);
    ctx.fillStyle = tone.bg;
    ctx.fill();
    ctx.strokeStyle = tone.border;
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.fillStyle = tone.fg;
    ctx.font = "700 22px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(line.label, pad + 72, ry + 53);

    ctx.fillStyle = "#F1F5F9";
    ctx.font = "500 25px 'JetBrainsMono Nerd Font', monospace";
    ctx.fillText(line.detail, pad + 266, ry + 54);

    ctx.restore();
  });

  // Progress bar animates smoothly only after command execution
  if (typeof screen.progress_pct === "number") {
    const barY = pad + winH - 64;
    const barW = winW - 72;
    drawRoundedRect(ctx, pad + 36, barY, barW, 24, 12);
    ctx.fillStyle = "#070B12";
    ctx.fill();

    const animatedPct = Math.min(
      100,
      screen.progress_pct * Math.min(1, execElapsed / 1.4),
    );
    const fillW = Math.max(24, (barW * animatedPct) / 100);
    drawRoundedRect(ctx, pad + 36, barY, fillW, 24, 12);
    ctx.fillStyle = accent_color;
    ctx.fill();
  }
}
