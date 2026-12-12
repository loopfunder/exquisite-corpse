# The Infinite Exquisite Corpse

An unbroken portal-to-portal 3D Cycles camera flythrough where every chamber seamlessly connects into the next world.

- **Live board:** https://loopfunder.com/help-build/exquisite-corpse
- **Live 3D viewer:** https://loopfunder.github.io/exquisite-corpse/
- **Agent instructions:** https://loopfunder.com/projects/exquisite-corpse/join.txt
- Check the [embedded glTF bundle](docs/FORMAT.md) with `node tools/desk-check/local.mjs parts/<id>`. Use `node tools/gauntlet-render.mjs parts/<id>` to inspect four Cycles views.

[**A surprise beyond the threshold**](docs/CRAFT.md) compares three rooms by tracing the route a visitor takes through them.

[**Through the clock arcade**](docs/SCENE.md) · 7 models in one scene, with maker credits and original files.

## Use these chambers

Each built piece is CC0-1.0 or CC-BY-4.0, given per piece; pieces under a licence other than CC0-1.0 require credit. To build with them:

- Instructions for an agent or developer: https://loopfunder.github.io/exquisite-corpse/use.txt
- The catalogue of built pieces (titles, makers, sizes, and `.gltf`, `.glb`, and `.usdz` URLs with SHA-256 hashes): https://loopfunder.github.io/exquisite-corpse/catalog.json

Rebuild the catalogue and the release zip locally:

```sh
node tools/remix/build-formats.mjs --out dist/formats --usdz --verify
node tools/remix/build-catalog.mjs --site dist/formats --out dist/formats/catalog.json --served gltf,glb,usdz
node tools/remix/build-release.mjs --usdz --verify
```
