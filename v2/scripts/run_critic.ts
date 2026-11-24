import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import { TimelineSchema } from "../schema/timeline";
import type { GeometryTelemetry } from "../src/components/MacBookStage3D";
import type { AuditReport } from "../src/components/SafeZoneAuditor";
import { CHROME_EXECUTABLE, CHROMIUM_OPTIONS } from "./validate_safe_zone";
import {
  evaluateAllCriticGates,
  type CriticGateViolation,
  type SampledFrameArtifact,
} from "./critic_pixels";
import { runAdvisoryVlmCritic } from "./critic_vlm";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_ROOT = path.resolve(__dirname, "..");

function parseArg(flag: string, fallback: string): string {
  const idx = process.argv.indexOf(flag);
  if (idx >= 0 && process.argv[idx + 1]) {
    return process.argv[idx + 1];
  }
  return fallback;
}

function parseOptionalArg(flag: string): string | null {
  const idx = process.argv.indexOf(flag);
  if (idx >= 0 && process.argv[idx + 1]) {
    return process.argv[idx + 1];
  }
  return null;
}

function computeCodeProvenance(): {
  gitHead: string;
  gitDirty: boolean;
  sourceTreeSha256: string;
} {
  let gitHead = "unknown";
  let gitDirty = false;
  try {
    gitHead = execFileSync("git", ["rev-parse", "HEAD"], {
      cwd: path.resolve(V2_ROOT, ".."),
      encoding: "utf-8",
    }).trim();
    const status = execFileSync("git", ["status", "--porcelain"], {
      cwd: path.resolve(V2_ROOT, ".."),
      encoding: "utf-8",
    }).trim();
    gitDirty = status.length > 0;
  } catch {
    // Non-git fallback
  }

  const hash = crypto.createHash("sha256");
  const filesToHash = [
    "schema/timeline.ts",
    "src/compositions/TechReelV2.tsx",
    "src/components/MacBookStage3D.tsx",
    "src/components/KineticCaptions.tsx",
    "src/components/NotificationCard.tsx",
    "src/components/SafeZoneAuditor.tsx",
    "scripts/critic_pixels.ts",
    "scripts/critic_vlm.ts",
    "scripts/run_critic.ts",
  ];
  for (const rel of filesToHash) {
    const abs = path.join(V2_ROOT, rel);
    if (fs.existsSync(abs)) {
      hash.update(rel);
      hash.update(fs.readFileSync(abs));
    }
  }

  return {
    gitHead,
    gitDirty,
    sourceTreeSha256: hash.digest("hex"),
  };
}

async function main() {
  const timelineArg = parseArg("--timeline", "schema/dummy_timeline.json");
  const timelinePath = path.resolve(V2_ROOT, timelineArg);
  const sampleStep = Math.max(1, Number(parseArg("--step", "5")));
  const customReportArg = parseOptionalArg("--out-report");
  const outDir = path.join(V2_ROOT, "out", "critic_frames");
  fs.mkdirSync(outDir, { recursive: true });

  const timeline = TimelineSchema.parse(
    JSON.parse(fs.readFileSync(timelinePath, "utf-8")),
  );
  const totalFrames = Math.max(
    1,
    Math.round((timeline.duration_ms / 1000) * timeline.fps),
  );

  // Sample frame 0, every Nth frame, every beat boundary (start-1, start), and beat midpoints
  const frameSet = new Set<number>([0]);
  for (let f = 0; f < totalFrames; f += sampleStep) {
    frameSet.add(f);
  }
  const keyframeSet = new Set<number>([0]);
  for (const beat of timeline.beats) {
    const startF = Math.min(
      totalFrames - 1,
      Math.max(0, Math.round((beat.start_ms / 1000) * timeline.fps)),
    );
    const midF = Math.min(
      totalFrames - 1,
      Math.max(0, Math.round(((beat.start_ms + beat.end_ms) / 2000) * timeline.fps)),
    );
    if (startF > 0) frameSet.add(startF - 1);
    frameSet.add(startF);
    frameSet.add(midF);
    keyframeSet.add(midF);
  }
  const sampledFrames = Array.from(frameSet).sort((a, b) => a - b);
  const provenance = computeCodeProvenance();

  console.log(
    `🔬 [Step 0 Critic] Fresh Remotion renderStill sampling ${sampledFrames.length} frames (step=${sampleStep}) from ${path.relative(V2_ROOT, timelinePath)} (git=${provenance.gitHead.slice(0, 7)}${provenance.gitDirty ? "-dirty" : ""})...`,
  );

  const serveUrl = await bundle({
    entryPoint: path.join(V2_ROOT, "src/index.ts"),
    webpackOverride: enableTailwind,
    publicDir: path.join(V2_ROOT, "public"),
  });

  const browser = await openBrowser("chrome", {
    browserExecutable: CHROME_EXECUTABLE,
    chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
    chromiumOptions: CHROMIUM_OPTIONS,
  });

  const samples: SampledFrameArtifact[] = [];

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

    for (const frame of sampledFrames) {
      const ms = Math.round((frame / timeline.fps) * 1000);
      const beat =
        timeline.beats.find((b) => ms >= b.start_ms && ms < b.end_ms) ??
        timeline.beats[timeline.beats.length - 1];
      const pngPath = path.join(outDir, `frame_${String(frame).padStart(4, "0")}.png`);

      let domReport: AuditReport | null = null;
      let geomReport: GeometryTelemetry | null = null;

      await renderStill({
        composition,
        serveUrl,
        output: pngPath,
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
            domReport = JSON.parse(
              log.text.slice(log.text.indexOf(domMarker) + domMarker.length),
            ) as AuditReport;
          }
          if (log.text.includes(geomMarker)) {
            geomReport = JSON.parse(
              log.text.slice(log.text.indexOf(geomMarker) + geomMarker.length),
            ) as GeometryTelemetry;
          }
        },
      });

      if (!domReport || !geomReport) {
        throw new Error(
          `Missing telemetry at frame ${frame} (dom=${Boolean(domReport)}, geom=${Boolean(geomReport)})`,
        );
      }

      samples.push({
        frame,
        ms,
        beatId: beat.id,
        cameraMode: beat.camera_mode,
        pngPath,
        domReport,
        geomReport,
      });
    }
  } finally {
    await browser.close({ silent: true });
  }

  // Layer 1 + Layer 2 deterministic evaluation
  const { violations, summary } = evaluateAllCriticGates(samples, timeline);

  // Layer 3 advisory VLM evaluation (non-gating)
  const vlmTargets = samples
    .filter((s) => keyframeSet.has(s.frame))
    .map((s) => ({ frame: s.frame, beatId: s.beatId, pngPath: s.pngPath }));
  const advisoryVlm = await runAdvisoryVlmCritic(
    vlmTargets,
    path.join(V2_ROOT, "out", "vlm_cache"),
  );

  // Summarize violations by gate
  const byGate = new Map<string, CriticGateViolation[]>();
  for (const v of violations) {
    const list = byGate.get(v.gate) ?? [];
    list.push(v);
    byGate.set(v.gate, list);
  }

  const reportPayload = {
    generatedAt: new Date().toISOString(),
    renderSource: "fresh_remotion_renderStill_of_timeline",
    timelineRelPath: path.relative(V2_ROOT, timelinePath),
    provenance,
    sampledFrameCount: samples.length,
    sampleStep,
    summary,
    gateCounts: Object.fromEntries(
      Array.from(byGate.entries()).map(([gate, list]) => [gate, list.length]),
    ),
    violations,
    advisoryVlm,
  };

  const reportOut = path.join(V2_ROOT, "out", "critic_report.json");
  fs.writeFileSync(reportOut, JSON.stringify(reportPayload, null, 2), "utf-8");

  if (customReportArg) {
    const customOut = path.resolve(V2_ROOT, customReportArg);
    fs.mkdirSync(path.dirname(customOut), { recursive: true });
    fs.writeFileSync(customOut, JSON.stringify(reportPayload, null, 2), "utf-8");
  }

  console.log("\n📊 [Step 0 Summary Metrics]");
  console.log(`   frame0LumaVariance         : ${summary.frame0LumaVariance.toFixed(1)}`);
  console.log(`   frame0CaptionOpacity       : ${summary.frame0CaptionOpacity.toFixed(2)}`);
  console.log(`   minActiveCaptionContrast   : ${summary.minActiveCaptionContrast.toFixed(2)}`);
  console.log(`   minInactiveCaptionContrast : ${summary.minInactiveCaptionContrast.toFixed(2)}`);
  console.log(`   maxFloorBandingMaxD2       : ${summary.maxFloorBandingMaxD2.toFixed(4)}`);
  console.log(`   maxFloorSeamEdge           : ${summary.maxFloorSeamEdge.toFixed(2)}`);
  console.log(`   maxMotionMadPerFrame       : ${summary.maxMotionMadPerFrame.toFixed(4)}`);
  console.log(`   unmarkedMotionSpikes       : ${summary.unmarkedMotionSpikes}`);
  console.log(`   advisoryVlm                : ${advisoryVlm.status}`);
  console.log(`   codeHash                   : ${provenance.sourceTreeSha256.slice(0, 12)} (git=${provenance.gitHead.slice(0, 7)})`);
  console.log(`   reportFile                 : ${reportOut}`);

  if (violations.length > 0) {
    console.error(`\n❌ [Step 0 Critic] FAILED with ${violations.length} violation(s) across ${byGate.size} gate(s):`);
    for (const [gate, list] of byGate.entries()) {
      console.error(`   - ${gate} (${list[0].layer}): ${list.length} frame(s) — e.g. frame ${list[0].frame}: ${list[0].detail}`);
    }
    process.exit(1);
  }

  console.log("\n✅ [Step 0 Critic] All deterministic Layer 1 + Layer 2 gates PASSED.");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
