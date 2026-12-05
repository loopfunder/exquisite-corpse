// glTF 2.0 loader for the corridor viewer. Every piece is contributor-supplied, so nothing is parsed
// for rendering until it has passed src/gltf-policy.js (no outside fetches, fixed size caps).
// In the browser the vendored Three.js GLTFLoader builds full PBR materials; without a DOM a small
// geometry-only builder is used, with the same single-scene and float32 POSITION rules as
// tools/desk-check/lib/glb-geometry.mjs.
import * as THREE from '../vendor/three.mjs';
import {
  GLTF_LIMITS,
  GltfPolicyError,
  checkImageSize,
  parseAndCheckGltfText,
  readGlbChunks,
} from './gltf-policy.js';
import { capTextureSize, estimateTextureBytes } from './piece-budget.js';
import { createCappedTextureLoader, createLimiter, dataUriBytes } from './texture-decode.js';

const GLTFLoaderClass = typeof THREE.GLTFLoader === 'function' ? THREE.GLTFLoader : null;
const gltfLoader = GLTFLoaderClass ? new GLTFLoaderClass() : null;

// One queue for every texture decode on the page, so two pieces loading together cannot double
// the decode spike. Its width comes from the device tier (see maxConcurrentDecodes).
const decodeLimiter = createLimiter(1);

// A response that stops arriving must not hold a load slot forever. `deadlineMs` bounds the whole
// request (headers and body); `idleMs` bounds the wait for each next chunk of the body.
export const FETCH_TIMEOUTS = Object.freeze({ deadlineMs: 90000, idleMs: 20000 });

export class FetchTimeoutError extends Error {
  constructor(href, why) {
    super(`${href}: ${why}`);
    this.name = 'TimeoutError';
  }
}

function pageUrl() {
  return typeof location !== 'undefined' && location.href ? location.href : undefined;
}

// A piece file must itself live on this origin, under the directory the page is served from.
function resolvePieceUrl(url) {
  const page = pageUrl();
  if (!page) return { href: url, base: undefined };
  const resolved = new URL(url, page);
  const root = new URL('./', page);
  if (resolved.origin !== root.origin || !resolved.pathname.startsWith(root.pathname)) {
    throw new GltfPolicyError(`piece url is outside this project: ${url}`);
  }
  return { href: resolved.href, base: resolved.href };
}

// Fetches `href` with a byte cap and the deadlines above. Rejects with GltfPolicyError when the body
// is too large or redirected off this origin, and with FetchTimeoutError when it stalls.
export async function fetchCapped(href, maxBytes, { deadlineMs = FETCH_TIMEOUTS.deadlineMs, idleMs = FETCH_TIMEOUTS.idleMs } = {}) {
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  let timedOut = null;
  let rejectStall;
  const stalled = new Promise((_, reject) => { rejectStall = reject; });
  stalled.catch(() => {});
  const fire = (why) => {
    if (timedOut) return;
    timedOut = new FetchTimeoutError(href, why);
    rejectStall(timedOut);
    try { ctrl?.abort(timedOut); } catch { /* already aborted */ }
  };
  const deadline = Number.isFinite(deadlineMs) && deadlineMs > 0
    ? setTimeout(() => fire(`no complete response within ${deadlineMs} ms`), deadlineMs)
    : null;
  let idle = null;
  const poke = () => {
    if (!Number.isFinite(idleMs) || idleMs <= 0) return;
    clearTimeout(idle);
    idle = setTimeout(() => fire(`no data for ${idleMs} ms`), idleMs);
  };
  let reader = null;
  try {
    poke();
    const res = await Promise.race([fetch(href, { credentials: 'same-origin', signal: ctrl?.signal }), stalled]);
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${href}`);
    const page = pageUrl();
    if (page && res.url && new URL(res.url).origin !== new URL(page).origin) {
      throw new GltfPolicyError('piece url redirected to another origin');
    }
    if (!res.body || typeof res.body.getReader !== 'function') {
      const buf = new Uint8Array(await Promise.race([res.arrayBuffer(), stalled]));
      if (buf.byteLength > maxBytes) throw new GltfPolicyError(`piece is larger than ${maxBytes} bytes`);
      return buf;
    }
    reader = res.body.getReader();
    const chunks = [];
    let total = 0;
    for (;;) {
      poke();
      const { done, value } = await Promise.race([reader.read(), stalled]);
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        try { await reader.cancel(); } catch { /* already closed */ }
        throw new GltfPolicyError(`piece is larger than ${maxBytes} bytes`);
      }
      chunks.push(value);
    }
    const out = new Uint8Array(total);
    let off = 0;
    for (const c of chunks) {
      out.set(c, off);
      off += c.byteLength;
    }
    return out;
  } catch (err) {
    if (timedOut) {
      reader?.cancel().catch(() => {});
      throw timedOut;
    }
    throw err;
  } finally {
    clearTimeout(deadline);
    clearTimeout(idle);
  }
}

// Returns the bytes of an image a piece refers to, for the capped texture decoder:
//   data: URIs     decoded in place (byte-capped)
//   blob: URLs     made by GLTFLoader from the piece's own, already checked, buffer views
//   relative files fetched through fetchCapped, and only from the piece's own directory
export function makeImageFetcher({ base, limits = GLTF_LIMITS, timeouts } = {}) {
  return async (url) => {
    if (/^data:/i.test(url)) return dataUriBytes(url, limits.maxFileBytes);
    if (/^blob:/i.test(url)) {
      const res = await fetch(url);
      const buf = new Uint8Array(await res.arrayBuffer());
      if (buf.byteLength > limits.maxFileBytes) throw new GltfPolicyError('image is larger than the file cap');
      return buf;
    }
    const page = pageUrl();
    const anchor = base || page;
    let resolved;
    let root;
    try {
      resolved = new URL(url, anchor);
      root = new URL('./', anchor);
    } catch {
      throw new GltfPolicyError(`image url cannot be resolved: ${String(url).slice(0, 120)}`);
    }
    const sameOrigin = resolved.origin === root.origin && (!page || resolved.origin === new URL(page).origin);
    if (!/^https?:$/.test(resolved.protocol) || !sameOrigin || !resolved.pathname.startsWith(root.pathname)) {
      throw new GltfPolicyError(`image url is outside the piece: ${String(url).slice(0, 120)}`);
    }
    return fetchCapped(resolved.href, limits.maxFileBytes, timeouts);
  };
}

function isGlb(bytes) {
  return bytes.byteLength >= 4 && bytes[0] === 0x67 && bytes[1] === 0x6c && bytes[2] === 0x54 && bytes[3] === 0x46;
}

// A texture problem that refuses the whole piece (anything else just leaves that texture out, as
// GLTFLoader always has).
function refusesPiece(err) {
  return err instanceof GltfPolicyError || err?.name === 'TimeoutError';
}

function parseWithThree(payload, basePath, options = {}) {
  const limits = options.limits ?? GLTF_LIMITS;
  const problems = [];
  if (Number.isFinite(options.decodeConcurrency)) decodeLimiter.setConcurrency(options.decodeConcurrency);
  const textureLoader = createCappedTextureLoader({
    maxTextureSize: options.maxTextureSize ?? Infinity,
    limits,
    limiter: decodeLimiter,
    fetchBytes: makeImageFetcher({ base: options.pieceUrl || basePath || undefined, limits, timeouts: options.fetchTimeouts }),
    onError: (err) => { if (refusesPiece(err)) problems.push(err); },
  });
  const loader = new GLTFLoaderClass();
  // Every image of the piece goes through the capped decoder instead of GLTFLoader's own loader.
  loader.register((parser) => {
    parser.textureLoader = textureLoader;
    return { name: 'LOOPFUNDER_capped_textures' };
  });
  return new Promise((resolve, reject) => {
    try {
      loader.parse(
        payload,
        basePath,
        (gltf) => resolve({ scene: gltf.scene || new THREE.Group(), problems }),
        (err) => reject(err instanceof Error ? err : new Error(String(err?.message ?? err))),
      );
    } catch (err) {
      reject(err);
    }
  });
}

const TEXTURE_SLOTS = [
  'map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap', 'alphaMap', 'bumpMap',
  'lightMap', 'displacementMap', 'clearcoatMap', 'clearcoatNormalMap', 'clearcoatRoughnessMap',
  'sheenColorMap', 'sheenRoughnessMap', 'transmissionMap', 'thicknessMap', 'specularColorMap',
  'specularIntensityMap', 'iridescenceMap', 'iridescenceThicknessMap', 'anisotropyMap',
];

// Every geometry, material and texture reachable from a loaded piece.
export function collectModelResources(root) {
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();
  root.traverse((obj) => {
    if (obj.geometry) geometries.add(obj.geometry);
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const mat of mats) {
      if (!mat) continue;
      materials.add(mat);
      for (const slot of TEXTURE_SLOTS) {
        const tex = mat[slot];
        if (tex && tex.isTexture) textures.add(tex);
      }
    }
  });
  return { geometries, materials, textures };
}

function imageOf(tex) {
  return tex.source?.data ?? tex.image ?? null;
}

// GPU bytes held by a loaded piece: textures (counted once per shared image, with mips) + vertex data.
export function measureModelBytes(root) {
  const { geometries, textures } = collectModelResources(root);
  const seen = new Set();
  let textureBytes = 0;
  let largest = 0;
  for (const tex of textures) {
    const img = imageOf(tex);
    if (!img || seen.has(img)) continue;
    seen.add(img);
    const w = img.width || 0;
    const h = img.height || 0;
    largest = Math.max(largest, w, h);
    textureBytes += estimateTextureBytes(w, h);
  }
  let geometryBytes = 0;
  for (const geo of geometries) {
    for (const attr of Object.values(geo.attributes ?? {})) geometryBytes += attr.array?.byteLength ?? 0;
    geometryBytes += geo.index?.array?.byteLength ?? 0;
  }
  return { textureBytes, geometryBytes, textures: seen.size, largestTexture: largest, bytes: textureBytes + geometryBytes };
}

function makeCanvas(w, h) {
  if (typeof OffscreenCanvas === 'function') return new OffscreenCanvas(w, h);
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

// Applies the device caps to a freshly decoded piece, before its first render uploads anything:
// oversized images are redrawn at the capped size (and the full-size bitmap released), and
// anisotropic filtering is clamped. Images past the hard limit make the whole piece fail.
export function capModelTextures(root, { maxTextureSize = Infinity, maxAnisotropy = 1, limits = GLTF_LIMITS } = {}) {
  const { textures } = collectModelResources(root);
  const done = new Map();
  let downscaled = 0;
  for (const tex of textures) {
    tex.anisotropy = Math.max(1, Math.min(maxAnisotropy, 16));
    const img = imageOf(tex);
    if (!img || !img.width || !img.height) continue;
    if (done.has(img)) {
      const replacement = done.get(img);
      if (replacement && tex.source && tex.source.data !== replacement) {
        tex.source.data = replacement;
        tex.source.needsUpdate = true;
      }
      continue;
    }
    const verdict = checkImageSize({ width: img.width, height: img.height }, limits);
    if (!verdict.ok) throw new GltfPolicyError(`texture refused: ${verdict.reason}`);
    const target = capTextureSize(img.width, img.height, maxTextureSize);
    if (!target.scaled) {
      done.set(img, null);
      continue;
    }
    const canvas = makeCanvas(target.width, target.height);
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      done.set(img, null);
      continue;
    }
    ctx.drawImage(img, 0, 0, target.width, target.height);
    if (typeof img.close === 'function') img.close();
    if (tex.source) {
      tex.source.data = canvas;
      tex.source.needsUpdate = true;
    } else {
      tex.image = canvas;
    }
    tex.needsUpdate = true;
    done.set(img, canvas);
    done.set(canvas, null);
    downscaled++;
  }
  return { downscaled };
}

// Releases everything a loaded piece holds on the GPU and in decoded-image memory.
export function disposeModel(root) {
  if (!root) return;
  const { geometries, materials, textures } = collectModelResources(root);
  for (const tex of textures) {
    const img = imageOf(tex);
    tex.dispose();
    if (img && typeof img.close === 'function') {
      try { img.close(); } catch { /* already released */ }
    }
  }
  for (const mat of materials) mat.dispose();
  for (const geo of geometries) geo.dispose();
  root.removeFromParent?.();
}

async function buildChecked(payload, basePath, options) {
  const { scene: root, problems } = await parseWithThree(payload, basePath, options);
  try {
    if (problems.length) throw problems[0] instanceof GltfPolicyError ? problems[0] : new GltfPolicyError(`texture refused: ${problems[0].message}`);
    // Images are already decoded at the cap; this clamps anisotropy and is a backstop for any
    // image that reached the scene some other way.
    capModelTextures(root, options);
  } catch (err) {
    disposeModel(root);
    throw err;
  }
  return root;
}

const DATA_URI_RE = /^data:[^;,]+;base64,([A-Za-z0-9+/=]+)$/;

function decodeBase64ToUint8(b64) {
  if (typeof Buffer !== 'undefined') {
    const buf = Buffer.from(b64, 'base64');
    return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
  }
  const binStr = atob(b64);
  const out = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i++) out[i] = binStr.charCodeAt(i);
  return out;
}

function readAccessorArray(doc, buffers, accIdx, { requireFloat = false } = {}) {
  const acc = doc.accessors[accIdx];
  if (requireFloat && (acc.componentType !== 5126 || acc.normalized === true)) {
    throw new Error(`POSITION accessor must be unnormalized float32 (got componentType ${acc.componentType})`);
  }
  const bv = doc.bufferViews[acc.bufferView];
  const binBytes = buffers[bv.buffer ?? 0];
  const byteOffset = (bv.byteOffset ?? 0) + (acc.byteOffset ?? 0);
  const compPerElem = acc.type === 'SCALAR' ? 1 : acc.type === 'VEC2' ? 2 : acc.type === 'VEC3' ? 3 : 4;
  const total = acc.count * compPerElem;
  const view = new DataView(binBytes.buffer, binBytes.byteOffset + byteOffset, bv.byteLength - (acc.byteOffset ?? 0));

  if (acc.componentType === 5126) {
    const out = new Float32Array(total);
    const stride = bv.byteStride ?? compPerElem * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < compPerElem; c++) out[i * compPerElem + c] = view.getFloat32(i * stride + c * 4, true);
    }
    return out;
  }
  if (acc.componentType === 5123) {
    const out = new Uint16Array(total);
    const stride = bv.byteStride ?? compPerElem * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < compPerElem; c++) out[i * compPerElem + c] = view.getUint16(i * stride + c * 2, true);
    }
    return out;
  }
  if (acc.componentType === 5125) {
    const out = new Uint32Array(total);
    for (let i = 0; i < total; i++) out[i] = view.getUint32(i * 4, true);
    return out;
  }
  if (acc.componentType === 5121) {
    const out = new Uint8Array(total);
    for (let i = 0; i < total; i++) out[i] = view.getUint8(i);
    return out;
  }
  throw new Error(`Unsupported glTF accessor componentType ${acc.componentType}`);
}

function buildGroupFromDoc(doc, buffers) {
  if (!Array.isArray(doc.scenes) || doc.scenes.length !== 1) {
    throw new Error(`glTF must declare exactly 1 scene (found ${doc.scenes?.length ?? 0})`);
  }
  const sceneIdx = Number.isInteger(doc.scene) ? doc.scene : 0;
  if (sceneIdx !== 0 || !Array.isArray(doc.scenes[0]?.nodes) || doc.scenes[0].nodes.length < 1) {
    throw new Error('glTF scene 0 must contain at least 1 root node');
  }

  const materials = (doc.materials ?? []).map((m) => {
    const pbr = m.pbrMetallicRoughness ?? {};
    const c = pbr.baseColorFactor ?? [0.65, 0.62, 0.58, 1];
    const emissive = m.emissiveFactor ?? [0, 0, 0];
    const emissiveStrength = m.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1;
    const isBlend = m.alphaMode === 'BLEND' || (c[3] !== undefined && c[3] < 0.99);
    return new THREE.MeshStandardMaterial({
      color: new THREE.Color().setRGB(c[0], c[1], c[2], THREE.LinearSRGBColorSpace),
      metalness: pbr.metallicFactor ?? 0.1,
      roughness: pbr.roughnessFactor ?? 0.65,
      emissive: new THREE.Color().setRGB(emissive[0], emissive[1], emissive[2], THREE.LinearSRGBColorSpace),
      emissiveIntensity: emissiveStrength,
      transparent: isBlend,
      opacity: c[3] ?? 1,
      side: m.doubleSided ? THREE.DoubleSide : THREE.FrontSide,
    });
  });
  const defaultMat = new THREE.MeshStandardMaterial({ color: 0x6f685f, metalness: 0.2, roughness: 0.7 });

  function buildMeshObject(meshDef) {
    const group = new THREE.Group();
    group.name = meshDef.name || 'mesh';
    for (const prim of meshDef.primitives ?? []) {
      const geo = new THREE.BufferGeometry();
      const pos = readAccessorArray(doc, buffers, prim.attributes.POSITION, { requireFloat: true });
      geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      if (prim.attributes.NORMAL !== undefined) {
        const norm = readAccessorArray(doc, buffers, prim.attributes.NORMAL);
        geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
      }
      if (prim.attributes.TEXCOORD_0 !== undefined) {
        const uv = readAccessorArray(doc, buffers, prim.attributes.TEXCOORD_0);
        geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
      }
      if (prim.indices !== undefined) {
        const idx = readAccessorArray(doc, buffers, prim.indices);
        geo.setIndex(new THREE.BufferAttribute(idx, 1));
      }
      if (!geo.getAttribute('normal')) geo.computeVertexNormals();
      const mat = Number.isInteger(prim.material) ? (materials[prim.material] || defaultMat) : defaultMat;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      group.add(mesh);
    }
    return group;
  }

  const root = new THREE.Group();
  const nodes = doc.nodes ?? [];
  const visited = new Set();

  function buildNode(nodeIdx) {
    if (visited.has(nodeIdx)) throw new Error(`glTF node ${nodeIdx} has multiple parents or cycle`);
    visited.add(nodeIdx);
    const n = nodes[nodeIdx];
    const obj = new THREE.Group();
    obj.name = n?.name || `node_${nodeIdx}`;
    if (Array.isArray(n?.matrix) && n.matrix.length === 16) {
      const m = new THREE.Matrix4().fromArray(n.matrix);
      m.decompose(obj.position, obj.quaternion, obj.scale);
    } else {
      if (Array.isArray(n?.translation)) obj.position.fromArray(n.translation);
      if (Array.isArray(n?.rotation)) obj.quaternion.fromArray(n.rotation);
      if (Array.isArray(n?.scale)) obj.scale.fromArray(n.scale);
    }
    if (Number.isInteger(n?.mesh) && doc.meshes?.[n.mesh]) {
      obj.add(buildMeshObject(doc.meshes[n.mesh]));
    }
    for (const childIdx of n?.children ?? []) {
      obj.add(buildNode(childIdx));
    }
    return obj;
  }

  for (const rIdx of doc.scenes[0].nodes) {
    root.add(buildNode(rIdx));
  }
  return root;
}

function tunePiece(root) {
  root.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const mat of mats) {
      if (mat && mat.isMeshStandardMaterial) mat.envMapIntensity = 1.15;
    }
  });
  return root;
}

// Geometry-only build of an embedded .gltf (no textures). Synchronous; throws when the piece is refused.
export function parseEmbeddedGltf(jsonText) {
  const text = typeof jsonText === 'string' ? jsonText : JSON.stringify(jsonText);
  const { doc } = parseAndCheckGltfText(text);
  const buffers = (doc.buffers ?? []).map((b, i) => {
    const m = typeof b.uri === 'string' && b.uri.match(DATA_URI_RE);
    if (!m) throw new Error(`buffer ${i} must use an embedded base64 data URI`);
    return decodeBase64ToUint8(m[1]);
  });
  return buildGroupFromDoc(doc, buffers);
}

// Geometry-only build of a binary .glb. Synchronous; throws when the piece is refused.
export function parseGlb(arrayBuffer) {
  const { jsonText, bin } = readGlbChunks(arrayBuffer);
  if (!bin) throw new Error('Missing GLB BIN chunk');
  const { doc } = parseAndCheckGltfText(jsonText, { glbBin: bin });
  return buildGroupFromDoc(doc, [bin]);
}

async function buildPiece(payload, basePath, options) {
  if (gltfLoader && typeof document !== 'undefined') {
    return tunePiece(await buildChecked(payload, basePath, options));
  }
  return typeof payload === 'string' ? parseEmbeddedGltf(payload) : parseGlb(payload);
}

// Fetches one piece, checks it against the untrusted-input policy, and builds it for the scene.
// options: { maxTextureSize, maxAnisotropy, decodeConcurrency, fetchTimeouts, limits }. Rejects (never throws synchronously) when the
// piece is refused or malformed, so one bad piece cannot take the rest of the scene down.
export async function loadPartModel(url, options = {}) {
  const limits = options.limits ?? GLTF_LIMITS;
  const { href, base } = resolvePieceUrl(url);
  const bytes = await fetchCapped(href, limits.maxFileBytes, options.fetchTimeouts);
  const basePath = href.slice(0, href.lastIndexOf('/') + 1);
  let payload;
  if (isGlb(bytes)) {
    const { jsonText, bin } = readGlbChunks(bytes, limits);
    parseAndCheckGltfText(jsonText, { limits, baseUrl: base, glbBin: bin });
    payload = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  } else {
    payload = new TextDecoder().decode(bytes);
    parseAndCheckGltfText(payload, { limits, baseUrl: base });
  }
  const root = await buildPiece(payload, basePath, { ...options, pieceUrl: href });
  root.userData.gpu = measureModelBytes(root);
  return root;
}
