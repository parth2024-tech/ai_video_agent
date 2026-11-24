import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import {
  cancelRender,
  continueRender,
  delayRender,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { DRACOLoader } from "three/examples/jsm/loaders/DRACOLoader.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";
import type { Beat, WordTiming } from "../../schema/timeline";
import { computeScreenStateKey, drawMacBookScreen } from "./screenCanvas";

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

/**
 * Synchronizes R3F camera position deterministically on every frame
 * so renderFrames/renderMedia and renderStill produce identical framing.
 */
const CameraSync: React.FC<{ targetCamZ: number }> = ({ targetCamZ }) => {
  const { camera } = useThree();
  camera.position.set(0, 2.05, targetCamZ);
  camera.updateMatrixWorld(true);
  return null;
};

/**
 * Loads local studio.hdr (PMREM) + Draco-compressed PBR laptop.glb from v2/public/
 * with zero external network fetches, dirty-state rasterizes screenCanvas before R3F
 * advances, and ensures R3F renders the committed GLB before releasing delayRender.
 */
const LocalPbrLaptopStage: React.FC<{
  canvas: HTMLCanvasElement;
  texture: THREE.CanvasTexture;
  beat: Beat;
  beatProgress: number;
  stateKey: string;
  targetRotY: number;
  subtleFloatY: number;
  vocalEnergy: number;
  timeSec: number;
  accentColor: THREE.Color;
  auditGeometry: boolean;
  frame: number;
  viewportW: number;
  viewportH: number;
}> = ({
  canvas,
  texture,
  beat,
  beatProgress,
  stateKey,
  targetRotY,
  subtleFloatY,
  vocalEnergy,
  timeSec,
  accentColor,
  auditGeometry,
  frame,
  viewportW,
  viewportH,
}) => {
  const { gl, scene, camera, advance } = useThree();
  const [assetsReady, setAssetsReady] = useState(false);
  const [laptopScene, setLaptopScene] = useState<THREE.Group | null>(null);
  const screenMeshRef = useRef<THREE.Mesh | null>(null);
  const laptopRootRef = useRef<THREE.Group | null>(null);
  const renderHandleRef = useRef<number | null>(null);
  const lastStateKeyRef = useRef<string | null>(null);

  if (renderHandleRef.current === null && !assetsReady) {
    renderHandleRef.current = delayRender("Loading local laptop.glb + studio.hdr");
  }

  // Dirty-state memoization BEFORE R3F's ManualFrameRenderer useEffect calls advance()
  useLayoutEffect(() => {
    if (lastStateKeyRef.current === stateKey) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    drawMacBookScreen(ctx, SCREEN_TEX_W, SCREEN_TEX_H, beat, beatProgress, timeSec);
    texture.needsUpdate = true;
    lastStateKeyRef.current = stateKey;
  }, [canvas, texture, stateKey, beat, beatProgress, timeSec]);

  // Clamp anisotropy to GPU WebGL capability limit
  useEffect(() => {
    const maxAniso = gl.capabilities.getMaxAnisotropy();
    texture.anisotropy = Math.min(16, Math.max(1, maxAniso));
    texture.needsUpdate = true;
  }, [gl, texture]);

  // Load local Draco-compressed GLB + local Radiance HDRI once per mount
  useEffect(() => {
    let cancelled = false;
    let envTarget: THREE.WebGLRenderTarget | null = null;
    let loadedGlb: THREE.Group | null = null;

    const pmrem = new THREE.PMREMGenerator(gl);
    pmrem.compileEquirectangularShader();

    const rgbeLoader = new RGBELoader();
    const dracoLoader = new DRACOLoader();
    dracoLoader.setDecoderPath(`${staticFile("draco")}/`);
    const gltfLoader = new GLTFLoader();
    gltfLoader.setDRACOLoader(dracoLoader);

    Promise.all([
      rgbeLoader.loadAsync(staticFile("env/studio.hdr")),
      gltfLoader.loadAsync(staticFile("models/laptop.glb")),
    ])
      .then(([hdrTex, gltf]) => {
        if (cancelled) {
          hdrTex.dispose();
          return;
        }
        envTarget = pmrem.fromEquirectangular(hdrTex);
        hdrTex.dispose();
        scene.environment = envTarget.texture;
        scene.environmentIntensity = 1.25;

        loadedGlb = gltf.scene;
        loadedGlb.traverse((obj) => {
          if (!(obj instanceof THREE.Mesh)) return;
          if (obj.name === "Screen") {
            obj.material = new THREE.MeshBasicMaterial({
              map: texture,
              toneMapped: false,
            });
            screenMeshRef.current = obj;
          } else if (obj.material instanceof THREE.MeshStandardMaterial) {
            obj.material.envMapIntensity = 1.35;
            obj.material.needsUpdate = true;
          }
        });

        setLaptopScene(loadedGlb);
        setAssetsReady(true);
      })
      .catch((err) => {
        if (renderHandleRef.current !== null) {
          renderHandleRef.current = null;
        }
        cancelRender(err);
      });

    return () => {
      cancelled = true;
      dracoLoader.dispose();
      pmrem.dispose();
      if (envTarget) envTarget.dispose();
      if (loadedGlb) {
        loadedGlb.traverse((obj) => {
          if (obj instanceof THREE.Mesh) {
            obj.geometry?.dispose();
            if (Array.isArray(obj.material)) {
              obj.material.forEach((m) => m.dispose());
            } else {
              obj.material?.dispose();
            }
          }
        });
      }
      if (renderHandleRef.current !== null) {
        continueRender(renderHandleRef.current);
        renderHandleRef.current = null;
      }
    };
  }, [gl, scene, texture]);

  // Once GLB + HDRI have committed into the R3F scene graph, render frame synchronously
  // and only then release delayRender().
  useEffect(() => {
    if (!assetsReady || !laptopScene) return;
    advance(performance.now());
    if (renderHandleRef.current !== null) {
      const h = renderHandleRef.current;
      renderHandleRef.current = null;
      continueRender(h);
    }
  }, [assetsReady, laptopScene, advance]);

  // Deterministic Box3 + planar screen quad projection telemetry
  useEffect(() => {
    if (!auditGeometry || !assetsReady || !laptopRootRef.current || !screenMeshRef.current) {
      return;
    }
    scene.updateMatrixWorld(true);
    camera.updateMatrixWorld(true);

    const box = new THREE.Box3().setFromObject(laptopRootRef.current);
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
    ].map((v) => v.applyMatrix4(screenMeshRef.current!.matrixWorld));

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
      beatId: beat.id,
      cameraMode: beat.camera_mode,
      deviceRect,
      outOfFrameCorners,
      screenRect,
      screenWidthRatio,
      effectiveTextHeightPx,
    };
    console.log(`__GEOMETRY_AUDIT__:${JSON.stringify(report)}`);
  }, [
    auditGeometry,
    assetsReady,
    frame,
    beat.id,
    beat.camera_mode,
    viewportW,
    viewportH,
    scene,
    camera,
    targetRotY,
  ]);

  const keyRows = 4;
  const keyCols = 12;

  return (
    <group
      position={[0, -0.95 + subtleFloatY, 0]}
      rotation={[0.08, targetRotY, 0]}
    >
      <group ref={laptopRootRef}>
        {laptopScene && <primitive object={laptopScene} />}

        {/* Backlit chiclet keycaps seated inside GLB KeyboardWell */}
        <group position={[0, 0.068, 0.56]}>
          {Array.from({ length: keyRows }).map((_, r) =>
            Array.from({ length: keyCols }).map((__, c) => {
              const kx = (c - (keyCols - 1) / 2) * 0.235;
              const kz = (r - (keyRows - 1) / 2) * 0.24;
              const wave =
                0.35 +
                0.65 * Math.max(0, Math.sin(timeSec * 6.0 - c * 0.45 + r * 0.6));
              return (
                <mesh key={`${r}-${c}`} position={[kx, 0, kz]}>
                  <boxGeometry args={[0.19, 0.02, 0.19]} />
                  <meshStandardMaterial
                    color="#111622"
                    emissive={accentColor}
                    emissiveIntensity={0.28 * vocalEnergy * wave}
                    roughness={0.42}
                    metalness={0.25}
                  />
                </mesh>
              );
            }),
          )}
        </group>

        {/* Clearcoat specular glass layer aligned over GLB Screen */}
        <group position={[0, 0.08, -0.26]} rotation={[-0.18, 0, 0]}>
          <mesh position={[0, 1.09, 0.017]}>
            <planeGeometry args={[3.16, 1.94]} />
            <meshPhysicalMaterial
              color="#FFFFFF"
              transparent
              opacity={0.055}
              roughness={0.06}
              metalness={0.1}
              clearcoat={1.0}
              clearcoatRoughness={0.05}
              reflectivity={0.95}
            />
          </mesh>
        </group>
      </group>

      {/* Studio desk floor plane */}
      <mesh position={[0, -0.07, 0.6]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[12, 10]} />
        <meshStandardMaterial color="#090C12" metalness={0.35} roughness={0.55} />
      </mesh>
    </group>
  );
};

/**
 * GPU-accelerated React Three Fiber 3D PBR Laptop Stage.
 * Uses local Draco-compressed GLB, local Radiance HDRI, and dirty-state memoized CanvasTexture.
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

  const activeWord = words.find(
    (w) => currentMs >= w.start_ms && currentMs <= w.end_ms,
  );
  const vocalEnergy = activeWord ? (activeWord.emphasis ? 1.0 : 0.65) : 0.22;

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

  const stateKey = computeScreenStateKey(beat, beatProgress, timeSec);

  useEffect(() => {
    return () => {
      texture.dispose();
    };
  }, [texture]);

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
        ? interpolate(camSpring, [0, 1], [0.2, -0.16])
        : interpolate(camSpring, [0, 1], [-0.34, -0.18]);

  const targetCamZ =
    beat.camera_mode === "SCREEN_FOCUS"
      ? interpolate(camSpring, [0, 1], [11.2, 10.0])
      : beat.camera_mode === "WIDE_DESK"
        ? 12.2
        : interpolate(camSpring, [0, 1], [11.6, 10.8]);

  const subtleFloatY = Math.sin(timeSec * 1.4) * 0.03;
  const accentColor = useMemo(() => new THREE.Color(beat.accent_color), [beat.accent_color]);

  return (
    <ThreeCanvas
      width={width}
      height={height}
      camera={{ position: [0, 2.05, targetCamZ], fov: 32 }}
      gl={{ antialias: true, alpha: true }}
    >
      <CameraSync targetCamZ={targetCamZ} />
      <ambientLight intensity={0.48} />
      <directionalLight position={[5, 7, 6]} intensity={1.4} color="#F8FAFC" />
      <directionalLight position={[-6, 4, 3]} intensity={0.95} color="#38BDF8" />
      <directionalLight position={[0, 5, -5]} intensity={0.9} color="#CBD5E1" />
      <pointLight
        position={[0, 1.4, 3.2]}
        intensity={1.3 * vocalEnergy}
        distance={8}
        color={accentColor}
      />

      <LocalPbrLaptopStage
        canvas={canvas}
        texture={texture}
        beat={beat}
        beatProgress={beatProgress}
        stateKey={stateKey}
        targetRotY={targetRotY}
        subtleFloatY={subtleFloatY}
        vocalEnergy={vocalEnergy}
        timeSec={timeSec}
        accentColor={accentColor}
        auditGeometry={auditGeometry}
        frame={frame}
        viewportW={width}
        viewportH={height}
      />
    </ThreeCanvas>
  );
};
