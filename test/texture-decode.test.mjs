import test from 'node:test';
import assert from 'node:assert/strict';
import { GltfPolicyError } from '../src/gltf-policy.js';
import {
  createCappedTextureLoader,
  createLimiter,
  dataUriBytes,
  decodeImageCapped,
  planImageDecode,
} from '../src/texture-decode.js';

function pngHeader(width, height) {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'latin1');
  b.writeUInt32BE(width, 16);
  b.writeUInt32BE(height, 20);
  b[24] = 8;
  b[25] = 2;
  return new Uint8Array(b);
}

// A stand-in for the browser decoder that records every bitmap it is asked to make.
function fakeEnv({ honoursResize = true, hasBitmap = true, delay = 0 } = {}) {
  const made = [];
  const drawn = [];
  let active = 0;
  let maxActive = 0;
  const env = {
    made,
    drawn,
    get maxActive() { return maxActive; },
    Blob,
    makeCanvas: (width, height) => ({
      width,
      height,
      getContext: () => ({ drawImage: (src, x, y, w, h) => drawn.push({ from: [src.width, src.height], to: [w, h] }) }),
    }),
    loadImage: async (blob) => {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const b = Buffer.from(bytes);
      return { width: b.readUInt32BE(16), height: b.readUInt32BE(20), kind: 'img' };
    },
  };
  if (hasBitmap) {
    env.createImageBitmap = async (blob, opts = {}) => {
      active++;
      maxActive = Math.max(maxActive, active);
      try {
        if (delay) await new Promise((r) => setTimeout(r, delay));
        const b = Buffer.from(new Uint8Array(await blob.arrayBuffer()));
        let width = b.readUInt32BE(16);
        let height = b.readUInt32BE(20);
        if (honoursResize && opts.resizeWidth && opts.resizeHeight) {
          width = opts.resizeWidth;
          height = opts.resizeHeight;
        }
        const bmp = { width, height, closed: false, opts, close() { this.closed = true; } };
        made.push(bmp);
        return bmp;
      } finally {
        active--;
      }
    };
  }
  return env;
}

test('decode plan caps the size and refuses oversized headers before decoding', () => {
  assert.deepEqual(planImageDecode({ width: 2048, height: 1024 }, { maxTextureSize: 1024 }), {
    width: 2048, height: 1024, targetWidth: 1024, targetHeight: 512, scaled: true,
  });
  assert.deepEqual(planImageDecode({ width: 512, height: 512 }, { maxTextureSize: 1024 }), {
    width: 512, height: 512, targetWidth: 512, targetHeight: 512, scaled: false,
  });
  assert.throws(() => planImageDecode({ width: 8192, height: 8192 }, { maxTextureSize: 1024 }), GltfPolicyError);
  assert.throws(() => planImageDecode(null, { maxTextureSize: 1024 }), GltfPolicyError);
});

test('a 2K texture is decoded straight to the capped size, never at full size', async () => {
  const env = fakeEnv();
  const out = await decodeImageCapped(pngHeader(2048, 2048), { maxTextureSize: 1024, env });
  assert.equal(out.image.width, 1024);
  assert.equal(out.image.height, 1024);
  assert.equal(out.resized, 'decode');
  assert.equal(env.made.length, 1);
  assert.equal(env.made[0].opts.resizeWidth, 1024);
  assert.equal(env.made[0].opts.resizeHeight, 1024);
  assert.equal(env.made[0].opts.resizeQuality, 'high');
  assert.equal(env.made[0].opts.premultiplyAlpha, 'none');
  assert.ok(env.made.every((b) => b.width <= 1024 && b.height <= 1024), 'no full-size bitmap was created');
  assert.equal(env.drawn.length, 0, 'no canvas redraw needed');
});

test('a texture already within the cap is decoded as is', async () => {
  const env = fakeEnv();
  const out = await decodeImageCapped(pngHeader(512, 256), { maxTextureSize: 1024, env });
  assert.equal(out.resized, false);
  assert.equal(env.made[0].opts.resizeWidth, undefined);
  assert.deepEqual([out.image.width, out.image.height], [512, 256]);
});

test('a decoder that ignores the resize options still ends up at the capped size', async () => {
  const env = fakeEnv({ honoursResize: false });
  const out = await decodeImageCapped(pngHeader(2048, 2048), { maxTextureSize: 512, env });
  assert.equal(out.resized, 'canvas');
  assert.deepEqual([out.image.width, out.image.height], [512, 512]);
  assert.equal(env.made[0].closed, true, 'the full-size bitmap is released straight away');
  assert.deepEqual(env.drawn, [{ from: [2048, 2048], to: [512, 512] }]);
});

test('without createImageBitmap the image element path is used and scaled', async () => {
  const env = fakeEnv({ hasBitmap: false });
  const out = await decodeImageCapped(pngHeader(2048, 1024), { maxTextureSize: 1024, env });
  assert.deepEqual([out.image.width, out.image.height], [1024, 512]);
  assert.equal(out.resized, 'canvas');
});

test('an oversized header is refused without ever reaching the decoder', async () => {
  const env = fakeEnv();
  await assert.rejects(decodeImageCapped(pngHeader(16384, 16384), { maxTextureSize: 1024, env }), GltfPolicyError);
  await assert.rejects(decodeImageCapped(new Uint8Array(64), { maxTextureSize: 1024, env }), GltfPolicyError);
  assert.equal(env.made.length, 0);
});

test('the limiter never runs more than its concurrency at once', async () => {
  const limit = createLimiter(2);
  let active = 0;
  let peak = 0;
  const jobs = Array.from({ length: 9 }, (_, i) => limit.run(async () => {
    active++;
    peak = Math.max(peak, active);
    await new Promise((r) => setTimeout(r, 2));
    active--;
    return i;
  }));
  assert.deepEqual(await Promise.all(jobs), [0, 1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(peak, 2);
  await assert.rejects(limit.run(async () => { throw new Error('boom'); }), /boom/);
  assert.equal(await limit.run(async () => 'still works'), 'still works');
});

test('a piece with twelve 2K textures decodes them one at a time at the capped size', async () => {
  const env = fakeEnv({ delay: 2 });
  const png = pngHeader(2048, 2048);
  const loader = createCappedTextureLoader({
    maxTextureSize: 1024,
    limiter: createLimiter(1),
    env,
    fetchBytes: async () => png,
  });
  assert.equal(loader.isImageBitmapLoader, true, 'GLTFLoader wraps the result in a Texture');
  const results = await Promise.all(Array.from({ length: 12 }, (_, i) => new Promise((resolve, reject) => {
    loader.load(`blob:x/${i}`, resolve, undefined, reject);
  })));
  assert.equal(results.length, 12);
  assert.equal(env.maxActive, 1, 'decoded sequentially');
  assert.ok(env.made.every((b) => b.width === 1024 && b.height === 1024));
  // Peak decoded memory: one 1K RGBA bitmap at a time instead of twelve 2K ones at once.
  assert.ok(env.maxActive * 1024 * 1024 * 4 < 12 * 2048 * 2048 * 4 / 40);
});

test('a refused image reports the policy error and never calls onLoad', async () => {
  const env = fakeEnv();
  const refused = [];
  const loader = createCappedTextureLoader({
    maxTextureSize: 1024,
    limiter: createLimiter(1),
    env,
    fetchBytes: async () => pngHeader(9000, 9000),
    onError: (err) => refused.push(err),
  });
  const err = await new Promise((resolve, reject) => loader.load('textures/huge.png', () => reject(new Error('loaded')), undefined, resolve));
  assert.ok(err instanceof GltfPolicyError);
  assert.equal(refused.length, 1);
  assert.equal(env.made.length, 0);
});

test('data uris are decoded with a byte cap', () => {
  const bytes = dataUriBytes(`data:image/png;base64,${Buffer.from([1, 2, 3, 4]).toString('base64')}`, 16);
  assert.deepEqual([...bytes], [1, 2, 3, 4]);
  assert.throws(() => dataUriBytes(`data:image/png;base64,${Buffer.alloc(64).toString('base64')}`, 16), GltfPolicyError);
  assert.throws(() => dataUriBytes('data:image/png,plain', 16), GltfPolicyError);
});
