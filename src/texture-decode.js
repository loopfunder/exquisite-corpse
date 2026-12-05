// Decodes the images of a contributor piece at the size they will be uploaded at.
//
// Downscaling after a full-size decode means a piece with twelve 2K textures briefly holds twelve
// 16 MB bitmaps, which is enough to get a phone tab killed. Here every image is sized from its
// encoded header first (refused when too large, before any decoder sees it), then decoded straight
// to the device cap with createImageBitmap's resize options, a few images at a time. Browsers that
// ignore the resize options, or have no createImageBitmap, still get the capped size through a
// canvas redraw; the limiter keeps that to one full-size image in memory at a time.
//
// No DOM or Three.js imports, so it runs under node:test with a stand-in decoder.
import { GLTF_LIMITS, GltfPolicyError, checkImageSize, sniffImageSize } from './gltf-policy.js';
import { capTextureSize } from './piece-budget.js';

// Validates an image size read from its header and works out the size to decode it at.
export function planImageDecode(size, { maxTextureSize = Infinity, limits = GLTF_LIMITS } = {}) {
  const verdict = checkImageSize(size, limits);
  if (!verdict.ok) throw new GltfPolicyError(`texture refused: ${verdict.reason}`);
  const target = capTextureSize(verdict.width, verdict.height, maxTextureSize);
  return {
    width: verdict.width,
    height: verdict.height,
    targetWidth: target.width,
    targetHeight: target.height,
    scaled: target.scaled,
  };
}

// Runs async jobs with at most `concurrency` of them in flight.
export function createLimiter(concurrency = 1) {
  let max = Math.max(1, Math.floor(concurrency) || 1);
  let active = 0;
  const waiting = [];
  const next = () => {
    while (active < max && waiting.length) {
      const { fn, resolve, reject } = waiting.shift();
      active++;
      Promise.resolve()
        .then(fn)
        .then(resolve, reject)
        .finally(() => {
          active--;
          next();
        });
    }
  };
  return {
    run(fn) {
      return new Promise((resolve, reject) => {
        waiting.push({ fn, resolve, reject });
        next();
      });
    },
    setConcurrency(n) {
      max = Math.max(1, Math.floor(n) || 1);
      next();
    },
    get active() { return active; },
    get pending() { return waiting.length; },
  };
}

// Bytes of a base64 `data:` URI, refused when the payload is larger than `maxBytes`.
export function dataUriBytes(uri, maxBytes = GLTF_LIMITS.maxFileBytes) {
  const comma = uri.indexOf(',');
  if (comma < 0 || !/;base64$/i.test(uri.slice(0, comma))) throw new GltfPolicyError('image data uri must be base64');
  const b64 = uri.slice(comma + 1);
  if (Math.floor((b64.length * 3) / 4) > maxBytes + 2) throw new GltfPolicyError(`image is larger than ${maxBytes} bytes`);
  let bytes;
  if (typeof Buffer !== 'undefined') {
    const buf = Buffer.from(b64, 'base64');
    bytes = new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
  } else {
    const bin = atob(b64);
    bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  }
  if (bytes.byteLength > maxBytes) throw new GltfPolicyError(`image is larger than ${maxBytes} bytes`);
  return bytes;
}

function defaultMakeCanvas(w, h) {
  if (typeof OffscreenCanvas === 'function') return new OffscreenCanvas(w, h);
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

function defaultLoadImage(blob) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('image could not be decoded'));
    };
    img.src = url;
  });
}

export function browserDecodeEnv() {
  return {
    createImageBitmap: typeof createImageBitmap === 'function' ? (src, opts) => createImageBitmap(src, opts) : null,
    Blob: typeof Blob === 'function' ? Blob : null,
    makeCanvas: defaultMakeCanvas,
    loadImage: defaultLoadImage,
  };
}

const MIME_BY_TYPE = { png: 'image/png', jpeg: 'image/jpeg', webp: 'image/webp' };

function release(image) {
  if (image && typeof image.close === 'function') {
    try { image.close(); } catch { /* already released */ }
  }
}

// Redraws a decoded image at the capped size of its own (decoded) dimensions.
function redrawCapped(env, image, maxTextureSize) {
  const target = capTextureSize(image.width, image.height, maxTextureSize);
  if (!target.scaled) return { image, resized: false };
  const canvas = env.makeCanvas(target.width, target.height);
  const ctx = canvas.getContext('2d');
  if (!ctx) return { image, resized: false };
  ctx.drawImage(image, 0, 0, target.width, target.height);
  release(image);
  return { image: canvas, resized: 'canvas' };
}

// Decodes one encoded image (PNG, JPEG or WebP bytes) no larger than `maxTextureSize` per side.
// Resolves { image, width, height, resized } where resized is 'decode' (the decoder did it),
// 'canvas' (redrawn after decoding) or false. Rejects with GltfPolicyError for a refused header.
export async function decodeImageCapped(bytes, { mimeType, maxTextureSize = Infinity, limits = GLTF_LIMITS, env = browserDecodeEnv() } = {}) {
  const sniffed = sniffImageSize(bytes);
  const plan = planImageDecode(sniffed, { maxTextureSize, limits });
  const blob = new env.Blob([bytes], { type: mimeType || MIME_BY_TYPE[sniffed.type] || '' });
  let result;
  if (env.createImageBitmap) {
    const base = { premultiplyAlpha: 'none', colorSpaceConversion: 'none' };
    let bitmap = null;
    if (plan.scaled) {
      try {
        bitmap = await env.createImageBitmap(blob, {
          ...base,
          resizeWidth: plan.targetWidth,
          resizeHeight: plan.targetHeight,
          resizeQuality: 'high',
        });
      } catch {
        bitmap = null; // an engine that rejects the resize options: decode plainly below
      }
      if (bitmap && bitmap.width === plan.targetWidth && bitmap.height === plan.targetHeight) {
        result = { image: bitmap, resized: 'decode' };
      } else if (bitmap) {
        // The options were ignored (or the image carries its own orientation): scale it now.
        result = redrawCapped(env, bitmap, maxTextureSize);
      }
    }
    if (!result) {
      bitmap = await env.createImageBitmap(blob, base);
      result = plan.scaled ? redrawCapped(env, bitmap, maxTextureSize) : { image: bitmap, resized: false };
    }
  } else {
    result = redrawCapped(env, await env.loadImage(blob), maxTextureSize);
  }
  const { image } = result;
  // The decoder reports the real size; it must agree with the header that was checked.
  const real = checkImageSize({ width: image.width, height: image.height }, limits);
  const longest = Math.max(image.width, image.height);
  if (!real.ok || (Number.isFinite(maxTextureSize) && maxTextureSize > 0 && longest > maxTextureSize)) {
    release(image);
    throw new GltfPolicyError(`texture refused: decoded size ${image.width}x${image.height} is past the cap`);
  }
  return { image, width: image.width, height: image.height, resized: result.resized };
}

// An image loader for Three.js GLTFLoader (it stands in for its ImageBitmapLoader). Every image of a
// piece goes through `fetchBytes(url)` and decodeImageCapped, under the shared `limiter`.
// `onError(err, url)` hears about every image that failed, so the caller can refuse the piece.
export function createCappedTextureLoader({ maxTextureSize = Infinity, limits = GLTF_LIMITS, fetchBytes, limiter = createLimiter(1), env = browserDecodeEnv(), onError, onDecoded } = {}) {
  const self = {
    isImageBitmapLoader: true,
    load(url, onLoad, _onProgress, onFail) {
      limiter
        .run(async () => {
          const bytes = await fetchBytes(url);
          return decodeImageCapped(bytes, { maxTextureSize, limits, env });
        })
        .then((out) => {
          onDecoded?.(out, url);
          onLoad?.(out.image);
        }, (err) => {
          onError?.(err, url);
          onFail?.(err);
        });
    },
  };
  // GLTFLoader configures its own loaders through these; none of them apply here.
  for (const name of ['setOptions', 'setCrossOrigin', 'setWithCredentials', 'setRequestHeader', 'setPath', 'setPriority', 'setCache', 'setResourcePath']) {
    self[name] = () => self;
  }
  self.abort = () => self;
  return self;
}
