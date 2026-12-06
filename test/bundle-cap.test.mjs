import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { readLocalBundle } from '../tools/desk-check/local.mjs';
import { loadProject } from '../tools/desk-check/lib/common.mjs';
import { runTemplateCheck } from '../tools/desk-check/template-check.mjs';
import {
  ALLOWED_BUNDLE_FILES,
  MAX_BUILD_PY_BYTES,
  MAX_BUNDLE_FILES,
  verifyPartBundle,
} from '../tools/desk-check/tower-part.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

function makeBundleEntry(rel, text) {
  const bytes = Buffer.byteLength(text, 'utf8');
  const sha256 = createHash('sha256').update(text, 'utf8').digest('hex');
  return { rel, bytes, sha256, text };
}

test('bundle cap configuration allows build.py, part.gltf, and part.json up to 3 files', () => {
  assert.equal(MAX_BUNDLE_FILES, 3);
  assert.equal(MAX_BUILD_PY_BYTES, 65536);
  assert.deepEqual([...ALLOWED_BUNDLE_FILES].sort(), ['build.py', 'part.gltf', 'part.json']);

  const kit = JSON.parse(readFileSync(join(ROOT, 'desk/kit.json'), 'utf8'));
  assert.deepEqual([...kit.bundleFiles].sort(), ['build.py', 'part.gltf', 'part.json']);

  const project = loadProject(join(ROOT, 'desk/project.json'));
  assert.equal(project.slots[0].max_files, 3);

  const p001Item = JSON.parse(readFileSync(join(ROOT, 'desk/items/p001.json'), 'utf8'));
  assert.equal(p001Item.spec.limits.max_files, 3);
});

test('verifyPartBundle and local bundle reader accept 3-file bundle and reject 4-file, unknown, or oversized build.py', async (t) => {
  const gltfText = readFileSync(join(ROOT, 'parts/p001/part.gltf'), 'utf8');
  const metaText = readFileSync(join(ROOT, 'parts/p001/part.json'), 'utf8');
  const itemSpec = JSON.parse(readFileSync(join(ROOT, 'desk/items/p001.json'), 'utf8')).spec;
  const buildPyText = 'def build():\n    pass\n';

  const threeFileVerdict = verifyPartBundle({
    itemId: 'p001',
    files: [
      makeBundleEntry('build.py', buildPyText),
      makeBundleEntry('part.gltf', gltfText),
      makeBundleEntry('part.json', metaText),
    ],
    spec: itemSpec,
  });
  assert.equal(threeFileVerdict.accepted, true, threeFileVerdict.reason);
  assert.equal(threeFileVerdict.stats.file_count, 3);

  const unknownVerdict = verifyPartBundle({
    itemId: 'p001',
    files: [
      makeBundleEntry('notes.txt', 'extra'),
      makeBundleEntry('part.gltf', gltfText),
      makeBundleEntry('part.json', metaText),
    ],
    spec: itemSpec,
  });
  assert.equal(unknownVerdict.accepted, false);
  assert.match(unknownVerdict.reason, /disallowed bundle file/);

  const fourFileVerdict = verifyPartBundle({
    itemId: 'p001',
    files: [
      makeBundleEntry('build.py', buildPyText),
      makeBundleEntry('part.gltf', gltfText),
      makeBundleEntry('part.json', metaText),
      makeBundleEntry('extra.txt', 'fourth'),
    ],
    spec: itemSpec,
  });
  assert.equal(fourFileVerdict.accepted, false);
  assert.match(fourFileVerdict.reason, /maximum allowed is 3/);

  const p002GltfText = readFileSync(join(ROOT, 'parts/p002/part.gltf'), 'utf8');
  const p002MetaText = readFileSync(join(ROOT, 'parts/p002/part.json'), 'utf8');
  const p002ItemSpec = JSON.parse(readFileSync(join(ROOT, 'desk/items/p002.json'), 'utf8')).spec;
  const oversizedBuildPy = verifyPartBundle({
    itemId: 'p002',
    files: [
      makeBundleEntry('build.py', `# ${'x'.repeat(MAX_BUILD_PY_BYTES)}\n`),
      makeBundleEntry('part.gltf', p002GltfText),
      makeBundleEntry('part.json', p002MetaText),
    ],
    spec: p002ItemSpec,
  });
  assert.equal(oversizedBuildPy.accepted, false);
  assert.match(oversizedBuildPy.reason, /build\.py is/);

  // Exercise readLocalBundle + runTemplateCheck on a temporary 3-file slot directory
  const tmpRoot = mkdtempSync(join(ROOT, '.bundle-cap-test-'));
  t.after(() => rmSync(tmpRoot, { recursive: true, force: true }));
  mkdirSync(join(tmpRoot, 'parts/p001'), { recursive: true });
  mkdirSync(join(tmpRoot, 'desk/items'), { recursive: true });
  writeFileSync(join(tmpRoot, 'parts/p001/build.py'), buildPyText, { mode: 0o644 });
  writeFileSync(join(tmpRoot, 'parts/p001/part.gltf'), gltfText, { mode: 0o644 });
  writeFileSync(join(tmpRoot, 'parts/p001/part.json'), metaText, { mode: 0o644 });
  writeFileSync(join(tmpRoot, 'desk/items/p001.json'), readFileSync(join(ROOT, 'desk/items/p001.json')));

  const project = loadProject(join(ROOT, 'desk/project.json'));
  const submission = readLocalBundle(tmpRoot, join(tmpRoot, 'parts/p001'), project);
  assert.equal(submission.files.length, 3);
  const localVerdict = await runTemplateCheck(submission);
  assert.equal(localVerdict.accepted, true, localVerdict.reason);

  // Adding a 4th file triggers the max_files cap in readLocalBundle
  writeFileSync(join(tmpRoot, 'parts/p001/extra.txt'), 'fourth', { mode: 0o644 });
  assert.throws(() => readLocalBundle(tmpRoot, join(tmpRoot, 'parts/p001'), project), /too many files/);
});
