import * as THREE from '../vendor/three.mjs';

// Batch repeated details by material and geometry. Dimensions and pivots are in metres.
function atelier() {
  const root = new THREE.Group();
  const batches = new Map();
  const transform = new THREE.Object3D();
  const cube = new THREE.BoxGeometry();
  function place(material, x, y, z, w, h, d, yaw = 0, roll = 0, geometry = cube, pitch = 0) {
    if (!batches.has(material)) batches.set(material, new Map());
    const shapes = batches.get(material);
    if (!shapes.has(geometry)) shapes.set(geometry, []);
    transform.position.set(x, y, z);
    transform.rotation.set(pitch, yaw, roll, 'YXZ');
    transform.scale.set(w, h, d);
    transform.updateMatrix();
    shapes.get(geometry).push(transform.matrix.clone());
  }
  function finish() {
    for (const [mat, shapes] of batches) {
      for (const [geo, matrices] of shapes) {
        const batch = new THREE.InstancedMesh(geo, mat, matrices.length);
        matrices.forEach((matrix, index) => batch.setMatrixAt(index, matrix));
        batch.receiveShadow = !mat.isMeshBasicMaterial;
        batch.castShadow = !!mat.userData.casts;
        root.add(batch);
      }
    }
    return root;
  }
  const surface = (color, metalness = 0.06, roughness = 0.68, casts = false) =>
    new THREE.MeshStandardMaterial({ color, metalness, roughness, userData: { casts } });
  const luminous = (color) => new THREE.MeshBasicMaterial({ color, toneMapped: false });
  return { root, place, finish, surface, luminous };
}

export function buildScenery(count, pitch = 29) {
  const { place, finish, surface, luminous } = atelier();
  // Brass escapements and enamel inlays track the built portals, leaving the centre clear.
  const gold = surface(0xc48737, 0.78, 0.24);
  const ink = surface(0x102432, 0.25, 0.46);
  const amber = luminous(0xffb962);
  const frost = luminous(0x72dce2);
  const hoop = new THREE.TorusGeometry(1, 0.013, 6, 48, Math.PI);
  const pearl = new THREE.SphereGeometry(0.5, 8, 6);
  for (let i = 0; i <= count; i++) {
    const z = (0.5 - i) * pitch;
    const light = i % 2 ? frost : amber;
    for (const side of [-1, 1]) {
      place(ink, side * 4.33, 2.68, z, 0.43, 5.36, 1.55);
      for (const dz of [-0.79, 0.79]) {
        place(gold, side * 4.33, 2.68, z + dz, 0.24, 5.36, 0.07);
        place(light, side * 4.33, 2.68, z + dz * 1.06, 0.05, 5.36, 0.04);
      }
      for (let k = 0; k < 7; k++) {
        const y = 0.55 + k * 0.73;
        place(light, side * 4.1, y, z, 0.2, 0.2, 0.2, 0, 0, pearl);
      }
    }
    for (const dz of [-0.82, 0.82]) {
      place(light, 0, 5.34, z + dz, 4.29, 3.06, 1, 0, 0, hoop);
      place(gold, 0, 5.34, z + dz, 4.04, 2.84, 1, 0, 0, hoop);
      for (let j = 1; j < 36; j++) {
        const a = (j * Math.PI) / 36;
        place(
          j % 3 === 0 ? light : gold,
          4.17 * Math.cos(a),
          5.34 + 2.96 * Math.sin(a),
          z + dz,
          0.28,
          0.062,
          0.065,
          0,
          a,
        );
      }
    }
  }

  // Two-sided, illuminated station clocks over the portals act as mileposts.
  const dial = luminous(0xffe5ad);
  dial.name = 'station dial';
  const disc = new THREE.RingGeometry(0.001, 1, 48);
  const rim = new THREE.RingGeometry(0.87, 1, 48);
  const haze = spill(0xffb253, 0.55);
  const pane = new THREE.PlaneGeometry();
  for (let i = 0; i <= count; i++) {
    const z = (0.5 - i) * pitch;
    for (const side of [-1, 1]) {
      const yaw = side < 0 ? Math.PI : 0;
      const y = 7.27;
      place(dial, 0, y, z + side * 0.93, 0.92, 0.92, 1, yaw, 0, disc);
      place(gold, 0, y, z + side * 0.95, 1, 1, 1, yaw, 0, rim);
      for (let k = 0; k < 60; k++) {
        const a = (k * Math.PI) / 30;
        place(
          ink,
          0.74 * Math.sin(a),
          y + 0.74 * Math.cos(a),
          z + side * 0.97,
          k % 5 ? 0.019 : 0.05,
          k % 5 ? 0.055 : 0.16,
          0.024,
          0,
          -a,
        );
      }
      for (const [a, len] of [
        [((i + 2) * Math.PI) / 6, 0.46],
        [-1.04, 0.69],
      ]) {
        place(
          ink,
          side * Math.sin(a) * len * 0.5,
          y + Math.cos(a) * len * 0.5,
          z + side * 1.01,
          0.057,
          len,
          0.04,
          yaw,
          -a,
        );
      }
      place(gold, 0, y, z + side * 1.05, 0.17, 0.17, 0.17, 0, 0, pearl);
      for (const wing of [-1, 1]) {
        place(gold, wing * 3.88, 3.75, z + side * 0.94, 0.82, 0.15, 0.58);
        place(amber, wing * 3.88, 4.34, z + side * 0.94, 0.28, 1, 0.28);
        place(gold, wing * 3.88, 4.92, z + side * 0.94, 0.6, 0.15, 0.58);
        place(haze, wing * 3.88, 4.34, z + side * 1.12, 2.56, 3.64, 1, yaw, 0, pane);
      }
      if (i < count)
        for (let k = 0; k < 24; k++) {
          place(
            k % 4 ? amber : frost,
            side * 2.1,
            0.037,
            z - ((k + 0.5) * pitch) / 24,
            0.078,
            0.052,
            k % 4 ? 0.19 : 0.6,
          );
        }
    }
  }
  return finish();
}

// Soft falloff cards are instanced along with the fixtures. No full-frame postprocessing.
function spill(color, opacity) {
  const mat = new THREE.MeshBasicMaterial({
    color,
    transparent: true,
    opacity,
    side: THREE.DoubleSide,
    depthWrite: false,
    toneMapped: false,
  });
  if (typeof document === 'undefined') return mat;
  const c = document.createElement('canvas');
  c.width = c.height = 96;
  const ctx = c.getContext('2d');
  const falloff = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
  falloff.addColorStop(0, 'white');
  falloff.addColorStop(0.18, 'rgba(255,255,255,.58)');
  falloff.addColorStop(0.5, 'rgba(255,255,255,.18)');
  falloff.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = falloff;
  ctx.fillRect(0, 0, 96, 96);
  mat.map = new THREE.CanvasTexture(c);
  return mat;
}
