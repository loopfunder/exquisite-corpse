// A fixed-size pool of point lights shared by many light positions.
//
// Each built piece wants a few local lights. Adding a real PointLight per position makes every lit
// material loop over all of them, and the shader has to be rebuilt whenever the count changes; at
// thirty pieces that is dozens of lights and no longer compiles on phones. Instead the scene holds at
// most `max` lights and hands them to the positions nearest the camera.
import * as THREE from '../vendor/three.mjs';
import { pickNearestLights } from './piece-budget.js';

export function createLightPool(parent, max) {
  const lights = [];
  const slots = []; // slots[i] = { light, def, defIndex, fade }
  let defs = [];

  function resize(count) {
    while (lights.length > count) {
      const l = lights.pop();
      slots.pop();
      parent.remove(l);
      l.dispose?.();
    }
    while (lights.length < count) {
      const l = new THREE.PointLight(0xffffff, 0, 10, 1.5);
      parent.add(l);
      lights.push(l);
      slots.push({ light: l, def: null, defIndex: -1, fade: 1 });
    }
  }

  function apply(slot, def, defIndex, fade) {
    slot.def = def;
    slot.defIndex = defIndex;
    slot.fade = fade;
    slot.light.color.setHex(def.color);
    slot.light.distance = def.distance;
    slot.light.decay = def.decay;
    slot.light.position.set(def.x, def.y, def.z);
    slot.light.intensity = def.intensity * fade;
  }

  // Replaces the full list of positions. def: { x, y, z, color, intensity, distance, decay, priority? }
  function setDefs(nextDefs, focus) {
    defs = nextDefs.slice();
    resize(Math.min(defs.length, max));
    for (const s of slots) {
      s.def = null;
      s.defIndex = -1;
    }
    update(focus ?? { x: 0, y: 0, z: 0 }, true);
  }

  // Re-targets the pool at the positions nearest `focus`. Lights that stay selected do not move.
  function update(focus, instant = false) {
    if (!slots.length) return;
    const wanted = pickNearestLights(defs, focus, slots.length);
    const wantedSet = new Set(wanted);
    const held = new Set();
    const free = [];
    for (const s of slots) {
      if (s.defIndex >= 0 && wantedSet.has(s.defIndex)) held.add(s.defIndex);
      else free.push(s);
    }
    for (const idx of wanted) {
      if (held.has(idx)) continue;
      const s = free.pop();
      if (!s) break;
      apply(s, defs[idx], idx, instant ? 1 : 0);
    }
  }

  // Newly assigned lights fade in over about a third of a second.
  function step(dt) {
    for (const s of slots) {
      if (s.fade < 1) s.fade = Math.min(1, s.fade + dt * 3);
    }
  }

  return {
    setDefs,
    update,
    step,
    slots,
    get size() { return lights.length; },
    get defCount() { return defs.length; },
  };
}
