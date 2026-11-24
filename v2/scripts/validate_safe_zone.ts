import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import { TimelineSchema, type Timeline } from "../schema/timeline";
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

export async function validateTimelineAndSafeZone(options: {
  timelinePath: string;
  keyframeOutDir?: string;
  serveUrl?: string;
}): Promise<{ timeline: Timeline; serveUrl: string; keyframes: string[] }> {
  const raw = JSON.parse(fs.readFileSync(options.timelinePath, "utf-8"));
  const timeline = TimelineSchema.parse(raw);

  const serveUrl =
    options.serveUrl ??
    (await bundle({
      entryPoint: path.join(V2_ROOT, "src/index.ts"),
      webpackOverride: enableTailwind,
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
      const midpointMs = Math.round((beat.start_ms + beat.end_ms) / 2);
      const frame = Math.min(
        composition.durationInFrames - 1,
        Math.max(0, Math.round((midpointMs / 1000) * timeline.fps)),
      );
      const outPng = path.join(keyframeDir, `beat_${beat.id}.png`);

      let capturedReport: AuditReport | null = null;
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
          const marker = "__SAFEZONE_AUDIT__:";
          if (log.text.includes(marker)) {
            const jsonText = log.text.slice(log.text.indexOf(marker) + marker.length);
            capturedReport = JSON.parse(jsonText) as AuditReport;
          }
        },
      });

      keyframes.push(outPng);
      if (!capturedReport) {
        throw new Error(
          `SafeZoneAuditor produced no telemetry at beat ${beat.id} (frame ${frame})`,
        );
      }
      reports.push(capturedReport);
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

  console.log(
    `✅ [SafeZone Critic] Passed across ${reports.length} beat midpoints ` +
      `(${reports.reduce((s, r) => s + r.checkedOverflowNodes, 0)} overflow checks, ` +
      `${reports.reduce((s, r) => s + r.checkedSafeZoneNodes, 0)} safe-zone checks).`,
  );

  return { timeline, serveUrl, keyframes };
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
