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
  return finish();
}
