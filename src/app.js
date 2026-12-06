// Application controller for The Infinite Exquisite Corpse portal-to-portal corridor viewer.
// Zero innerHTML usage: all text rendered via textContent.
import { createCorridorViewer, chamberNumber } from './viewer3d.js';
import { claimUrl, relativeTime, slotLabel, watchActivity } from './activity.js';
import { createPresenceController } from './presence.js';
import { makeReplay, replayFrame } from './replay.js';

const stageEl = document.getElementById('stage');
const plateLayer = document.getElementById('plate-layer');
const hudEl = document.getElementById('corridor-hud');
const inspectorEl = document.getElementById('inspector');
const listEl = document.getElementById('chamber-list');
const creditsEl = document.getElementById('credits-list');
const statsEl = document.getElementById('corridor-stats');
const tierFilterEl = document.getElementById('tier-filter');
const modeFlyBtn = document.getElementById('mode-fly');
const flyToggleBtn = document.getElementById('fly-toggle');
const modeOrbitBtn = document.getElementById('mode-orbit');
const modeElevationBtn = document.getElementById('mode-elevation');
const walkControlsEl = document.getElementById('walk-controls');
const roomJumpGroupEl = document.getElementById('room-jump-group');
const liveToggle = document.getElementById('live-toggle');
const liveStatusEl = document.getElementById('live-status');
const presenceToggle = document.getElementById('presence-toggle');
const replayBarEl = document.getElementById('replay-bar');
const replayRangeEl = document.getElementById('replay-range');
const replayPlayBtn = document.getElementById('replay-play');
const replayCaptionEl = document.getElementById('replay-caption');

let indexData = null;
let liveMap = new Map();
let replayData = null;
let replayPlaying = false;
let replayTimer = null;

function contributorHref(handle, projectSlug = 'exquisite-corpse') {
  const h = String(handle || '').trim();
  if (h.startsWith('@') && h.length > 1) return `https://github.com/${encodeURIComponent(h.slice(1))}`;
  if (h) return `https://loopfunder.com/help-build/${projectSlug}/by/${encodeURIComponent(h)}`;
  return `https://loopfunder.com/help-build/${projectSlug}`;
}

function makeLink(href, text, className = '', external = true) {
  const a = document.createElement('a');
  if (className) a.className = className;
  a.href = href;
  a.textContent = text;
  if (external) {
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
  }
  return a;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function portalTag(id) {
  const n = chamberNumber(id) ?? 1;
  return `CHAMBER ${id.toUpperCase()} · PORTAL ${n} → ${n + 1}`;
}

function syncModeButtons(activeMode) {
  modeFlyBtn.classList.toggle('is-active', activeMode === 'fly');
  modeOrbitBtn.classList.toggle('is-active', activeMode === 'orbit');
  modeElevationBtn.classList.toggle('is-active', activeMode === 'elevation');
  const isFly = activeMode === 'fly';
  walkControlsEl.hidden = !isFly;
  hudEl.hidden = !isFly;
}

function syncPlayButton(playing) {
  flyToggleBtn.textContent = playing ? 'Pause' : 'Play';
  flyToggleBtn.setAttribute('aria-pressed', String(playing));
  flyToggleBtn.classList.toggle('is-active', playing);
}

function updateHud(id) {
  const item = indexData?.items.find((it) => it.id === id);
  const title = item ? (item.part?.title ?? item.title) : '';
  hudEl.textContent = title ? `${portalTag(id)} · ${title}` : portalTag(id);
}

const viewer = createCorridorViewer({
  container: stageEl,
  plateLayer,
  onSelect: (id) => selectChamber(id, { push: true }),
  onModeChange: syncModeButtons,
  onPlayChange: syncPlayButton,
  onChamberPass: updateHud,
});

function selectChamber(id, { frame = false, interior = false, push = false } = {}) {
  const item = indexData?.items.find((it) => it.id === id);
  if (!item) return false;
  const hash = `#${id}`;
  if (push && window.location.hash !== hash) window.history.pushState(null, '', hash);
  viewer.selectItem(id);
  if (interior) {
    viewer.focusChamberInterior(id);
  } else if (frame) {
    viewer.focusChamber(id, { interior: item.built });
  }
  updateHud(id);
  renderInspector(item);
  for (const btn of roomJumpGroupEl.querySelectorAll('[data-room]')) {
    btn.classList.toggle('is-active', btn.dataset.room === id);
  }
  return true;
}

function selectDefaultChamber() {
  const first = indexData.items.find((item) => item.built) ?? indexData.items[0];
  if (first) selectChamber(first.id);
}

function restoreChamberFromHash() {
  const id = window.location.hash.slice(1);
  if (!id) return false;
  const item = indexData?.items.find((it) => it.id === id);
  if (!item) return false;
  return selectChamber(id, { frame: true, interior: item.built });
}

window.addEventListener('hashchange', () => {
  if (!indexData) return;
  if (window.location.hash) {
    restoreChamberFromHash();
  } else {
    viewer.focusPreset('fly');
    selectDefaultChamber();
  }
});

function renderInspector(item) {
  inspectorEl.replaceChildren();
  const title = item.part?.title ?? item.title;
  const num = chamberNumber(item.id) ?? 1;

  const head = el('div', 'insp-head');
  head.append(
    el('span', 'insp-id', portalTag(item.id)),
    el('span', `badge badge-${item.tier}`, item.tier),
  );
  inspectorEl.appendChild(head);
  inspectorEl.appendChild(el('h3', 'insp-title', title));

  if (item.preview) {
    const img = document.createElement('img');
    img.className = 'insp-preview';
    img.src = item.preview;
    img.alt = `${title} portal section blueprint`;
    inspectorEl.appendChild(img);
  }

  inspectorEl.appendChild(el('p', 'insp-summary', item.part?.note ?? item.detail.summary));

  const meta = el('dl', 'insp-meta');
  const addRow = (k, v) => {
    meta.append(el('dt', '', k), el('dd', '', v));
  };
  addRow('Corridor link', `Portal ${num} (Z +14.5 m) → Portal ${num + 1} (Z -14.5 m)`);
  addRow('Height clearance', `${item.height_band.min_m} to ${item.height_band.max_m} m`);
  addRow('Effort', `${item.detail.effort.model} effort (~${item.detail.effort.minutes} min)`);
  if (item.built && item.geometry) {
    const maker = item.builder || 'contributor';
    const makerDd = el('dd', '');
    makerDd.appendChild(makeLink(contributorHref(maker, 'exquisite-corpse'), maker, 'credit-link'));
    meta.append(el('dt', '', 'Maker'), makerDd);
    addRow('Vault height', `${item.geometry.height_m} m`);
    addRow('Geometry', `${item.geometry.triangles.toLocaleString()} tris · ${item.geometry.materials} PBR mats`);
    addRow('Off-axis surface', `${(item.geometry.off_axis_area_share * 100).toFixed(1)}% · ${item.geometry.distinct_normals} normals`);
    addRow('Bundle size', `${(item.part.total_bytes / 1024).toFixed(1)} KB (${item.part.licence})`);
  } else {
    const liveRow = liveMap.get(item.id);
    if (liveRow) addRow('Desk status', slotLabel(liveRow));
    addRow('Chamber envelope', '29 × 29 m flush portal-to-portal bay');
  }
  inspectorEl.appendChild(meta);

  const actions = el('div', 'insp-actions');
  const enterBtn = el('button', 'btn btn-secondary', item.built ? 'Enter chamber' : 'Inspect portal slot');
  enterBtn.type = 'button';
  enterBtn.addEventListener('click', () => {
    if (item.built) {
      viewer.focusChamberInterior(item.id);
    } else {
      viewer.focusChamber(item.id, { interior: false });
    }
  });
  actions.appendChild(enterBtn);

  if (item.built) {
    const orbitBtn = el('button', 'btn btn-secondary', 'Orbit chamber');
    orbitBtn.type = 'button';
    orbitBtn.addEventListener('click', () => viewer.focusChamber(item.id, { interior: false }));
    actions.appendChild(orbitBtn);
  } else {
    const claim = document.createElement('a');
    claim.className = 'btn btn-primary';
    claim.href = claimUrl(item.id);
    claim.target = '_blank';
    claim.rel = 'noopener noreferrer';
    claim.textContent = 'Claim chamber ticket';
    actions.appendChild(claim);
  }
  inspectorEl.appendChild(actions);

  const needsHead = el('h4', 'insp-sub', 'Ticket requirements');
  const ul = el('ul', 'insp-needs');
  for (const n of item.detail.needs) {
    ul.appendChild(el('li', '', n));
  }
  inspectorEl.append(needsHead, ul);
}

function renderRoomButtons() {
  const built = indexData.items.filter((it) => it.built);
  const rooms = built.length ? built.slice(0, 6) : indexData.items.slice(0, 3);
  roomJumpGroupEl.replaceChildren();
  for (const item of rooms) {
    const n = chamberNumber(item.id) ?? 1;
    const btn = el('button', 'btn', `Room ${n}`);
    btn.type = 'button';
    btn.dataset.room = item.id;
    btn.title = `Jump inside ${item.part?.title ?? item.title}`;
    btn.addEventListener('click', () => selectChamber(item.id, { interior: true, push: true }));
    roomJumpGroupEl.appendChild(btn);
  }
}

function renderList() {
  if (!indexData) return;
  const filter = tierFilterEl.value;
  listEl.replaceChildren();
  for (const item of indexData.items) {
    if (filter === 'built' && !item.built) continue;
    if (filter === 'open' && item.built) continue;
    if (['starter', 'standard', 'showcase'].includes(filter) && item.tier !== filter) continue;

    const n = chamberNumber(item.id) ?? 1;
    const card = el('button', `plot-card ${item.built ? 'is-built' : 'is-open'}`);
    card.type = 'button';
    const top = el('div', 'card-top');
    top.append(
      el('span', 'card-id', `${item.id.toUpperCase()} · PORTAL ${n}→${n + 1}`),
      el('span', `badge badge-${item.tier}`, item.tier),
    );
    card.appendChild(top);
    card.appendChild(el('div', 'card-title', item.part?.title ?? item.title));
    const subText = item.built
      ? `${item.builder} · ${item.geometry?.height_m ?? 0} m · ${(item.geometry?.triangles ?? 0).toLocaleString()} tris`
      : `${item.detail.effort.model} effort · ${item.height_band.min_m}–${item.height_band.max_m} m`;
    card.appendChild(el('div', 'card-sub', subText));
    const liveRow = liveMap.get(item.id);
    if (!item.built && liveRow) {
      card.appendChild(el('div', 'card-live', slotLabel(liveRow)));
    }
    card.addEventListener('click', () => {
      selectChamber(item.id, { frame: true, interior: item.built, push: true });
    });
    listEl.appendChild(card);
  }
}

function renderCredits() {
  creditsEl.replaceChildren();
  for (const entry of indexData.credits ?? []) {
    const li = el('li', 'credit-row');
    const strong = el('strong', '');
    strong.appendChild(makeLink(contributorHref(entry.handle, 'exquisite-corpse'), entry.handle, 'credit-link'));
    li.append(strong, el('span', '', ' — '));
    const builtList = entry.chambers ?? entry.towers ?? [];
    builtList.forEach((c, idx) => {
      if (idx > 0) li.appendChild(el('span', '', ', '));
      const a = makeLink(`#${encodeURIComponent(c.id)}`, `${c.id.toUpperCase()} ${c.title}`, 'credit-piece-link', false);
      a.addEventListener('click', (e) => {
        e.preventDefault();
        selectChamber(c.id, { interior: true, push: true });
      });
      li.appendChild(a);
    });
    creditsEl.appendChild(li);
  }
}

function applyReplayStep(step) {
  if (!replayData) return;
  const frame = replayFrame(replayData, step);
  viewer.setVisibleIds(frame.ids);
  replayCaptionEl.textContent = frame.event
    ? `${step} / ${replayData.events.length} · ${frame.event.id.toUpperCase()} ${frame.event.title}`
    : `0 / ${replayData.events.length} · Empty portal chain`;
}

function setupReplay() {
  replayData = makeReplay(indexData.items);
  if (!replayData.events.length) return;
  replayBarEl.hidden = false;
  replayRangeEl.max = String(replayData.events.length);
  replayRangeEl.value = String(replayData.events.length);
  applyReplayStep(replayData.events.length);

  replayRangeEl.addEventListener('input', () => {
    replayPlaying = false;
    clearInterval(replayTimer);
    replayPlayBtn.textContent = 'Play build';
    applyReplayStep(Number(replayRangeEl.value));
  });

  replayPlayBtn.addEventListener('click', () => {
    if (replayPlaying) {
      replayPlaying = false;
      clearInterval(replayTimer);
      replayPlayBtn.textContent = 'Play build';
      return;
    }
    replayPlaying = true;
    replayPlayBtn.textContent = 'Pause';
    let cur = 0;
    replayRangeEl.value = '0';
    applyReplayStep(0);
    replayTimer = setInterval(() => {
      cur += 1;
      if (cur > replayData.events.length) {
        replayPlaying = false;
        clearInterval(replayTimer);
        replayPlayBtn.textContent = 'Play build';
        return;
      }
      replayRangeEl.value = String(cur);
      applyReplayStep(cur);
    }, 850);
  });
}

// Camera mode controls
modeFlyBtn.addEventListener('click', () => viewer.focusPreset('fly'));
flyToggleBtn.addEventListener('click', () => viewer.toggleFlyPlaying());
modeOrbitBtn.addEventListener('click', () => viewer.focusPreset('orbit'));
modeElevationBtn.addEventListener('click', () => viewer.focusPreset('elevation'));

// Initial static room button bindings (replaced dynamically after index loads)
for (const btn of roomJumpGroupEl.querySelectorAll('[data-room]')) {
  btn.addEventListener('click', () => selectChamber(btn.dataset.room, { interior: true, push: true }));
}

for (const btn of document.querySelectorAll('[data-step]')) {
  btn.addEventListener('click', () => {
    const [f, s] = btn.dataset.step.split(',').map(Number);
    viewer.stepWalk(f, s);
  });
}

tierFilterEl.addEventListener('change', renderList);

const activity = watchActivity({
  onUpdate(state) {
    liveMap = state.live;
    viewer.setLiveConstruction(liveMap);
    const latest = state.recent[0];
    liveStatusEl.textContent = latest
      ? `Live · ${latest.item_id.toUpperCase()} ${latest.kind} (${relativeTime(latest.at)})`
      : 'Live · connected to desk';
    renderList();
  },
  onOffline() {
    liveStatusEl.textContent = 'Live feed unavailable offline';
  },
});
liveToggle.addEventListener('change', () => {
  activity.setLive(liveToggle.checked);
  if (!liveToggle.checked) liveStatusEl.textContent = 'Live activity off';
});

const presence = createPresenceController({
  onChange(_peers, count) {
    liveStatusEl.textContent = count > 0 ? `${count} exploring now` : 'Presence active';
  },
});
presenceToggle.addEventListener('change', () => presence.enable(presenceToggle.checked));

async function init() {
  const res = await fetch('./parts/index.json');
  indexData = await res.json();
  const builtDepth = indexData.counts.built * 29;
  statsEl.textContent = `${indexData.counts.built} stitched chambers (${builtDepth} m corridor) · ${indexData.counts.open} open portal slots · ${indexData.counts.total} chambers in the first set`;
  renderRoomButtons();
  renderList();
  renderCredits();
  setupReplay();
  if (!restoreChamberFromHash()) selectDefaultChamber();
  await viewer.loadIndex(indexData);
  syncModeButtons(viewer.getMode());
  syncPlayButton(viewer.isFlyPlaying());
  liveToggle.checked = true;
  activity.setLive(true);
}

init().catch((err) => {
  statsEl.textContent = `Could not load corridor index: ${err.message}`;
});
