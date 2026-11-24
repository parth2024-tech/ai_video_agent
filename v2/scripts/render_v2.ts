import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderMedia, selectComposition } from "@remotion/renderer";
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
  const outDir = path.dirname(outMp4);
  fs.mkdirSync(outDir, { recursive: true });

  const masterMov = path.join(outDir, "rendered_master.mov");

  console.log("🔍 [Gate 1] Running Closed-Loop DOM Overflow & IG Safe-Zone Critic...");
  const { timeline, serveUrl } = await validateTimelineAndSafeZone({
    timelinePath,
    keyframeOutDir: path.join(outDir, "keyframes"),
  });

  console.log("🎬 [Stage 2] Rendering ProRes master via Remotion (ANGLE Vulkan)...");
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

  await renderMedia({
    composition,
    serveUrl,
    codec: "prores",
    proResProfile: "hq",
    outputLocation: masterMov,
    overwrite: true,
    browserExecutable: CHROME_EXECUTABLE,
    chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
    chromiumOptions: CHROMIUM_OPTIONS,
    concurrency: 2,
    inputProps: {
      timeline,
      showSafeZoneDebug: false,
      auditSafeZone: false,
    },
    onProgress: ({ progress }) => {
      const pct = Math.round(progress * 100);
      if (pct % 25 === 0) {
        process.stdout.write(`\r   -> Remotion ProRes progress: ${pct}%`);
      }
    },
  });
  process.stdout.write("\n");

  console.log("🚀 [Stage 3] Transcoding master -> H.264 NVENC (CQ 19, BT.709, 1% dither)...");
  const ffmpegArgs = [
    "-y",
    "-i",
    masterMov,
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

  // Clean intermediate master after successful encode
  if (fs.existsSync(masterMov)) {
    fs.unlinkSync(masterMov);
  }

  console.log("🔬 [Gate 2] Verifying BT.709 & stream metadata via ffprobe...");
  const probeOut = execFileSync(
    "ffprobe",
    [
      "-v",
      "error",
      "-show_entries",
      "stream=codec_type,codec_name,width,height,r_frame_rate,duration,pix_fmt,color_space,color_primaries,color_transfer,sample_rate,channels",
      "-of",
      "default=noprint_wrappers=1",
      outMp4,
    ],
    { encoding: "utf-8" },
  );
  console.log(probeOut.trim());
  console.log(`✅ [Done] Video written to: ${outMp4}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
