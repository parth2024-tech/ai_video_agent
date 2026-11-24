import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderFrames, selectComposition } from "@remotion/renderer";
import {
  CHROME_EXECUTABLE,
  CHROMIUM_OPTIONS,
  validateTimelineAndSafeZone,
} from "./validate_safe_zone";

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

async function main() {
  const timelinePath = path.resolve(
    V2_ROOT,
    parseArg("--timeline", "schema/dummy_timeline.json"),
  );
  const outMp4 = path.resolve(
    V2_ROOT,
    parseArg("--out", "out/test_5s_v2.mp4"),
  );
  const audioArg = parseOptionalArg("--audio");
  const audioPath = audioArg ? path.resolve(V2_ROOT, audioArg) : null;
  if (audioPath && !fs.existsSync(audioPath)) {
    throw new Error(`Audio file not found: ${audioPath}`);
  }

  const fpsArg = parseOptionalArg("--fps");
  const fpsOverride = fpsArg ? (Number(fpsArg) as 30 | 60) : undefined;
  if (fpsOverride !== undefined && fpsOverride !== 30 && fpsOverride !== 60) {
    throw new Error(`Unsupported --fps ${fpsArg}; expected 30 or 60.`);
  }

  const concurrency = Math.max(1, Number(parseArg("--concurrency", "2")));

  const outDir = path.dirname(outMp4);
  fs.mkdirSync(outDir, { recursive: true });
  const framesDir = path.join(
    "/tmp/ai_video_agent_frames",
    `run_${process.pid}_${Date.now()}`,
  );
  fs.rmSync(framesDir, { recursive: true, force: true });
  fs.mkdirSync(framesDir, { recursive: true });

  try {
    console.log("🔍 [Gate 1] Running Peak-Envelope + Sibling + Screen ROI Critic...");
    const { timeline, serveUrl } = await validateTimelineAndSafeZone({
      timelinePath,
      fpsOverride,
      keyframeOutDir: path.join(outDir, "keyframes"),
    });

    console.log(
      `🎬 [Stage 2] Rendering lossless PNG sequence to tmpfs (${framesDir}) via Remotion (ANGLE Vulkan, fps=${timeline.fps}, concurrency=${concurrency})...`,
    );
    const composition = await selectComposition({
      serveUrl,
      id: "TechReelV2",
      browserExecutable: CHROME_EXECUTABLE,
      chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
      chromiumOptions: CHROMIUM_OPTIONS,
      inputProps: {
        timeline,
        showSafeZoneDebug: false,
        auditSafeZone: false,
      },
    });

    const renderStartMs = Date.now();
    let lastLoggedPct = -1;
    const framesOutput = await renderFrames({
      composition,
      serveUrl,
      outputDir: framesDir,
      imageFormat: "png",
      browserExecutable: CHROME_EXECUTABLE,
      chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
      chromiumOptions: CHROMIUM_OPTIONS,
      concurrency,
      inputProps: {
        timeline,
        showSafeZoneDebug: false,
        auditSafeZone: false,
      },
      onStart: () => {},
      onFrameUpdate: (framesRendered) => {
        const pct = Math.round((framesRendered / composition.durationInFrames) * 100);
        if (pct % 25 === 0 && pct !== lastLoggedPct) {
          lastLoggedPct = pct;
          process.stdout.write(`\r   -> Remotion lossless PNG progress: ${pct}% (${framesRendered}/${composition.durationInFrames})`);
        }
      },
    });
    process.stdout.write("\n");
    const renderSec = (Date.now() - renderStartMs) / 1000;

    console.log(
      "🚀 [Stage 3] Single-pass H.264 NVENC encode (lossless PNGs -> BT.709, 1% dither, spatial/temporal AQ)...",
    );
    const encodeStartMs = Date.now();
    const ffmpegArgs = [
      "-y",
      "-framerate",
      String(timeline.fps),
      "-start_number",
      String(framesOutput.assetsInfo.firstFrameIndex),
      "-i",
      framesOutput.assetsInfo.imageSequenceName,
      ...(audioPath ? ["-i", audioPath] : []),
      "-c:v",
      "h264_nvenc",
      "-preset",
      "p6",
      "-rc",
      "vbr",
      "-cq",
      "19",
      "-b:v",
      "0",
      "-maxrate",
      "16M",
      "-bufsize",
      "32M",
      "-spatial-aq",
      "1",
      "-temporal-aq",
      "1",
      "-aq-strength",
      "8",
      "-vf",
      "scale=out_color_matrix=bt709,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709,noise=alls=1:allf=t+u",
      "-colorspace",
      "bt709",
      "-color_primaries",
      "bt709",
      "-color_trc",
      "bt709",
      "-pix_fmt",
      "yuv420p",
      ...(audioPath
        ? [
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
          ]
        : []),
      "-movflags",
      "+faststart",
      outMp4,
    ];
    execFileSync("ffmpeg", ffmpegArgs, { stdio: "inherit" });
    const encodeSec = (Date.now() - encodeStartMs) / 1000;

    const totalSec = renderSec + encodeSec;
    const effectiveFps = composition.durationInFrames / Math.max(0.001, totalSec);

    console.log(
      `⏱️  [Throughput] frames=${composition.durationInFrames}, render=${renderSec.toFixed(2)}s, nvenc_encode=${encodeSec.toFixed(2)}s, total=${totalSec.toFixed(2)}s, effective_fps=${effectiveFps.toFixed(2)}`,
    );

    console.log("🔬 [Gate 2] Verifying BT.709 & A/V drift via ffprobe...");
    const probeJsonRaw = execFileSync(
      "ffprobe",
      [
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,duration,pix_fmt,color_space,color_primaries,color_transfer,sample_rate,channels",
        "-of",
        "json",
        outMp4,
      ],
      { encoding: "utf-8" },
    );
    const probe = JSON.parse(probeJsonRaw) as {
      streams: Array<Record<string, unknown>>;
    };
    const vStream = probe.streams.find((s) => s.codec_type === "video");
    const aStream = probe.streams.find((s) => s.codec_type === "audio");
    if (!vStream) throw new Error("Missing video stream in ffprobe output");
    if (
      vStream.color_space !== "bt709" ||
      vStream.color_primaries !== "bt709" ||
      vStream.color_transfer !== "bt709"
    ) {
      throw new Error(`BT.709 check failed: ${JSON.stringify(vStream)}`);
    }
    if (aStream) {
      const vDur = Number(vStream.duration);
      const aDur = Number(aStream.duration);
      const driftMs = Math.abs(vDur - aDur) * 1000;
      console.log(
        `   -> Video: ${vStream.width}x${vStream.height} @ ${vStream.r_frame_rate} (${vStream.color_space}/${vStream.color_primaries}/${vStream.color_transfer}), dur=${vDur.toFixed(3)}s | Audio: ${aStream.codec_name} ${aStream.sample_rate}Hz ${aStream.channels}ch, dur=${aDur.toFixed(3)}s | A/V drift=${driftMs.toFixed(1)}ms`,
      );
      if (driftMs > 30) {
        throw new Error(`A/V drift ${driftMs.toFixed(1)}ms > 30ms limit`);
      }
    } else {
      console.log(
        `   -> Video: ${vStream.width}x${vStream.height} @ ${vStream.r_frame_rate} (${vStream.color_space}/${vStream.color_primaries}/${vStream.color_transfer}), dur=${Number(vStream.duration).toFixed(3)}s`,
      );
    }

    console.log(`✅ [Done] Single-pass NVENC video written to: ${outMp4}`);
  } finally {
    fs.rmSync(framesDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
