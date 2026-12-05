import test from 'node:test';
import assert from 'node:assert/strict';
import { createPlateOverlay, defaultMaxFullPlates, layoutPlates } from '../src/plate-layout.js';

const W = 220;
const H = 34;

function plate(id, x, y, depth, extra = {}) {
  return { id, x, y, depth, w: W, h: H, cw: 46, ch: 20, ...extra };
}

function overlaps(a, b, gap = 0) {
  return a.left < b.left + b.width + gap && b.left < a.left + a.width + gap
    && a.top < b.top + b.height + gap && b.top < a.top + a.height + gap;
}

function assertTidy(out, width, height, margin = 4) {
  const shown = out.filter((p) => p.mode !== 'hidden');
  for (const p of shown) {
    assert.ok(p.left >= margin - 0.01 && p.top >= margin - 0.01, `${p.id} inside top-left (${p.left}, ${p.top})`);
    assert.ok(p.left + p.width <= width - margin + 0.01 || p.width > width - 2 * margin, `${p.id} inside right edge`);
    assert.ok(p.top + p.height <= height - margin + 0.01, `${p.id} inside bottom edge`);
  }
  for (let i = 0; i < shown.length; i++) {
    for (let j = i + 1; j < shown.length; j++) {
      assert.ok(!overlaps(shown[i], shown[j]), `${shown[i].id} (${shown[i].mode}) overlaps ${shown[j].id} (${shown[j].mode})`);
    }
  }
}

// Five plates bunched over the middle of a phone-sized canvas, like the citadel's mobile default.
const PHONE = { width: 390, height: 430 };
const bunched = [
  plate('p001', 190, 260, 40),
  plate('p002', 230, 220, 44),
  plate('p003', 250, 175, 52),
  plate('p004', 150, 215, 47),
  plate('p005', 120, 170, 55),
];

test('five bunched plates on a phone: no overlaps, all inside the canvas', () => {
  const out = layoutPlates(bunched, { ...PHONE, selectedId: 'p001' });
  assert.equal(out.length, 5);
  assertTidy(out, PHONE.width, PHONE.height);
  const byId = Object.fromEntries(out.map((p) => [p.id, p]));
  assert.equal(byId.p001.mode, 'full', 'the selected plate is always shown in full');
  assert.ok(out.filter((p) => p.mode === 'full').length >= 2, 'more than just the selection fits');
  assert.ok(out.some((p) => p.mode === 'compact'), 'the rest collapse to small markers');
});

test('the selected plate wins over a nearer one', () => {
  const out = layoutPlates([plate('near', 200, 200, 10), plate('sel', 205, 202, 90)], { ...PHONE, selectedId: 'sel', maxFull: 1 });
  const byId = Object.fromEntries(out.map((p) => [p.id, p]));
  assert.equal(byId.sel.mode, 'full');
  assert.notEqual(byId.near.mode, 'full');
});

test('nearer plates get the full label when space is short', () => {
  const out = layoutPlates([plate('far', 200, 200, 90), plate('near', 204, 203, 10)], { ...PHONE, maxFull: 1 });
  const byId = Object.fromEntries(out.map((p) => [p.id, p]));
  assert.equal(byId.near.mode, 'full');
  assert.equal(byId.far.mode, 'compact');
});

test('plates with room keep their natural spot above the anchor', () => {
  const out = layoutPlates([plate('a', 300, 300, 10), plate('b', 900, 300, 12)], { width: 1200, height: 700 });
  for (const p of out) {
    assert.equal(p.mode, 'full');
    assert.equal(p.top, 300 - H);
  }
  assert.equal(out[0].left, 300 - W / 2);
});

test('a plate near the edge is pulled inside the canvas', () => {
  const out = layoutPlates([plate('edge', 8, 30, 10)], { width: 390, height: 430, selectedId: 'edge' });
  assertTidy(out, 390, 430);
  assert.equal(out[0].mode, 'full');
});

test('anchors off screen or behind the camera are hidden, unless selected and just past the edge', () => {
  const out = layoutPlates([
    plate('behind', 100, 100, 10, { behind: true }),
    plate('off', -400, 100, 10),
    plate('nan', NaN, 100, 10),
    plate('sel', 200, -40, 10),
  ], { width: 390, height: 430, selectedId: 'sel' });
  const byId = Object.fromEntries(out.map((p) => [p.id, p]));
  assert.equal(byId.behind.mode, 'hidden');
  assert.equal(byId.off.mode, 'hidden');
  assert.equal(byId.nan.mode, 'hidden');
  assert.equal(byId.sel.mode, 'full');
  assertTidy(out, 390, 430);
});

function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

test('thirty built pieces: still tidy on a phone and on a desktop canvas', () => {
  for (const size of [PHONE, { width: 925, height: 560 }]) {
    for (let seed = 1; seed <= 20; seed++) {
      const r = rng(seed);
      const plates = Array.from({ length: 30 }, (_, i) => plate(`p${String(i + 1).padStart(3, '0')}`,
        size.width * (0.1 + 0.8 * r()), size.height * (0.15 + 0.75 * r()), 20 + 80 * r()));
      const out = layoutPlates(plates, { ...size, selectedId: 'p007' });
      assertTidy(out, size.width, size.height);
      const full = out.filter((p) => p.mode === 'full').length;
      assert.ok(full >= 1 && full <= defaultMaxFullPlates(size.width, size.height), `full=${full}`);
      assert.equal(out.find((p) => p.id === 'p007').mode, 'full');
    }
  }
});

test('the layout is deterministic and keeps input order', () => {
  const a = layoutPlates(bunched, { ...PHONE, selectedId: 'p003' });
  const b = layoutPlates(bunched, { ...PHONE, selectedId: 'p003' });
  assert.deepEqual(a, b);
  assert.deepEqual(a.map((p) => p.id), bunched.map((p) => p.id));
});

test('a phone shows fewer full plates than a desktop', () => {
  assert.ok(defaultMaxFullPlates(390, 430) <= 4);
  assert.ok(defaultMaxFullPlates(925, 560) >= 8);
  assert.ok(defaultMaxFullPlates(10, 10) >= 1);
});

test('the overlay positions elements, collapses the overflow and hides the rest', () => {
  const make = (id) => {
    const classes = new Set();
    return {
      id,
      dataset: { short: id.toUpperCase() },
      style: {},
      classList: {
        contains: (c) => classes.has(c),
        toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); },
      },
      get offsetWidth() { return classes.has('is-compact') ? 40 : 200; },
      get offsetHeight() { return classes.has('is-compact') ? 18 : 34; },
    };
  };
  const overlay = createPlateOverlay();
  const items = bunched.map((p) => ({ id: p.id, el: make(p.id), x: p.x, y: p.y, depth: p.depth }));
  items.push({ id: 'gone', el: make('gone'), x: 100, y: 100, depth: 1, behind: true });
  const out = overlay.apply(items, { ...PHONE, selectedId: 'p002' });
  assert.equal(out.length, 6);
  const sel = items.find((i) => i.id === 'p002').el;
  assert.equal(sel.style.opacity, '1');
  assert.match(sel.style.transform, /^translate\(\d+(\.\d)?px, \d+(\.\d)?px\)$/);
  assert.equal(items.at(-1).el.style.opacity, '0');
  assert.ok(items.some((i) => i.el.classList.contains('is-compact')));
  // Second frame: sizes are now measured from the elements in both modes.
  const again = overlay.apply(items, { ...PHONE, selectedId: 'p002' });
  assertTidy(again, PHONE.width, PHONE.height);
});

test('a plate that grows (newly selected, so it shows its maker line) is measured again', () => {
  let wide = false;
  const el = {
    dataset: { short: 'P001' },
    style: {},
    classList: { contains: () => false, toggle: () => {} },
    get offsetWidth() { return wide ? 260 : 120; },
    get offsetHeight() { return wide ? 40 : 22; },
  };
  const overlay = createPlateOverlay();
  const first = overlay.apply([{ id: 'p001', el, x: 200, y: 200, depth: 10 }], { ...PHONE });
  assert.equal(first[0].width, 120);
  wide = true;
  const second = overlay.apply([{ id: 'p001', el, x: 200, y: 200, depth: 10 }], { ...PHONE });
  assert.equal(second[0].width, 260);
  assert.equal(second[0].height, 40);
});
