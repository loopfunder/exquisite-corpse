// Deterministic architectural portal-archway blueprint SVG generator for The Infinite Exquisite Corpse.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

const TIER_COLORS = {
  starter: { stroke: '#2c6e5a', fill: '#dff0e8', accent: '#b86d24', badge: '#2c6e5a' },
  standard: { stroke: '#9b5c22', fill: '#f8ecdc', accent: '#2c6e5a', badge: '#9b5c22' },
  showcase: { stroke: '#6f3255', fill: '#f4e6ef', accent: '#b86d24', badge: '#6f3255' },
};

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function chamberIndex(id) {
  const m = String(id || '').match(/^p(\d{3})$/);
  return m ? Number(m[1]) : 1;
}

function interiorMotif(item, pal) {
  const s = `${item.title} ${item.detail?.summary || ''}`.toLowerCase();
  const st = pal.stroke;
  const ac = pal.accent;

  // Celestial / armillary / clockwork / planetarium / astronomical
  if (/clock|observatory|planetarium|astronom|jantar|belfry/.test(s)) {
    return `
      <circle cx="120" cy="96" r="19" fill="none" stroke="${ac}" stroke-width="1.2" opacity="0.85"/>
      <ellipse cx="120" cy="96" rx="19" ry="7" fill="none" stroke="${ac}" stroke-width="1" opacity="0.75"/>
      <ellipse cx="120" cy="96" rx="7" ry="19" fill="none" stroke="${st}" stroke-width="0.9" opacity="0.65"/>
      <circle cx="120" cy="96" r="2.8" fill="${ac}"/>`;
  }

  // Metro / canal / cistern / bathysphere / tunnel / ice
  if (/metro|canal|cistern|bathysphere|glacier|ice|submerged|boathouse/.test(s)) {
    return `
      <path d="M90,132 Q105,129 120,132 T150,132" fill="none" stroke="${st}" stroke-width="1.1" opacity="0.7"/>
      <path d="M95,137 Q108,134.5 120,137 T145,137" fill="none" stroke="${st}" stroke-width="0.9" opacity="0.5"/>
      <path d="M98,128 V96 A22,20 0 0 1 142,96 V128" fill="none" stroke="${ac}" stroke-width="1" stroke-dasharray="2.5 2" opacity="0.75"/>`;
  }

  // Botanical / conservatory / shrine / desert / courtyard
  if (/botanical|conservatory|shrine|torii|caravanserai|fern/.test(s)) {
    return `
      <path d="M95,142 Q120,70 145,142" fill="none" stroke="${st}" stroke-width="1.1" opacity="0.6"/>
      <path d="M104,142 Q120,86 136,142" fill="none" stroke="${st}" stroke-width="0.9" opacity="0.5"/>
      <path d="M92,142 C96,128 103,124 108,132 C104,136 98,138 92,142 Z" fill="${st}" fill-opacity="0.28"/>
      <path d="M148,142 C144,128 137,124 132,132 C136,136 142,138 148,142 Z" fill="${st}" fill-opacity="0.28"/>`;
  }

  // Industrial / foundry / engine / turbine / cableway / orbital / server / library
  if (/foundry|engine|turbine|cableway|orbital|server|iron|crane|radio|library/.test(s)) {
    return `
      <rect x="96" y="88" width="6" height="54" fill="${st}" fill-opacity="0.18" stroke="${st}" stroke-width="0.9"/>
      <rect x="138" y="88" width="6" height="54" fill="${st}" fill-opacity="0.18" stroke="${st}" stroke-width="0.9"/>
      <line x1="96" y1="92" x2="144" y2="92" stroke="${ac}" stroke-width="1.3"/>
      <line x1="102" y1="92" x2="138" y2="108" stroke="${st}" stroke-width="0.8" opacity="0.6"/>
      <line x1="138" y1="92" x2="102" y2="108" stroke="${st}" stroke-width="0.8" opacity="0.6"/>`;
  }

  // Default monumental vaulted corridor ribs
  return `
    <path d="M97,142 V100 A23,20 0 0 1 143,100 V142" fill="none" stroke="${ac}" stroke-width="1" opacity="0.65"/>
    <path d="M105,142 V106 A15,13 0 0 1 135,106 V142" fill="none" stroke="${st}" stroke-width="0.9" opacity="0.5"/>`;
}

function renderSvg(item, built = false) {
  const tier = item.spec?.tier ?? 'starter';
  const pal = TIER_COLORS[tier] ?? TIER_COLORS.starter;
  const num = chamberIndex(item.item_id);
  const shortTitle = item.title.length > 23 ? `${item.title.slice(0, 22)}…` : item.title;
  const motif = interiorMotif(item, pal);
  const baseY = 144;

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 180" width="240" height="180">
  <defs>
    <clipPath id="hdr"><rect x="10" y="6" width="162" height="22"/></clipPath>
    <pattern id="grid" width="12" height="12" patternUnits="userSpaceOnUse">
      <path d="M 12 0 L 0 0 0 12" fill="none" stroke="#e4dccd" stroke-width="0.6"/>
    </pattern>
  </defs>
  <rect width="240" height="180" rx="8" fill="#f5f1e8" stroke="#d8cfc0" stroke-width="1"/>
  <rect x="12" y="34" width="216" height="118" rx="4" fill="url(#grid)"/>

  <g clip-path="url(#hdr)">
    <text x="12" y="21" font-family="ui-sans-serif,system-ui,sans-serif" font-size="8.6" font-weight="600" fill="#23201b">${esc(item.item_id.toUpperCase())} ${esc(shortTitle)}</text>
  </g>
  <rect x="176" y="9" width="54" height="16" rx="8" fill="${pal.badge}"/>
  <text x="203" y="20" text-anchor="middle" font-family="ui-sans-serif,system-ui,sans-serif" font-size="7.5" font-weight="600" fill="#ffffff">${esc(tier.toUpperCase())}</text>
  <line x1="12" y1="30" x2="228" y2="30" stroke="#dfd7c9" stroke-width="1"/>

  <!-- Outer 29m calibrated chamber envelope -->
  <rect x="52" y="46" width="136" height="98" rx="2" fill="${pal.fill}" fill-opacity="0.45" stroke="${pal.stroke}" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="3 2.5"/>

  <!-- Perspective corridor sightlines converging toward exit portal -->
  <g stroke="${pal.stroke}" stroke-opacity="0.32" stroke-width="0.85">
    <line x1="78" y1="${baseY}" x2="106" y2="${baseY}"/>
    <line x1="162" y1="${baseY}" x2="134" y2="${baseY}"/>
    <line x1="78" y1="92" x2="106" y2="108"/>
    <line x1="162" y1="92" x2="134" y2="108"/>
    <line x1="120" y1="58" x2="120" y2="95" stroke-dasharray="2 2"/>
  </g>

  <!-- Entry portal masonry wall with arched cutout -->
  <path d="M62,${baseY} V54 H178 V${baseY} H156 V94 A36,34 0 0 0 84,94 V${baseY} Z" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="1.35"/>

  <!-- Archway inner perspective void -->
  <path d="M84,${baseY} V94 A36,34 0 0 1 156,94 V${baseY} Z" fill="#fffdf8" stroke="${pal.stroke}" stroke-width="1.2"/>

  <!-- Theme architectural interior silhouette -->
  ${motif}

  <!-- Calibrated distant exit portal archway (Portal N+1) -->
  <path d="M106,${baseY} V110 A14,13 0 0 1 134,110 V${baseY} Z" fill="${pal.fill}" fill-opacity="0.7" stroke="${pal.stroke}" stroke-width="1.15"/>
  <path d="M111,${baseY} V113 A9,8.5 0 0 1 129,113 V${baseY} Z" fill="#f5f1e8" stroke="${pal.accent}" stroke-width="0.9" stroke-dasharray="2 1.5"/>

  <!-- Warm amber portal jamb sconces -->
  <circle cx="80" cy="108" r="2.7" fill="${pal.accent}"/>
  <circle cx="160" cy="108" r="2.7" fill="${pal.accent}"/>

  <!-- Datum floor and dimension callouts -->
  <line x1="18" y1="${baseY}" x2="222" y2="${baseY}" stroke="#7e7365" stroke-width="1.4"/>
  <text x="48" y="54" text-anchor="end" font-family="ui-monospace,monospace" font-size="6.8" fill="#5e564a">29m</text>
  <text x="48" y="96" text-anchor="end" font-family="ui-monospace,monospace" font-size="6.8" fill="#5e564a">8.6m</text>
  <text x="218" y="45" text-anchor="end" font-family="ui-monospace,monospace" font-size="6.8" fill="#6f6659">Z ±14.5m</text>

  <!-- Footer -->
  <text x="12" y="168" font-family="ui-monospace,monospace" font-size="7.5" fill="#5e564a">CHAMBER ${esc(item.item_id.toUpperCase())} · PORTAL ${num} → ${num + 1}</text>
  <text x="228" y="168" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.5" font-weight="600" fill="${pal.badge}">${built ? 'BUILT' : 'OPEN'}</text>
</svg>
`;
}

function detectBuiltSet(root) {
  const built = new Set();
  const partsDir = join(root, 'parts');
  if (!existsSync(partsDir)) return built;
  for (const name of readdirSync(partsDir)) {
    if (/^p\d{3}$/.test(name) && existsSync(join(partsDir, name, 'part.gltf'))) {
      built.add(name);
    }
  }
  return built;
}

export function generateAllThumbs(root = ROOT, builtSet = null) {
  const resolvedBuilt = builtSet instanceof Set ? builtSet : detectBuiltSet(root);
  const itemsDir = join(root, 'desk/items');
  const thumbsDir = join(root, 'thumbs');
  mkdirSync(thumbsDir, { recursive: true });
  const files = readdirSync(itemsDir).filter((f) => /^p\d{3}\.json$/.test(f)).sort();
  for (const file of files) {
    const item = JSON.parse(readFileSync(join(itemsDir, file), 'utf8'));
    const isBuilt = resolvedBuilt.has(item.item_id);
    const svg = renderSvg(item, isBuilt);
    writeFileSync(join(thumbsDir, `slot-${item.item_id}.svg`), svg, 'utf8');
    if (isBuilt) {
      writeFileSync(join(thumbsDir, `${item.item_id}.svg`), svg, 'utf8');
    }
  }
  return files.length;
}

import { isMainModule } from './desk-check/lib/common.mjs';

if (isMainModule(import.meta)) {
  const n = generateAllThumbs(ROOT);
  console.log(`Generated ${n} portal archway SVG thumbnails in thumbs/`);
}
