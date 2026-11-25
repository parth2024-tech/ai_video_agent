import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderFrames, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import { PNG } from "pngjs";
import { loadEditingSkillFile } from "../src/skills/skillRegistry";
import { resolveAudioSchedule, resolveSfxAssetFilename } from "../src/skills/skillMotionMath";
import { CHROME_EXECUTABLE, CHROMIUM_OPTIONS } from "./validate_safe_zone";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_ROOT = path.resolve(__dirname, "..");

function parseArg(flag: string): string | undefined {
  const idx = process.argv.indexOf(flag);
  if (idx !== -1 && idx + 1 < process.argv.length) {
    return process.argv[idx + 1];
  }
  return undefined;
}

function resolveDefaultSkillPath(): string {
  const explicit = parseArg("--skill");
  if (explicit) {
    return path.resolve(process.cwd(), explicit);
  }
  const preferred = [
    path.join(V2_ROOT, "skills", "smooth_zoom_in_v1", "skill.json"),
    path.join(V2_ROOT, "skills", "punch_in_zoom_v1", "skill.json"),
  ];
  for (const candidate of preferred) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  throw new Error("No compiled skill.json found under v2/skills/. Pass --skill <path>.");
}

function computePngMad(pathA: string, pathB: string): number {
  const imgA = PNG.sync.read(fs.readFileSync(pathA));
  const imgB = PNG.sync.read(fs.readFileSync(pathB));
  if (imgA.width !== imgB.width || imgA.height !== imgB.height) {
    throw new Error("Frame dimension mismatch during MAD comparison");
  }
  const totalChannels = imgA.width * imgA.height * 3;
  let sumAbs = 0;
  for (let i = 0; i < imgA.data.length; i += 4) {
    sumAbs += Math.abs(imgA.data[i] - imgB.data[i]);
    sumAbs += Math.abs(imgA.data[i + 1] - imgB.data[i + 1]);
    sumAbs += Math.abs(imgA.data[i + 2] - imgB.data[i + 2]);
  }
  return sumAbs / totalChannels;
}

function frameFileName(framesDir: string, imageSeqPattern: string, index: number): string {
  const match = imageSeqPattern.match(/%0?(\d+)d/);
  const width = match ? Number(match[1]) : 0;
  const padded = width > 0 ? String(index).padStart(width, "0") : String(index);
  const replaced = match
    ? imageSeqPattern.replace(match[0], padded)
    : imageSeqPattern.replace("%d", padded);
  return path.isAbsolute(replaced) ? replaced : path.join(framesDir, replaced);
}

async function main(): Promise<void> {
  const skillPath = resolveDefaultSkillPath();
  const outArg = parseArg("--out");
  const outMp4 = outArg
    ? path.resolve(process.cwd(), outArg)
    : path.join(V2_ROOT, "out", "skill_repro_test.mp4");
  const triggerFrame = Number(parseArg("--trigger-frame") ?? "15");
  const fps = 30;

  const skill = loadEditingSkillFile(skillPath);
  const cues = resolveAudioSchedule(skill, fps, triggerFrame);
  console.log(`🎬 Loaded EditingSkill '${skill.skill_id}' (${skill.transforms.length} transforms, ${cues.length} active audio cues)`);

  fs.mkdirSync(path.dirname(outMp4), { recursive: true });
  const framesDir = `/tmp/ai_video_agent_frames/skill_repro_${Date.now()}`;
  fs.mkdirSync(framesDir, { recursive: true });

  try {
    const serveUrl = await bundle({
      entryPoint: path.join(V2_ROOT, "src", "index.ts"),
      webpackOverride: enableTailwind,
    });

    const inputProps = { skill, triggerFrame };
    const composition = await selectComposition({
      serveUrl,
      id: "SkillPreview",
      browserExecutable: CHROME_EXECUTABLE,
      chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
      chromiumOptions: CHROMIUM_OPTIONS,
      inputProps,
    });

    const framesOutput = await renderFrames({
      composition,
      serveUrl,
      outputDir: framesDir,
      imageFormat: "png",
      browserExecutable: CHROME_EXECUTABLE,
      chromeMode: CHROME_EXECUTABLE ? "chrome-for-testing" : "headless-shell",
      chromiumOptions: CHROMIUM_OPTIONS,
      concurrency: 2,
      inputProps,
      onStart: () => {},
      onFrameUpdate: () => {},
    });

    const seqPattern = framesOutput.assetsInfo.imageSequenceName;
    const baseIdx = framesOutput.assetsInfo.firstFrameIndex;
    const frame0Path = frameFileName(framesDir, seqPattern, baseIdx);
    const probeIndices = [21, 60, 105].filter((idx) => idx < composition.durationInFrames);
    const madByFrame: Record<number, number> = {};
    let peakMad = 0;

    for (const idx of probeIndices) {
      const targetPath = frameFileName(framesDir, seqPattern, baseIdx + idx);
      const mad = computePngMad(frame0Path, targetPath);
      madByFrame[idx] = Number(mad.toFixed(3));
      if (mad > peakMad) {
        peakMad = mad;
      }
    }

    console.log("📏 Keyframe MAD vs frame 0:", madByFrame, `peakMAD=${peakMad.toFixed(3)}`);
    if (peakMad <= 5.0) {
      throw new Error(
        `Reproduction gate failed: peak keyframe MAD (${peakMad.toFixed(3)}) <= 5.0; SkillMotion CSS transform may be a no-op.`,
      );
    }

    const sfxInputs: Array<{ wavPath: string; delayMs: number; volumeLinear: number }> = [];
    for (const cue of cues) {
      const filename = resolveSfxAssetFilename(cue.sfx_type);
      if (!filename) {
        continue;
      }
      const wavPath = path.join(V2_ROOT, "assets", "sfx", filename);
      if (fs.existsSync(wavPath)) {
        sfxInputs.push({
          wavPath,
          delayMs: Math.max(0, Math.round((cue.fromFrame / fps) * 1000)),
          volumeLinear: cue.volumeLinear,
        });
      }
    }

    const ffmpegArgs: string[] = [
      "-y",
      "-framerate",
      String(fps),
      "-start_number",
      String(baseIdx),
      "-i",
      seqPattern,
    ];

    if (sfxInputs.length > 0) {
      for (const sfx of sfxInputs) {
        ffmpegArgs.push("-i", sfx.wavPath);
      }
      const filterParts = sfxInputs.map(
        (sfx, idx) =>
          `[${idx + 1}:a]adelay=${sfx.delayMs}|${sfx.delayMs},volume=${sfx.volumeLinear.toFixed(4)}[s${idx}]`,
      );
      const mixInputs = sfxInputs.map((_, idx) => `[s${idx}]`).join("");
      filterParts.push(
        `${mixInputs}amix=inputs=${sfxInputs.length}:duration=longest:normalize=0,apad=whole_dur=4[aout]`,
      );
      ffmpegArgs.push("-filter_complex", filterParts.join(";"), "-map", "0:v", "-map", "[aout]");
    }

    ffmpegArgs.push(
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
      "-pix_fmt",
      "yuv420p",
      ...(sfxInputs.length > 0 ? ["-c:a", "aac", "-b:a", "192k"] : []),
      "-t",
      "4",
      outMp4,
    );

    execFileSync("ffmpeg", ffmpegArgs, { stdio: "inherit" });
    console.log(`✅ Reproduction test passed -> ${outMp4} (peakMAD=${peakMad.toFixed(3)})`);
  } finally {
    fs.rmSync(framesDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
