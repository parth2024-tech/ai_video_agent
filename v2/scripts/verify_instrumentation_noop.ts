import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { enableTailwind } from "@remotion/tailwind-v4";
import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";
import { TimelineSchema } from "../schema/timeline";
import { CHROME_EXECUTABLE, CHROMIUM_OPTIONS } from "./validate_safe_zone";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_ROOT = path.resolve(__dirname, "..");

async function main() {
  const timelinePath = path.join(V2_ROOT, "schema/dummy_timeline.json");
  const mp4Path = path.join(V2_ROOT, "out/test_5s_v2.mp4");
  const tmpDir = path.join(V2_ROOT, "out/noop_check");
  fs.mkdirSync(tmpDir, { recursive: true });

  const timeline = TimelineSchema.parse(JSON.parse(fs.readFileSync(timelinePath, "utf-8")));
  const testFrames = [0, 75, 150, 225];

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

  try {
    const compNoAudit = await selectComposition({
      serveUrl,
      id: "TechReelV2",
      inputProps: { timeline, showSafeZoneDebug: false, auditSafeZone: false },
      puppeteerInstance: browser,
    });
    const compAudit = await selectComposition({
      serveUrl,
      id: "TechReelV2",
      inputProps: { timeline, showSafeZoneDebug: false, auditSafeZone: true },
      puppeteerInstance: browser,
    });

    for (const frame of testFrames) {
      const noAuditPng = path.join(tmpDir, `noaudit_${frame}.png`);
      const auditPng = path.join(tmpDir, `audit_${frame}.png`);

      await renderStill({
        composition: compNoAudit,
        serveUrl,
        output: noAuditPng,
        frame,
        imageFormat: "png",
        overwrite: true,
        puppeteerInstance: browser,
        inputProps: { timeline, showSafeZoneDebug: false, auditSafeZone: false },
      });

      await renderStill({
        composition: compAudit,
        serveUrl,
        output: auditPng,
        frame,
        imageFormat: "png",
        overwrite: true,
        puppeteerInstance: browser,
        inputProps: { timeline, showSafeZoneDebug: false, auditSafeZone: true },
      });

      const imgA = PNG.sync.read(fs.readFileSync(noAuditPng));
      const imgB = PNG.sync.read(fs.readFileSync(auditPng));
      const probeDiff = pixelmatch(imgA.data, imgB.data, null, imgA.width, imgA.height, {
        threshold: 0,
      });

      let mp4LowerHalfMeanDelta = -1;
      if (fs.existsSync(mp4Path)) {
        const mp4Png = path.join(tmpDir, `mp4_${frame}.png`);
        execFileSync(
          "ffmpeg",
          [
            "-y",
            "-v",
            "error",
            "-i",
            mp4Path,
            "-vf",
            `select=eq(n\\,${frame})`,
            "-vframes",
            "1",
            mp4Png,
          ],
          { stdio: "inherit" },
        );
        const imgMp4 = PNG.sync.read(fs.readFileSync(mp4Png));
        // Compare lower 3D stage (y >= 550, below caption leading tweak) to verify 3D MacBook & card unchanged vs Phase 1 test_5s_v2.mp4
        let sumAbs = 0;
        let cnt = 0;
        for (let y = 550; y < imgA.height; y++) {
          for (let x = 0; x < imgA.width; x++) {
            const o = (y * imgA.width + x) * 4;
            sumAbs +=
              Math.abs(imgA.data[o] - imgMp4.data[o]) +
              Math.abs(imgA.data[o + 1] - imgMp4.data[o + 1]) +
              Math.abs(imgA.data[o + 2] - imgMp4.data[o + 2]);
            cnt += 3;
          }
        }
        mp4LowerHalfMeanDelta = sumAbs / cnt;
      }

      console.log(
        `Frame ${String(frame).padStart(3, " ")}: auditOff_vs_auditOn_diffPixels=${probeDiff}, lowerStage_vs_test_5s_v2_meanChannelDelta=${mp4LowerHalfMeanDelta.toFixed(3)}/255`,
      );
      if (probeDiff !== 0) {
        throw new Error(`Instrumentation altered rendered pixels at frame ${frame}: ${probeDiff} diff px`);
      }
    }
  } finally {
    await browser.close({ silent: true });
  }

  console.log("✅ Instrumentation verified: 0 pixel difference between auditSafeZone=false and auditSafeZone=true.");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
