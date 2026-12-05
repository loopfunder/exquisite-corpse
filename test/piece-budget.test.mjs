import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PieceStreamer,
  QUALITY_TIERS,
  capTextureSize,
  detectDeviceProfile,
  estimatePieceTextureBytes,
  estimateTextureBytes,
  fitOrbitToPoints,
  fogDensityForDistance,
  framingScale,
  pickNearestLights,
  planResidency,
  profileFromEnvironment,
  projectSceneTextureBytes,
} from '../src/piece-budget.js';

const MB = 1024 * 1024;
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1';
const PIXEL = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15';

test('desktop keeps its existing pixel ratio cap of 2', () => {
  const p = detectDeviceProfile({ userAgent: MAC, devicePixelRatio: 3, maxTouchPoints: 0 });
  assert.equal(p.tier, 'desktop');
  assert.equal(p.mobile, false);
  assert.equal(p.pixelRatio, 2);
  assert.equal(p.shadowMapSize, 2048);
  assert.equal(detectDeviceProfile({ userAgent: MAC, devicePixelRatio: 1 }).pixelRatio, 1);
});

test('phones are capped at 1.5x with a smaller shadow map and texture size', () => {
  const p = detectDeviceProfile({ userAgent: IPHONE, devicePixelRatio: 3, maxTouchPoints: 5, screenWidth: 390, screenHeight: 844, hardwareConcurrency: 4 });
  assert.equal(p.tier, 'mobile');
  assert.equal(p.pixelRatio, 1.5);
  assert.equal(p.shadowMapSize, 1024);
  assert.equal(p.softShadows, false);
  assert.equal(p.maxTextureSize, 1024);
  assert.ok(p.maxAnisotropy <= 2);
  assert.ok(p.textureBudgetBytes <= 200 * MB);
  const android = detectDeviceProfile({ userAgent: PIXEL, devicePixelRatio: 2.625, deviceMemory: 8, hardwareConcurrency: 8 });
  assert.equal(android.tier, 'mobile');
  assert.equal(android.pixelRatio, 1.5);
});

test('ipad reporting a desktop user agent is still treated as mobile', () => {
  const p = detectDeviceProfile({ userAgent: MAC, platform: 'MacIntel', maxTouchPoints: 5, devicePixelRatio: 2 });
  assert.equal(p.mobile, true);
  assert.equal(p.pixelRatio, 1.5);
});

test('low-end phones get the tightest caps', () => {
  const lowAndroid = detectDeviceProfile({ userAgent: PIXEL, devicePixelRatio: 2, deviceMemory: 2, hardwareConcurrency: 8 });
  assert.equal(lowAndroid.tier, 'lowEndMobile');
  assert.equal(lowAndroid.pixelRatio, 1.25);
  assert.equal(lowAndroid.shadowMapSize, 512);
  assert.equal(lowAndroid.maxTextureSize, 512);
  const fewCores = detectDeviceProfile({ userAgent: PIXEL, devicePixelRatio: 2, hardwareConcurrency: 4 });
  assert.equal(fewCores.tier, 'lowEndMobile');
  const iphoneSe = detectDeviceProfile({ userAgent: IPHONE, devicePixelRatio: 2, screenWidth: 375, screenHeight: 667, hardwareConcurrency: 2 });
  assert.equal(iphoneSe.tier, 'lowEndMobile');
  assert.equal(detectDeviceProfile({ userAgent: PIXEL, devicePixelRatio: 1 }).pixelRatio, 1);
});

test('the url can force a tier and lower the piece cap', () => {
  const win = (search, ua = MAC) => ({ navigator: { userAgent: ua, maxTouchPoints: 0 }, screen: { width: 1440, height: 900 }, devicePixelRatio: 2, location: { search } });
  assert.equal(profileFromEnvironment(win('')).tier, 'desktop');
  const forced = profileFromEnvironment(win('?quality=mobile'));
  assert.equal(forced.tier, 'mobile');
  assert.equal(forced.pixelRatio, 1.5);
  assert.equal(profileFromEnvironment(win('?quality=low')).tier, 'lowEndMobile');
  assert.equal(profileFromEnvironment(win('?quality=bogus')).tier, 'desktop');
  assert.equal(profileFromEnvironment(win('?pieces=3')).maxLivePieces, 3);
  assert.equal(profileFromEnvironment(win('?pieces=999')).maxLivePieces, QUALITY_TIERS.desktop.maxLivePieces);
  assert.equal(profileFromEnvironment(win('?pieces=0')).maxLivePieces, QUALITY_TIERS.desktop.maxLivePieces);
  assert.equal(profileFromEnvironment(undefined).tier, 'desktop');
});

test('texture memory estimate matches RGBA8 with mips', () => {
  assert.equal(estimateTextureBytes(2048, 2048, { mipmaps: false }), 16 * MB);
  assert.equal(Math.round(estimateTextureBytes(2048, 2048) / MB), 21);
  assert.equal(estimateTextureBytes(0, 0), 0);
  assert.deepEqual(capTextureSize(2048, 2048, 1024), { width: 1024, height: 1024, scaled: true });
  assert.deepEqual(capTextureSize(4096, 1024, 1024), { width: 1024, height: 256, scaled: true });
  assert.deepEqual(capTextureSize(512, 256, 1024), { width: 512, height: 256, scaled: false });
  const sizes = Array.from({ length: 3 }, () => ({ width: 2048, height: 2048 }));
  assert.equal(estimatePieceTextureBytes(sizes, 1024), 3 * estimateTextureBytes(1024, 1024));
});

test('scaling cliff: eager 2K pieces blow a phone budget, the caps hold it', () => {
  const twoK = { texturesPerPiece: 12, textureSize: 2048 };
  const eager30 = projectSceneTextureBytes({ pieces: 30, ...twoK });
  const eager60 = projectSceneTextureBytes({ pieces: 60, ...twoK });
  assert.ok(eager30.eagerBytes > 7.5 * 1024 * MB, '30 pieces of 12 x 2K maps is over 7.5 GB');
  assert.ok(eager60.eagerBytes > 15 * 1024 * MB);
  // A single such piece is already ~256 MB: two of them cross a 400 MB tab budget.
  assert.ok(projectSceneTextureBytes({ pieces: 2, ...twoK }).eagerBytes > 400 * MB);

  for (const pieces of [30, 60]) {
    for (const tier of [QUALITY_TIERS.mobile, QUALITY_TIERS.lowEndMobile]) {
      const capped = projectSceneTextureBytes({ pieces, ...twoK, ...tier });
      assert.ok(capped.residentBytes <= tier.textureBudgetBytes, `${tier.tier} ${pieces}`);
      assert.ok(capped.livePieces >= 1);
    }
  }
});

function grid(n, pitch = 29) {
  return Array.from({ length: n }, (_, i) => ({ id: `p${String(i + 1).padStart(3, '0')}`, position: { x: 0, y: 0, z: -i * pitch }, state: 'unloaded' }));
}

test('residency plan keeps the nearest pieces within count and byte limits', () => {
  const pieces = grid(30).map((p) => ({ ...p, bytes: 40 * MB }));
  const plan = planResidency({ pieces, focusPoints: [{ x: 0, y: 0, z: -29 * 10 }], maxLivePieces: 8, textureBudgetBytes: 160 * MB });
  assert.equal(plan.keep.size, 4, '160 MB / 40 MB');
  assert.ok(plan.keep.has('p011'));
  assert.ok(plan.plannedBytes <= 160 * MB);
  for (const id of plan.keep) {
    const n = Number(id.slice(1));
    assert.ok(Math.abs(n - 11) <= 2, `${id} is near the camera`);
  }
  const byCount = planResidency({ pieces, focusPoints: [{ x: 0, y: 0, z: 0 }], maxLivePieces: 3, textureBudgetBytes: Infinity });
  assert.deepEqual([...byCount.keep].sort(), ['p001', 'p002', 'p003']);
});

test('residency plan always keeps one piece, honours pins and look-ahead, and evicts the rest', () => {
  const huge = grid(5).map((p) => ({ ...p, bytes: 500 * MB }));
  const one = planResidency({ pieces: huge, focusPoints: [{ x: 0, y: 0, z: -58 }], maxLivePieces: 8, textureBudgetBytes: 160 * MB });
  assert.deepEqual([...one.keep], ['p003']);

  const pieces = grid(10).map((p, i) => ({ ...p, bytes: 10 * MB, state: i < 3 ? 'loaded' : 'unloaded', pinned: p.id === 'p010' }));
  const plan = planResidency({
    pieces,
    focusPoints: [{ x: 0, y: 0, z: -29 * 6 }, { x: 0, y: 0, z: -29 * 8 }],
    maxLivePieces: 4,
    textureBudgetBytes: 1024 * MB,
  });
  assert.ok(plan.keep.has('p010'), 'pinned piece stays');
  assert.ok(plan.keep.has('p007') && plan.keep.has('p009'), 'camera and look-ahead pieces load');
  assert.deepEqual(plan.evict.sort(), ['p001', 'p002', 'p003']);
  assert.ok(plan.load.includes('p007'));

  const hidden = planResidency({
    pieces: [{ id: 'a', position: { x: 0, y: 0, z: 0 }, state: 'loaded', hidden: true, bytes: MB }, { id: 'b', position: { x: 0, y: 0, z: 5 }, state: 'unloaded', failed: true }],
    focusPoints: [{ x: 0, y: 0, z: 0 }],
    maxLivePieces: 4,
    textureBudgetBytes: 100 * MB,
  });
  assert.equal(hidden.keep.size, 0);
  assert.deepEqual(hidden.evict, ['a']);
  assert.deepEqual(hidden.load, []);
});

test('residency plan does not thrash between two equally distant pieces', () => {
  const pieces = [
    { id: 'a', position: { x: 0, y: 0, z: -10 }, state: 'loaded', bytes: MB },
    { id: 'b', position: { x: 0, y: 0, z: 10.5 }, state: 'unloaded', bytes: MB },
  ];
  const plan = planResidency({ pieces, focusPoints: [{ x: 0, y: 0, z: 0.5 }], maxLivePieces: 1, textureBudgetBytes: 100 * MB });
  assert.deepEqual([...plan.keep], ['a'], 'the resident piece wins a near tie');
  assert.deepEqual(plan.evict, []);
});

function fakeHost({ bytesFor, failIds = new Set(), delay = 0 }) {
  const live = new Map();
  const log = { loads: 0, unloads: 0, maxLive: 0, maxBytes: 0, errors: [] };
  const sum = () => [...live.values()].reduce((a, b) => a + b, 0);
  return {
    live,
    log,
    load: async (id) => {
      if (delay) await new Promise((r) => setTimeout(r, delay));
      else await Promise.resolve();
      if (failIds.has(id)) throw new Error(`bad piece ${id}`);
      const bytes = bytesFor(id);
      live.set(id, bytes);
      log.loads++;
      log.maxLive = Math.max(log.maxLive, live.size);
      log.maxBytes = Math.max(log.maxBytes, sum());
      return { bytes };
    },
    unload: (id) => {
      if (live.delete(id)) log.unloads++;
    },
    onError: (id, err) => log.errors.push(`${id}: ${err.message}`),
  };
}

test('stress: flying past 60 pieces of 2K maps never exceeds the phone budget', async () => {
  for (const tier of [QUALITY_TIERS.mobile, QUALITY_TIERS.lowEndMobile]) {
    const perPiece = estimatePieceTextureBytes(Array.from({ length: 12 }, () => ({ width: 2048, height: 2048 })), tier.maxTextureSize);
    const host = fakeHost({ bytesFor: () => perPiece });
    const streamer = new PieceStreamer({ profile: tier, ...host });
    const pieces = grid(60);
    for (const p of pieces) streamer.add(p.id, p.position);

    for (let z = 20; z > -29 * 60; z -= 7) {
      streamer.update([{ x: 0, y: 4, z }, { x: 0, y: 4, z: z - 43 }]);
      await streamer.whenIdle();
      const actual = [...host.live.values()].reduce((a, b) => a + b, 0);
      assert.ok(host.live.size <= tier.maxLivePieces, `${tier.tier}: ${host.live.size} live at z=${z}`);
      assert.ok(actual <= tier.textureBudgetBytes, `${tier.tier}: ${Math.round(actual / MB)} MB at z=${z}`);
      assert.ok(host.live.size >= 1, 'the chamber around the camera is resident');
      const n = Math.max(1, Math.min(60, Math.round(-z / 29) + 1));
      const here = `p${String(n).padStart(3, '0')}`;
      // Near a doorway the neighbour may win; well inside a chamber it must be the resident one.
      if (Math.abs(z + (n - 1) * 29) <= 10) assert.ok(host.live.has(here), `${here} is resident when the camera is inside it (z=${z})`);
    }
    assert.ok(host.log.maxBytes <= tier.textureBudgetBytes);
    assert.ok(host.log.unloads >= 50, 'pieces left behind were disposed');
    assert.equal(host.log.errors.length, 0);
    assert.ok(streamer.stats().peakLive <= tier.maxLivePieces);
  }
});

test('stress: uncapped 2K pieces degrade to one resident piece instead of piling up', async () => {
  const tier = QUALITY_TIERS.mobile;
  const perPiece = 12 * estimateTextureBytes(2048, 2048); // what a piece costs if it could not be downscaled
  const host = fakeHost({ bytesFor: () => perPiece });
  const streamer = new PieceStreamer({ profile: tier, ...host });
  for (const p of grid(30)) streamer.add(p.id, p.position);
  for (let z = 0; z > -29 * 30; z -= 29) {
    streamer.update([{ x: 0, y: 4, z }]);
    await streamer.whenIdle();
    assert.ok(host.live.size <= 1, `never more than one oversized piece (z=${z}, live=${host.live.size})`);
  }
  assert.ok(host.log.maxLive <= 2, 'at most the one in-flight piece that first revealed its real size');
});

test('a piece that fails to load is skipped and the rest still load', async () => {
  const host = fakeHost({ bytesFor: () => 5 * MB, failIds: new Set(['p002']) });
  const streamer = new PieceStreamer({ profile: QUALITY_TIERS.desktop, ...host });
  for (const p of grid(5)) streamer.add(p.id, p.position);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  await streamer.whenIdle();
  assert.deepEqual([...host.live.keys()].sort(), ['p001', 'p003', 'p004', 'p005']);
  assert.equal(host.log.errors.length, 1);
  assert.match(host.log.errors[0], /p002: bad piece/);
  assert.equal(streamer.stats().failed, 1);
  streamer.update([{ x: 0, y: 0, z: -29 }]);
  await streamer.whenIdle();
  assert.equal(host.log.errors.length, 1, 'the failed piece is not retried every frame');
});

test('a camera jump while a piece is still loading disposes it on arrival', async () => {
  const host = fakeHost({ bytesFor: () => 30 * MB, delay: 5 });
  const tier = { ...QUALITY_TIERS.mobile, maxLivePieces: 1 };
  const streamer = new PieceStreamer({ profile: tier, ...host });
  for (const p of grid(10)) streamer.add(p.id, p.position);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  streamer.update([{ x: 0, y: 0, z: -29 * 9 }]);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  streamer.update([{ x: 0, y: 0, z: -29 * 9 }]);
  await streamer.whenIdle();
  assert.deepEqual([...host.live.keys()], ['p010']);
  assert.equal(streamer.liveCount(), 1);
});

test('light pool selection takes the nearest positions and respects priority', () => {
  const defs = Array.from({ length: 61 }, (_, i) => ({ x: 0, y: 5, z: -i * 14.5 }));
  const picked = pickNearestLights(defs, { x: 0, y: 4, z: -290 }, 12);
  assert.equal(picked.length, 12);
  for (const i of picked) assert.ok(Math.abs(i - 20) <= 6);
  assert.deepEqual(pickNearestLights(defs.slice(0, 3), { x: 0, y: 0, z: 0 }, 12), [0, 1, 2]);
  assert.deepEqual(pickNearestLights(defs, { x: 0, y: 0, z: 0 }, 0), []);
  const weighted = pickNearestLights([{ x: 10, y: 0, z: 0 }, { x: 18, y: 0, z: 0, priority: 2 }], { x: 0, y: 0, z: 0 }, 1);
  assert.deepEqual(weighted, [1]);
});

test('portrait framing and overview fog helpers', () => {
  assert.equal(framingScale(16 / 9), 1);
  assert.equal(framingScale(1.35), 1);
  assert.ok(framingScale(0.8) > 1.6 && framingScale(0.8) <= 1.9);
  assert.equal(framingScale(0.2), 1.9);
  assert.equal(framingScale(NaN), 1);
  assert.equal(fogDensityForDistance(0.0068, 20), 0.0068, 'close views keep the base fog');
  const far = fogDensityForDistance(0.0068, 170);
  assert.ok(far < 0.0068);
  assert.ok(Math.exp(-((far * 170) ** 2)) >= 0.799, 'subject keeps 80% of its colour');
  assert.equal(fogDensityForDistance(0.0068, 0), 0.0068);
});

test('a load that never settles times out, frees its slot and keeps the stand-in', async () => {
  const live = new Map();
  const errors = [];
  const unloads = [];
  const tier = { ...QUALITY_TIERS.mobile, maxConcurrentLoads: 1 };
  const streamer = new PieceStreamer({
    profile: tier,
    loadTimeoutMs: 30,
    load: (id) => {
      if (id === 'p001') return new Promise(() => {}); // a stalled response
      live.set(id, 5 * MB);
      return Promise.resolve({ bytes: 5 * MB });
    },
    unload: (id) => { unloads.push(id); live.delete(id); },
    onError: (id, err) => errors.push(`${id}: ${err.name}`),
  });
  for (const p of grid(3)) streamer.add(p.id, p.position);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  await streamer.whenIdle();
  assert.deepEqual(errors, ['p001: TimeoutError']);
  assert.equal(streamer.stats().failed, 1);
  assert.equal(streamer.isLoaded('p001'), false, 'the stand-in stays');
  assert.equal(streamer.inFlight, 0, 'the load slot is free again');
  assert.deepEqual([...live.keys()].sort(), ['p002', 'p003'], 'the next pieces still loaded through the single slot');
  assert.deepEqual(unloads, [], 'nothing to dispose for a load that never produced a model');
});

test('a piece that arrives after its load timed out is disposed, not shown', async () => {
  const live = new Set();
  const unloads = [];
  let finish;
  const streamer = new PieceStreamer({
    profile: { ...QUALITY_TIERS.desktop, maxConcurrentLoads: 1 },
    loadTimeoutMs: 20,
    load: (id) => new Promise((resolve) => {
      finish = () => { live.add(id); resolve({ bytes: MB }); };
    }),
    unload: (id) => { unloads.push(id); live.delete(id); },
    onError: () => {},
  });
  streamer.add('a', { x: 0, y: 0, z: 0 });
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  await streamer.whenIdle();
  assert.equal(streamer.stats().failed, 1);
  finish();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(unloads, ['a']);
  assert.equal(live.size, 0);
  assert.equal(streamer.isLoaded('a'), false);
});

test('hidden pieces give their GPU memory back and reload when shown again', async () => {
  const host = fakeHost({ bytesFor: () => 5 * MB });
  const streamer = new PieceStreamer({ profile: QUALITY_TIERS.desktop, ...host });
  for (const p of grid(5)) streamer.add(p.id, p.position);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  await streamer.whenIdle();
  assert.equal(host.live.size, 5);

  // Build replay scrubbed back to the first two pieces.
  for (const id of ['p003', 'p004', 'p005']) streamer.setHidden(id, true);
  streamer.update();
  await streamer.whenIdle();
  assert.deepEqual([...host.live.keys()].sort(), ['p001', 'p002']);
  assert.equal(streamer.liveBytes(), 10 * MB);
  assert.equal(host.log.unloads, 3);

  // Scrubbed forward again: the pieces come back.
  for (const id of ['p003', 'p004', 'p005']) streamer.setHidden(id, false);
  streamer.update();
  await streamer.whenIdle();
  assert.equal(host.live.size, 5);
  assert.equal(host.log.loads, 8);
  assert.equal(streamer.stats().failed, 0);
});

test('a piece hidden while it is still loading is disposed on arrival', async () => {
  const host = fakeHost({ bytesFor: () => 5 * MB, delay: 5 });
  const streamer = new PieceStreamer({ profile: QUALITY_TIERS.desktop, ...host });
  for (const p of grid(2)) streamer.add(p.id, p.position);
  streamer.update([{ x: 0, y: 0, z: 0 }]);
  streamer.setHidden('p002', true);
  streamer.update();
  await streamer.whenIdle();
  assert.deepEqual([...host.live.keys()], ['p001']);
  assert.equal(streamer.isLoaded('p002'), false);
});

test('every tier decodes textures one or two at a time', () => {
  assert.equal(QUALITY_TIERS.desktop.maxConcurrentDecodes, 2);
  assert.equal(QUALITY_TIERS.mobile.maxConcurrentDecodes, 1);
  assert.equal(QUALITY_TIERS.lowEndMobile.maxConcurrentDecodes, 1);
});

// Projects a point for a camera at target + dir * distance looking at target (world up = +y).
function projectNdc(p, target, dir, distance, fovDeg, aspect) {
  const cam = { x: target.x + dir.x * distance, y: target.y + dir.y * distance, z: target.z + dir.z * distance };
  const f = { x: -dir.x, y: -dir.y, z: -dir.z };
  let r = { x: f.y * 0 - f.z * 1, y: f.z * 0 - f.x * 0, z: f.x * 1 - f.y * 0 };
  const rl = Math.hypot(r.x, r.y, r.z);
  r = { x: r.x / rl, y: r.y / rl, z: r.z / rl };
  const u = { x: r.y * f.z - r.z * f.y, y: r.z * f.x - r.x * f.z, z: r.x * f.y - r.y * f.x };
  const v = { x: p.x - cam.x, y: p.y - cam.y, z: p.z - cam.z };
  const depth = v.x * f.x + v.y * f.y + v.z * f.z;
  const t = Math.tan((fovDeg * Math.PI) / 360);
  return { x: (v.x * r.x + v.y * r.y + v.z * r.z) / (depth * t * aspect), y: (v.x * u.x + v.y * u.y + v.z * u.z) / (depth * t) };
}

test('fitting the orbit camera to the built boxes keeps every corner inside the frame, centred', () => {
  // An L of five 25 m chambers, 15 m tall, like the citadel's first five.
  const cells = [[0, 0], [0, 28], [0, 56], [28, 0], [56, 0]];
  const points = [];
  for (const [x, z] of cells) for (const dx of [-12.5, 12.5]) for (const dz of [-12.5, 12.5]) for (const y of [0, 15]) points.push({ x: x + dx, y, z: z + dz });
  const len = Math.hypot(-56, 42.5, -56);
  const dir = { x: -56 / len, y: 42.5 / len, z: -56 / len };
  for (const aspect of [0.9, 1.65]) {
    const fit = fitOrbitToPoints({ points, target: { x: 28, y: 5.5, z: 28 }, dir, fovDeg: 36, aspect, margin: 0.06 });
    let minX = Infinity; let maxX = -Infinity; let minY = Infinity; let maxY = -Infinity;
    for (const p of points) {
      const n = projectNdc(p, fit.target, dir, fit.distance, 36, aspect);
      minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x); minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
    }
    assert.ok(minX >= -0.95 && maxX <= 0.95 && minY >= -0.95 && maxY <= 0.95, `aspect ${aspect}: x ${minX.toFixed(2)}..${maxX.toFixed(2)} y ${minY.toFixed(2)}..${maxY.toFixed(2)}`);
    assert.ok(Math.max(maxX - minX, maxY - minY) >= 1.6, `aspect ${aspect}: the subject fills the frame (${(maxX - minX).toFixed(2)} x ${(maxY - minY).toFixed(2)})`);
    assert.ok(Math.abs(minX + maxX) < 0.1, `aspect ${aspect}: centred horizontally (${minX.toFixed(2)}..${maxX.toFixed(2)})`);
  }
});
