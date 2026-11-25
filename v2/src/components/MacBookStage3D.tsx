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
  chassisRect: Rect2D;
  outOfFrameCorners: number;
  screenRect: Rect2D;
  screenWidthRatio: number;
  effectiveTextHeightPx: number;
};

const SCREEN_TEX_W = 1600;
const SCREEN_TEX_H = 1000;
const TERMINAL_BASE_FONT_PX = 25;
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
 * Synchronizes R3F camera position, lookAt target, and FOV deterministically on every frame.
 */
const CameraSync: React.FC<{
  camX: number;
  camY: number;
  camZ: number;
  lookAt: [number, number, number];
  fov: number;
}> = ({ camX, camY, camZ, lookAt, fov }) => {
  const { camera } = useThree();
  camera.position.set(camX, camY, camZ);
  camera.lookAt(lookAt[0], lookAt[1], lookAt[2]);
  if (camera instanceof THREE.PerspectiveCamera && Math.abs(camera.fov - fov) > 0.01) {
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }
  camera.updateMatrixWorld(true);
  return null;
};

/**
 * Loads local studio.hdr (PMREM) + Draco-compressed PBR laptop.glb from v2/public/
 * with soft desk contact shadow, studio rim glow, and dirty-state CanvasTexture memoization.
 */
const LocalPbrLaptopStage: React.FC<{
  canvas: HTMLCanvasElement;
  texture: THREE.CanvasTexture;
  contactShadowTexture: THREE.CanvasTexture;
  beat: Beat;
  beatElapsedSec: number;
  stateKey: string;
  targetRotX: number;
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
  contactShadowTexture,
  beat,
  beatElapsedSec,
  stateKey,
  targetRotX,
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
  const chassisMeshRef = useRef<THREE.Mesh | null>(null);
  const laptopRootRef = useRef<THREE.Group | null>(null);
  const renderHandleRef = useRef<number | null>(null);
  const lastStateKeyRef = useRef<string | null>(null);

  if (renderHandleRef.current === null && !assetsReady) {
    renderHandleRef.current = delayRender("Loading local laptop.glb + studio.hdr");
  }

  useLayoutEffect(() => {
    if (lastStateKeyRef.current === stateKey) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    drawMacBookScreen(ctx, SCREEN_TEX_W, SCREEN_TEX_H, beat, beatElapsedSec, timeSec);
    texture.needsUpdate = true;
    lastStateKeyRef.current = stateKey;
  }, [canvas, texture, stateKey, beat, beatElapsedSec, timeSec]);

  useEffect(() => {
    const maxAniso = gl.capabilities.getMaxAnisotropy();
    texture.anisotropy = Math.min(16, Math.max(1, maxAniso));
    texture.needsUpdate = true;
  }, [gl, texture]);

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
        scene.environmentIntensity = 0.95;

        loadedGlb = gltf.scene;
        loadedGlb.traverse((obj) => {
          if (!(obj instanceof THREE.Mesh)) return;
          if (obj.name === "Screen") {
            obj.material = new THREE.MeshBasicMaterial({
              map: texture,
              toneMapped: false,
            });
            screenMeshRef.current = obj;
          } else {
            if (obj.name === "ChassisBase") {
              chassisMeshRef.current = obj;
            }
            if (obj.material instanceof THREE.MeshStandardMaterial) {
              obj.material.envMapIntensity = 0.48;
              obj.material.needsUpdate = true;
            }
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

  useEffect(() => {
    if (!assetsReady || !laptopScene) return;
    advance(performance.now());
    if (renderHandleRef.current !== null) {
      const h = renderHandleRef.current;
      renderHandleRef.current = null;
      continueRender(h);
    }
  }, [assetsReady, laptopScene, advance]);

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
    let chassisRect = deviceRect;
    if (chassisMeshRef.current) {
      const cBox = new THREE.Box3().setFromObject(chassisMeshRef.current);
      const cCorners = [
        new THREE.Vector3(cBox.min.x, cBox.min.y, cBox.min.z),
        new THREE.Vector3(cBox.min.x, cBox.min.y, cBox.max.z),
        new THREE.Vector3(cBox.min.x, cBox.max.y, cBox.min.z),
        new THREE.Vector3(cBox.min.x, cBox.max.y, cBox.max.z),
        new THREE.Vector3(cBox.max.x, cBox.min.y, cBox.min.z),
        new THREE.Vector3(cBox.max.x, cBox.min.y, cBox.max.z),
        new THREE.Vector3(cBox.max.x, cBox.max.y, cBox.min.z),
        new THREE.Vector3(cBox.max.x, cBox.max.y, cBox.max.z),
      ];
      chassisRect = projectBoxToRect(cCorners, camera, viewportW, viewportH).rect;
    }

    const screenWidthRatio = screenRect.width / viewportW;
    const effectiveTextHeightPx =
      (TERMINAL_BASE_FONT_PX * screenRect.height) / SCREEN_TEX_H;

    const report: GeometryTelemetry = {
      frame,
      beatId: beat.id,
      cameraMode: beat.camera_mode,
      deviceRect,
      chassisRect,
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
    targetRotX,
  ]);

  const keyRows = 4;
  const keyCols = 12;

  return (
    <group
      position={[0, -0.58 + subtleFloatY, 0]}
      rotation={[targetRotX, targetRotY, 0]}
    >
      <group ref={laptopRootRef}>
        {laptopScene && <primitive object={laptopScene} />}

        {/* Backlit matte charcoal (#121418) keycaps seated inside GLB KeyboardWell */}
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
                    color="#0B0D11"
                    emissive={accentColor}
                    emissiveIntensity={0.18 * vocalEnergy * wave}
                    roughness={0.88}
                    metalness={0.05}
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
              opacity={0.05}
              roughness={0.05}
              metalness={0.12}
              clearcoat={1.0}
              clearcoatRoughness={0.04}
              reflectivity={0.96}
            />
          </mesh>
        </group>
      </group>

      {/* Soft radial contact shadow plane directly beneath chassis */}
      <mesh position={[0, -0.065, 0.6]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[5.4, 4.2]} />
        <meshBasicMaterial
          map={contactShadowTexture}
          transparent
          opacity={0.78}
          depthWrite={false}
        />
      </mesh>
    </group>
  );
};

/**
 * GPU-accelerated React Three Fiber 3D PBR Laptop Stage with dramatic camera choreography.
 */
export const MacBookStage3D: React.FC<MacBookStage3DProps> = ({
  beat,
  words,
  auditGeometry = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const timeSec = frame / fps;
  const currentMs = timeSec * 1000;
  const beatElapsedSec = Math.max(0, (currentMs - beat.start_ms) / 1000);

  const activeWord = words.find(
    (w) => currentMs >= w.start_ms && currentMs <= w.end_ms,
  );
  const vocalEnergy = activeWord ? (activeWord.emphasis ? 1.0 : 0.65) : 0.22;

  const { canvas, texture, contactShadowTexture } = useMemo(() => {
    const c = document.createElement("canvas");
    c.width = SCREEN_TEX_W;
    c.height = SCREEN_TEX_H;
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.generateMipmaps = true;
    tex.anisotropy = 16;

    const sc = document.createElement("canvas");
    sc.width = 256;
    sc.height = 256;
    const sctx = sc.getContext("2d");
    if (sctx) {
      const grad = sctx.createRadialGradient(128, 128, 12, 128, 128, 124);
      grad.addColorStop(0, "rgba(0, 0, 0, 0.92)");
      grad.addColorStop(0.55, "rgba(0, 0, 0, 0.45)");
      grad.addColorStop(1, "rgba(0, 0, 0, 0.0)");
      sctx.fillStyle = grad;
      sctx.fillRect(0, 0, 256, 256);
    }
    const shadowTex = new THREE.CanvasTexture(sc);
    return { canvas: c, texture: tex, contactShadowTexture: shadowTex };
  }, []);

  const stateKey = computeScreenStateKey(beat, beatElapsedSec, timeSec);

  useEffect(() => {
    return () => {
      texture.dispose();
      contactShadowTexture.dispose();
    };
  }, [texture, contactShadowTexture]);

  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);
  const camSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 115, mass: 1.05 },
  });

  // Dramatic per-camera-mode choreography
  let camX = 0;
  let camY = 2.05;
  let camZ = 10.2;
  let fov = 32;
  let lookAt: [number, number, number] = [0, -0.05, 0.1];
  let targetRotX = 0.08;
  let targetRotY = -0.32;

  if (beat.camera_mode === "SCREEN_FOCUS") {
    camX = interpolate(camSpring, [0, 1], [-0.45, 0.0]);
    camY = interpolate(camSpring, [0, 1], [1.45, 1.04]);
    camZ = interpolate(camSpring, [0, 1], [10.8, 10.25]);
    fov = 34;
    lookAt = [0, -0.02, -0.18];
    targetRotX = interpolate(camSpring, [0, 1], [0.09, 0.04]);
    targetRotY = interpolate(camSpring, [0, 1], [-0.14, 0.01]);
  } else if (beat.camera_mode === "KEYBOARD_MACRO") {
    camX = interpolate(camSpring, [0, 1], [0.60, 0.22]);
    camY = interpolate(camSpring, [0, 1], [2.25, 1.98]);
    camZ = interpolate(camSpring, [0, 1], [12.4, 11.8]);
    fov = 33;
    lookAt = [0, -0.18, 0.36];
    targetRotX = interpolate(camSpring, [0, 1], [0.14, 0.10]);
    targetRotY = interpolate(camSpring, [0, 1], [0.34, 0.16]);
  } else if (beat.camera_mode === "WIDE_DESK") {
    camX = 0;
    camY = interpolate(camSpring, [0, 1], [2.10, 2.38]);
    camZ = interpolate(camSpring, [0, 1], [12.2, 13.8]);
    fov = 32;
    lookAt = [0, -0.08, 0.18];
    targetRotX = 0.08;
    targetRotY = interpolate(camSpring, [0, 1], [-0.28, 0.0]);
  } else {
    // HERO_ISOMETRIC: bold 3/4 tilted hero angle seated between captions and NotificationCard
    camX = interpolate(camSpring, [0, 1], [-0.45, 0.0]);
    camY = interpolate(camSpring, [0, 1], [2.25, 1.95]);
    camZ = interpolate(camSpring, [0, 1], [13.0, 12.2]);
    fov = 32;
    lookAt = [0, -0.18, 0.15];
    targetRotX = 0.10;
    targetRotY = interpolate(camSpring, [0, 1], [-0.56, -0.36]);
  }

  const subtleFloatY = Math.sin(timeSec * 1.4) * 0.025;
  const accentColor = useMemo(() => new THREE.Color(beat.accent_color), [beat.accent_color]);

  return (
    <ThreeCanvas
      width={width}
      height={height}
      camera={{ position: [camX, camY, camZ], fov }}
      gl={{ antialias: true, alpha: true }}
    >
      <CameraSync camX={camX} camY={camY} camZ={camZ} lookAt={lookAt} fov={fov} />
      {/* Studio key + contrast fill + crisp Space Gray specular rim light */}
      <ambientLight intensity={0.28} />
      <directionalLight position={[5.8, 6.2, 3.8]} intensity={1.35} color="#F8FAFC" />
      <directionalLight position={[-6.5, 3.8, 2.5]} intensity={1.15} color="#38BDF8" />
      <directionalLight position={[0, 3.8, -6.2]} intensity={2.85} color="#E2E8F0" />
      <pointLight
        position={[0, 1.3, 3.0]}
        intensity={1.5 * vocalEnergy}
        distance={8}
        color={accentColor}
      />

      <LocalPbrLaptopStage
        canvas={canvas}
        texture={texture}
        contactShadowTexture={contactShadowTexture}
        beat={beat}
        beatElapsedSec={beatElapsedSec}
        stateKey={stateKey}
        targetRotX={targetRotX}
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
