import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, copyFileSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildRelease, readZipEntries } from '../tools/remix/build-release.mjs';

const source = name => new URL('../' + name, import.meta.url);

test('release ZIP includes the rebuild kit for a scripted room and a glTF-only room', async t => {
  const root = mkdtempSync(join(tmpdir(), 'interiors-zip-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const rooms = JSON.parse(readFileSync(source('tools/interiors-manifest.json'))).rooms;
  const ids = ['p001', 'p007'];
  const files = [
    'LICENSE', 'LICENSE-ASSETS', 'use.txt', 'desk/credits.json',
    'tools/refine_interiors.py', 'tools/interiors-manifest.json', 'tools/INTERIORS.md',
  ];
  for (const id of ids) files.push('parts/' + id + '/part.json', 'parts/' + id + '/part.gltf');
  files.push('parts/p001/build.py');
  for (const name of files) {
    mkdirSync(join(root, name, '..'), { recursive: true });
    copyFileSync(source(name), join(root, name));
  }
  writeFileSync(join(root, 'tools/unrelated.py'), 'This file must stay out of the ZIP.');
  const index = { items: ids.map(id => ({ id, built: true, builder: rooms[id].maker })) };
  const { zipPath, catalog } = await buildRelease({
    root, index, outDir: join(root, 'dist'), commit: 'a'.repeat(40),
  });
  const zip = new Map(readZipEntries(readFileSync(zipPath)).map(row => [row.name, row.data]));
  const member = file => zip.get(catalog.release_root + file);
  for (const file of files.filter(f => !f.startsWith('desk/'))) {
    assert.ok(member(file)?.equals(readFileSync(source(file))), file);
  }
  assert.equal(member('parts/p007/build.py'), undefined);
  assert.equal(member('tools/unrelated.py'), undefined);
  const published = JSON.parse(member('catalog.json'));
  assert.deepEqual(published.pieces.map(p => p.id), ids);
  for (const piece of published.pieces) {
    assert.equal(piece.maker, rooms[piece.id].maker);
    assert.equal(piece.licence, rooms[piece.id].licence);
    assert.ok(member('CREDITS.txt').toString().includes('by ' + piece.maker + '  (' + piece.licence + ')'));
  }
});
