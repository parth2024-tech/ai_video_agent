import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { parseEditingSkill } from "../src/skills/skillSchema";
import {
  clampStageMotionState,
  evaluateSkillMotion,
  parseEasingFunction,
  resolveAudioSchedule,
  resolveSfxAssetFilename,
} from "../src/skills/skillMotionMath";
import { loadEditingSkillFile, loadSkillRegistry } from "../src/skills/skillRegistry";

const makeSkillFixture = (overrides: Record<string, unknown> = {}) =>
  parseEditingSkill({
    schema_version: "editing-skill-v1",
    skill_id: "compound_zoom_test",
    name: "Compound Smooth Zoom In And Out",
    category: "camera_move",
    source_url: "https://example.com/tutorial",
    source_nle: "premiere",
    narrative_intent: ["emphasize_metric", "focus_ui"],
    trigger_condition: "Zoom into focal panel, hold, then return cleanly",
    anti_patterns: ["Linear robotic pan"],
    transforms: [
      {
        property: "scale",
        from_val: 1.0,
        to_val: 2.0,
        delay_ms: 0,
        duration_ms: 500,
        easing: "cubic-bezier(0.16, 1, 0.3, 1)",
      },
      {
        property: "scale",
        from_val: 2.0,
        to_val: 1.0,
        delay_ms: 1500,
        duration_ms: 500,
        easing: "cubic-bezier(0.16, 1, 0.3, 1)",
      },
    ],
    hold_ms: 1000,
    audio_cues: [
      { sfx_type: "whoosh", offset_ms: -60, gain_db: -14 },
      { sfx_type: "pop", offset_ms: 140, gain_db: -6 },
      { sfx_type: "none", offset_ms: 0, gain_db: -14 },
    ],
    after_window_sec: [10, 14],
    compiler_target: "remotion_interpolate",
    implementation_notes: "Compound zoom in -> hold -> zoom out fixture.",
    ...overrides,
  });

test("parseEasingFunction distinguishes linear from non-linear cubic-bezier", () => {
  const linearFn = parseEasingFunction("linear");
  const easeOutFn = parseEasingFunction("cubic-bezier(0.16, 1, 0.3, 1)");

  assert.ok(Math.abs(linearFn(0.5) - 0.5) < 1e-6);
  assert.ok(easeOutFn(0.5) > 0.7, `expected fast start easeOut(0.5) > 0.7, got ${easeOutFn(0.5)}`);
  assert.ok(Math.abs(easeOutFn(0) - 0) < 1e-6);
  assert.ok(Math.abs(easeOutFn(1) - 1) < 1e-6);
});

test("evaluateSkillMotion executes compound multi-phase delay_ms zoom in -> hold -> zoom out", () => {
  const skill = makeSkillFixture();
  const fps = 30;
  const triggerFrame = 15; // 0.5s

  // Before trigger
  const preTrigger = evaluateSkillMotion(skill, 10, fps, triggerFrame);
  assert.equal(preTrigger.scale, 1.0);

  // Mid zoom-in (trigger + ~8 frames ~ 267ms): cubic-bezier(0.16,1,0.3,1) must be well above 1.5
  const midZoomIn = evaluateSkillMotion(skill, triggerFrame + 8, fps, triggerFrame);
  assert.ok(
    midZoomIn.scale > 1.65 && midZoomIn.scale < 2.0,
    `expected mid zoom-in scale in (1.65, 2.0), got ${midZoomIn.scale}`,
  );

  // Hold phase (500ms..1500ms after trigger -> frames 30..60)
  const holdMid = evaluateSkillMotion(skill, triggerFrame + 30, fps, triggerFrame);
  assert.equal(holdMid.scale, 2.0);

  // Mid zoom-out (1500ms + ~267ms -> trigger + 45 + 8 = frame 68)
  const midZoomOut = evaluateSkillMotion(skill, triggerFrame + 53, fps, triggerFrame);
  assert.ok(
    midZoomOut.scale > 1.0 && midZoomOut.scale < 1.35,
    `expected mid zoom-out scale in (1.0, 1.35), got ${midZoomOut.scale}`,
  );

  // End state (after 2000ms -> trigger + 60 = frame 75)
  const settled = evaluateSkillMotion(skill, triggerFrame + 70, fps, triggerFrame);
  assert.equal(settled.scale, 1.0);
});

test("evaluateSkillMotion handles spring easing and Premiere 0..100 opacity normalization", () => {
  const skill = makeSkillFixture({
    transforms: [
      {
        property: "y",
        from_val: 120,
        to_val: 0,
        delay_ms: 0,
        duration_ms: 400,
        easing: "spring",
      },
      {
        property: "opacity",
        from_val: 0,
        to_val: 100,
        delay_ms: 0,
        duration_ms: 300,
        easing: "linear",
      },
    ],
  });

  const mid = evaluateSkillMotion(skill, 15 + 6, 30, 15);
  assert.ok(mid.y < 120 && mid.y >= -15, `expected spring motion toward 0, got y=${mid.y}`);
  const end = evaluateSkillMotion(skill, 15 + 30, 30, 15);
  assert.ok(Math.abs(end.y) < 1, `expected settled spring near 0, got y=${end.y}`);
  assert.equal(end.opacity, 1);
});

test("resolveAudioSchedule maps offset_ms, gain_db, and SFX filenames deterministically", () => {
  const skill = makeSkillFixture();
  const cues = resolveAudioSchedule(skill, 30, 15);

  assert.equal(cues.length, 2); // 'none' cue filtered out
  assert.equal(cues[0].sfx_type, "whoosh");
  assert.equal(cues[0].rawFromFrame, 13); // 15 + round(-0.06 * 30) = 15 - 2 = 13
  assert.equal(cues[0].fromFrame, 13);
  assert.ok(Math.abs(cues[0].volumeLinear - Math.pow(10, -14 / 20)) < 1e-6);
  assert.equal(resolveSfxAssetFilename(cues[0].sfx_type), "whoosh_01.wav");

  assert.equal(cues[1].sfx_type, "pop");
  assert.equal(cues[1].rawFromFrame, 19); // 15 + round(0.14 * 30) = 19
  assert.ok(Math.abs(cues[1].volumeLinear - Math.pow(10, -6 / 20)) < 1e-6);
  assert.equal(resolveSfxAssetFilename(cues[1].sfx_type), "ui_pop_01.wav");

  // Clamping at triggerFrame=0 with negative offset_ms preserves rawFromFrame for logging and clamps fromFrame to 0
  const earlyCues = resolveAudioSchedule(skill, 30, 0);
  assert.equal(earlyCues[0].rawFromFrame, -2);
  assert.equal(earlyCues[0].fromFrame, 0);
});

test("loadSkillRegistry loads compiled skill directories from v2/skills", () => {
  const skillsRoot = path.resolve(process.cwd(), "skills");
  const single = loadEditingSkillFile(path.join(skillsRoot, "punch_in_zoom_v1", "skill.json"));
  assert.equal(single.skill_id, "punch_in_zoom_v1");

  const registry = loadSkillRegistry(skillsRoot);
  assert.ok("punch_in_zoom_v1" in registry);
  assert.ok(registry.punch_in_zoom_v1.transforms.length >= 1);
});

test("evaluateSkillMotion normalizes NLE absolute canvas center coordinates (>=480px) to relative deltas", () => {
  const nleSkill = makeSkillFixture({
    transforms: [
      {
        property: "x",
        from_val: 1920,
        to_val: 1670,
        delay_ms: 0,
        duration_ms: 300,
        easing: "linear",
      },
      {
        property: "x",
        from_val: 1670,
        to_val: 1920,
        delay_ms: 1500,
        duration_ms: 300,
        easing: "linear",
      },
      {
        property: "y",
        from_val: 1080,
        to_val: 930,
        delay_ms: 0,
        duration_ms: 300,
        easing: "linear",
      },
    ],
  });
  const start = evaluateSkillMotion(nleSkill, 15, 30, 15);
  assert.equal(start.x, 0);
  assert.equal(start.y, 0);

  const midHold = evaluateSkillMotion(nleSkill, 30, 30, 15);
  assert.equal(midHold.x, -250);
  assert.equal(midHold.y, -150);

  const returned = evaluateSkillMotion(nleSkill, 80, 30, 15);
  assert.equal(returned.x, 0);
});

test("resolveAudioSchedule suppresses whoosh/hit cues within +/-200ms of existing transition SFX", () => {
  const skill = makeSkillFixture({
    audio_cues: [
      { sfx_type: "whoosh", offset_ms: -60, gain_db: -14 },
      { sfx_type: "hit", offset_ms: 180, gain_db: -12 },
      { sfx_type: "pop", offset_ms: 140, gain_db: -6 },
    ],
  });
  // Beat already has transition SFX at offset 0ms -> both whoosh (-60ms) and hit (+180ms) sit within +-200ms
  const deduped = resolveAudioSchedule(skill, 30, 15, [0]);
  assert.equal(deduped.length, 1);
  assert.equal(deduped[0].sfx_type, "pop");
});

test("clampStageMotionState enforces >= 0.85 scale floor, +/-64px X, and asymmetric y in [-16, +64]", () => {
  const shrunk = clampStageMotionState({
    scale: 0.5,
    x: 360,
    y: -360,
    rotation: 0,
    opacity: 1,
    blur_px: 0,
    crop_y: 0,
  });
  assert.equal(shrunk.scale, 0.85);
  assert.equal(shrunk.x, 64);
  assert.equal(shrunk.y, -16);

  const zoomed = clampStageMotionState({
    scale: 2.5,
    x: -120,
    y: 120,
    rotation: 0,
    opacity: 1,
    blur_px: 0,
    crop_y: 0,
  });
  assert.equal(zoomed.scale, 1.25);
  assert.equal(zoomed.x, -64);
  assert.equal(zoomed.y, 64);
});
