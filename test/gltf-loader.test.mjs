import test from 'node:test';
import assert from 'node:assert/strict';
import { GltfPolicyError } from '../src/gltf-policy.js';
import { fetchCapped, makeImageFetcher } from '../src/gltf-loader.js';
import { createCappedTextureLoader, createLimiter } from '../src/texture-decode.js';

function pngHeader(width, height) {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'latin1');
  b.writeUInt32BE(width, 16);
  b.writeUInt32BE(height, 20);
  return new Uint8Array(b);
}

// Replaces global fetch for one test. `respond(url, init)` returns a Response (or a promise of one).
async function withFetch(respond, fn) {
  const real = globalThis.fetch;
  const calls = [];
  globalThis.fetch = (url, init = {}) => {
    calls.push(String(url));
    return respond(String(url), init);
  };
  try {
    return await fn(calls);
  } finally {
    globalThis.fetch = real;
  }
}

// A body that sends one chunk and then never another, like a stalled connection.
function stalledBody(signal) {
  return new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array(1024));
      signal?.addEventListener('abort', () => controller.error(signal.reason));
    },
  });
}

test('a body that stops arriving is abandoned after the idle timeout', async () => {
  await withFetch((url, init) => new Response(stalledBody(init.signal)), async () => {
    const t0 = Date.now();
    await assert.rejects(fetchCapped('https://x.test/p/part.gltf', 1 << 20, { idleMs: 40, deadlineMs: 5000 }), (err) => {
      assert.equal(err.name, 'TimeoutError');
      return true;
    });
    assert.ok(Date.now() - t0 < 1000, 'well before the overall deadline');
  });
});

test('a response whose headers never come is abandoned at the deadline', async () => {
  let sawSignal = false;
  await withFetch((url, init) => {
    sawSignal = Boolean(init.signal);
    return new Promise(() => {}); // never answers, even when aborted
  }, async () => {
    await assert.rejects(fetchCapped('https://x.test/p/part.gltf', 1 << 20, { idleMs: 0, deadlineMs: 40 }), { name: 'TimeoutError' });
  });
  assert.ok(sawSignal, 'the request carries an abort signal');
});

test('a body that trickles in under the idle limit is still bounded by the overall deadline', async () => {
  await withFetch((url, init) => new Response(new ReadableStream({
    start(controller) {
      const t = setInterval(() => controller.enqueue(new Uint8Array(8)), 10);
      init.signal?.addEventListener('abort', () => { clearInterval(t); controller.error(init.signal.reason); });
    },
  })), async () => {
    await assert.rejects(fetchCapped('https://x.test/p/part.gltf', 1 << 20, { idleMs: 200, deadlineMs: 80 }), { name: 'TimeoutError' });
  });
});

test('a normal response is returned whole, and the byte cap still applies', async () => {
  await withFetch(() => new Response(new Uint8Array([1, 2, 3, 4])), async () => {
    const bytes = await fetchCapped('https://x.test/p/a.bin', 16, { idleMs: 50, deadlineMs: 100 });
    assert.deepEqual([...bytes], [1, 2, 3, 4]);
  });
  await withFetch(() => new Response(new Uint8Array(64)), async () => {
    await assert.rejects(fetchCapped('https://x.test/p/a.bin', 16), GltfPolicyError);
  });
  // No timer is left behind to fire later.
  await new Promise((r) => setTimeout(r, 120));
});

test('relative image files are fetched through the capped fetch from the piece folder only', async () => {
  const fetchImage = makeImageFetcher({ base: 'https://x.test/proj/parts/p001/part.gltf' });
  await withFetch(() => new Response(pngHeader(64, 64)), async (calls) => {
    const bytes = await fetchImage('https://x.test/proj/parts/p001/tex/base.png');
    assert.equal(bytes.byteLength, 33);
    assert.deepEqual(calls, ['https://x.test/proj/parts/p001/tex/base.png']);
    for (const bad of ['https://x.test/proj/parts/p002/base.png', 'https://evil.test/proj/parts/p001/base.png', 'ftp://x.test/proj/parts/p001/a.png']) {
      await assert.rejects(fetchImage(bad), GltfPolicyError, bad);
    }
    assert.equal(calls.length, 1, 'refused urls are never requested');
  });
});

test('an oversized relative image is refused from its header, before any decode', async () => {
  const fetchImage = makeImageFetcher({ base: 'https://x.test/proj/parts/p001/part.gltf' });
  let decodes = 0;
  const env = {
    Blob,
    createImageBitmap: async () => { decodes++; return { width: 1, height: 1, close() {} }; },
    makeCanvas: () => null,
  };
  await withFetch(() => new Response(pngHeader(9000, 9000)), async () => {
    const loader = createCappedTextureLoader({ maxTextureSize: 1024, limiter: createLimiter(1), env, fetchBytes: fetchImage });
    const err = await new Promise((resolve, reject) => loader.load('https://x.test/proj/parts/p001/huge.png', () => reject(new Error('decoded')), undefined, resolve));
    assert.ok(err instanceof GltfPolicyError, String(err));
    assert.match(err.message, /9000x9000/);
  });
  assert.equal(decodes, 0);
});

test('embedded data uri images still go through the same check', async () => {
  const fetchImage = makeImageFetcher({ base: 'https://x.test/proj/parts/p001/part.gltf' });
  const bytes = await fetchImage(`data:image/png;base64,${Buffer.from(pngHeader(32, 16)).toString('base64')}`);
  assert.equal(bytes.byteLength, 33);
});
