import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import { PNG } from "pngjs";
import { TimelineSchema, type Timeline } from "../schema/timeline";
import type { GeometryTelemetry, Rect2D } from "../src/components/MacBookStage3D";
import type { AuditReport } from "../src/components/SafeZoneAuditor";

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
  minScreenRoiStd: number;
  interBeatScreenRoiMeanAbsDiff: number;
  comparedBeats: [number, number];
};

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
 * Sample a normalized 128x80 grid across two screenRect crops so screen UI deltas
 * remain measurable even when camera framing shifts between Beat 1 and Beat 4.
 */
function computeNormalizedScreenRoiDiff(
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
  const beatWrapSamples = new Map<number, { png: PNG; rect: Rect2D }>();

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
          label: "overshoot",
          ms: Math.min(beat.end_ms - 1, beat.start_ms + 180),
        },
        {
          label: "wrap",
          ms: Math.min(beat.end_ms - 1, Math.round(beat.start_ms + beatSpan * 0.65)),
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
        if (!capturedDom || !capturedGeom) {
          throw new Error(
            `Missing critic telemetry at beat ${beat.id} (${sample.label}, frame ${frame}): dom=${Boolean(capturedDom)}, geom=${Boolean(capturedGeom)}`,
          );
        }
        const domReport = capturedDom as AuditReport;
        const geomReport = capturedGeom as GeometryTelemetry;
        reports.push(domReport);

        // Strictly cropped MacBook Screen ROI non-black WebGL variance sentinel
        const png = PNG.sync.read(fs.readFileSync(outPng));
        const roiStd = computeScreenRoiStd(png, geomReport.screenRect);
        if (roiStd < minScreenRoiStd) minScreenRoiStd = roiStd;
        if (roiStd <= 5.0) {
          throw new Error(
            `WebGL screen ROI luma std=${roiStd.toFixed(2)} <= 5.0 at beat ${beat.id} (${sample.label}, frame ${frame}) — blank/crashed WebGL screen suspected.`,
          );
        }

        if (sample.label === "wrap") {
          beatWrapSamples.set(beat.id, { png, rect: geomReport.screenRect });
        }
      }
    }
  } finally {
    await browser.close({ silent: true });
  }

  const allViolations = reports.flatMap((r) => r.violations);
  if (allViolations.length > 0) {
    console.error("❌ [SafeZone Critic] Layout violations detected:");
    console.error(JSON.stringify(allViolations, null, 2));
    throw new Error(`Safe-zone/overflow audit failed with ${allViolations.length} violation(s).`);
  }

  // Assert inter-beat screen ROI pixel delta (Beat 1 vs Beat 4, or Beat 1 vs last beat if < 4 beats)
  const firstBeatId = timeline.beats[0].id;
  const targetBeatId =
    timeline.beats.find((b) => b.id === 4)?.id ??
    timeline.beats[timeline.beats.length - 1].id;
  let interBeatScreenRoiMeanAbsDiff = 0;
  if (firstBeatId !== targetBeatId) {
    const sampleA = beatWrapSamples.get(firstBeatId);
    const sampleB = beatWrapSamples.get(targetBeatId);
    if (!sampleA || !sampleB) {
      throw new Error(`Missing screen ROI samples for Beat ${firstBeatId} / Beat ${targetBeatId}`);
    }
    interBeatScreenRoiMeanAbsDiff = computeNormalizedScreenRoiDiff(
      sampleA.png,
      sampleA.rect,
      sampleB.png,
      sampleB.rect,
    );
    if (interBeatScreenRoiMeanAbsDiff <= 3.0) {
      throw new Error(
        `Screen ROI pixel delta Beat ${firstBeatId} vs Beat ${targetBeatId} is ${interBeatScreenRoiMeanAbsDiff.toFixed(2)} <= 3.0 — screen CanvasTexture appears frozen!`,
      );
    }
  }

  const metrics: RoiCriticMetrics = {
    sampledFrames: reports.length,
    overflowChecks: reports.reduce((s, r) => s + r.checkedOverflowNodes, 0),
    safeZoneChecks: reports.reduce((s, r) => s + r.checkedSafeZoneNodes, 0),
    minScreenRoiStd,
    interBeatScreenRoiMeanAbsDiff,
    comparedBeats: [firstBeatId, targetBeatId],
  };

  console.log(
    `✅ [Peak-Envelope + ROI Critic] Passed ${metrics.sampledFrames} frames (3/beat: +180ms overshoot, wrap, -120ms transition) | ` +
      `${metrics.overflowChecks} overflow, ${metrics.safeZoneChecks} safe-zone | ` +
      `minScreenRoiStd=${metrics.minScreenRoiStd.toFixed(2)} (>5.0) | ` +
      `Beat${firstBeatId}↔Beat${targetBeatId} screenRoiMAD=${metrics.interBeatScreenRoiMeanAbsDiff.toFixed(2)} (>3.0).`,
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
