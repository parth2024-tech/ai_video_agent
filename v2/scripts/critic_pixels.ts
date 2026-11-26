import fs from "node:fs";
import { PNG } from "pngjs";
import type { Timeline } from "../schema/timeline";
import type { GeometryTelemetry, Rect2D } from "../src/components/MacBookStage3D";
import type { AuditReport, CaptionBoxTelemetry, RectBox } from "../src/components/SafeZoneAuditor";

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
  minActiveCaptionContrast: number;
  minInactiveCaptionContrast: number;
  maxFloorBandingMaxD2: number;
  maxFloorSeamEdge: number;
  maxMotionMadPerFrame: number;
  unmarkedMotionSpikes: number;
};

export const CRITIC_THRESHOLDS = {
  frame0MinLumaVariance: 120.0,
  frame0MinCaptionOpacity: 0.85,
  wcagActiveMinContrast: 4.5,
  wcagInactiveMinContrast: 3.0,
  screenFocusMinWidthRatio: 0.78,
  screenFocusMinTextPx: 28.0,
  bandingStripWidthPx: 32,
  maxFloorBandingMaxD2: 0.14,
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
  box: CaptionBoxTelemetry,
): {
  minActiveContrast: number;
  minInactiveContrast: number | null;
  activeDetail: string;
  inactiveDetail: string | null;
} {
  const x0 = Math.max(0, Math.floor(box.left));
  const x1 = Math.min(png.width - 1, Math.ceil(box.right));
  const y0 = Math.max(0, Math.floor(box.top));
  const y1 = Math.min(png.height - 1, Math.ceil(box.bottom));

  const lumSamples: number[] = [];
  for (let y = y0; y <= y1; y += 2) {
    for (let x = x0; x <= x1; x += 2) {
      const o = (y * png.width + x) * 4;
      lumSamples.push(relativeLuminance(png.data[o], png.data[o + 1], png.data[o + 2]));
    }
  }
  if (lumSamples.length === 0) {
    return {
      minActiveContrast: 21,
      minInactiveContrast: null,
      activeDetail: "empty box",
      inactiveDetail: null,
    };
  }
  lumSamples.sort((a, b) => a - b);
  // Estimate backdrop luminance via median (handles both dark studios and light/warm_paper canvases cleanly)
  const medianLum = lumSamples[Math.floor(lumSamples.length * 0.5)];
  const isLightBackdrop = medianLum > 0.45;
  const bgLum = isLightBackdrop
    ? lumSamples[Math.floor(lumSamples.length * 0.85)]
    : lumSamples[Math.floor(lumSamples.length * 0.15)];
  const renderedFgLum = isLightBackdrop
    ? lumSamples[Math.floor(lumSamples.length * 0.02)]
    : lumSamples[Math.floor(lumSamples.length * 0.98)];

  let minActiveContrast = contrastRatio(renderedFgLum, bgLum);
  let worstActive = "rendered-p98";
  for (const css of box.activeColors) {
    const rgb = parseRgbCss(css);
    if (!rgb) continue;
    const fgLum = relativeLuminance(rgb[0], rgb[1], rgb[2]);
    // Account for container opacity by compositing declared active text color over bgLum
    const effectiveLum = box.opacity * fgLum + (1 - box.opacity) * bgLum;
    const cr = contrastRatio(effectiveLum, bgLum);
    if (cr < minActiveContrast) {
      minActiveContrast = cr;
      worstActive = `${css}@opacity=${box.opacity.toFixed(2)}`;
    }
  }

  let minInactiveContrast: number | null = null;
  let worstInactive = "";
  for (const css of box.inactiveColors) {
    const rgb = parseRgbCss(css);
    if (!rgb) continue;
    const fgLum = relativeLuminance(rgb[0], rgb[1], rgb[2]);
    const effectiveLum = box.opacity * fgLum + (1 - box.opacity) * bgLum;
    const cr = contrastRatio(effectiveLum, bgLum);
    if (minInactiveContrast === null || cr < minInactiveContrast) {
      minInactiveContrast = cr;
      worstInactive = `${css}@opacity=${box.opacity.toFixed(2)}`;
    }
  }

  return {
    minActiveContrast,
    minInactiveContrast,
    activeDetail: `activeContrast=${minActiveContrast.toFixed(2)} (worst=${worstActive}, bgLum=${bgLum.toFixed(4)})`,
    inactiveDetail:
      minInactiveContrast !== null
        ? `inactiveContrast=${minInactiveContrast.toFixed(2)} (worst=${worstInactive}, bgLum=${bgLum.toFixed(4)})`
        : null,
  };
}

/**
 * Low-pass row banding & floor-seam detector.
 *
 * Banding definition (ADR-0003):
 *   1. Partition unoccluded floor/backdrop rows (y in [1480..1890]) into 32px horizontal strips.
 *   2. Compute strip row means Y_bar(y).
 *   3. Apply a 3-tap vertical binomial filter [0.25, 0.5, 0.25] -> Y_tilde(y).
 *   4. Compute B_max = max |Y_tilde(y+1) - 2*Y_tilde(y) + Y_tilde(y-1)|.
 *      Undithered 8-bit staircase contours peak around 0.21-0.25; shader blue-noise drops <= 0.08.
 */
export function measureFloorBandingAndSeam(
  luma: Float32Array,
  width: number,
  height: number,
  deviceRect: Rect2D,
  notificationRect: RectBox | null,
): { bandingMaxD2: number; maxSeamEdge: number; seamY: number } {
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

  // 1. Low-pass row banding B_max over 32px-wide horizontal strips in floor region
  const bw = CRITIC_THRESHOLDS.bandingStripWidthPx;
  const xMin = 60;
  const xMax = width - 60;
  const yMin = 1480;
  const yMax = Math.min(height - 20, 1890);

  let bandingMaxD2 = 0;
  for (let xStart = xMin; xStart + bw <= xMax; xStart += bw) {
    // Gather consecutive unoccluded row means inside this 32px strip
    let runMeans: number[] = [];
    const flushRun = () => {
      if (runMeans.length >= 5) {
        const sm: number[] = [];
        for (let i = 1; i < runMeans.length - 1; i++) {
          sm.push(0.25 * runMeans[i - 1] + 0.5 * runMeans[i] + 0.25 * runMeans[i + 1]);
        }
        for (let i = 1; i < sm.length - 1; i++) {
          const d2 = Math.abs(sm[i + 1] - 2 * sm[i] + sm[i - 1]);
          if (d2 > bandingMaxD2) bandingMaxD2 = d2;
        }
      }
      runMeans = [];
    };

    for (let y = yMin; y <= yMax; y++) {
      let occluded = false;
      let sum = 0;
      for (let x = xStart; x < xStart + bw; x++) {
        if (isOccluded(x, y)) {
          occluded = true;
          break;
        }
        sum += luma[y * width + x];
      }
      if (occluded) {
        flushRun();
      } else {
        runMeans.push(sum / bw);
      }
    }
    flushRun();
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

  return { bandingMaxD2, maxSeamEdge, seamY };
}

export function evaluateAllCriticGates(
  samples: SampledFrameArtifact[],
  timeline: Timeline,
): { violations: CriticGateViolation[]; summary: PixelMetricsSummary } {
  const violations: CriticGateViolation[] = [];

  let frame0LumaVariance = 0;
  let frame0CaptionOpacity = 0;
  let minActiveCaptionContrast = 21;
  let minInactiveCaptionContrast = 21;
  let maxFloorBandingMaxD2 = 0;
  let maxFloorSeamEdge = 0;
  let maxMotionMadPerFrame = 0;
  let unmarkedMotionSpikes = 0;

  let prevLuma: Float32Array | null = null;
  let prevSample: SampledFrameArtifact | null = null;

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

    // Per-state Caption WCAG contrast checks (active >= 4.5, inactive >= 3.0)
    for (const cbox of domReport.captionBoxes) {
      if (cbox.opacity < 0.05) continue;
      const cr = sampleCaptionContrast(png, cbox);
      if (cr.minActiveContrast < minActiveCaptionContrast) {
        minActiveCaptionContrast = cr.minActiveContrast;
      }
      if (cr.minActiveContrast < CRITIC_THRESHOLDS.wcagActiveMinContrast) {
        violations.push({
          layer: "pixel",
          gate: "caption_wcag_contrast_active",
          frame,
          beatId,
          detail: `${cr.activeDetail} < ${CRITIC_THRESHOLDS.wcagActiveMinContrast}`,
        });
      }
      if (cr.minInactiveContrast !== null) {
        if (cr.minInactiveContrast < minInactiveCaptionContrast) {
          minInactiveCaptionContrast = cr.minInactiveContrast;
        }
        if (cr.minInactiveContrast < CRITIC_THRESHOLDS.wcagInactiveMinContrast) {
          violations.push({
            layer: "pixel",
            gate: "caption_wcag_contrast_inactive",
            frame,
            beatId,
            detail: `${cr.inactiveDetail} < ${CRITIC_THRESHOLDS.wcagInactiveMinContrast}`,
          });
        }
      }
    }

    // Low-pass floor banding & seam detection
    const { bandingMaxD2, maxSeamEdge, seamY } = measureFloorBandingAndSeam(
      luma,
      png.width,
      png.height,
      geomReport.deviceRect,
      domReport.notificationRect,
    );
    if (bandingMaxD2 > maxFloorBandingMaxD2) maxFloorBandingMaxD2 = bandingMaxD2;
    if (maxSeamEdge > maxFloorSeamEdge) maxFloorSeamEdge = maxSeamEdge;

    if (bandingMaxD2 > CRITIC_THRESHOLDS.maxFloorBandingMaxD2) {
      violations.push({
        layer: "pixel",
        gate: "floor_banding",
        frame,
        beatId,
        detail: `low-pass floor banding B_max=${bandingMaxD2.toFixed(4)} > ${CRITIC_THRESHOLDS.maxFloorBandingMaxD2}`,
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
      minActiveCaptionContrast,
      minInactiveCaptionContrast,
      maxFloorBandingMaxD2,
      maxFloorSeamEdge,
      maxMotionMadPerFrame,
      unmarkedMotionSpikes,
    },
  };
}
