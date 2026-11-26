import assert from "node:assert/strict";
import test from "node:test";
import { buildCaptionBursts, selectActiveBurst } from "../src/components/captionChunks";
import {
  checkHorizontalEntranceBounds,
  evaluateVerticalCanvasFill,
} from "../scripts/validate_safe_zone";

test("buildCaptionBursts slices long beat copy into synchronized 2-4 word bursts", () => {
  const display = "Paisa Kit tracks daily UPI spending while keeping tax terms simple.";
  const words = display.split(" ").map((word, idx) => ({
    word,
    beat_id: 1,
    start_ms: 200 + idx * 240,
    end_ms: 410 + idx * 240,
    emphasis: idx === 4,
  }));

  const bursts = buildCaptionBursts(display, words, 0, 3200);
  assert.ok(bursts.length >= 3, `Expected >=3 caption bursts, got ${bursts.length}`);
  for (const b of bursts) {
    assert.ok(
      b.words.length >= 2 && b.words.length <= 4,
      `Burst '${b.text}' must stay 2..4 words (got ${b.words.length})`,
    );
  }
  // Frame 0 returns opening burst cleanly so Beat 1 hook is never invisible at t=0
  assert.equal(selectActiveBurst(bursts, 0)?.index, 0);
  // Advancing time shifts to later bursts
  assert.ok((selectActiveBurst(bursts, bursts[bursts.length - 1].start_ms + 20)?.index ?? 0) >= 2);
});

test("Gate 1 evaluateVerticalCanvasFill rejects squat 16:9 box and accepts 60% vertical stage", () => {
  const squatFail = evaluateVerticalCanvasFill(
    { left: 54, top: 680, right: 1026, bottom: 1120, width: 972, height: 440 },
    [{ bottom: 320 }],
    1920,
  );
  assert.ok(
    squatFail.violations.some((v) => v.includes("vertical_fill")),
    "Expected squat 440px stage to fail vertical_fill >= 52%",
  );
  assert.ok(
    squatFail.violations.some((v) => v.includes("vertical_gap")),
    "Expected 360px gap below caption to fail vertical_gap <= 14%",
  );

  const verticalPass = evaluateVerticalCanvasFill(
    { left: 54, top: 380, right: 1026, bottom: 1520, width: 972, height: 1140 },
    [{ bottom: 310 }],
    1920,
  );
  assert.equal(verticalPass.violations.length, 0);
  assert.ok(verticalPass.fillRatio >= 0.59);
});

test("Gate 3 checkHorizontalEntranceBounds blocks horizontal entrance clipping", () => {
  assert.ok(checkHorizontalEntranceBounds({ left: -24, right: 940 }) !== null);
  assert.ok(checkHorizontalEntranceBounds({ left: 100, right: 1068 }) !== null);
  assert.equal(checkHorizontalEntranceBounds({ left: 54, right: 1026 }), null);
});
