// Interactive Three.js portal-to-portal architectural corridor viewer for The Infinite Exquisite Corpse.
// Stitches chambers end-to-end along -Z with calibrated portal junction frames, PMREM vault reflections,
// warm amber archway sconce lighting, receding wireframe future portals, and automated rail flythrough.
import { buildScenery } from './scenery.js';
import * as THREE from '../vendor/three.mjs';
import { disposeModel, loadPartModel } from './gltf-loader.js';
import { createLightPool } from './light-pool.js';
import { PieceStreamer, fogDensityForDistance, framingScale, profileFromEnvironment } from './piece-budget.js';
import { createPlateOverlay } from './plate-layout.js';

export const CHAMBER_PITCH = 29.0;
const BASE_FOG_DENSITY = 0.011;
const BASE_EXPOSURE = 1.14;
const OVERVIEW_MAX_CHAMBERS = 6;
export const CHAMBER_COUNT = 30;
export const PORTAL_HALF_W = 4.6;
export const PORTAL_SPRING_Y = 5.4;
export const PORTAL_CROWN_Y = 8.6;

const TIER_COLORS = {
  starter: 0x38a888,
  standard: 0xd48938,
  showcase: 0xb8568e,
};

export function chamberNumber(id) {
  const m = typeof id === 'string' && id.match(/^p(\d{3})$/);
  return m ? Number(m[1]) : null;
}

export function chamberCenter(id) {
  const n = chamberNumber(id);
  if (!n || n < 1 || n > CHAMBER_COUNT) return null;
  return {
    x: 0,
    y: 0,
    z: -(n - 1) * CHAMBER_PITCH,
    index: n - 1,
    number: n,
  };
}

// Pass beside the 2.6 m pedestal and below the wide brass wheels.
export function observatoryPass() {
  return [[3.2,3.3,8.5],[5.3,2.28,4.45],[5.5,2.12,0],[5.2,2.3,-4.5],[3.1,3.45,-9]];
}

function createVaultEnvironment(renderer) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x0b0e14);

  const shellMat = new THREE.MeshBasicMaterial({ color: 0x151a24, side: THREE.BackSide });
  const shell = new THREE.Mesh(new THREE.BoxGeometry(60, 32, 80), shellMat);
  envScene.add(shell);

  // Cool skylight strip along the vault axis
  const skyMat = new THREE.MeshBasicMaterial({ color: 0xaad0f5 });
  const skyStrip = new THREE.Mesh(new THREE.PlaneGeometry(10, 68), skyMat);
  skyStrip.position.set(0, 15.6, 0);
  skyStrip.rotation.x = Math.PI / 2;
  envScene.add(skyStrip);

  // Warm amber architectural sconce cove strips on left & right walls
  const warmMat = new THREE.MeshBasicMaterial({ color: 0xffb868 });
  const warmLeft = new THREE.Mesh(new THREE.PlaneGeometry(60, 4.5), warmMat);
  warmLeft.position.set(-29.2, 2.5, 0);
  warmLeft.rotation.y = Math.PI / 2;
  envScene.add(warmLeft);

  const warmRight = new THREE.Mesh(new THREE.PlaneGeometry(60, 4.5), warmMat);
  warmRight.position.set(29.2, 2.5, 0);
  warmRight.rotation.y = -Math.PI / 2;
  envScene.add(warmRight);

  // Soft warm bounce from stone floor
  const floorMat = new THREE.MeshBasicMaterial({ color: 0x26211c });
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(58, 76), floorMat);
  floor.position.set(0, -15.6, 0);
  floor.rotation.x = -Math.PI / 2;
  envScene.add(floor);

  const rt = pmrem.fromScene(envScene, 0.04);
  pmrem.dispose();
  envScene.traverse((obj) => {
    if (obj.isMesh) {
      obj.geometry?.dispose();
      obj.material?.dispose();
    }
  });
  return rt;
}

function makePortalArchPoints(halfW, springY, crownY, z, segments = 16) {
  const pts = [];
  pts.push(new THREE.Vector3(-halfW, 0.05, z));
  pts.push(new THREE.Vector3(-halfW, springY, z));
  const rx = halfW;
  const ry = Math.max(0.5, crownY - springY);
  for (let i = 1; i <= segments; i++) {
    const a = Math.PI - (i / segments) * Math.PI;
    pts.push(new THREE.Vector3(Math.cos(a) * rx, springY + Math.sin(a) * ry, z));
  }
  pts.push(new THREE.Vector3(halfW, 0.05, z));
  return pts;
}

function buildOpenSlotWireframe(item, centerZ, selected) {
  const group = new THREE.Group();
  const color = TIER_COLORS[item.tier] ?? 0x38a888;
  const primaryMat = new THREE.LineBasicMaterial({
    color,
    transparent: true,
    opacity: selected ? 0.95 : 0.48,
  });
  const subtleMat = new THREE.LineBasicMaterial({
    color,
    transparent: true,
    opacity: selected ? 0.52 : 0.18,
  });

  const halfD = CHAMBER_PITCH * 0.5;
  const outerW = 13.6;
  const outerH = 15.0;

  // Front and back arched portal frames + outer structural frame
  for (const dz of [halfD, -halfD]) {
    const archPts = makePortalArchPoints(PORTAL_HALF_W, PORTAL_SPRING_Y, PORTAL_CROWN_Y, dz, 18);
    const archGeo = new THREE.BufferGeometry().setFromPoints(archPts);
    group.add(new THREE.Line(archGeo, primaryMat));

    const outerPts = [
      new THREE.Vector3(-outerW, 0.05, dz),
      new THREE.Vector3(-outerW, outerH, dz),
      new THREE.Vector3(outerW, outerH, dz),
      new THREE.Vector3(outerW, 0.05, dz),
      new THREE.Vector3(-outerW, 0.05, dz),
    ];
    group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(outerPts), subtleMat));
  }

  // Longitudinal guide rails connecting front and back portals
  const railCoords = [
    [-PORTAL_HALF_W, 0.05],
    [PORTAL_HALF_W, 0.05],
    [-PORTAL_HALF_W, PORTAL_SPRING_Y],
    [PORTAL_HALF_W, PORTAL_SPRING_Y],
    [0, PORTAL_CROWN_Y],
    [-outerW, outerH],
    [outerW, outerH],
  ];
  const segVerts = [];
  for (const [rx, ry] of railCoords) {
    segVerts.push(rx, ry, halfD, rx, ry, -halfD);
  }
  const railGeo = new THREE.BufferGeometry();
  railGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(segVerts), 3));
  group.add(new THREE.LineSegments(railGeo, subtleMat));

  group.position.set(0, 0, centerZ);
  group.userData = { id: item.id, primaryMat, subtleMat };
  return group;
}

export function createCorridorViewer({ container, plateLayer, onSelect, onModeChange, onPlayChange, onChamberPass }) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x123041);
  scene.fog = new THREE.FogExp2(0x123041, BASE_FOG_DENSITY);

  // Device caps: pixel ratio, shadow map, texture size and how many pieces may be resident at once.
  const profile = profileFromEnvironment(window);

  const camera = new THREE.PerspectiveCamera(52, 16 / 9, 0.25, 1200);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(profile.pixelRatio);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = BASE_EXPOSURE;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  container.appendChild(renderer.domElement);

  const envRT = createVaultEnvironment(renderer);
  scene.environment = envRT.texture;

  // Calibrated dark atmospheric architectural lighting
  const hemi = new THREE.HemisphereLight(0x88a8cc, 0x261f1a, 0.72);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xffe6c8, 1.9);
  keyLight.position.set(42, 68, 28);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(profile.shadowMapSize, profile.shadowMapSize);
  keyLight.shadow.camera.left = -85;
  keyLight.shadow.camera.right = 85;
  keyLight.shadow.camera.top = 85;
  keyLight.shadow.camera.bottom = -85;
  keyLight.shadow.camera.near = 5;
  keyLight.shadow.camera.far = 260;
  keyLight.shadow.bias = -0.0004;
  scene.add(keyLight);

  const rimLight = new THREE.DirectionalLight(0x74dffc, 1.32);
  rimLight.position.set(-48, 34, -90);
  scene.add(rimLight);

  // Dark honed-slate datum floor running down the corridor chain
  const totalChainDepth = CHAMBER_COUNT * CHAMBER_PITCH + 80;
  const deck = new THREE.Mesh(
    new THREE.BoxGeometry(34, 0.36, totalChainDepth),
    new THREE.MeshStandardMaterial({ color: 0x16181f, roughness: 0.86, metalness: 0.1 }),
  );
  deck.position.set(0, -0.2, -(totalChainDepth * 0.5) + 36);
  deck.receiveShadow = true;
  scene.add(deck);

  // Subtle brass floor sightline runners leading down the corridor axis
  const runnerMat = new THREE.MeshStandardMaterial({
    color: 0x8e6b3a,
    roughness: 0.42,
    metalness: 0.72,
  });
  for (const rx of [-4.75, 4.75]) {
    const runner = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.04, totalChainDepth - 40), runnerMat);
    runner.position.set(rx, 0.01, -(totalChainDepth * 0.5) + 34);
    scene.add(runner);
  }

  // Portal junction collars and warm amber sconce lights
  const junctionGroup = new THREE.Group();
  scene.add(junctionGroup);

  const collarStoneMat = new THREE.MeshStandardMaterial({
    color: 0x1e2028,
    roughness: 0.78,
    metalness: 0.16,
  });
  const sconceMetalMat = new THREE.MeshStandardMaterial({
    color: 0x9b743e,
    roughness: 0.35,
    metalness: 0.82,
  });
  const sconceGlowMat = new THREE.MeshStandardMaterial({
    color: 0xffd28c,
    emissive: 0xff9b38,
    emissiveIntensity: 3.4,
    roughness: 0.18,
    metalness: 0.0,
  });

  // Light positions for every junction and room; a fixed pool of real lights follows the camera.
  const lightDefs = [];
  const lightPoolGroup = new THREE.Group();
  scene.add(lightPoolGroup);
  const lightPool = createLightPool(lightPoolGroup, profile.maxPointLights);

  function addPortalJunction(zPos, includeSconceLight = true) {
    const g = new THREE.Group();
    g.position.set(0, 0, zPos);

    // Subtle dark architectural collar bridging any millimeter gap between adjacent chambers
    const collarDepth = 0.72;
    const pierW = 1.4;
    const pierH = 8.6;
    const leftPier = new THREE.Mesh(new THREE.BoxGeometry(pierW, pierH, collarDepth), collarStoneMat);
    leftPier.position.set(-(PORTAL_HALF_W + pierW * 0.5), pierH * 0.5, 0);
    const rightPier = new THREE.Mesh(new THREE.BoxGeometry(pierW, pierH, collarDepth), collarStoneMat);
    rightPier.position.set(PORTAL_HALF_W + pierW * 0.5, pierH * 0.5, 0);
    const lintel = new THREE.Mesh(new THREE.BoxGeometry(PORTAL_HALF_W * 2 + pierW * 2, 1.0, collarDepth), collarStoneMat);
    lintel.position.set(0, pierH + 0.5, 0);
    const threshold = new THREE.Mesh(new THREE.BoxGeometry(PORTAL_HALF_W * 2 + 1.2, 0.12, collarDepth + 0.2), collarStoneMat);
    threshold.position.set(0, 0.06, 0);
    g.add(leftPier, rightPier, lintel, threshold);

    // Paired warm amber archway sconces on both portal jambs
    for (const side of [-1, 1]) {
      const bracket = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.65, 0.28), sconceMetalMat);
      bracket.position.set(side * (PORTAL_HALF_W - 0.12), 4.2, 0);
      const lantern = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.12, 0.48, 12), sconceGlowMat);
      lantern.position.set(side * (PORTAL_HALF_W - 0.16), 4.65, 0);
      g.add(bracket, lantern);
    }

    if (includeSconceLight) {
      lightDefs.push({
        x: 0, y: 5.8, z: zPos, color: 0xffad58, intensity: 34, distance: 34, decay: 1.45,
        flicker: true, phase: Math.abs(zPos) * 0.13,
      });
    }

    junctionGroup.add(g);
  }

  function rebuildJunctions(builtIndices) {
    junctionGroup.traverse((obj) => {
      if (obj.isMesh) obj.geometry.dispose();
    });
    junctionGroup.clear();
    lightDefs.length = 0;
    if (!builtIndices.length) {
      addPortalJunction(CHAMBER_PITCH * 0.5, true);
      lightPool.setDefs(lightDefs, lightFocus());
      return;
    }
    const maxIdx = Math.max(...builtIndices);
    junctionGroup.add(buildScenery(maxIdx + 1, CHAMBER_PITCH));
    const seen = new Set();
    for (let i = 0; i <= maxIdx; i++) {
      const entryZ = -(i * CHAMBER_PITCH) + CHAMBER_PITCH * 0.5;
      const exitZ = -(i * CHAMBER_PITCH) - CHAMBER_PITCH * 0.5;
      if (!seen.has(entryZ)) {
        seen.add(entryZ);
        addPortalJunction(entryZ, true);
      }
      if (!seen.has(exitZ)) {
        seen.add(exitZ);
        addPortalJunction(exitZ, true);
      }
      // Subtle warm interior vault fill light for each built chamber
      lightDefs.push({
        x: 0, y: 10.2, z: -(i * CHAMBER_PITCH), color: 0xffcf96, intensity: 26, distance: 36, decay: 1.4,
        flicker: false, phase: 0, priority: 1.25,
      });
    }
    lightPool.setDefs(lightDefs, lightFocus());
  }

  function lightFocus() {
    return mode === 'orbit' ? { x: target.x, y: target.y, z: target.z } : { x: walkPos.x, y: walkPos.y, z: walkPos.z };
  }

  // Viewer state
  let mode = 'fly'; // 'fly' | 'orbit'
  let flyPlaying = true;
  let flyProgress = 0; // 0..1 along automated rail
  let flyHold = 0;
  let selectedId = null;

  const target = new THREE.Vector3(0, 7, -29);
  let sphRadius = 86;
  let sphTheta = 0.86;
  let sphPhi = 1.18;

  // Interior / fly camera state
  const walkPos = new THREE.Vector3(0, 3.8, 16.5);
  let walkYaw = Math.PI; // looking down -Z (sin(PI)=0, cos(PI)=-1)
  let walkPitch = 0.04;
  let lookOffsetYaw = 0;
  let lookOffsetPitch = 0;

  let railCurve = null;
  let railLookCurve = null;
  let railLengthM = 90;
  let builtCount = 3;

  const builtGroups = new Map();
  let streamDirty = true;
  let streamClock = 0;

  // Stand-in for a built chamber whose model is not resident: an open-ended dark shell with the
  // chamber's outline, so the corridor still reads as built from a distance and from inside.
  const proxyShellGeo = new THREE.BoxGeometry(27.2, 15.0, CHAMBER_PITCH - 0.6);
  // Unlit on purpose: it costs nothing per light and never needs a shader rebuild.
  const proxyWallMat = new THREE.MeshBasicMaterial({ color: 0x14161c, side: THREE.DoubleSide });
  const proxyOpenMat = new THREE.MeshBasicMaterial({ visible: false });
  const proxyMats = [proxyWallMat, proxyWallMat, proxyWallMat, proxyOpenMat, proxyOpenMat, proxyOpenMat];

  function makeProxy(id) {
    const shell = new THREE.Mesh(proxyShellGeo, proxyMats);
    shell.position.y = 7.5;
    shell.userData = { id, kind: 'built' };
    return shell;
  }

  function removePickTargets(list) {
    if (!list.length) return;
    const drop = new Set(list);
    for (let i = pickTargets.length - 1; i >= 0; i--) {
      if (drop.has(pickTargets[i])) pickTargets.splice(i, 1);
    }
  }

  async function loadPiece(id) {
    const entry = builtGroups.get(id);
    if (!entry) throw new Error(`unknown piece ${id}`);
    const model = await loadPartModel(entry.url, {
      maxTextureSize: profile.maxTextureSize,
      maxAnisotropy: Math.min(profile.maxAnisotropy, renderer.capabilities.getMaxAnisotropy()),
      decodeConcurrency: profile.maxConcurrentDecodes,
    });
    if (entry.model) unloadPiece(id);
    model.userData = { ...model.userData, id, kind: 'built' };
    const meshes = [];
    model.traverse((obj) => {
      if (obj.isMesh) {
        obj.userData = { id, kind: 'built' };
        meshes.push(obj);
      }
    });
    entry.group.add(model);
    entry.model = model;
    entry.meshes = meshes;
    entry.proxy.visible = false;
    removePickTargets([entry.proxy]);
    pickTargets.push(...meshes);
    const box = new THREE.Box3().setFromObject(model);
    if (Number.isFinite(box.max.y)) entry.height = Math.max(12, box.max.y);
    return { bytes: model.userData.gpu?.bytes };
  }

  function unloadPiece(id) {
    const entry = builtGroups.get(id);
    if (!entry || !entry.model) return;
    removePickTargets(entry.meshes);
    disposeModel(entry.model);
    entry.model = null;
    entry.meshes = [];
    entry.proxy.visible = true;
    if (!pickTargets.includes(entry.proxy)) pickTargets.push(entry.proxy);
  }

  const streamer = new PieceStreamer({
    profile,
    load: loadPiece,
    unload: unloadPiece,
    onError: (id, err) => console.error(`Failed loading ${id}:`, err),
  });

  function registerBuilt(item, c) {
    const group = new THREE.Group();
    group.position.set(c.x, 0, c.z);
    group.userData = { id: item.id, kind: 'built' };
    const proxy = makeProxy(item.id);
    group.add(proxy);
    scene.add(group);
    pickTargets.push(proxy);
    builtGroups.set(item.id, {
      group,
      proxy,
      model: null,
      meshes: [],
      url: item.part.gltfUrl,
      center: c,
      height: item.geometry?.height_m ?? 18,
    });
    plateEls.set(item.id, makePlate(item));
    streamer.add(item.id, { x: c.x, y: 4, z: c.z });
  }

  // Where the camera is, plus where it is heading, so pieces are resident before they come into view.
  function streamFocus() {
    if (mode === 'orbit') return [{ x: target.x, y: target.y, z: target.z }];
    const yaw = walkYaw + lookOffsetYaw;
    const ahead = CHAMBER_PITCH * 1.5;
    return [
      { x: walkPos.x, y: walkPos.y, z: walkPos.z },
      { x: walkPos.x + Math.sin(yaw) * ahead, y: walkPos.y, z: walkPos.z + Math.cos(yaw) * ahead },
    ];
  }

  function updateAtmosphere() {
    // The walk-through fog is far too thick for the pulled-back exterior views; thin it with distance.
    if (mode === 'orbit') {
      scene.fog.density = fogDensityForDistance(BASE_FOG_DENSITY, sphRadius * 1.25);
      renderer.toneMappingExposure = BASE_EXPOSURE * 1.45;
    } else {
      scene.fog.density = BASE_FOG_DENSITY;
      renderer.toneMappingExposure = BASE_EXPOSURE;
    }
  }

  const openWireframes = new Map();
  const plateEls = new Map();
  const pickTargets = [];
  const keys = new Set();

  function rebuildRail() {
    const builtIndices = [...builtGroups.values()].map((e) => e.center.index).sort((a, b) => a - b);
    const maxBuiltIdx = builtIndices.length ? Math.max(...builtIndices) : 0;
    builtCount = Math.max(1, maxBuiltIdx + 1);

    const posPts = [];
    const lookPts = [];

    // Approach just outside Room 1 entry portal
    posPts.push(new THREE.Vector3(0.0, 4.1, 18.0));
    lookPts.push(new THREE.Vector3(0.0, 4.6, 0.0));

    for (let i = 0; i <= maxBuiltIdx; i++) {
      const cz = -i * CHAMBER_PITCH;
      const entryZ = cz + CHAMBER_PITCH * 0.5;
      const exitZ = cz - CHAMBER_PITCH * 0.5;

      // Pass cleanly through entry portal centerline
      posPts.push(new THREE.Vector3(0.0, 3.9, entryZ - 1.5));
      lookPts.push(new THREE.Vector3(0.0, 4.5, cz - 4.0));

      // Inside chamber: gently offset around Room 1's central armillary pedestal so we frame it cleanly
      if (i === 0) {
        for (const [x,y,z] of observatoryPass()) {
          posPts.push(new THREE.Vector3(x,y,z));
          lookPts.push(new THREE.Vector3(z > 0 ? 2 : 1, z > 4 ? 6.3 : 4, z - 12));
        }
      } else {
        const midX = i % 2 === 1 ? -.45 : .45;
        const midY = i === 1 ? 3.65 : 4.05;
        posPts.push(new THREE.Vector3(midX, midY, cz + 2.5));
        lookPts.push(new THREE.Vector3(0, 4.8, cz - 10));
        posPts.push(new THREE.Vector3(midX * .55, midY + .1, cz - 5));
        lookPts.push(new THREE.Vector3(0, 4.2, exitZ - 8));
      }

      // Align cleanly through exit archway
      posPts.push(new THREE.Vector3(0.0, 3.85, exitZ + 1.5));
      lookPts.push(new THREE.Vector3(0.0, 4.2, exitZ - 16.0));
    }

    // Emerge slightly past the final built exit portal to peer into the foggy wireframe future portals
    const endZ = -maxBuiltIdx * CHAMBER_PITCH - CHAMBER_PITCH * 0.5 - 4.5;
    posPts.push(new THREE.Vector3(0.0, 4.0, endZ));
    lookPts.push(new THREE.Vector3(0.0, 4.4, endZ - 42.0));

    railCurve = new THREE.CatmullRomCurve3(posPts, false, 'centripetal', 0.45);
    railLookCurve = new THREE.CatmullRomCurve3(lookPts, false, 'centripetal', 0.45);
    railLengthM = Math.max(30, railCurve.getLength());
  }

  function applyRailSample(t) {
    if (!railCurve || !railLookCurve) return;
    const clamped = THREE.MathUtils.clamp(t, 0, 1);
    const p = railCurve.getPointAt(clamped);
    const look = railLookCurve.getPoint(railCurve.getUtoTmapping(clamped));
    walkPos.copy(p);
    const dir = look.clone().sub(p).normalize();
    walkYaw = Math.atan2(dir.x, dir.z);
    walkPitch = Math.asin(THREE.MathUtils.clamp(dir.y, -0.75, 0.75));
  }

  function syncCamera() {
    if (mode === 'orbit') {
      const sinP = Math.sin(sphPhi);
      camera.position.set(
        target.x + sphRadius * sinP * Math.sin(sphTheta),
        Math.max(1.2, target.y + sphRadius * Math.cos(sphPhi)),
        target.z + sphRadius * sinP * Math.cos(sphTheta),
      );
      camera.lookAt(target);
    } else {
      const yaw = walkYaw + lookOffsetYaw;
      const pitch = THREE.MathUtils.clamp(walkPitch + lookOffsetPitch, -0.75, 0.85);
      camera.position.copy(walkPos);
      const look = new THREE.Vector3(
        walkPos.x + Math.sin(yaw) * Math.cos(pitch) * 20,
        walkPos.y + Math.sin(pitch) * 20,
        walkPos.z + Math.cos(yaw) * Math.cos(pitch) * 20,
      );
      camera.lookAt(look);
    }
    updateAtmosphere();
    streamDirty = true;
  }

  function fitScale() {
    return framingScale(camera.aspect);
  }

  function setFlyPlaying(next) {
    const val = Boolean(next);
    if (val) {
      if (mode !== 'fly') {
        mode = 'fly';
        onModeChange?.('fly');
      }
      // Re-sync rail progress smoothly to current Z position if paused manually
      if (railCurve) {
        const startZ = 18.0;
        const endZ = -(builtCount - 1) * CHAMBER_PITCH - CHAMBER_PITCH * 0.5 - 4.5;
        const span = startZ - endZ;
        if (span > 1) {
          flyProgress = THREE.MathUtils.clamp((startZ - walkPos.z) / span, 0, 0.99);
        }
      }
      lookOffsetYaw = 0;
      lookOffsetPitch = 0;
    }
    flyPlaying = val;
    onPlayChange?.(flyPlaying);
  }

  function toggleFlyPlaying() {
    setFlyPlaying(!flyPlaying);
    return flyPlaying;
  }

  function getChainMidZ() {
    return -((builtCount - 1) * CHAMBER_PITCH) * 0.5;
  }

  function focusPreset(name) {
    // Exterior views frame a run of at most OVERVIEW_MAX_CHAMBERS around the chamber the visitor is
    // in. Framing the whole chain stops working once it is long: the camera ends up past the far plane.
    const shown = Math.min(builtCount, OVERVIEW_MAX_CHAMBERS);
    const span = Math.max(CHAMBER_PITCH, shown * CHAMBER_PITCH);
    let midZ = getChainMidZ();
    if (builtCount > shown) {
      const here = THREE.MathUtils.clamp(Math.round(-walkPos.z / CHAMBER_PITCH), 0, builtCount - 1);
      const first = THREE.MathUtils.clamp(here - Math.floor(shown / 2), 0, builtCount - shown);
      midZ = -(first + (shown - 1) * 0.5) * CHAMBER_PITCH;
    }
    if (name === 'elevation') {
      mode = 'orbit';
      flyPlaying = false;
      onPlayChange?.(false);
      onModeChange?.('elevation');
      target.set(0, 8.5, midZ);
      const off = new THREE.Vector3(span * 1.12, 10.5, 0);
      sphRadius = off.length() * fitScale();
      sphTheta = Math.atan2(off.x, off.z);
      sphPhi = Math.acos(THREE.MathUtils.clamp(off.y / sphRadius, -0.98, 0.98));
      syncCamera();
      return;
    }
    if (name === 'fly') {
      mode = 'fly';
      onModeChange?.('fly');
      lookOffsetYaw = 0;
      lookOffsetPitch = 0;
      setFlyPlaying(true);
      applyRailSample(flyProgress);
      syncCamera();
      return;
    }
    // Default 'orbit' 3/4 cutaway overview of stitched chain
    mode = 'orbit';
    flyPlaying = false;
    onPlayChange?.(false);
    onModeChange?.('orbit');
    target.set(0, 7.5, midZ);
    const off = new THREE.Vector3(span * 0.72, 26, span * 0.56);
    sphRadius = off.length() * fitScale();
    sphTheta = Math.atan2(off.x, off.z);
    sphPhi = Math.acos(THREE.MathUtils.clamp(off.y / sphRadius, -0.98, 0.98));
    syncCamera();
  }

  function setMode(nextMode) {
    if (nextMode === 'fly') {
      focusPreset('fly');
    } else if (nextMode === 'elevation') {
      focusPreset('elevation');
    } else {
      focusPreset('orbit');
    }
  }

  function focusChamberInterior(id) {
    const c = chamberCenter(id);
    if (!c) return;
    mode = 'fly';
    flyPlaying = false;
    onPlayChange?.(false);
    onModeChange?.('fly');
    lookOffsetYaw = 0;
    lookOffsetPitch = 0;
    const entryOffset = c.index === 0 ? 11.2 : 11.6;
    const xOff = c.index === 0 ? 2.4 : 0.0;
    walkPos.set(xOff, 3.85, c.z + entryOffset);
    walkYaw = Math.PI - (c.index === 0 ? 0.14 : 0);
    walkPitch = 0.05;
    syncCamera();
  }

  function focusChamber(id, { interior = false } = {}) {
    const c = chamberCenter(id);
    if (!c) return;
    if (interior || builtGroups.has(id)) {
      if (interior) {
        focusChamberInterior(id);
        return;
      }
    }
    mode = 'orbit';
    flyPlaying = false;
    onPlayChange?.(false);
    onModeChange?.('orbit');
    const entry = builtGroups.get(id);
    const h = entry?.height ?? 16;
    target.set(0, Math.min(10, h * 0.42), c.z);
    sphRadius = 46 * fitScale();
    sphTheta = 0.78;
    sphPhi = 1.16;
    syncCamera();
  }

  function stepWalk(forward, strafe) {
    if (mode !== 'fly') {
      mode = 'fly';
      onModeChange?.('fly');
    }
    if (flyPlaying) {
      flyPlaying = false;
      onPlayChange?.(false);
    }
    const yaw = walkYaw + lookOffsetYaw;
    const fwdX = Math.sin(yaw);
    const fwdZ = Math.cos(yaw);
    const rightX = -Math.cos(yaw);
    const rightZ = Math.sin(yaw);
    const minZ = -(CHAMBER_COUNT - 1) * CHAMBER_PITCH - 18;
    const maxZ = 24;
    walkPos.x = THREE.MathUtils.clamp(walkPos.x + fwdX * forward + rightX * strafe, -11.5, 11.5);
    walkPos.z = THREE.MathUtils.clamp(walkPos.z + fwdZ * forward + rightZ * strafe, minZ, maxZ);
    syncCamera();
  }

  function resize() {
    const w = Math.max(320, container.clientWidth);
    const h = Math.max(320, container.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  }

  function makePlate(item) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'maker-plate';
    btn.dataset.id = item.id;
    btn.dataset.short = item.id.toUpperCase();
    const titleSpan = document.createElement('span');
    titleSpan.className = 'plate-title';
    titleSpan.textContent = `${item.id.toUpperCase()} · ${item.part?.title ?? item.title}`;
    const makerSpan = document.createElement('span');
    makerSpan.className = 'plate-maker';
    makerSpan.textContent = item.builder ? `by ${item.builder}` : 'Built chamber';
    btn.append(titleSpan, makerSpan);
    btn.classList.toggle('is-selected', item.id === selectedId);
    btn.addEventListener('click', () => onSelect?.(item.id));
    plateLayer.appendChild(btn);
    return btn;
  }

  function selectItem(id) {
    selectedId = id;
    for (const [k, el] of plateEls.entries()) {
      el.classList.toggle('is-selected', k === id);
    }
    for (const [k, wf] of openWireframes.entries()) {
      const isSel = k === id;
      wf.userData.primaryMat.opacity = isSel ? 0.96 : 0.48;
      wf.userData.subtleMat.opacity = isSel ? 0.56 : 0.18;
    }
  }

  async function loadIndex(index) {
    const builtIndices = [];
    for (const item of index.items) {
      const c = chamberCenter(item.id);
      if (!c) continue;
      if (item.built && item.part?.gltfUrl) {
        registerBuilt(item, c);
        builtIndices.push(c.index);
      } else {
        const wf = buildOpenSlotWireframe(item, c.z, item.id === selectedId);
        scene.add(wf);
        openWireframes.set(item.id, wf);

        const hit = new THREE.Mesh(
          new THREE.BoxGeometry(24, 14, CHAMBER_PITCH - 2),
          new THREE.MeshBasicMaterial({ visible: false }),
        );
        hit.position.set(0, 7, c.z);
        hit.userData = { id: item.id, kind: 'open' };
        scene.add(hit);
        pickTargets.push(hit);
      }
    }

    rebuildJunctions(builtIndices);
    rebuildRail();
    if (mode === 'fly') {
      applyRailSample(flyProgress);
      syncCamera();
    } else {
      focusPreset('orbit');
    }
    // Bring in the pieces around the camera (nearest first, within the device budget) before returning.
    streamer.update(streamFocus());
    await streamer.whenIdle();
  }

  // Build replay: pieces not yet built at the scrubbed moment are hidden and give their GPU memory
  // back; scrubbing forward again streams them back in.
  function setVisibleIds(visibleSet) {
    for (const [id, entry] of builtGroups.entries()) {
      const show = !visibleSet || visibleSet.has(id);
      entry.group.visible = show;
      streamer.setHidden(id, !show);
      const plate = plateEls.get(id);
      if (plate) plate.style.display = show ? '' : 'none';
    }
    streamer.update(streamFocus());
  }

  // Pointer orbit / interior look + click picking
  let dragging = false;
  let moved = false;
  let lastX = 0;
  let lastY = 0;
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  renderer.domElement.addEventListener('pointerdown', (e) => {
    dragging = true;
    moved = false;
    lastX = e.clientX;
    lastY = e.clientY;
    renderer.domElement.setPointerCapture(e.pointerId);
  });

  renderer.domElement.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    if (Math.hypot(dx, dy) > 3) moved = true;
    lastX = e.clientX;
    lastY = e.clientY;
    if (mode === 'orbit') {
      sphTheta -= dx * 0.006;
      sphPhi = THREE.MathUtils.clamp(sphPhi - dy * 0.005, 0.16, Math.PI * 0.49);
    } else if (flyPlaying) {
      lookOffsetYaw = THREE.MathUtils.clamp(lookOffsetYaw - dx * 0.0045, -1.25, 1.25);
      lookOffsetPitch = THREE.MathUtils.clamp(lookOffsetPitch - dy * 0.0038, -0.55, 0.65);
    } else {
      walkYaw -= dx * 0.005;
      walkPitch = THREE.MathUtils.clamp(walkPitch - dy * 0.004, -0.55, 0.72);
    }
    syncCamera();
  });

  renderer.domElement.addEventListener('pointerup', (e) => {
    dragging = false;
    if (!moved) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickTargets, false);
      if (hits.length > 0 && hits[0].object.userData?.id) {
        onSelect?.(hits[0].object.userData.id);
      }
    }
  });

  renderer.domElement.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (mode === 'orbit') {
      sphRadius = THREE.MathUtils.clamp(sphRadius * (1 + e.deltaY * 0.0012), 18, 280);
      syncCamera();
    } else {
      stepWalk(-Math.sign(e.deltaY) * 4.5, 0);
    }
  }, { passive: false });

  window.addEventListener('keydown', (e) => {
    if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    keys.add(e.code);
  });
  window.addEventListener('keyup', (e) => keys.delete(e.code));
  window.addEventListener('resize', resize);

  // Live portal construction beacons on actively claimed slots
  const beaconGroups = new Map();
  const beaconPlates = new Map();
  const risingModels = [];
  const gantryMat = new THREE.MeshStandardMaterial({ color: 0xd98a26, roughness: 0.4, metalness: 0.55 });
  const pulseBeaconMat = new THREE.MeshStandardMaterial({
    color: 0xffc857,
    emissive: 0xff8c1a,
    emissiveIntensity: 1.8,
    roughness: 0.2,
  });

  function makePortalBeaconGroup(center) {
    const g = new THREE.Group();
    g.position.set(0, 0, center.z);
    const leftPost = new THREE.Mesh(new THREE.BoxGeometry(0.45, 10.5, 0.45), gantryMat);
    leftPost.position.set(-5.6, 5.25, 0);
    const rightPost = new THREE.Mesh(new THREE.BoxGeometry(0.45, 10.5, 0.45), gantryMat);
    rightPost.position.set(5.6, 5.25, 0);
    const beam = new THREE.Mesh(new THREE.BoxGeometry(11.8, 0.45, 0.45), gantryMat);
    beam.position.set(0, 10.5, 0);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(1.4, 0.14, 10, 28), pulseBeaconMat);
    ring.position.set(0, 12.2, 0);
    g.add(leftPost, rightPost, beam, ring);
    g.userData = { ring, center, height: 13.5 };
    return g;
  }

  function setLiveConstruction(liveMap) {
    const active = liveMap instanceof Map ? liveMap : new Map();
    for (const [id, bg] of beaconGroups.entries()) {
      if (!active.has(id) || builtGroups.has(id)) {
        scene.remove(bg);
        beaconGroups.delete(id);
        const pel = beaconPlates.get(id);
        if (pel) { pel.remove(); beaconPlates.delete(id); }
      }
    }
    for (const [id, info] of active.entries()) {
      if (builtGroups.has(id) || beaconGroups.has(id)) continue;
      const c = chamberCenter(id);
      if (!c) continue;
      const bg = makePortalBeaconGroup(c);
      scene.add(bg);
      beaconGroups.set(id, bg);
      const badge = document.createElement('div');
      badge.className = 'maker-plate is-live';
      badge.dataset.short = id.toUpperCase();
      const strong = document.createElement('span');
      strong.className = 'plate-title';
      strong.textContent = `${id.toUpperCase()} · Sculpting now`;
      const span = document.createElement('span');
      span.className = 'plate-maker';
      span.textContent = typeof info === 'string' ? info : (info?.handle || 'Builder active');
      badge.append(strong, span);
      plateLayer.appendChild(badge);
      beaconPlates.set(id, badge);
    }
  }

  async function installLivePiece(item) {
    if (!item || !item.id || builtGroups.has(item.id) || !item.part?.gltfUrl) return;
    const c = chamberCenter(item.id);
    if (!c) return;
    registerBuilt(item, c);
    const entry = builtGroups.get(item.id);
    entry.group.scale.set(1, 0.04, 1);
    risingModels.push({ model: entry.group, progress: 0.04 });
    const wf = openWireframes.get(item.id);
    if (wf) { scene.remove(wf); openWireframes.delete(item.id); }
    const bg = beaconGroups.get(item.id);
    if (bg) { scene.remove(bg); beaconGroups.delete(item.id); }
    const bp = beaconPlates.get(item.id);
    if (bp) { bp.remove(); beaconPlates.delete(item.id); }
    rebuildJunctions([...builtGroups.values()].map((e) => e.center.index));
    rebuildRail();
    streamDirty = true;
  }

  const proj = new THREE.Vector3();
  const plateOverlay = createPlateOverlay();
  const plateItems = [];
  let plateW = 0;
  let plateH = 0;
  function pushPlate(id, el, x, y, z) {
    proj.set(x, y, z);
    const depth = camera.position.distanceTo(proj);
    proj.project(camera);
    plateItems.push({
      id,
      el,
      x: (proj.x * 0.5 + 0.5) * plateW,
      y: (-proj.y * 0.5 + 0.5) * plateH,
      depth,
      behind: proj.z > 1 || proj.z < -1,
    });
  }
  // Plates are laid out together each frame: the selected and nearest ones in full, nudged apart
  // and kept inside the canvas, the rest collapsed to their id or hidden (see plate-layout.js).
  function updatePlates() {
    plateW = renderer.domElement.clientWidth;
    plateH = renderer.domElement.clientHeight;
    const hidePlates = mode === 'fly';
    plateItems.length = 0;
    for (const [id, entry] of builtGroups.entries()) {
      const el = plateEls.get(id);
      if (!el || !entry.group.visible) continue;
      if (hidePlates) {
        plateOverlay.hide(el);
        continue;
      }
      pushPlate(id, el, 0, entry.height + 2.5, entry.center.z);
    }
    for (const [id, bg] of beaconGroups.entries()) {
      const el = beaconPlates.get(id);
      if (!el) continue;
      if (hidePlates) {
        plateOverlay.hide(el);
        continue;
      }
      pushPlate(`live:${id}`, el, 0, bg.userData.height + 2, bg.userData.center.z);
    }
    plateOverlay.apply(plateItems, { width: plateW, height: plateH, selectedId });
  }

  let raf = 0;
  let lastTime = performance.now();
  let lastActiveChamberId = null;

  function updateActiveChamber() {
    if (mode !== 'fly' || !onChamberPass) return;
    const idx = Math.max(0, Math.min(CHAMBER_COUNT - 1, Math.round(-walkPos.z / CHAMBER_PITCH)));
    const id = `p${String(idx + 1).padStart(3, '0')}`;
    if (id !== lastActiveChamberId) {
      lastActiveChamberId = id;
      onChamberPass(id);
    }
  }

  function tick(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) * 0.001));
    lastTime = now;

    if (mode === 'fly') {
      const spd = 16.0 * dt;
      if (keys.has('KeyW') || keys.has('ArrowUp')) stepWalk(spd, 0);
      if (keys.has('KeyS') || keys.has('ArrowDown')) stepWalk(-spd, 0);
      if (keys.has('KeyA') || keys.has('ArrowLeft')) stepWalk(0, -spd * 0.75);
      if (keys.has('KeyD') || keys.has('ArrowRight')) stepWalk(0, spd * 0.75);

      if (flyPlaying && railCurve) {
        if (flyHold > 0) {
          flyHold -= dt;
          if (flyHold <= 0) {
            flyProgress = 0;
          }
        } else {
          // Smooth ~2.65 m/s glide through connected chambers
          const speedFraction = 2.65 / railLengthM;
          flyProgress += dt * speedFraction;
          if (flyProgress >= 1) {
            flyProgress = 1;
            flyHold = 1.6;
          }
        }
        applyRailSample(flyProgress);
        // Gentle relax of manual look offset during auto-flight
        if (!dragging) {
          lookOffsetYaw *= Math.pow(0.25, dt);
          lookOffsetPitch *= Math.pow(0.25, dt);
        }
        syncCamera();
      }
    }

    const nowSec = now * 0.001;
    // Warm subtle candlelight flicker on portal junction sconces
    lightPool.step(dt);
    for (const slot of lightPool.slots) {
      if (!slot.def) continue;
      const flick = slot.def.flicker ? 0.95 + 0.05 * Math.sin(nowSec * 2.4 + slot.def.phase) : 1;
      slot.light.intensity = slot.def.intensity * flick * slot.fade;
    }

    // Re-plan which pieces and lights are resident a few times a second, sooner after a camera jump.
    streamClock += dt;
    if (streamClock > 0.25 && (streamDirty || streamClock > 1)) {
      streamClock = 0;
      streamDirty = false;
      streamer.update(streamFocus());
      lightPool.update(lightFocus());
    }

    for (const bg of beaconGroups.values()) {
      bg.userData.ring.rotation.y = nowSec * 1.1;
      const pulse = 0.9 + 0.18 * Math.sin(nowSec * 3.5);
      bg.userData.ring.scale.set(pulse, pulse, pulse);
    }

    for (let i = risingModels.length - 1; i >= 0; i--) {
      const r = risingModels[i];
      r.progress = Math.min(1, r.progress + dt * 1.4);
      r.model.scale.set(1, r.progress, 1);
      if (r.progress >= 1) risingModels.splice(i, 1);
    }

    renderer.render(scene, camera);
    updatePlates();
    updateActiveChamber();
    raf = requestAnimationFrame(tick);
  }

  function getStats() {
    return {
      tier: profile.tier,
      pixelRatio: renderer.getPixelRatio(),
      shadowMapSize: profile.shadowMapSize,
      maxTextureSize: profile.maxTextureSize,
      pointLights: lightPool.size,
      lightPositions: lightPool.defCount,
      pieces: streamer.stats(),
      render: { ...renderer.info.render },
      memory: { ...renderer.info.memory },
    };
  }
  window.__viewerStats = getStats;

  resize();
  rebuildRail();
  applyRailSample(0);
  syncCamera();
  raf = requestAnimationFrame(tick);

  return {
    loadIndex,
    focusPreset,
    focusChamber,
    focusChamberInterior,
    focusPlot: focusChamber,
    setMode,
    setFlyPlaying,
    toggleFlyPlaying,
    isFlyPlaying: () => flyPlaying,
    getMode: () => mode,
    setVisibleIds,
    selectItem,
    stepWalk,
    setLiveConstruction,
    installLivePiece,
    getStats,
    dispose() {
      cancelAnimationFrame(raf);
      for (const id of builtGroups.keys()) unloadPiece(id);
      proxyShellGeo.dispose();
      proxyWallMat.dispose();
      proxyOpenMat.dispose();
      envRT.dispose();
      renderer.dispose();
    },
  };
}

export const createCityViewer = createCorridorViewer;
