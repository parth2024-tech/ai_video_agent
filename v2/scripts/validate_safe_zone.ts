import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import { PNG } from "pngjs";
import { TimelineSchema, type Timeline } from "../schema/timeline";
import type { GeometryTelemetry, Rect2D } from "../src/components/MacBookStage3D";
import type { AuditReport, RectBox } from "../src/components/SafeZoneAuditor";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_ROOT = path.resolve(__dirname, "..");

export const CHROME_EXECUTABLE = fs.existsSync("/usr/bin/google-chrome-stable")
  ? "/usr/bin/google-chrome-stable"
  : null;

export const CHROMIUM_OPTIONS = {
  gl: "angle" as const,
  enableMultiProcessOnLinux: true,
  flags: {
    "use-angle": "vulkan",
    "ignore-gpu-blocklist": true,
    "disable-gpu-sandbox": true,
  },
};

export type RoiCriticMetrics = {
  sampledFrames: number;
  overflowChecks: number;
  safeZoneChecks: number;
  siblingPairChecks: number;
  minScreenRoiStd: number;
  minVerticalFillRatio: number;
  maxVerticalGapRatio: number;
  screenFocusMaxWidthPct: number;
  interBeatRoiMeanAbsDiff: number;
  interBeat3DScreenMeanAbsDiff: number;
  comparedBeats: [number, number];
};

/**
 * Gate 1: Vertical Canvas-Fill Critic for non-3D stages (9:16 short-form framing).
 */
export function evaluateVerticalCanvasFill(
  stageRect: Rect2D,
  captionBoxes: { bottom: number }[],
  frameHeight = 1920,
): { fillRatio: number; gapRatio: number; violations: string[] } {
  const fillRatio = stageRect.height / frameHeight;
  const captionBottom = Math.max(0, ...captionBoxes.map((b) => b.bottom));
  const verticalGap = captionBottom > 0 ? Math.max(0, stageRect.top - captionBottom) : 0;
  const gapRatio = verticalGap / frameHeight;
  const violations: string[] = [];
  if (fillRatio < 0.52) {
    violations.push(
      `Gate 1 (vertical_fill): stage height ${(fillRatio * 100).toFixed(1)}% (${Math.round(stageRect.height)}px) < 52.0% minimum.`,
    );
  }
  if (gapRatio > 0.14) {
    violations.push(
      `Gate 1 (vertical_gap): dead whitespace below caption ${(gapRatio * 100).toFixed(1)}% (${Math.round(verticalGap)}px) > 14.0% max.`,
    );
  }
  return { fillRatio, gapRatio, violations };
}

/**
 * Gate 3: Entrance-clipping horizontal bounds guard (54 <= x <= 1026 on 1080px canvas).
 */
export function checkHorizontalEntranceBounds(
  box: { left: number; right: number },
  minX = 52,
  maxX = 1028,
): string | null {
  if (box.left < minX || box.right > maxX) {
    return `Gate 3 (entrance_clipping): horizontal bounds [${Math.round(box.left)}, ${Math.round(box.right)}] clip outside [${minX}, ${maxX}].`;
  }
  return null;
}

function toRect2D(box: RectBox): Rect2D {
  return {
    left: box.left,
    top: box.top,
    right: box.right,
    bottom: box.bottom,
    width: Math.max(1, box.right - box.left),
    height: Math.max(1, box.bottom - box.top),
  };
}

function computeScreenRoiStd(png: PNG, rect: Rect2D): number {
  const x0 = Math.max(0, Math.floor(rect.left));
  const x1 = Math.min(png.width - 1, Math.ceil(rect.right));
  const y0 = Math.max(0, Math.floor(rect.top));
  const y1 = Math.min(png.height - 1, Math.ceil(rect.bottom));
  if (x1 <= x0 || y1 <= y0) return 0;

  const luma: number[] = [];
  for (let y = y0; y <= y1; y += 2) {
    for (let x = x0; x <= x1; x += 2) {
      const o = (y * png.width + x) * 4;
      luma.push(0.2126 * png.data[o] + 0.7152 * png.data[o + 1] + 0.0722 * png.data[o + 2]);
    }
  }
  if (luma.length === 0) return 0;
  const mean = luma.reduce((a, b) => a + b, 0) / luma.length;
  const variance = luma.reduce((s, v) => s + (v - mean) * (v - mean), 0) / luma.length;
  return Math.sqrt(variance);
}

/**
 * Sample a normalized 128x80 grid across two ROI crops so screen/stage deltas
 * remain measurable even when camera framing shifts across beats.
 */
function computeNormalizedRoiDiff(
  pngA: PNG,
  rectA: Rect2D,
  pngB: PNG,
  rectB: Rect2D,
): number {
  const gridW = 128;
  const gridH = 80;
  let sumAbs = 0;
  let count = 0;

  const sampleLuma = (png: PNG, rect: Rect2D, u: number, v: number): number => {
    const x = Math.max(0, Math.min(png.width - 1, Math.round(rect.left + u * rect.width)));
    const y = Math.max(0, Math.min(png.height - 1, Math.round(rect.top + v * rect.height)));
    const o = (y * png.width + x) * 4;
    return 0.2126 * png.data[o] + 0.7152 * png.data[o + 1] + 0.0722 * png.data[o + 2];
  };

  for (let gy = 0; gy < gridH; gy++) {
    const v = (gy + 0.5) / gridH;
    for (let gx = 0; gx < gridW; gx++) {
      const u = (gx + 0.5) / gridW;
      sumAbs += Math.abs(sampleLuma(pngA, rectA, u, v) - sampleLuma(pngB, rectB, u, v));
      count++;
    }
  }
  return count > 0 ? sumAbs / count : 0;
}

export async function validateTimelineAndSafeZone(options: {
  timelinePath: string;
  fpsOverride?: 30 | 60;
  keyframeOutDir?: string;
  serveUrl?: string;
}): Promise<{
  timeline: Timeline;
  serveUrl: string;
  keyframes: string[];
  metrics: RoiCriticMetrics;
}> {
  const raw = JSON.parse(fs.readFileSync(options.timelinePath, "utf-8"));
  const parsed = TimelineSchema.parse(raw);
  const timeline: Timeline = options.fpsOverride
    ? { ...parsed, fps: options.fpsOverride }
    : parsed;

  const serveUrl =
    options.serveUrl ??
    (await bundle({
      entryPoint: path.join(V2_ROOT, "src/index.ts"),
      webpackOverride: enableTailwind,
      publicDir: path.join(V2_ROOT, "public"),
    }));

  const keyframeDir =
    options.keyframeOutDir ?? path.join(V2_ROOT, "out/keyframes");
  fs.mkdirSync(keyframeDir, { recursive: true });

  const browser = await openBrowser("chrome", {
    browserExecutable: CHROME_EXECUTABLE,
    chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
    chromiumOptions: CHROMIUM_OPTIONS,
  });

  const keyframes: string[] = [];
  const reports: AuditReport[] = [];
  let minScreenRoiStd = Infinity;
  let minVerticalFillRatio = 1.0;
  let maxVerticalGapRatio = 0.0;
  let screenFocusMaxWidthPct = 0;
  const beatWrapSamples = new Map<number, { png: PNG; rect: Rect2D; shotType: string }>();

  try {
    const composition = await selectComposition({
      serveUrl,
      id: "TechReelV2",
      inputProps: {
        timeline,
        showSafeZoneDebug: false,
        auditSafeZone: true,
      },
      puppeteerInstance: browser,
    });

    for (const beat of timeline.beats) {
      const beatSpan = Math.max(1, beat.end_ms - beat.start_ms);
      const peakInstants = [
        {
          label: "enter0",
          ms: beat.start_ms,
        },
        {
          label: "enter80",
          ms: Math.min(beat.end_ms - 1, beat.start_ms + 80),
        },
        {
          label: "overshoot",
          ms: Math.min(beat.end_ms - 1, beat.start_ms + 180),
        },
        {
          label: "enter320",
          ms: Math.min(beat.end_ms - 1, beat.start_ms + 320),
        },
        {
          label: "wrap",
          ms: Math.min(beat.end_ms - 1, Math.round(beat.start_ms + beatSpan * 0.65)),
        },
        {
          label: "late",
          ms: Math.min(beat.end_ms - 1, Math.round(beat.start_ms + beatSpan * 0.9)),
        },
        {
          label: "transition",
          ms: Math.max(beat.start_ms, beat.end_ms - 120),
        },
      ];

      for (const sample of peakInstants) {
        const frame = Math.min(
          composition.durationInFrames - 1,
          Math.max(0, Math.round((sample.ms / 1000) * timeline.fps)),
        );
        const outPng = path.join(keyframeDir, `beat_${beat.id}_${sample.label}.png`);

        let capturedDom: AuditReport | null = null;
        let capturedGeom: GeometryTelemetry | null = null;
        await renderStill({
          composition,
          serveUrl,
          output: outPng,
          frame,
          imageFormat: "png",
          overwrite: true,
          puppeteerInstance: browser,
          inputProps: {
            timeline,
            showSafeZoneDebug: false,
            auditSafeZone: true,
          },
          onBrowserLog: (log) => {
            const domMarker = "__SAFEZONE_AUDIT__:";
            const geomMarker = "__GEOMETRY_AUDIT__:";
            if (log.text.includes(domMarker)) {
              capturedDom = JSON.parse(
                log.text.slice(log.text.indexOf(domMarker) + domMarker.length),
              ) as AuditReport;
            }
            if (log.text.includes(geomMarker)) {
              capturedGeom = JSON.parse(
                log.text.slice(log.text.indexOf(geomMarker) + geomMarker.length),
              ) as GeometryTelemetry;
            }
          },
        });

        keyframes.push(outPng);
        if (!capturedDom) {
          throw new Error(`Missing DOM critic telemetry at beat ${beat.id} (${sample.label}, frame ${frame})`);
        }
        const domReport = capturedDom as AuditReport;
        const geomReport = capturedGeom as GeometryTelemetry | null;
        const is3dBeat = beat.shot_type === "laptop_3d";
        if (is3dBeat && !geomReport) {
          throw new Error(`Missing 3D Geometry telemetry at laptop_3d beat ${beat.id} (${sample.label}, frame ${frame})`);
        }
        reports.push(domReport);

        const roiRect = is3dBeat
          ? geomReport!.screenRect
          : domReport.stageRoiRect
            ? toRect2D(domReport.stageRoiRect)
            : null;
        if (!roiRect) {
          throw new Error(`Missing stage ROI rect at beat ${beat.id} (${sample.label}, shot_type=${beat.shot_type})`);
        }

        if (is3dBeat && (sample.label === "wrap" || sample.label === "overshoot")) {
          const captionBottom = Math.max(0, ...domReport.captionBoxes.map((b) => b.bottom));
          if (captionBottom > 0 && geomReport!.screenRect.top < captionBottom) {
            throw new Error(
              `Beat ${beat.id} (${beat.camera_mode}, ${sample.label}) screen top (${geomReport!.screenRect.top.toFixed(1)}px) collides with caption bottom (${captionBottom.toFixed(1)}px)!`,
            );
          }
        }
        if (is3dBeat && domReport.notificationRect) {
          const chassisBottom = (geomReport!.chassisRect ?? geomReport!.deviceRect).bottom;
          const maxAllowedBottom = domReport.notificationRect.top - 12;
          if (chassisBottom > maxAllowedBottom) {
            throw new Error(
              `Beat ${beat.id} (${beat.camera_mode}, ${sample.label}) chassis bottom (${chassisBottom.toFixed(1)}px) overlaps NotificationCard (${domReport.notificationRect.top.toFixed(1)}px, max=${maxAllowedBottom.toFixed(1)}px)!`,
            );
          }
        }
        if (is3dBeat && beat.camera_mode === "SCREEN_FOCUS" && sample.label === "wrap") {
          const widthPct = geomReport!.screenWidthRatio * 100;
          if (widthPct > screenFocusMaxWidthPct) screenFocusMaxWidthPct = widthPct;
          if (geomReport!.screenWidthRatio < 0.85 || geomReport!.screenWidthRatio > 0.96) {
            throw new Error(
              `SCREEN_FOCUS beat ${beat.id} screen width ${widthPct.toFixed(1)}% outside [85.0%, 96.0%] target!`,
            );
          }
        }

        // Strictly cropped ROI non-black variance sentinel
        const png = PNG.sync.read(fs.readFileSync(outPng));
        const roiStd = computeScreenRoiStd(png, roiRect);
        if (roiStd < minScreenRoiStd) minScreenRoiStd = roiStd;
        if (roiStd <= 5.0) {
          throw new Error(
            `Stage/Screen ROI luma std=${roiStd.toFixed(2)} <= 5.0 at beat ${beat.id} (${sample.label}, frame ${frame})`,
          );
        }

        if (sample.label === "wrap") {
          beatWrapSamples.set(beat.id, { png, rect: roiRect, shotType: beat.shot_type });
          if (!is3dBeat) {
            const fillCheck = evaluateVerticalCanvasFill(roiRect, domReport.captionBoxes, timeline.height);
            if (fillCheck.fillRatio < minVerticalFillRatio) {
              minVerticalFillRatio = fillCheck.fillRatio;
            }
            if (fillCheck.gapRatio > maxVerticalGapRatio) {
              maxVerticalGapRatio = fillCheck.gapRatio;
            }
            if (fillCheck.violations.length > 0) {
              throw new Error(
                `Beat ${beat.id} (${beat.shot_type}) failed vertical fill audit: ${fillCheck.violations.join(" ")}`,
              );
            }
          }
        }
        if (
          !is3dBeat &&
          (sample.label === "enter0" ||
            sample.label === "enter80" ||
            sample.label === "overshoot" ||
            sample.label === "enter320")
        ) {
          const clipErr = checkHorizontalEntranceBounds(
            roiRect,
            timeline.safe_zone.left - 4,
            timeline.safe_zone.right + 4,
          );
          if (clipErr) {
            throw new Error(`Beat ${beat.id} (${sample.label}): ${clipErr}`);
          }
        }
      }
    }
  } finally {
    await browser.close({ silent: true });
  }

  const allViolations = reports.flatMap((r) => r.violations);
  if (allViolations.length > 0) {
    console.error("❌ [SafeZone + Sibling Critic] Layout violations detected:");
    console.error(JSON.stringify(allViolations, null, 2));
    throw new Error(`Layout audit failed with ${allViolations.length} violation(s).`);
  }

  const firstBeatId = timeline.beats[0].id;
  const targetBeatId =
    timeline.beats.find((b) => b.id === 4)?.id ??
    timeline.beats[timeline.beats.length - 1].id;
  let interBeatRoiMeanAbsDiff = 0;
  if (firstBeatId !== targetBeatId) {
    const sampleA = beatWrapSamples.get(firstBeatId);
    const sampleB = beatWrapSamples.get(targetBeatId);
    if (!sampleA || !sampleB) {
      throw new Error(`Missing ROI samples for Beat ${firstBeatId} / Beat ${targetBeatId}`);
    }
    interBeatRoiMeanAbsDiff = computeNormalizedRoiDiff(
      sampleA.png,
      sampleA.rect,
      sampleB.png,
      sampleB.rect,
    );
    if (interBeatRoiMeanAbsDiff <= 3.0) {
      throw new Error(
        `ROI pixel delta Beat ${firstBeatId} vs Beat ${targetBeatId} is ${interBeatRoiMeanAbsDiff.toFixed(2)} <= 3.0 — stage appears frozen!`,
      );
    }
  }

  // Also explicitly verify two laptop_3d beats differ on the 3D screen CanvasTexture
  const laptop3dEntries = Array.from(beatWrapSamples.entries()).filter(
    ([, val]) => val.shotType === "laptop_3d",
  );
  let interBeat3DScreenMeanAbsDiff = interBeatRoiMeanAbsDiff;
  if (laptop3dEntries.length >= 2) {
    const [bA, sA] = laptop3dEntries[0];
    const [bB, sB] = laptop3dEntries[1];
    interBeat3DScreenMeanAbsDiff = computeNormalizedRoiDiff(sA.png, sA.rect, sB.png, sB.rect);
    if (interBeat3DScreenMeanAbsDiff <= 3.0) {
      throw new Error(
        `3D Screen CanvasTexture frozen between Beat ${bA} and Beat ${bB}: MAD=${interBeat3DScreenMeanAbsDiff.toFixed(2)} <= 3.0`,
      );
    }
  }

  const metrics: RoiCriticMetrics = {
    sampledFrames: reports.length,
    overflowChecks: reports.reduce((s, r) => s + r.checkedOverflowNodes, 0),
    safeZoneChecks: reports.reduce((s, r) => s + r.checkedSafeZoneNodes, 0),
    siblingPairChecks: reports.reduce((s, r) => s + r.checkedSiblingPairs, 0),
    minScreenRoiStd,
    minVerticalFillRatio,
    maxVerticalGapRatio,
    screenFocusMaxWidthPct,
    interBeatRoiMeanAbsDiff,
    interBeat3DScreenMeanAbsDiff,
    comparedBeats: [firstBeatId, targetBeatId],
  };

  console.log(
    `✅ [Peak-Envelope + Sibling + ROI Critic] Passed ${metrics.sampledFrames} frames (7/beat) | ` +
      `${metrics.overflowChecks} overflow, ${metrics.safeZoneChecks} safe-zone, ${metrics.siblingPairChecks} sibling-pairs | ` +
      `minFill=${(metrics.minVerticalFillRatio * 100).toFixed(1)}% maxGap=${(metrics.maxVerticalGapRatio * 100).toFixed(1)}% | ` +
      `minRoiStd=${metrics.minScreenRoiStd.toFixed(2)} (>5.0) | ` +
      `Beat${firstBeatId}↔Beat${targetBeatId} MAD=${metrics.interBeatRoiMeanAbsDiff.toFixed(2)} (3D MAD=${metrics.interBeat3DScreenMeanAbsDiff.toFixed(2)})`,
  );

  return { timeline, serveUrl, keyframes, metrics };
}

// CLI entrypoint
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const tlIdx = args.indexOf("--timeline");
  const timelineArg =
    tlIdx >= 0 && args[tlIdx + 1]
      ? args[tlIdx + 1]
      : path.join(V2_ROOT, "schema/dummy_timeline.json");

  await validateTimelineAndSafeZone({
    timelinePath: path.resolve(timelineArg),
  });
}
