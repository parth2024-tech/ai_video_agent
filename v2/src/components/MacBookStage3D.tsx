import React, { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat, WordTiming } from "../../schema/timeline";
import { drawMacBookScreen } from "./screenCanvas";

type MacBookStage3DProps = {
  beat: Beat;
  beatProgress: number;
  words: WordTiming[];
  auditGeometry?: boolean;
};

export type Rect2D = {
  left: number;
  top: number;
  right: number;
  bottom: number;
  width: number;
  height: number;
};

export type GeometryTelemetry = {
  frame: number;
  beatId: number;
  cameraMode: Beat["camera_mode"];
  deviceRect: Rect2D;
  outOfFrameCorners: number;
  screenRect: Rect2D;
  screenWidthRatio: number;
  effectiveTextHeightPx: number;
};

const SCREEN_TEX_W = 1600;
const SCREEN_TEX_H = 1000;
const TERMINAL_BASE_FONT_PX = 23;
const FRAME_MARGIN_PX = 16;

function projectBoxToRect(
  points: THREE.Vector3[],
  camera: THREE.Camera,
  viewportW: number,
  viewportH: number,
): { rect: Rect2D; cornersPx: Array<{ x: number; y: number }> } {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const cornersPx: Array<{ x: number; y: number }> = [];

  for (const pt of points) {
    const ndc = pt.clone().project(camera);
    const x = (ndc.x * 0.5 + 0.5) * viewportW;
    const y = (-ndc.y * 0.5 + 0.5) * viewportH;
    cornersPx.push({ x, y });
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }

  return {
    rect: {
      left: minX,
      top: minY,
      right: maxX,
      bottom: maxY,
      width: maxX - minX,
      height: maxY - minY,
    },
    cornersPx,
  };
}

const GeometryProbe: React.FC<{
  enabled: boolean;
  frame: number;
  beatId: number;
  cameraMode: Beat["camera_mode"];
  viewportW: number;
  viewportH: number;
  laptopRef: React.RefObject<THREE.Group | null>;
  screenRef: React.RefObject<THREE.Mesh | null>;
}> = ({
  enabled,
  frame,
  beatId,
  cameraMode,
  viewportW,
  viewportH,
  laptopRef,
  screenRef,
}) => {
  const { camera, scene } = useThree();

  useEffect(() => {
    if (!enabled || !laptopRef.current || !screenRef.current) return;

    scene.updateMatrixWorld(true);
    camera.updateMatrixWorld(true);

    const box = new THREE.Box3().setFromObject(laptopRef.current);
    const corners = [
      new THREE.Vector3(box.min.x, box.min.y, box.min.z),
      new THREE.Vector3(box.min.x, box.min.y, box.max.z),
      new THREE.Vector3(box.min.x, box.max.y, box.min.z),
      new THREE.Vector3(box.min.x, box.max.y, box.max.z),
      new THREE.Vector3(box.max.x, box.min.y, box.min.z),
      new THREE.Vector3(box.max.x, box.min.y, box.max.z),
      new THREE.Vector3(box.max.x, box.max.y, box.min.z),
      new THREE.Vector3(box.max.x, box.max.y, box.max.z),
    ];

    const { rect: deviceRect, cornersPx } = projectBoxToRect(
      corners,
      camera,
      viewportW,
      viewportH,
    );
    const outOfFrameCorners = cornersPx.filter(
      (c) =>
        c.x < FRAME_MARGIN_PX ||
        c.x > viewportW - FRAME_MARGIN_PX ||
        c.y < FRAME_MARGIN_PX ||
        c.y > viewportH - FRAME_MARGIN_PX,
    ).length;

    const screenHalfW = 3.16 / 2;
    const screenHalfH = 1.94 / 2;
    const screenCorners = [
      new THREE.Vector3(-screenHalfW, -screenHalfH, 0),
      new THREE.Vector3(screenHalfW, -screenHalfH, 0),
      new THREE.Vector3(-screenHalfW, screenHalfH, 0),
      new THREE.Vector3(screenHalfW, screenHalfH, 0),
    ].map((v) => v.applyMatrix4(screenRef.current!.matrixWorld));

    const { rect: screenRect } = projectBoxToRect(
      screenCorners,
      camera,
      viewportW,
      viewportH,
    );
    const screenWidthRatio = screenRect.width / viewportW;
    const effectiveTextHeightPx =
      (TERMINAL_BASE_FONT_PX * screenRect.height) / SCREEN_TEX_H;

    const report: GeometryTelemetry = {
      frame,
      beatId,
      cameraMode,
      deviceRect,
      outOfFrameCorners,
      screenRect,
      screenWidthRatio,
      effectiveTextHeightPx,
    };
    console.log(`__GEOMETRY_AUDIT__:${JSON.stringify(report)}`);
  }, [enabled, frame, beatId, cameraMode, viewportW, viewportH, camera, scene, laptopRef, screenRef]);

  return null;
};

/**
 * GPU-accelerated React Three Fiber 3D MacBook Pro stage.
 * All camera, keyboard keyglow, and CanvasTexture updates are driven deterministically by useCurrentFrame().
 */
export const MacBookStage3D: React.FC<MacBookStage3DProps> = ({
  beat,
  beatProgress,
  words,
  auditGeometry = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const timeSec = frame / fps;
  const currentMs = timeSec * 1000;

  // Determine whether a word is currently being spoken for subtle keyboard backlight pulse
  const activeWord = words.find(
    (w) => currentMs >= w.start_ms && currentMs <= w.end_ms,
  );
  const vocalEnergy = activeWord ? (activeWord.emphasis ? 1.0 : 0.65) : 0.22;

  // Create deterministic offscreen 2D canvas + mipmapped CanvasTexture
  const { canvas, texture } = useMemo(() => {
    const c = document.createElement("canvas");
    c.width = SCREEN_TEX_W;
    c.height = SCREEN_TEX_H;
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.generateMipmaps = true;
    tex.anisotropy = 16;
    return { canvas: c, texture: tex };
  }, []);

  // Redraw screen texture deterministically on every frame
  useEffect(() => {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    drawMacBookScreen(ctx, SCREEN_TEX_W, SCREEN_TEX_H, beat, beatProgress, timeSec);
    texture.needsUpdate = true;
  }, [canvas, texture, beat, beatProgress, timeSec]);

  useEffect(() => {
    return () => {
      texture.dispose();
    };
  }, [texture]);

  // Smooth spring-driven camera orbit based on beat camera_mode
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);
  const camSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 24, stiffness: 120, mass: 1.1 },
  });

  const targetRotY =
    beat.camera_mode === "SCREEN_FOCUS"
      ? interpolate(camSpring, [0, 1], [-0.26, 0.05])
      : beat.camera_mode === "KEYBOARD_MACRO"
        ? interpolate(camSpring, [0, 1], [0.20, -0.16])
        : interpolate(camSpring, [0, 1], [-0.34, -0.18]);

  const targetCamZ =
    beat.camera_mode === "SCREEN_FOCUS"
      ? interpolate(camSpring, [0, 1], [11.2, 10.0])
      : beat.camera_mode === "WIDE_DESK"
        ? 12.2
        : interpolate(camSpring, [0, 1], [11.6, 10.8]);

  const subtleFloatY = Math.sin(timeSec * 1.4) * 0.03;
  const accentColor = useMemo(() => new THREE.Color(beat.accent_color), [beat.accent_color]);

  // Keycap grid coordinates (12 x 4)
  const keyRows = 4;
  const keyCols = 12;
  const keycapsRef = useRef<THREE.Group>(null);
  const laptopGroupRef = useRef<THREE.Group>(null);
  const screenMeshRef = useRef<THREE.Mesh>(null);

  return (
    <ThreeCanvas
      width={width}
      height={height}
      camera={{ position: [0, 2.05, targetCamZ], fov: 32 }}
      gl={{ antialias: true, alpha: true }}
    >
      {/* Studio three-point + rim lighting */}
      <ambientLight intensity={0.62} />
      <directionalLight position={[5, 7, 6]} intensity={1.7} color="#F8FAFC" />
      <directionalLight position={[-6, 4, 3]} intensity={1.1} color="#38BDF8" />
      <directionalLight position={[0, 5, -5]} intensity={1.0} color="#CBD5E1" />
      <pointLight
        position={[0, 1.4, 3.2]}
        intensity={1.3 * vocalEnergy}
        distance={8}
        color={accentColor}
      />

      {/* MacBook Pro Assembly framed below top captions */}
      <group
        position={[0, -0.95 + subtleFloatY, 0]}
        rotation={[0.08, targetRotY, 0]}
      >
        {/* Laptop Hardware Group (measured by GeometryProbe Box3) */}
        <group ref={laptopGroupRef}>
          {/* Lower aluminum unibody base */}
          <mesh position={[0, 0, 0.85]}>
            <boxGeometry args={[3.4, 0.11, 2.25]} />
            <meshStandardMaterial color="#333C4D" metalness={0.84} roughness={0.24} />
          </mesh>

        {/* Recessed dark keyboard well */}
        <mesh position={[0, 0.056, 0.56]}>
          <boxGeometry args={[2.96, 0.015, 1.18]} />
          <meshStandardMaterial color="#0A0D14" metalness={0.3} roughness={0.7} />
        </mesh>

        {/* Backlit chiclet keycaps */}
        <group ref={keycapsRef} position={[0, 0.072, 0.56]}>
          {Array.from({ length: keyRows }).map((_, r) =>
            Array.from({ length: keyCols }).map((__, c) => {
              const kx = (c - (keyCols - 1) / 2) * 0.235;
              const kz = (r - (keyRows - 1) / 2) * 0.24;
              const wave =
                0.35 +
                0.65 * Math.max(0, Math.sin(timeSec * 6.0 - c * 0.45 + r * 0.6));
              return (
                <mesh key={`${r}-${c}`} position={[kx, 0, kz]}>
                  <boxGeometry args={[0.19, 0.022, 0.19]} />
                  <meshStandardMaterial
                    color="#111622"
                    emissive={accentColor}
                    emissiveIntensity={0.28 * vocalEnergy * wave}
                    roughness={0.45}
                    metalness={0.2}
                  />
                </mesh>
              );
            }),
          )}
        </group>

        {/* Glass Force Touch trackpad */}
        <mesh position={[0, 0.058, 1.54]}>
          <boxGeometry args={[1.28, 0.012, 0.72]} />
          <meshPhysicalMaterial
            color="#151B26"
            metalness={0.35}
            roughness={0.18}
            clearcoat={0.85}
            clearcoatRoughness={0.15}
          />
        </mesh>

        {/* Hinge cylinder */}
        <mesh position={[0, 0.07, -0.25]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.045, 0.045, 2.75, 24]} />
          <meshStandardMaterial color="#0B0F17" metalness={0.9} roughness={0.25} />
        </mesh>

        {/* Display Lid Assembly */}
        <group position={[0, 0.08, -0.26]} rotation={[-0.18, 0, 0]}>
          {/* Aluminum lid backplate */}
          <mesh position={[0, 1.08, -0.025]}>
            <boxGeometry args={[3.4, 2.16, 0.055]} />
            <meshStandardMaterial color="#333C4D" metalness={0.86} roughness={0.22} />
          </mesh>

          {/* Dark glass bezel */}
          <mesh position={[0, 1.08, 0.006]}>
            <planeGeometry args={[3.32, 2.08]} />
            <meshStandardMaterial color="#05070B" roughness={0.2} metalness={0.1} />
          </mesh>

          {/* Mipmapped 1600x1000 Retina Screen */}
          <mesh ref={screenMeshRef} position={[0, 1.09, 0.012]}>
            <planeGeometry args={[3.16, 1.94]} />
            <meshBasicMaterial map={texture} toneMapped={false} />
          </mesh>

          {/* Specular Clearcoat Glass Glare Overlay */}
          <mesh position={[0, 1.09, 0.016]}>
            <planeGeometry args={[3.16, 1.94]} />
            <meshPhysicalMaterial
              color="#FFFFFF"
              transparent
              opacity={0.07}
              roughness={0.06}
              metalness={0.1}
              clearcoat={1.0}
              clearcoatRoughness={0.05}
              reflectivity={0.95}
            />
          </mesh>
        </group>
        </group>

        {/* Subtle matte studio desk reflection plane */}
        <mesh position={[0, -0.07, 0.6]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[12, 10]} />
          <meshStandardMaterial color="#090C12" metalness={0.35} roughness={0.55} />
        </mesh>
      </group>
      <GeometryProbe
        enabled={auditGeometry}
        frame={frame}
        beatId={beat.id}
        cameraMode={beat.camera_mode}
        viewportW={width}
        viewportH={height}
        laptopRef={laptopGroupRef}
        screenRef={screenMeshRef}
      />
    </ThreeCanvas>
  );
};
