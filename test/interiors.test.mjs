import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { Box3, Matrix4, Vector3 } from '../vendor/three.mjs';
import { parseAndCheckGltfText } from '../src/gltf-policy.js';
import { CatmullRomCurve3 } from '../vendor/three.mjs';
import { chamberCenter, CHAMBER_PITCH, observatoryPass } from '../src/viewer3d.js';

// Mirror the first eight rooms of rebuildRail, including the official
// detour around the original observatory and both portal control points.
function routeFor(id) {
  const points = [new Vector3(0, 4.1, 18)];
  for (let i = 0; i < 8; i++) {
    const z = -CHAMBER_PITCH * i;
    points.push(new Vector3(0, 3.9, z + CHAMBER_PITCH / 2 - 1.5));
    if (!i) {
      for (const p of observatoryPass()) points.push(new Vector3(...p));
    } else {
      const x = i % 2 ? -.45 : .45;
      const h = i === 1 ? 3.65 : 4.05;
      points.push(new Vector3(x, h, z + 2.5), new Vector3(.55 * x, h + .1, z - 5));
    }
    points.push(new Vector3(0, 3.85, z - CHAMBER_PITCH / 2 + 1.5));
  }
  const rail = new CatmullRomCurve3(points, false, 'centripetal', .45);
  const { z } = chamberCenter(id);
  return rail.getPoints(points.length * 160)
    .filter(p => Math.abs(p.z - z) <= CHAMBER_PITCH / 2)
    .map(p => ({ eye: new Vector3(p.x, p.y, p.z - z) }));
}

const manifest = JSON.parse(readFileSync(new URL('../tools/interiors-manifest.json', import.meta.url)));
const hash = path => createHash('sha256').update(readFileSync(path)).digest('hex');

function inspect(doc, record, samples) {
  const buffers = doc.buffers.map(b => Buffer.from(b.uri.split(',')[1], 'base64'));
  const added = new Box3();
  const original = new Box3();
  const radius = .42;
  const route = new Box3().setFromPoints(samples.map(s => s.eye));
  const side = new Vector3().setScalar(2 * radius);
  const volume = new Box3();
  const ab = new Vector3();
  const ac = new Vector3();
  const box = new Box3();
  let faces = 0;
  let flat = 0;
  const hits = [null, null];

  // Read the final embedded geometry independently of the Blender writer.
  function read(index, componentType, type, elementSize) {
    const a = doc.accessors[index];
    assert.equal(a.type, type);
    assert.equal(a.componentType, componentType);
    const view = doc.bufferViews[a.bufferView];
    const b = buffers[view.buffer];
    const stride = view.byteStride ?? elementSize;
    const start = (view.byteOffset ?? 0) + (a.byteOffset ?? 0);
    return { b, count: a.count, offset: i => start + i * stride };
  }

  for (const n of doc.scenes[0].nodes) {
    const node = doc.nodes[n];
    const transform = new Matrix4();
    if (node.matrix) transform.fromArray(node.matrix);
    if (node.translation) transform.makeTranslation(...node.translation);
    assert.ok(!(node.children || node.rotation || node.scale));
    const detail = n >= record.originalCounts.nodes;
    const mesh = doc.meshes[node.mesh];
    for (const p of mesh.primitives) {
      const data = read(p.attributes.POSITION, 5126, 'VEC3', 12);
      const idx = read(p.indices, 5123, 'SCALAR', 2);
      const verts = [];
      for (let v = 0; v < data.count; v++) {
        const o = data.offset(v);
        const pt = new Vector3(data.b.readFloatLE(o), data.b.readFloatLE(o + 4), data.b.readFloatLE(o + 8));
        pt.applyMatrix4(transform);
        assert.ok(Number.isFinite(pt.lengthSq()));
        (detail ? added : original).expandByPoint(pt);
        verts.push(pt);
      }
      const at = i => verts[idx.b.readUInt16LE(idx.offset(i))];
      for (let i = 0; i < idx.count; i += 3) {
        const tri = { a: at(i), b: at(i + 1), c: at(i + 2) };
        if (detail) {
          faces++;
          if (ab.subVectors(tri.b, tri.a).cross(ac.subVectors(tri.c, tri.a)).lengthSq() < 1e-20) flat++;
        }
        box.makeEmpty().expandByPoint(tri.a).expandByPoint(tri.b).expandByPoint(tri.c).expandByScalar(.65);
        if (!box.intersectsBox(route)) continue;
        for (const { eye, clips } of samples) {
          if (!box.containsPoint(eye)) continue;
          const contact = volume.setFromCenterAndSize(eye, side).intersectsTriangle(tri);
          if (!contact && !clips?.(tri)) continue;
          const k = detail ? 1 : 0;
          hits[k] ??= { mesh: mesh.name, eye: eye.toArray(), contact };
        }
      }
    }
  }
  return { original, added, faces, flat, hits };
}

for (const [id, record] of Object.entries(manifest.rooms)) {
  test(id + ' preserves its source, extent and camera route', (t) => {
    const path = name => new URL('../parts/' + id + '/' + name, import.meta.url);
    assert.equal(hash(path('part.json')), record.creditSHA256);
    assert.equal(existsSync(path('build.py')) ? hash(path('build.py')) : null, record.sourceSHA256);
    const file = readFileSync(path('part.gltf'));
    assert.ok(file.length <= 2_095_000);
    const { doc } = parseAndCheckGltfText(file.toString());
    assert.equal(doc.buffers.length, 2);
    assert.equal(doc.buffers[1].name, 'Architectural details');
    const base = Buffer.from(doc.buffers[0].uri.split(',')[1], 'base64');
    assert.equal(createHash('sha256').update(base).digest('hex'), record.bufferSHA256);
    const samples = routeFor(id);
    assert.ok(samples.length > 150);
    const { original, added, faces, flat, hits } = inspect(doc, record, samples);
    t.diagnostic(faces + ' added triangles, ' + samples.length + ' camera positions');
    const lift = record.liftMetres ?? 0;
    const bounds = [
      original.min.x, original.max.x, -original.max.z, -original.min.z,
      original.min.y - lift, original.max.y - lift,
    ];
    assert.ok(bounds.every((v, i) => Math.abs(v - record.boundsXYZ[i]) < 1e-5));
    assert.ok(faces > 0);
    assert.ok(Math.abs(original.min.y) < 1e-6, id + ' must stand at ground level');
    assert.ok(original.clone().expandByScalar(.0001).containsBox(added));
    assert.equal(flat, 0);
    assert.deepEqual(hits, [null, null]);
  });
}
