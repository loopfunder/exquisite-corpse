import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../vendor/three.mjs';

test('the vault lights follow the first five chambers', async () => {
  const stage = await import('../src/scenery.js').catch((e) => {
    if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e;
  });
  assert.ok(stage?.buildScenery, 'missing environmental geometry');
  const group = stage.buildScenery(5);
  const box = new T.Box3().setFromObject(group);
  assert.ok(box.min.z < -125 && box.max.z > 12 && box.max.y > 5);
  let draws = 0;
  group.traverse((mesh) => {
    if (!mesh.isMesh) return;
    draws++;
    if (!mesh.isInstancedMesh) return;
    for (let i = 0; i < mesh.count; i++) {
      const m = new T.Matrix4();
      mesh.getMatrixAt(i, m);
      assert.ok(m.determinant() > 0, 'finite, non-degenerate instance');
    }
  });
  assert.ok(draws > 0 && draws <= 18, 'bounded scenery draw calls');
});

test('the first flight goes under the brass rings beside the plinth, clear of the side shelves', async () => {
  const viewer = await import('../src/viewer3d.js');
  assert.ok(viewer.observatoryPass);
  const path = new T.CatmullRomCurve3(viewer.observatoryPass().map((p) => new T.Vector3(...p)));
  for (const point of path.getSpacedPoints(100)) {
    assert.ok(point.x < 7.7);
    if (Math.abs(point.z) < 3.5) assert.ok(point.x > 3.4 && point.y < 2.65 && point.y > 1.65);
  }
});

test('the station dial is batched and has finite bounds', async () => {
  const { buildScenery } = await import('../src/scenery.js');
  const scene = buildScenery(5);
  const batch = scene.children.find((child) => child.material?.name === 'station dial');
  assert.ok(batch?.isInstancedMesh && batch.count > 6);
  const box = new T.Box3().setFromObject(batch);
  assert.ok(!box.isEmpty() && Number.isFinite(box.min.x + box.max.y + box.min.z));
});
