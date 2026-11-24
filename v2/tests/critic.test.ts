import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { PNG } from "pngjs";
import type { Timeline } from "../schema/timeline";
import {
  CRITIC_THRESHOLDS,
  evaluateAllCriticGates,
  type SampledFrameArtifact,
} from "../scripts/critic_pixels";

const TMP_DIR = fs.mkdtempSync(path.join(os.tmpdir(), "v2-critic-test-"));

after(() => {
  fs.rmSync(TMP_DIR, { recursive: true, force: true });
});

const W = 1080;
const H = 1920;

function baseTimeline(extraTransitionMs?: number): Timeline {
  const tl: Timeline & { transitions?: Array<{ at_ms: number; type: string }> } = {
    version: "2.0",
    topic: "Synthetic Critic Test",
    fps: 60,
    width: 1080,
    height: 1920,
    duration_ms: 2000,
    safe_zone: { top: 180, bottom: 1480, left: 48, right: 920 },
    beats: [
      {
        id: 1,
        start_ms: 0,
        end_ms: 1000,
        eyebrow: "01 / TEST",
        shot_type: "laptop_3d",
        camera_mode: "HERO_ISOMETRIC",
        accent_color: "#00F0FF",
        display_text: "Synthetic good headline.",
        spoken_text: "Synthetic good headline.",
        highlight_phrase: "good",
        screen: {
          window_title: "Terminal",
          mode: "terminal_remotes",
          command: "echo ok",
          lines: [{ label: "OK", detail: "Ready", tone: "cyan" }],
        },
      },
      {
        id: 2,
        start_ms: 1000,
        end_ms: 2000,
        eyebrow: "02 / TEST",
        shot_type: "laptop_3d",
        camera_mode: "SCREEN_FOCUS",
        accent_color: "#10B981",
        display_text: "Second beat focus.",
        spoken_text: "Second beat focus.",
        highlight_phrase: "focus",
        screen: {
          window_title: "Terminal 2",
          mode: "cloud_transfer",
          command: "echo run",
          lines: [{ label: "RUN", detail: "Fast", tone: "emerald" }],
        },
      },
    ],
    words: [],
    sfx_events: [],
  };
  if (typeof extraTransitionMs === "number") {
    tl.transitions = [{ at_ms: extraTransitionMs, type: "camera_ease" }];
  }
  return tl;
}

type SyntheticPngOpts = {
  solidLuma?: number;
  dithered?: boolean;
  seamAtY?: number;
  seamDelta?: number;
  captionBgLuma?: number;
  captionTextLuma?: number;
};

function writeSyntheticPng(name: string, opts: SyntheticPngOpts = {}): string {
  const png = new PNG({ width: W, height: H });
  const dithered = opts.dithered ?? true;
  const bgBase = opts.captionBgLuma ?? 12;
  const textLuma = opts.captionTextLuma ?? 248;

  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      let val: number;
      if (typeof opts.solidLuma === "number") {
        val = opts.solidLuma;
      } else {
        // Smooth studio dark ramp (luma ~10..28) + bright device rectangle inside [120..960, 520..1200]
        const inDevice = x >= 140 && x <= 940 && y >= 540 && y <= 1180;
        const inCaption = x >= 60 && x <= 880 && y >= 200 && y <= 340;
        if (inDevice) {
          val = 65 + ((x + y) % 40);
        } else if (inCaption) {
          // Draw crisp glyph blocks inside caption rect so P15=bgBase and P98=textLuma
          const isGlyph = x >= 80 && x <= 400 && y >= 230 && y <= 290 && (x % 6 < 3);
          val = isGlyph ? textLuma : bgBase;
        } else {
          const raw = 10 + (18 * y) / H;
          if (dithered) {
            // Interleaved Gradient Noise (IGN) blue-noise dither
            const ign = ((52.9829189 * ((0.06711056 * x + 0.00583715 * y) % 1)) % 1) - 0.5;
            val = Math.max(0, Math.min(255, Math.round(raw + ign)));
          } else {
            val = Math.max(0, Math.min(255, Math.round(raw)));
          }
        }
        if (typeof opts.seamAtY === "number" && y >= opts.seamAtY) {
          val = Math.max(0, Math.min(255, val + (opts.seamDelta ?? 24)));
        }
      }
      const o = (y * W + x) * 4;
      png.data[o] = val;
      png.data[o + 1] = val;
      png.data[o + 2] = val;
      png.data[o + 3] = 255;
    }
  }

  const outPath = path.join(TMP_DIR, `${name}.png`);
  fs.writeFileSync(outPath, PNG.sync.write(png));
  return outPath;
}

function makeGoodSample(
  name: string,
  overrides: Partial<SampledFrameArtifact> & { pngOpts?: SyntheticPngOpts } = {},
): SampledFrameArtifact {
  const pngPath = overrides.pngPath ?? writeSyntheticPng(name, overrides.pngOpts);
  return {
    frame: overrides.frame ?? 0,
    ms: overrides.ms ?? 0,
    beatId: overrides.beatId ?? 1,
    cameraMode: overrides.cameraMode ?? "HERO_ISOMETRIC",
    pngPath,
    domReport: overrides.domReport ?? {
      beatId: overrides.beatId ?? 1,
      frame: overrides.frame ?? 0,
      checkedOverflowNodes: 3,
      checkedSafeZoneNodes: 2,
      checkedSiblingPairs: 3,
      captionBoxes: [
        {
          left: 48,
          top: 188,
          right: 900,
          bottom: 350,
          text: "Synthetic good headline.",
          opacity: 1,
          activeColors: ["rgb(248, 250, 252)"],
          inactiveColors: [],
        },
      ],
      notificationRect: { left: 48, top: 1320, right: 920, bottom: 1450 },
      stageRoiRect: null,
      violations: [],
    },
    geomReport: overrides.geomReport ?? {
      frame: overrides.frame ?? 0,
      beatId: overrides.beatId ?? 1,
      cameraMode: (overrides.cameraMode as "HERO_ISOMETRIC" | "SCREEN_FOCUS") ?? "HERO_ISOMETRIC",
      deviceRect: { left: 120, top: 520, right: 960, bottom: 1200, width: 840, height: 680 },
      outOfFrameCorners: 0,
      screenRect: { left: 160, top: 550, right: 920, bottom: 980, width: 760, height: 430 },
      screenWidthRatio: 0.703,
      effectiveTextHeightPx: 30,
    },
  };
}

describe("Step 0 Critic Synthetic Fixtures", () => {
  it("passes on a known-good frame", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("good-0");
    const { violations, summary } = evaluateAllCriticGates([s], tl);
    assert.equal(violations.length, 0, JSON.stringify(violations));
    assert.ok(summary.frame0LumaVariance >= CRITIC_THRESHOLDS.frame0MinLumaVariance);
    assert.ok(summary.maxFloorBandingMaxD2 <= CRITIC_THRESHOLDS.maxFloorBandingMaxD2);
  });

  it("passes on a mid-quality frame with muted inactive karaoke words (>= 3.0) and active (>= 4.5)", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("mid-0", {
      domReport: {
        beatId: 1,
        frame: 0,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 3,
        captionBoxes: [
          {
            left: 48,
            top: 188,
            right: 900,
            bottom: 350,
            text: "Synthetic good headline.",
            opacity: 1,
            activeColors: ["rgb(248, 250, 252)"],
            // Tailwind slate-500 (#64748B) is ~4.1:1 on #090B10 (>= 3.0 inactive threshold)
            inactiveColors: ["rgb(100, 116, 139)"],
          },
        ],
        notificationRect: { left: 48, top: 1320, right: 920, bottom: 1450 },
        stageRoiRect: null,
        violations: [],
      },
    });
    const { violations, summary } = evaluateAllCriticGates([s], tl);
    assert.equal(violations.length, 0, JSON.stringify(violations));
    assert.ok(summary.minInactiveCaptionContrast >= 3.0 && summary.minInactiveCaptionContrast < 4.5);
  });

  it("fails device_edge_clipping when Box3 corners sit outside frame margin", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-clip", {
      geomReport: {
        frame: 0,
        beatId: 1,
        cameraMode: "HERO_ISOMETRIC",
        deviceRect: { left: -40, top: 520, right: 1120, bottom: 1200, width: 1160, height: 680 },
        outOfFrameCorners: 4,
        screenRect: { left: 100, top: 550, right: 980, bottom: 980, width: 880, height: 430 },
        screenWidthRatio: 0.81,
        effectiveTextHeightPx: 30,
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "device_edge_clipping"));
  });

  it("fails screen_focus_width and screen_text_size on undersized SCREEN_FOCUS frames", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-screen", {
      beatId: 2,
      cameraMode: "SCREEN_FOCUS",
      geomReport: {
        frame: 0,
        beatId: 2,
        cameraMode: "SCREEN_FOCUS",
        deviceRect: { left: 200, top: 520, right: 880, bottom: 1200, width: 680, height: 680 },
        outOfFrameCorners: 0,
        screenRect: { left: 240, top: 550, right: 840, bottom: 900, width: 600, height: 350 },
        screenWidthRatio: 0.55,
        effectiveTextHeightPx: 14.0,
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "screen_focus_width"));
    assert.ok(violations.some((v) => v.gate === "screen_text_size"));
  });

  it("fails card_device_overlap when notification card intersects device Box3 rect", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-overlap", {
      domReport: {
        beatId: 1,
        frame: 0,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 3,
        captionBoxes: [
          {
            left: 48,
            top: 188,
            right: 900,
            bottom: 350,
            text: "Synthetic good headline.",
            opacity: 1,
            activeColors: ["rgb(248, 250, 252)"],
            inactiveColors: [],
          },
        ],
        notificationRect: { left: 48, top: 1120, right: 920, bottom: 1260 },
        stageRoiRect: null,
        violations: [],
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "card_device_overlap"));
  });

  it("propagates DOM safe_zone and overflow layout violations", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-dom", {
      domReport: {
        beatId: 1,
        frame: 0,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 3,
        captionBoxes: [
          {
            left: 48,
            top: 188,
            right: 900,
            bottom: 350,
            text: "Synthetic good headline.",
            opacity: 1,
            activeColors: ["rgb(248, 250, 252)"],
            inactiveColors: [],
          },
        ],
        notificationRect: null,
        stageRoiRect: null,
        violations: [
          { kind: "overflow", beatId: 1, frame: 0, text: "H1", detail: "scroll > client" },
          { kind: "safe_zone", beatId: 1, frame: 0, text: "Card", detail: "y > 1480" },
          { kind: "sibling_overlap", beatId: 1, frame: 0, text: "notification-card[1,2]", detail: "overlap" },
        ],
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "overflow"));
    assert.ok(violations.some((v) => v.gate === "safe_zone"));
    assert.ok(violations.some((v) => v.gate === "sibling_overlap"));
  });

  it("fails frame0_luma_variance and frame0_hook_missing on an empty solid Frame 0", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-frame0", {
      pngOpts: { solidLuma: 10 },
      domReport: {
        beatId: 1,
        frame: 0,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 3,
        captionBoxes: [
          {
            left: 48,
            top: 188,
            right: 900,
            bottom: 350,
            text: "Hidden",
            opacity: 0,
            activeColors: ["rgb(248, 250, 252)"],
            inactiveColors: [],
          },
        ],
        notificationRect: null,
        stageRoiRect: null,
        violations: [],
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "frame0_luma_variance"));
    assert.ok(violations.some((v) => v.gate === "frame0_hook_missing"));
  });

  it("enforces per-state caption WCAG contrast (active >= 4.5, inactive >= 3.0)", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-contrast", {
      pngOpts: { captionBgLuma: 20, captionTextLuma: 40 },
      domReport: {
        beatId: 1,
        frame: 0,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 3,
        captionBoxes: [
          {
            left: 48,
            top: 188,
            right: 900,
            bottom: 350,
            text: "Dim text",
            opacity: 1,
            activeColors: ["rgb(95, 100, 110)"],
            inactiveColors: ["rgb(55, 60, 68)"],
          },
        ],
        notificationRect: { left: 48, top: 1320, right: 920, bottom: 1450 },
        stageRoiRect: null,
        violations: [],
      },
    });
    const { violations } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "caption_wcag_contrast_active"));
    assert.ok(violations.some((v) => v.gate === "caption_wcag_contrast_inactive"));
  });

  it("fails floor_seam on a synthetic hard horizontal seam frame", () => {
    const tl = baseTimeline();
    const s = makeGoodSample("bad-seam", {
      pngOpts: { dithered: true, seamAtY: 1260, seamDelta: 24 },
    });
    const { violations, summary } = evaluateAllCriticGates([s], tl);
    assert.ok(violations.some((v) => v.gate === "floor_seam"));
    assert.ok(summary.maxFloorSeamEdge > CRITIC_THRESHOLDS.maxFloorSeamEdge);
  });

  it("fails floor_banding on an undithered staircase ramp and improves below threshold with IGN blue-noise dither", () => {
    const tl = baseTimeline();
    const undithered = makeGoodSample("bad-banding", {
      pngOpts: { dithered: false },
    });
    const dithered = makeGoodSample("good-banding", {
      pngOpts: { dithered: true },
    });

    const badRes = evaluateAllCriticGates([undithered], tl);
    const goodRes = evaluateAllCriticGates([dithered], tl);

    assert.ok(
      badRes.violations.some((v) => v.gate === "floor_banding"),
      `Expected floor_banding violation, got B_max=${badRes.summary.maxFloorBandingMaxD2}`,
    );
    assert.ok(
      !goodRes.violations.some((v) => v.gate === "floor_banding"),
      `Expected dithered frame to pass floor_banding, got B_max=${goodRes.summary.maxFloorBandingMaxD2}`,
    );
    assert.ok(
      goodRes.summary.maxFloorBandingMaxD2 < badRes.summary.maxFloorBandingMaxD2 * 0.5,
      `Expected >2x banding improvement (${badRes.summary.maxFloorBandingMaxD2} -> ${goodRes.summary.maxFloorBandingMaxD2})`,
    );
  });

  it("fails unmarked_motion_spike on large inter-frame jump and passes when transition is declared", () => {
    const f0 = makeGoodSample("motion-0", { frame: 0, ms: 0, pngOpts: { dithered: true } });
    // Frame 1 jumps drastically in luminance
    const f1Path = writeSyntheticPng("motion-1", { solidLuma: 210 });
    const f1 = makeGoodSample("motion-1", {
      frame: 1,
      ms: 17,
      pngPath: f1Path,
      domReport: {
        beatId: 1,
        frame: 1,
        checkedOverflowNodes: 3,
        checkedSafeZoneNodes: 2,
        checkedSiblingPairs: 0,
        captionBoxes: [],
        notificationRect: null,
        stageRoiRect: null,
        violations: [],
      },
    });

    const failRes = evaluateAllCriticGates([f0, f1], baseTimeline());
    assert.ok(failRes.violations.some((v) => v.gate === "unmarked_motion_spike"));

    const passRes = evaluateAllCriticGates([f0, f1], baseTimeline(17));
    assert.ok(!passRes.violations.some((v) => v.gate === "unmarked_motion_spike"));
  });
});
