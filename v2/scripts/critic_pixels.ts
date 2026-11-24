import fs from "node:fs";
import { PNG } from "pngjs";
import type { Timeline } from "../schema/timeline";
import type { GeometryTelemetry, Rect2D } from "../src/components/MacBookStage3D";
import type { AuditReport, RectBox } from "../src/components/SafeZoneAuditor";

export type SampledFrameArtifact = {
  frame: number;
  ms: number;
  beatId: number;
  cameraMode: string;
  pngPath: string;
  domReport: AuditReport;
  geomReport: GeometryTelemetry;
};

export type CriticGateViolation = {
  layer: "geometry" | "layout" | "pixel";
  gate: string;
  frame: number;
  beatId: number;
  detail: string;
};

export type PixelMetricsSummary = {
  frame0LumaVariance: number;
  frame0CaptionOpacity: number;
  minCaptionContrast: number;
  maxFloorBandingRunPx: number;
  maxFloorSeamEdge: number;
  maxMotionMadPerFrame: number;
  unmarkedMotionSpikes: number;
};

export const CRITIC_THRESHOLDS = {
  frame0MinLumaVariance: 120.0,
  frame0MinCaptionOpacity: 0.85,
  wcagMinContrast: 4.5,
  screenFocusMinWidthRatio: 0.78,
  screenFocusMinTextPx: 28.0,
  maxFloorBandingRunPx: 32,
  maxFloorSeamEdge: 1.2,
  motionBudgetPerFrame: 0.008,
};

function srgbChannelToLinear(c8: number): number {
  const c = c8 / 255;
  return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function relativeLuminance(r: number, g: number, b: number): number {
  return (
    0.2126 * srgbChannelToLinear(r) +
    0.7152 * srgbChannelToLinear(g) +
    0.0722 * srgbChannelToLinear(b)
  );
}

function contrastRatio(l1: number, l2: number): number {
  const hi = Math.max(l1, l2);
  const lo = Math.min(l1, l2);
  return (hi + 0.05) / (lo + 0.05);
}

function parseRgbCss(cssColor: string): [number, number, number] | null {
  const m = cssColor.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (!m) return null;
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

function computeLumaBuffer(png: PNG): Float32Array {
  const n = png.width * png.height;
  const luma = new Float32Array(n);
  const d = png.data;
  for (let i = 0; i < n; i++) {
    const o = i * 4;
    luma[i] = 0.2126 * d[o] + 0.7152 * d[o + 1] + 0.0722 * d[o + 2];
  }
  return luma;
}

function lumaVariance(luma: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < luma.length; i++) sum += luma[i];
  const mean = sum / luma.length;
  let sq = 0;
  for (let i = 0; i < luma.length; i++) {
    const diff = luma[i] - mean;
    sq += diff * diff;
  }
  return sq / luma.length;
}

function rectsIntersect(a: RectBox, b: Rect2D): boolean {
  return !(a.right <= b.left || a.left >= b.right || a.bottom <= b.top || a.top >= b.bottom);
}

function sampleCaptionContrast(
  png: PNG,
  luma: Float32Array,
  box: { left: number; top: number; right: number; bottom: number; spanColors: string[] },
): { minContrast: number; detail: string } {
  const x0 = Math.max(0, Math.floor(box.left));
  const x1 = Math.min(png.width - 1, Math.ceil(box.right));
  const y0 = Math.max(0, Math.floor(box.top));
  const y1 = Math.min(png.height - 1, Math.ceil(box.bottom));

  // Sample background luminance from the bottom-25% percentile of pixels inside the caption box
  const bgSamples: number[] = [];
  const fgSamples: number[] = [];
  for (let y = y0; y <= y1; y += 2) {
    for (let x = x0; x <= x1; x += 2) {
      const idx = y * png.width + x;
      const o = idx * 4;
      const lum = relativeLuminance(png.data[o], png.data[o + 1], png.data[o + 2]);
      bgSamples.push(lum);
      fgSamples.push(lum);
    }
  }
  if (bgSamples.length === 0) {
    return { minContrast: 21, detail: "empty box" };
  }
  bgSamples.sort((a, b) => a - b);
  fgSamples.sort((a, b) => a - b);
  const bgLum = bgSamples[Math.floor(bgSamples.length * 0.15)];
  const renderedFgLum = fgSamples[Math.floor(fgSamples.length * 0.98)];

  let minContrast = contrastRatio(renderedFgLum, bgLum);
  let worstColor = "rendered-p98";

  for (const css of box.spanColors) {
    const rgb = parseRgbCss(css);
    if (!rgb) continue;
    const fgLum = relativeLuminance(rgb[0], rgb[1], rgb[2]);
    const cr = contrastRatio(fgLum, bgLum);
    if (cr < minContrast) {
      minContrast = cr;
      worstColor = css;
    }
  }

  // Also ensure luma buffer stays referenced
  if (luma.length === 0) minContrast = 0;

  return {
    minContrast,
    detail: `minContrast=${minContrast.toFixed(2)} (worst=${worstColor}, bgLum=${bgLum.toFixed(4)})`,
  };
}

function measureFloorBandingAndSeam(
  luma: Float32Array,
  width: number,
  height: number,
  deviceRect: Rect2D,
  notificationRect: RectBox | null,
): { maxBandRunPx: number; maxSeamEdge: number; seamY: number } {
  const isOccluded = (x: number, y: number): boolean => {
    if (
      x >= deviceRect.left - 8 &&
      x <= deviceRect.right + 8 &&
      y >= deviceRect.top - 8 &&
      y <= deviceRect.bottom + 8
    ) {
      return true;
    }
    if (
      notificationRect &&
      x >= notificationRect.left - 8 &&
      x <= notificationRect.right + 8 &&
      y >= notificationRect.top - 8 &&
      y <= notificationRect.bottom + 8
    ) {
      return true;
    }
    return false;
  };

  // 1. Banding run-length on vertical backdrop/floor columns outside device/card
  let maxBandRunPx = 0;
  const yStartBand = 1480;
  const yEndBand = Math.min(height - 20, 1890);
  for (let x = 80; x <= width - 80; x += 24) {
    let currentRun = 0;
    let sawGradientStep = false;
    let prevQ = Math.round(luma[yStartBand * width + x]);
    for (let y = yStartBand + 1; y <= yEndBand; y++) {
      if (isOccluded(x, y)) {
        currentRun = 0;
        sawGradientStep = false;
        prevQ = Math.round(luma[y * width + x]);
        continue;
      }
      const q = Math.round(luma[y * width + x]);
      const diff = Math.abs(q - prevQ);
      if (diff === 0) {
        currentRun++;
      } else if (diff <= 3) {
        if (sawGradientStep && currentRun > maxBandRunPx) {
          maxBandRunPx = currentRun;
        }
        sawGradientStep = true;
        currentRun = 1;
      } else {
        sawGradientStep = false;
        currentRun = 0;
      }
      prevQ = q;
    }
  }

  // 2. Floor seam horizontal edge response across y in [700..1780]
  let maxSeamEdge = 0;
  let seamY = -1;
  for (let y = 700; y <= Math.min(height - 4, 1780); y++) {
    let sumEdge = 0;
    let count = 0;
    for (let x = 20; x <= width - 20; x += 4) {
      if (isOccluded(x, y) || isOccluded(x, y - 1) || isOccluded(x, y + 1)) {
        continue;
      }
      const edge = Math.abs(luma[(y + 1) * width + x] - luma[(y - 1) * width + x]);
      sumEdge += edge;
      count++;
    }
    if (count >= 12) {
      const meanEdge = sumEdge / count;
      if (meanEdge > maxSeamEdge) {
        maxSeamEdge = meanEdge;
        seamY = y;
      }
    }
  }

  return { maxBandRunPx, maxSeamEdge, seamY };
}

export function evaluateAllCriticGates(
  samples: SampledFrameArtifact[],
  timeline: Timeline,
): { violations: CriticGateViolation[]; summary: PixelMetricsSummary } {
  const violations: CriticGateViolation[] = [];

  let frame0LumaVariance = 0;
  let frame0CaptionOpacity = 0;
  let minCaptionContrast = 21;
  let maxFloorBandingRunPx = 0;
  let maxFloorSeamEdge = 0;
  let maxMotionMadPerFrame = 0;
  let unmarkedMotionSpikes = 0;

  let prevLuma: Float32Array | null = null;
  let prevSample: SampledFrameArtifact | null = null;

  // Declared transitions (future schema field; empty in current timeline)
  const declaredTransitions: Array<{ at_ms?: number }> =
    (timeline as unknown as { transitions?: Array<{ at_ms?: number }> }).transitions ?? [];

  for (const sample of samples) {
    const { frame, ms, beatId, cameraMode, pngPath, domReport, geomReport } = sample;

    // Layer 1a: DOM overflow & safe-zone
    for (const v of domReport.violations) {
      violations.push({
        layer: "layout",
        gate: v.kind,
        frame,
        beatId,
        detail: `${v.detail} (${v.text})`,
      });
    }

    // Layer 1b: Geometry Box3 edge-clipping gate
    if (geomReport.outOfFrameCorners > 0) {
      violations.push({
        layer: "geometry",
        gate: "device_edge_clipping",
        frame,
        beatId,
        detail: `${geomReport.outOfFrameCorners}/8 Box3 corners outside [16..1064]x[16..1904], deviceRect=[${Math.round(geomReport.deviceRect.left)},${Math.round(geomReport.deviceRect.top)},${Math.round(geomReport.deviceRect.right)},${Math.round(geomReport.deviceRect.bottom)}]`,
      });
    }

    // Layer 1c: Screen-focus size & effective text height gate
    if (cameraMode === "SCREEN_FOCUS") {
      if (geomReport.screenWidthRatio < CRITIC_THRESHOLDS.screenFocusMinWidthRatio) {
        violations.push({
          layer: "geometry",
          gate: "screen_focus_width",
          frame,
          beatId,
          detail: `projected screen width ${(geomReport.screenWidthRatio * 100).toFixed(1)}% < 78.0%`,
        });
      }
      if (geomReport.effectiveTextHeightPx < CRITIC_THRESHOLDS.screenFocusMinTextPx) {
        violations.push({
          layer: "geometry",
          gate: "screen_text_size",
          frame,
          beatId,
          detail: `effective terminal text height ${geomReport.effectiveTextHeightPx.toFixed(1)}px < 28.0px`,
        });
      }
    }

    // Layer 1d: Notification card vs device Box3 rect intersection
    if (domReport.notificationRect && rectsIntersect(domReport.notificationRect, geomReport.deviceRect)) {
      violations.push({
        layer: "layout",
        gate: "card_device_overlap",
        frame,
        beatId,
        detail: `notificationCard [${Math.round(domReport.notificationRect.left)},${Math.round(domReport.notificationRect.top)},${Math.round(domReport.notificationRect.right)},${Math.round(domReport.notificationRect.bottom)}] intersects deviceRect [${Math.round(geomReport.deviceRect.left)},${Math.round(geomReport.deviceRect.top)},${Math.round(geomReport.deviceRect.right)},${Math.round(geomReport.deviceRect.bottom)}]`,
      });
    }

    // Layer 2: Pixel gate from rendered PNG
    const png = PNG.sync.read(fs.readFileSync(pngPath));
    const luma = computeLumaBuffer(png);

    if (frame === 0) {
      frame0LumaVariance = lumaVariance(luma);
      const topCaption = domReport.captionBoxes[0];
      frame0CaptionOpacity = topCaption ? topCaption.opacity : 0;

      if (frame0LumaVariance < CRITIC_THRESHOLDS.frame0MinLumaVariance) {
        violations.push({
          layer: "pixel",
          gate: "frame0_luma_variance",
          frame,
          beatId,
          detail: `luma variance ${frame0LumaVariance.toFixed(1)} < ${CRITIC_THRESHOLDS.frame0MinLumaVariance}`,
        });
      }
      if (
        !topCaption ||
        topCaption.opacity < CRITIC_THRESHOLDS.frame0MinCaptionOpacity ||
        topCaption.text.length === 0
      ) {
        violations.push({
          layer: "pixel",
          gate: "frame0_hook_missing",
          frame,
          beatId,
          detail: `frame 0 hook caption opacity=${frame0CaptionOpacity.toFixed(2)} (< ${CRITIC_THRESHOLDS.frame0MinCaptionOpacity})`,
        });
      }
    }

    // Caption WCAG >= 4.5 contrast check
    for (const cbox of domReport.captionBoxes) {
      if (cbox.opacity < 0.25) continue;
      const cr = sampleCaptionContrast(png, luma, cbox);
      if (cr.minContrast < minCaptionContrast) {
        minCaptionContrast = cr.minContrast;
      }
      if (cr.minContrast < CRITIC_THRESHOLDS.wcagMinContrast) {
        violations.push({
          layer: "pixel",
          gate: "caption_wcag_contrast",
          frame,
          beatId,
          detail: `${cr.detail} < ${CRITIC_THRESHOLDS.wcagMinContrast}`,
        });
      }
    }

    // Floor banding & seam detection
    const { maxBandRunPx, maxSeamEdge, seamY } = measureFloorBandingAndSeam(
      luma,
      png.width,
      png.height,
      geomReport.deviceRect,
      domReport.notificationRect,
    );
    if (maxBandRunPx > maxFloorBandingRunPx) maxFloorBandingRunPx = maxBandRunPx;
    if (maxSeamEdge > maxFloorSeamEdge) maxFloorSeamEdge = maxSeamEdge;

    if (maxBandRunPx > CRITIC_THRESHOLDS.maxFloorBandingRunPx) {
      violations.push({
        layer: "pixel",
        gate: "floor_banding",
        frame,
        beatId,
        detail: `max quantized gradient run ${maxBandRunPx}px > ${CRITIC_THRESHOLDS.maxFloorBandingRunPx}px`,
      });
    }
    if (maxSeamEdge > CRITIC_THRESHOLDS.maxFloorSeamEdge) {
      violations.push({
        layer: "pixel",
        gate: "floor_seam",
        frame,
        beatId,
        detail: `horizontal floor seam edge ${maxSeamEdge.toFixed(2)} at y=${seamY} > ${CRITIC_THRESHOLDS.maxFloorSeamEdge}`,
      });
    }

    // Motion budget & unmarked transition spike check
    if (prevLuma && prevSample) {
      const df = Math.max(1, frame - prevSample.frame);
      let absDiff = 0;
      for (let i = 0; i < luma.length; i++) {
        absDiff += Math.abs(luma[i] - prevLuma[i]);
      }
      const madPerFrame = absDiff / (luma.length * 255 * df);
      if (madPerFrame > maxMotionMadPerFrame) {
        maxMotionMadPerFrame = madPerFrame;
      }
      if (madPerFrame > CRITIC_THRESHOLDS.motionBudgetPerFrame) {
        const hasDeclaredTransition = declaredTransitions.some(
          (tr) => typeof tr.at_ms === "number" && Math.abs(tr.at_ms - ms) <= 150,
        );
        if (!hasDeclaredTransition) {
          unmarkedMotionSpikes++;
          violations.push({
            layer: "pixel",
            gate: "unmarked_motion_spike",
            frame,
            beatId,
            detail: `delta ${madPerFrame.toFixed(4)}/frame (${prevSample.frame}->${frame}) > budget ${CRITIC_THRESHOLDS.motionBudgetPerFrame} with no declared transition`,
          });
        }
      }
    }

    prevLuma = luma;
    prevSample = sample;
  }

  return {
    violations,
    summary: {
      frame0LumaVariance,
      frame0CaptionOpacity,
      minCaptionContrast,
      maxFloorBandingRunPx,
      maxFloorSeamEdge,
      maxMotionMadPerFrame,
      unmarkedMotionSpikes,
    },
  };
}
