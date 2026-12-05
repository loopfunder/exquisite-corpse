// GPU budget rules for the viewer. Pure logic only (no DOM, no WebGL, no Three.js) so the caps and the
// load/evict planner are unit-tested under node:test.
//
// Every built piece is a glTF carrying its own PBR textures. Loading all of them at once does not
// scale: thirty pieces with 2K maps is several gigabytes of texture memory, far past what a phone
// browser tab is allowed. The viewer therefore keeps only the pieces nearest the camera resident,
// within a byte budget, and shows a cheap stand-in for the rest.

const MB = 1024 * 1024;

export const QUALITY_TIERS = Object.freeze({
  desktop: Object.freeze({
    tier: 'desktop',
    maxPixelRatio: 2,
    shadowMapSize: 2048,
    softShadows: true,
    maxAnisotropy: 4,
    maxTextureSize: 2048,
    maxLivePieces: 24,
    textureBudgetBytes: 768 * MB,
    maxPointLights: 24,
    maxConcurrentLoads: 2,
    maxConcurrentDecodes: 2,
  }),
  mobile: Object.freeze({
    tier: 'mobile',
    maxPixelRatio: 1.5,
    shadowMapSize: 1024,
    softShadows: false,
    maxAnisotropy: 2,
    maxTextureSize: 1024,
    maxLivePieces: 8,
    textureBudgetBytes: 160 * MB,
    maxPointLights: 12,
    maxConcurrentLoads: 1,
    maxConcurrentDecodes: 1,
  }),
  lowEndMobile: Object.freeze({
    tier: 'lowEndMobile',
    maxPixelRatio: 1.25,
    shadowMapSize: 512,
    softShadows: false,
    maxAnisotropy: 1,
    maxTextureSize: 512,
    maxLivePieces: 5,
    textureBudgetBytes: 96 * MB,
    maxPointLights: 8,
    maxConcurrentLoads: 1,
    maxConcurrentDecodes: 1,
  }),
});

// Classifies the device from plain values (pass `navigator`/`window` fields in). Phones and tablets
// are "mobile"; a mobile device reporting little memory or few cores is "lowEndMobile".
export function detectDeviceProfile({
  userAgent = '',
  maxTouchPoints = 0,
  platform = '',
  deviceMemory,
  hardwareConcurrency,
  devicePixelRatio = 1,
  screenWidth,
  screenHeight,
} = {}) {
  const ua = String(userAgent);
  const phoneOrTablet = /Android|iPhone|iPad|iPod|Mobile|Silk|Kindle|Opera Mini|IEMobile/i.test(ua);
  // iPadOS reports a desktop Safari user agent; the touch points give it away.
  const iPadDesktopUa = /Macintosh/i.test(ua) && maxTouchPoints > 1;
  const iPadPlatform = platform === 'MacIntel' && maxTouchPoints > 1;
  const mobile = phoneOrTablet || iPadDesktopUa || iPadPlatform;

  let tier = QUALITY_TIERS.desktop;
  if (mobile) {
    const apple = /iPhone|iPad|iPod/i.test(ua) || iPadDesktopUa || iPadPlatform;
    const shortSide = Math.min(screenWidth ?? Infinity, screenHeight ?? Infinity);
    const lowMemory = Number.isFinite(deviceMemory) && deviceMemory <= 3;
    // Safari reports a clamped core count, so cores only say something on other browsers.
    const fewCores = !apple && Number.isFinite(hardwareConcurrency) && hardwareConcurrency > 0 && hardwareConcurrency <= 4;
    // Small 2x iPhones (SE / 8 class) are the Apple devices with the least memory.
    const smallApple = apple && Number.isFinite(shortSide) && shortSide <= 375 && devicePixelRatio <= 2;
    const smallLowDpr = Number.isFinite(shortSide) && shortSide <= 360 && devicePixelRatio < 2;
    tier = lowMemory || fewCores || smallApple || smallLowDpr ? QUALITY_TIERS.lowEndMobile : QUALITY_TIERS.mobile;
  }
  const dpr = Number.isFinite(devicePixelRatio) && devicePixelRatio > 0 ? devicePixelRatio : 1;
  return { ...tier, mobile, pixelRatio: Math.min(dpr, tier.maxPixelRatio) };
}

// Bytes one RGBA8 texture occupies on the GPU, with a full mip chain by default.
export function estimateTextureBytes(width, height, { mipmaps = true } = {}) {
  const w = Math.max(0, Math.floor(width) || 0);
  const h = Math.max(0, Math.floor(height) || 0);
  const base = w * h * 4;
  return mipmaps ? Math.ceil((base * 4) / 3) : base;
}

// Size a texture is uploaded at once the per-side cap is applied (aspect ratio kept).
export function capTextureSize(width, height, maxSize) {
  const w = Math.max(1, Math.floor(width) || 1);
  const h = Math.max(1, Math.floor(height) || 1);
  const longest = Math.max(w, h);
  if (!Number.isFinite(maxSize) || maxSize <= 0 || longest <= maxSize) return { width: w, height: h, scaled: false };
  const k = maxSize / longest;
  return { width: Math.max(1, Math.round(w * k)), height: Math.max(1, Math.round(h * k)), scaled: true };
}

// Texture memory of one piece given its image sizes, after the per-side cap.
export function estimatePieceTextureBytes(imageSizes, maxTextureSize = Infinity) {
  let total = 0;
  for (const im of imageSizes ?? []) {
    const c = capTextureSize(im.width, im.height, maxTextureSize);
    total += estimateTextureBytes(c.width, c.height);
  }
  return total;
}

// Projection used in the docs and tests: what N identical pieces cost with and without the cap.
export function projectSceneTextureBytes({ pieces, texturesPerPiece, textureSize, maxTextureSize = Infinity, maxLivePieces = Infinity, textureBudgetBytes = Infinity }) {
  const c = capTextureSize(textureSize, textureSize, maxTextureSize);
  const perPiece = texturesPerPiece * estimateTextureBytes(c.width, c.height);
  const eager = pieces * texturesPerPiece * estimateTextureBytes(textureSize, textureSize);
  const byBudget = perPiece > 0 ? Math.max(1, Math.floor(textureBudgetBytes / perPiece)) : pieces;
  const live = Math.min(pieces, maxLivePieces, byBudget);
  return { perPieceBytes: perPiece, eagerBytes: eager, livePieces: live, residentBytes: live * perPiece };
}

function nearestDistance(position, focusPoints) {
  let best = Infinity;
  for (const f of focusPoints) {
    const dx = position.x - f.x;
    const dy = (position.y ?? 0) - (f.y ?? 0);
    const dz = position.z - f.z;
    const d = Math.hypot(dx, dy, dz) / (f.weight > 0 ? f.weight : 1);
    if (d < best) best = d;
  }
  return best;
}

// Decides which pieces should be resident. Pieces are ranked by distance to the nearest focus point
// (camera position, look-ahead on a fly-through rail, the target of a camera flight). Pinned pieces
// rank first. A piece that is already resident is treated as a little closer than it is, so two
// pieces at similar distances do not swap every frame. The nearest piece is always kept even when it
// alone is over budget, so the view is never empty.
export function planResidency({
  pieces,
  focusPoints,
  maxLivePieces,
  textureBudgetBytes,
  defaultPieceBytes = 16 * MB,
  hysteresis = 0.85,
}) {
  const focus = focusPoints && focusPoints.length ? focusPoints : [{ x: 0, y: 0, z: 0 }];
  const ranked = pieces
    .filter((p) => !p.failed && !p.hidden)
    .map((p) => {
      const raw = nearestDistance(p.position, focus);
      const resident = p.state === 'loaded' || p.state === 'loading';
      return {
        id: p.id,
        state: p.state,
        pinned: Boolean(p.pinned),
        bytes: Number.isFinite(p.bytes) && p.bytes > 0 ? p.bytes : defaultPieceBytes,
        distance: raw,
        rank: resident ? raw * hysteresis : raw,
      };
    })
    .sort((a, b) => (Number(b.pinned) - Number(a.pinned)) || (a.rank - b.rank) || (a.id < b.id ? -1 : 1));

  const keep = new Set();
  let bytes = 0;
  for (const p of ranked) {
    if (keep.size >= maxLivePieces) break;
    if (keep.size > 0 && bytes + p.bytes > textureBudgetBytes) continue;
    keep.add(p.id);
    bytes += p.bytes;
  }

  const load = [];
  const evict = [];
  for (const p of ranked) {
    const resident = p.state === 'loaded' || p.state === 'loading';
    if (keep.has(p.id) && !resident) load.push(p.id);
    if (!keep.has(p.id) && resident) evict.push(p.id);
  }
  // Hidden pieces (filtered out by the build replay) and failed ones give their memory back too; a
  // hidden piece that is still loading is disposed when it arrives.
  for (const p of pieces) {
    if ((p.hidden || p.failed) && (p.state === 'loaded' || p.state === 'loading')) evict.push(p.id);
  }
  return { keep, load, evict, plannedBytes: bytes };
}

export class PieceLoadTimeoutError extends Error {
  constructor(id, ms) {
    super(`piece ${id} did not finish loading within ${Math.round(ms / 1000)} s`);
    this.name = 'TimeoutError';
  }
}

// Keeps a set of pieces within the budget as the camera moves. The host supplies three callbacks:
//   load(id)            -> Promise<{ bytes }>  create the real model and show it
//   unload(id)          -> void                dispose the real model and show the stand-in
//   onError(id, error)  -> void                optional
// Call update(focusPoints) whenever the camera has moved (a few times a second is plenty).
// A load still unsettled after `loadTimeoutMs` counts as a failed piece: its slot is freed, its
// stand-in stays, and a model that turns up later is disposed.
export class PieceStreamer {
  constructor({ profile, load, unload, onError, defaultPieceBytes = 16 * MB, loadTimeoutMs = 120000 }) {
    this.loadTimeoutMs = loadTimeoutMs;
    this.maxLivePieces = profile.maxLivePieces;
    this.textureBudgetBytes = profile.textureBudgetBytes;
    this.maxConcurrentLoads = profile.maxConcurrentLoads ?? 1;
    this.defaultPieceBytes = defaultPieceBytes;
    this._load = load;
    this._unload = unload;
    this._onError = onError;
    this.pieces = new Map();
    this.inFlight = 0;
    this.queue = [];
    this.lastFocus = [{ x: 0, y: 0, z: 0 }];
    this.peakBytes = 0;
    this.peakLive = 0;
    this._idle = [];
    this._generation = 0;
  }

  add(id, position, { bytes, pinned = false } = {}) {
    if (this.pieces.has(id)) return;
    this.pieces.set(id, { id, position, bytes, pinned, state: 'unloaded', hidden: false, failed: false, token: 0, busy: false });
  }

  has(id) {
    return this.pieces.has(id);
  }

  isLoaded(id) {
    return this.pieces.get(id)?.state === 'loaded';
  }

  setPinned(id, pinned) {
    const p = this.pieces.get(id);
    if (p) p.pinned = Boolean(pinned);
  }

  setHidden(id, hidden) {
    const p = this.pieces.get(id);
    if (p) p.hidden = Boolean(hidden);
  }

  liveBytes() {
    let total = 0;
    for (const p of this.pieces.values()) {
      if (p.state === 'loaded' || p.state === 'loading') total += this._bytesOf(p);
    }
    return total;
  }

  liveCount() {
    let n = 0;
    for (const p of this.pieces.values()) if (p.state === 'loaded' || p.state === 'loading') n++;
    return n;
  }

  stats() {
    let loaded = 0;
    let failed = 0;
    for (const p of this.pieces.values()) {
      if (p.state === 'loaded') loaded++;
      if (p.failed) failed++;
    }
    return {
      total: this.pieces.size,
      loaded,
      loading: this.inFlight,
      failed,
      liveBytes: this.liveBytes(),
      peakBytes: this.peakBytes,
      peakLive: this.peakLive,
      maxLivePieces: this.maxLivePieces,
      textureBudgetBytes: this.textureBudgetBytes,
    };
  }

  _bytesOf(p) {
    if (Number.isFinite(p.bytes) && p.bytes > 0) return p.bytes;
    // Before the first load of a piece, assume it costs as much as the largest one seen so far.
    let known = 0;
    for (const q of this.pieces.values()) if (Number.isFinite(q.bytes) && q.bytes > known) known = q.bytes;
    return known || this.defaultPieceBytes;
  }

  update(focusPoints) {
    if (focusPoints && focusPoints.length) this.lastFocus = focusPoints;
    const view = [...this.pieces.values()].map((p) => ({
      id: p.id,
      position: p.position,
      state: p.state,
      pinned: p.pinned,
      hidden: p.hidden,
      failed: p.failed,
      bytes: this._bytesOf(p),
    }));
    const plan = planResidency({
      pieces: view,
      focusPoints: this.lastFocus,
      maxLivePieces: this.maxLivePieces,
      textureBudgetBytes: this.textureBudgetBytes,
      defaultPieceBytes: this.defaultPieceBytes,
    });
    // Free memory first, then start loads into the room that made.
    for (const id of plan.evict) this._evict(id);
    this.queue = plan.load;
    this._pump();
    return plan;
  }

  _evict(id) {
    const p = this.pieces.get(id);
    if (!p) return;
    if (p.state === 'loaded') {
      p.state = 'unloaded';
      try {
        this._unload(id);
      } catch (err) {
        this._onError?.(id, err);
      }
    } else if (p.state === 'loading') {
      // The fetch is still running; mark it stale so its result is disposed on arrival.
      p.state = 'unloaded';
      p.token++;
    }
  }

  _pump() {
    while (this.inFlight < this.maxConcurrentLoads && this.queue.length) {
      const id = this.queue.shift();
      const p = this.pieces.get(id);
      // `busy` is an earlier, since-cancelled fetch of the same piece; wait for it to settle first.
      if (!p || p.state !== 'unloaded' || p.failed || p.hidden || p.busy) continue;
      // Re-check the budget at start time: an earlier load may have turned out larger than assumed.
      const cost = this._bytesOf(p);
      const live = this.liveBytes();
      if (this.liveCount() >= this.maxLivePieces) continue;
      if (this.liveCount() > 0 && live + cost > this.textureBudgetBytes) continue;
      p.state = 'loading';
      p.busy = true;
      const token = ++p.token;
      this.inFlight++;
      this._track();
      this._guard(id, Promise.resolve().then(() => this._load(id)))
        .then((result) => {
          const stale = p.token !== token || p.state !== 'loading';
          if (Number.isFinite(result?.bytes) && result.bytes > 0) p.bytes = result.bytes;
          if (stale) {
            try { this._unload(id); } catch (err) { this._onError?.(id, err); }
            return;
          }
          p.state = 'loaded';
          this._track();
        })
        .catch((err) => {
          if (p.token === token) {
            p.state = 'unloaded';
            p.failed = true;
          }
          this._onError?.(id, err);
        })
        .finally(() => {
          p.busy = false;
          this.inFlight--;
          // A finished load reports its real size; re-plan so an oversized piece cannot push the
          // total over budget for longer than one step.
          if (this.inFlight === 0 || this.queue.length === 0) this.update();
          else this._pump();
          if (this.inFlight === 0 && this.queue.length === 0) {
            const waiters = this._idle;
            this._idle = [];
            for (const w of waiters) w();
          }
        });
    }
  }

  _guard(id, run) {
    const ms = this.loadTimeoutMs;
    if (!Number.isFinite(ms) || ms <= 0) return run;
    return new Promise((resolve, reject) => {
      let timedOut = false;
      const timer = setTimeout(() => {
        timedOut = true;
        reject(new PieceLoadTimeoutError(id, ms));
      }, ms);
      run.then(
        (result) => {
          clearTimeout(timer);
          if (!timedOut) return resolve(result);
          // Too late: the piece was already given up on, so drop what it built.
          try { this._unload(id); } catch (err) { this._onError?.(id, err); }
        },
        (err) => {
          clearTimeout(timer);
          if (!timedOut) reject(err);
        },
      );
    });
  }

  _track() {
    const bytes = this.liveBytes();
    const live = this.liveCount();
    if (bytes > this.peakBytes) this.peakBytes = bytes;
    if (live > this.peakLive) this.peakLive = live;
  }

  // Resolves when no load is running or queued.
  whenIdle() {
    if (this.inFlight === 0 && this.queue.length === 0) return Promise.resolve();
    return new Promise((resolve) => this._idle.push(resolve));
  }
}

// Picks which light positions get one of the fixed pool of point lights. The number of lights in the
// scene stays constant (so shaders are never recompiled as the camera moves); only the nearest
// `max` definitions are lit. `priority` (default 1) scales the distance: 2 means "counts as half as far".
export function pickNearestLights(lightDefs, focus, max) {
  const scored = lightDefs.map((def, index) => {
    const d = Math.hypot(def.x - focus.x, (def.y ?? 0) - (focus.y ?? 0), def.z - focus.z);
    return { index, score: d / (def.priority > 0 ? def.priority : 1) };
  });
  scored.sort((a, b) => (a.score - b.score) || (a.index - b.index));
  return scored.slice(0, Math.max(0, max)).map((s) => s.index).sort((a, b) => a - b);
}

const QUALITY_OVERRIDES = { desktop: 'desktop', mobile: 'mobile', low: 'lowEndMobile', lowendmobile: 'lowEndMobile' };

// Builds the profile from a window-like object. `?quality=desktop|mobile|low` in the page URL forces a
// tier (for checking the mobile caps on a desktop browser); `?pieces=N` lowers the live-piece cap.
export function profileFromEnvironment(win) {
  const nav = win?.navigator ?? {};
  const scr = win?.screen ?? {};
  const profile = detectDeviceProfile({
    userAgent: nav.userAgent,
    maxTouchPoints: nav.maxTouchPoints,
    platform: nav.platform,
    deviceMemory: nav.deviceMemory,
    hardwareConcurrency: nav.hardwareConcurrency,
    devicePixelRatio: win?.devicePixelRatio,
    screenWidth: scr.width,
    screenHeight: scr.height,
  });
  let search = '';
  try {
    search = String(win?.location?.search ?? '');
  } catch { /* opaque location */ }
  const params = new URLSearchParams(search);
  const forced = QUALITY_OVERRIDES[String(params.get('quality') ?? '').toLowerCase()];
  let out = profile;
  if (forced) {
    const tier = QUALITY_TIERS[forced];
    const dpr = Number.isFinite(win?.devicePixelRatio) && win.devicePixelRatio > 0 ? win.devicePixelRatio : 1;
    out = { ...tier, mobile: forced !== 'desktop', pixelRatio: Math.min(dpr, tier.maxPixelRatio) };
  }
  const pieces = Number.parseInt(params.get('pieces') ?? '', 10);
  if (Number.isInteger(pieces) && pieces >= 1) out = { ...out, maxLivePieces: Math.min(out.maxLivePieces, pieces) };
  return out;
}

// How much farther back an orbit camera must sit on a narrow (portrait) canvas to show the same width
// it shows on a landscape one. 1 on landscape, growing as the canvas narrows, capped.
export function framingScale(aspect, { reference = 1.35, max = 1.9 } = {}) {
  if (!Number.isFinite(aspect) || aspect <= 0) return 1;
  return Math.min(max, Math.max(1, reference / aspect));
}

// Exponential-squared fog tuned for walking through a scene swallows it whole when the camera pulls
// back for an overview. This lowers the density so that the subject at `distance` keeps at least
// `minVisibility` of its own colour, and never raises it above the base value.
export function fogDensityForDistance(baseDensity, distance, { minVisibility = 0.8 } = {}) {
  if (!Number.isFinite(distance) || distance <= 0) return baseDensity;
  const v = Math.min(0.999, Math.max(0.05, minVisibility));
  const limit = Math.sqrt(-Math.log(v)) / distance;
  return Math.min(baseDensity, limit);
}

// Frames a set of world points (the corners of what is built) for an orbit camera that keeps its
// viewing direction `dir` (unit vector from target to camera, world up +y). Returns the distance and
// a re-centred target so every point lands inside the frame, `margin` (in NDC) from the edges, with
// the subject centred. Exact for perspective, unlike a bounding-sphere fit, so an L-shaped or long
// cluster is neither cropped on a phone nor lost in empty space.
export function fitOrbitToPoints({ points, target, dir, fovDeg, aspect, margin = 0.06, iterations = 4 }) {
  const f = { x: -dir.x, y: -dir.y, z: -dir.z };
  let r = { x: -f.z, y: 0, z: f.x }; // f x up
  const rl = Math.hypot(r.x, r.z) || 1;
  r = { x: r.x / rl, y: 0, z: r.z / rl };
  const u = { x: r.y * f.z - r.z * f.y, y: r.z * f.x - r.x * f.z, z: r.x * f.y - r.y * f.x };
  const ty = Math.tan((fovDeg * Math.PI) / 360);
  const tx = ty * (Number.isFinite(aspect) && aspect > 0 ? aspect : 1);
  const k = 1 - Math.min(0.5, Math.max(0, margin));
  const t = { x: target.x, y: target.y, z: target.z };
  const local = points.map((p) => {
    const v = { x: p.x - t.x, y: p.y - t.y, z: p.z - t.z };
    return {
      x: v.x * r.x + v.y * r.y + v.z * r.z,
      y: v.x * u.x + v.y * u.y + v.z * u.z,
      z: v.x * dir.x + v.y * dir.y + v.z * dir.z,
    };
  });
  const solve = () => {
    let d = 0;
    for (const p of local) d = Math.max(d, p.z + Math.abs(p.x) / (tx * k), p.z + Math.abs(p.y) / (ty * k));
    return d;
  };
  let distance = solve();
  for (let i = 0; i < iterations; i++) {
    let minX = Infinity; let maxX = -Infinity; let minY = Infinity; let maxY = -Infinity;
    for (const p of local) {
      const depth = Math.max(1e-6, distance - p.z);
      const nx = p.x / (depth * tx);
      const ny = p.y / (depth * ty);
      minX = Math.min(minX, nx); maxX = Math.max(maxX, nx);
      minY = Math.min(minY, ny); maxY = Math.max(maxY, ny);
    }
    const sx = ((minX + maxX) / 2) * distance * tx;
    const sy = ((minY + maxY) / 2) * distance * ty;
    for (const p of local) {
      p.x -= sx;
      p.y -= sy;
    }
    t.x += r.x * sx + u.x * sy;
    t.y += r.y * sx + u.y * sy;
    t.z += r.z * sx + u.z * sy;
    distance = solve();
  }
  return { distance, target: t };
}
