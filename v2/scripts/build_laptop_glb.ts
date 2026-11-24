import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as THREE from "three";
import { Document, NodeIO } from "@gltf-transform/core";
import { KHRDracoMeshCompression } from "@gltf-transform/extensions";
import { draco } from "@gltf-transform/functions";
import draco3d from "draco3dgltf";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_ROOT = path.resolve(__dirname, "..");

function roundedRectShape(w: number, h: number, r: number): THREE.Shape {
  const s = new THREE.Shape();
  const hw = w / 2;
  const hh = h / 2;
  s.moveTo(-hw + r, -hh);
  s.lineTo(hw - r, -hh);
  s.quadraticCurveTo(hw, -hh, hw, -hh + r);
  s.lineTo(hw, hh - r);
  s.quadraticCurveTo(hw, hh, hw - r, hh);
  s.lineTo(-hw + r, hh);
  s.quadraticCurveTo(-hw, hh, -hw, hh - r);
  s.lineTo(-hw, -hh + r);
  s.quadraticCurveTo(-hw, -hh, -hw + r, -hh);
  return s;
}

function createBeveledSlab(
  width: number,
  height: number,
  depth: number,
  cornerRadius: number,
  bevel: number,
): THREE.BufferGeometry {
  const shape = roundedRectShape(width - bevel * 2, height - bevel * 2, Math.max(0.01, cornerRadius - bevel));
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.004, depth - bevel * 2),
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 4,
    curveSegments: 8,
  });
  geo.center();
  geo.computeVertexNormals();
  return geo;
}

function addMeshToGltf(
  doc: Document,
  parentNode: ReturnType<Document["createNode"]>,
  name: string,
  geo: THREE.BufferGeometry,
  material: ReturnType<Document["createMaterial"]>,
  opts?: {
    position?: [number, number, number];
    rotationEuler?: [number, number, number];
    requirePlanarUv?: boolean;
  },
) {
  const buf = doc.getRoot().listBuffers()[0] ?? doc.createBuffer();
  const posAttr = geo.getAttribute("position") as THREE.BufferAttribute;
  const normAttr = geo.getAttribute("normal") as THREE.BufferAttribute;
  const uvAttr = geo.getAttribute("uv") as THREE.BufferAttribute | undefined;
  const indexAttr = geo.getIndex();

  const prim = doc.createPrimitive().setMaterial(material);

  const posArr = new Float32Array(posAttr.array.length);
  posArr.set(posAttr.array as Float32Array);
  prim.setAttribute(
    "POSITION",
    doc.createAccessor().setType("VEC3").setArray(posArr).setBuffer(buf),
  );

  if (normAttr) {
    const normArr = new Float32Array(normAttr.array.length);
    normArr.set(normAttr.array as Float32Array);
    prim.setAttribute(
      "NORMAL",
      doc.createAccessor().setType("VEC3").setArray(normArr).setBuffer(buf),
    );
  }

  if (uvAttr) {
    const uvArr = new Float32Array(uvAttr.array.length);
    uvArr.set(uvAttr.array as Float32Array);
    if (opts?.requirePlanarUv) {
      let minU = Infinity;
      let maxU = -Infinity;
      let minV = Infinity;
      let maxV = -Infinity;
      for (let i = 0; i < uvArr.length; i += 2) {
        minU = Math.min(minU, uvArr[i]);
        maxU = Math.max(maxU, uvArr[i]);
        minV = Math.min(minV, uvArr[i + 1]);
        maxV = Math.max(maxV, uvArr[i + 1]);
      }
      if (minU !== 0 || maxU !== 1 || minV !== 0 || maxV !== 1) {
        throw new Error(`Invalid planar UV bounds on ${name}: u=[${minU},${maxU}], v=[${minV},${maxV}]`);
      }
    }
    prim.setAttribute(
      "TEXCOORD_0",
      doc.createAccessor().setType("VEC2").setArray(uvArr).setBuffer(buf),
    );
  }

  if (indexAttr) {
    const idxArr = new Uint32Array(indexAttr.count);
    for (let i = 0; i < indexAttr.count; i++) {
      idxArr[i] = indexAttr.getX(i);
    }
    prim.setIndices(doc.createAccessor().setType("SCALAR").setArray(idxArr).setBuffer(buf));
  }

  const mesh = doc.createMesh(name).addPrimitive(prim);
  const node = doc.createNode(name).setMesh(mesh);
  if (opts?.position) node.setTranslation(opts.position);
  if (opts?.rotationEuler) {
    const q = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(opts.rotationEuler[0], opts.rotationEuler[1], opts.rotationEuler[2]),
    );
    node.setRotation([q.x, q.y, q.z, q.w]);
  }
  parentNode.addChild(node);
  return node;
}

async function main() {
  const doc = new Document();
  doc.createBuffer();
  const scene = doc.createScene("LaptopScene");
  const rootNode = doc.createNode("LaptopRoot");
  scene.addChild(rootNode);

  // PBR Materials (true dark anodized Space Gray #262a33 aluminum + brushed dark titanium chamfer trim)
  const aluminumMat = doc
    .createMaterial("AluminumChassis")
    .setBaseColorFactor([0.022, 0.025, 0.032, 1.0])
    .setMetallicFactor(0.42)
    .setRoughnessFactor(0.38);

  const chamferTrimMat = doc
    .createMaterial("ChamferTrim")
    .setBaseColorFactor([0.09, 0.11, 0.15, 1.0])
    .setMetallicFactor(0.88)
    .setRoughnessFactor(0.22);

  const darkAnodizedMat = doc
    .createMaterial("DarkAnodized")
    .setBaseColorFactor([0.008, 0.010, 0.015, 1.0])
    .setMetallicFactor(0.20)
    .setRoughnessFactor(0.78);

  const trackpadGlassMat = doc
    .createMaterial("TrackpadGlass")
    .setBaseColorFactor([0.012, 0.015, 0.022, 1.0])
    .setMetallicFactor(0.22)
    .setRoughnessFactor(0.26);

  const bezelGlassMat = doc
    .createMaterial("BezelGlass")
    .setBaseColorFactor([0.02, 0.03, 0.045, 1.0])
    .setMetallicFactor(0.12)
    .setRoughnessFactor(0.16);

  const screenMat = doc
    .createMaterial("ScreenDisplay")
    .setBaseColorFactor([1.0, 1.0, 1.0, 1.0])
    .setMetallicFactor(0.0)
    .setRoughnessFactor(0.12);

  // 1. Beveled Aluminum Lower Unibody Base (3.40 x 0.11 x 2.25)
  const baseGeo = createBeveledSlab(3.4, 2.25, 0.11, 0.11, 0.018);
  baseGeo.rotateX(Math.PI / 2);
  addMeshToGltf(doc, rootNode, "ChassisBase", baseGeo, aluminumMat, {
    position: [0, 0, 0.85],
  });

  // 2. Recessed Keyboard Well (2.96 x 0.016 x 1.18)
  const wellGeo = createBeveledSlab(2.96, 1.18, 0.016, 0.04, 0.004);
  wellGeo.rotateX(Math.PI / 2);
  addMeshToGltf(doc, rootNode, "KeyboardWell", wellGeo, darkAnodizedMat, {
    position: [0, 0.052, 0.56],
  });

  // 3. Beveled Force Touch Trackpad (1.28 x 0.012 x 0.72)
  const padGeo = createBeveledSlab(1.28, 0.72, 0.012, 0.04, 0.003);
  padGeo.rotateX(Math.PI / 2);
  addMeshToGltf(doc, rootNode, "Trackpad", padGeo, trackpadGlassMat, {
    position: [0, 0.056, 1.54],
  });

  // 4. Precision Metallic Hinge Barrel
  const hingeGeo = new THREE.CylinderGeometry(0.042, 0.042, 2.74, 24);
  hingeGeo.rotateZ(Math.PI / 2);
  addMeshToGltf(doc, rootNode, "HingeBarrel", hingeGeo, chamferTrimMat, {
    position: [0, 0.068, -0.25],
  });

  // 5. Display Lid Group (tilted -0.18 rad)
  const lidNode = doc.createNode("LidAssembly");
  lidNode.setTranslation([0, 0.08, -0.26]);
  const lidQ = new THREE.Quaternion().setFromEuler(new THREE.Euler(-0.18, 0, 0));
  lidNode.setRotation([lidQ.x, lidQ.y, lidQ.z, lidQ.w]);
  rootNode.addChild(lidNode);

  // Beveled aluminum lid shell (3.40 x 2.16 x 0.055)
  const lidShellGeo = createBeveledSlab(3.4, 2.16, 0.055, 0.1, 0.016);
  addMeshToGltf(doc, lidNode, "LidShell", lidShellGeo, aluminumMat, {
    position: [0, 1.08, -0.025],
  });

  // Matte black glass display bezel
  const bezelGeo = createBeveledSlab(3.32, 2.08, 0.01, 0.07, 0.003);
  addMeshToGltf(doc, lidNode, "DisplayBezel", bezelGeo, bezelGlassMat, {
    position: [0, 1.08, 0.006],
  });

  // Subtle webcam pill bezel (generic, no notch trade dress)
  const camGeo = new THREE.CylinderGeometry(0.022, 0.022, 0.008, 16);
  camGeo.rotateX(Math.PI / 2);
  addMeshToGltf(doc, lidNode, "WebcamLens", camGeo, darkAnodizedMat, {
    position: [0, 2.075, 0.012],
  });

  // Dedicated Planar Screen Mesh (3.16 x 1.94) with verified [0..1]x[0..1] UVs
  const screenGeo = new THREE.PlaneGeometry(3.16, 1.94);
  addMeshToGltf(doc, lidNode, "Screen", screenGeo, screenMat, {
    position: [0, 1.09, 0.013],
    requirePlanarUv: true,
  });

  // Compress with Draco mesh compression
  await doc.transform(
    draco({
      method: "edgebreaker",
      encodeSpeed: 5,
      decodeSpeed: 5,
      quantizePosition: 14,
      quantizeNormal: 10,
      quantizeTexcoord: 12,
    }),
  );

  const io = new NodeIO()
    .registerExtensions([KHRDracoMeshCompression])
    .registerDependencies({
      "draco3d.decoder": await draco3d.createDecoderModule(),
      "draco3d.encoder": await draco3d.createEncoderModule(),
    });

  const outPath = path.join(V2_ROOT, "public/models/laptop.glb");
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  await io.write(outPath, doc);

  const stats = fs.statSync(outPath);
  console.log(`✅ Built Draco-compressed PBR laptop.glb -> ${outPath} (${(stats.size / 1024).toFixed(1)} KB)`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
