// Screen-space layout for the maker plates that float over built pieces.
//
// With a handful of pieces seen from far away, or thirty pieces on a phone, plates drawn at their
// anchors pile on top of each other and run off the canvas. This decides, each frame, which plates
// are shown in full (the selected one first, then the nearest), nudges each into a free spot near its
// anchor, keeps every plate inside the canvas, and collapses the rest to a small id marker or hides
// them when even that has no room. Pure function: no DOM, unit-tested under node:test.

// How many full plates a canvas of this size can carry before they become clutter.
export function defaultMaxFullPlates(width, height) {
  const area = Math.max(0, width || 0) * Math.max(0, height || 0);
  return Math.max(1, Math.min(12, Math.round(area / 50000)));
}

function clampRect(left, top, w, h, width, height, margin) {
  const maxLeft = width - margin - w;
  const maxTop = height - margin - h;
  return {
    left: maxLeft < margin ? margin : Math.min(Math.max(left, margin), maxLeft),
    top: maxTop < margin ? margin : Math.min(Math.max(top, margin), maxTop),
  };
}

function hits(rect, placed, gap) {
  for (const p of placed) {
    if (rect.left < p.left + p.width + gap && p.left < rect.left + rect.width + gap
      && rect.top < p.top + p.height + gap && p.top < rect.top + rect.height + gap) return true;
  }
  return false;
}

// Candidate offsets around the natural spot, nearest first.
function offsets(w, h, gap) {
  const dys = [0, -(h + gap), h + gap, -2 * (h + gap), 2 * (h + gap)];
  const dxs = [0, -(w / 2 + gap), w / 2 + gap, -(w + gap), w + gap];
  const out = [];
  for (const dy of dys) for (const dx of dxs) out.push([dx, dy]);
  out.sort((a, b) => Math.hypot(a[0], a[1] * 1.5) - Math.hypot(b[0], b[1] * 1.5));
  return out;
}

function place(item, w, h, opts, placed, maxShift) {
  const { width, height, margin, gap, lift } = opts;
  const base = clampRect(item.x - w / 2, item.y - h - lift, w, h, width, height, margin);
  for (const [dx, dy] of offsets(w, h, gap)) {
    const c = clampRect(base.left + dx, base.top + dy, w, h, width, height, margin);
    if (Math.hypot(c.left - base.left, c.top - base.top) > maxShift) continue;
    const rect = { left: c.left, top: c.top, width: w, height: h };
    if (!hits(rect, placed, gap)) return rect;
  }
  return null;
}

// plates: [{ id, x, y, depth, w, h, cw?, ch?, behind? }]
//   x, y    anchor in canvas pixels; the plate hangs above it, centred
//   depth   distance from the camera (nearer plates win)
//   w, h    size of the full plate; cw, ch size of the collapsed marker
//   behind  true when the anchor is behind the camera
// options: { width, height, selectedId, maxFull, margin, gap, lift }
// Returns [{ id, mode: 'full' | 'compact' | 'hidden', left, top, width, height }] in input order.
export function layoutPlates(plates, {
  width,
  height,
  selectedId = null,
  maxFull = defaultMaxFullPlates(width, height),
  margin = 4,
  gap = 4,
  lift = 0,
} = {}) {
  const opts = { width, height, margin, gap, lift };
  const result = new Map();
  const eligible = [];
  for (const p of plates) {
    const selected = p.id === selectedId;
    const finite = Number.isFinite(p.x) && Number.isFinite(p.y);
    const onCanvas = finite && p.x >= 0 && p.x <= width && p.y >= 0 && p.y <= height;
    const nearCanvas = finite && p.x >= -width * 0.5 && p.x <= width * 1.5 && p.y >= -height * 0.5 && p.y <= height * 1.5;
    if (p.behind || !(onCanvas || (selected && nearCanvas))) {
      result.set(p.id, { id: p.id, mode: 'hidden', left: 0, top: 0, width: 0, height: 0 });
    } else {
      eligible.push({ ...p, selected });
    }
  }
  eligible.sort((a, b) => (Number(b.selected) - Number(a.selected))
    || ((a.depth ?? 0) - (b.depth ?? 0))
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

  const placed = [];
  const leftover = [];
  let full = 0;
  for (const p of eligible) {
    const w = Math.max(1, p.w || 1);
    const h = Math.max(1, p.h || 1);
    let rect = null;
    if (p.selected) {
      rect = place(p, w, h, opts, placed, Infinity)
        ?? { ...clampRect(p.x - w / 2, p.y - h - lift, w, h, width, height, margin), width: w, height: h };
    } else if (full < maxFull) {
      rect = place(p, w, h, opts, placed, Math.max(w * 0.75, h * 3));
    }
    if (rect) {
      placed.push(rect);
      full++;
      result.set(p.id, { id: p.id, mode: 'full', ...rect });
    } else {
      leftover.push(p);
    }
  }
  for (const p of leftover) {
    const cw = Math.max(1, p.cw || 40);
    const ch = Math.max(1, p.ch || 18);
    const rect = place(p, cw, ch, opts, placed, Math.max(cw, ch * 2.5));
    if (rect) {
      placed.push(rect);
      result.set(p.id, { id: p.id, mode: 'compact', ...rect });
    } else {
      result.set(p.id, { id: p.id, mode: 'hidden', left: 0, top: 0, width: 0, height: 0 });
    }
  }
  return plates.map((p) => result.get(p.id));
}

// Applies layoutPlates to plate elements. Sizes are measured from the elements themselves so the
// layout follows whatever the stylesheet makes of them: the mode an element is in now is measured
// every frame (a plate grows when it is selected), the other mode is remembered from the last time
// the element was in it.
// items: [{ id, el, x, y, depth, behind }]; elements are positioned with a transform from the
// top-left corner of the overlay and get the `is-compact` class when collapsed.
export function createPlateOverlay() {
  const sizes = new WeakMap();
  function sizeOf(el, compact) {
    let entry = sizes.get(el);
    if (!entry) {
      entry = {};
      sizes.set(el, entry);
    }
    const key = compact ? 'compact' : 'full';
    const isCompact = el.classList.contains('is-compact');
    if (isCompact === compact && el.offsetWidth > 0) {
      entry[key] = { w: el.offsetWidth, h: el.offsetHeight };
    }
    if (entry[key]) return entry[key];
    const short = el.dataset?.short ?? '';
    return compact ? { w: 14 + 7 * short.length, h: 20 } : { w: 200, h: 34 };
  }
  function hide(el) {
    el.style.opacity = '0';
    el.style.pointerEvents = 'none';
  }
  function apply(items, { width, height, selectedId = null, maxFull } = {}) {
    const plates = items.map((it) => {
      const f = sizeOf(it.el, false);
      const c = sizeOf(it.el, true);
      return { id: it.id, x: it.x, y: it.y, depth: it.depth, behind: it.behind, w: f.w, h: f.h, cw: c.w, ch: c.h };
    });
    const out = layoutPlates(plates, { width, height, selectedId, ...(Number.isFinite(maxFull) ? { maxFull } : {}) });
    out.forEach((o, i) => {
      const el = items[i].el;
      if (o.mode === 'hidden') {
        hide(el);
        return;
      }
      el.classList.toggle('is-compact', o.mode === 'compact');
      el.style.opacity = o.mode === 'compact' ? '0.82' : '1';
      el.style.pointerEvents = 'auto';
      el.style.transform = `translate(${o.left.toFixed(1)}px, ${o.top.toFixed(1)}px)`;
    });
    return out;
  }
  return { apply, hide };
}
