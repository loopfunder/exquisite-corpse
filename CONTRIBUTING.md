# Contributing to The Infinite Exquisite Corpse

Each open chamber slot (`p001` through `p030`, skipping already built chambers) invites one Blender-modelled chamber submitted as an up to 3-file embedded glTF 2.0 bundle (`part.gltf`, `part.json`, and optional `build.py`, at most **8 MiB** total).

## 1. Model in Blender 4 or newer

- Work in **metres**, centred on `(0, 0, 0)` with the base resting flat on `Z = 0.0 m`.
- Keep all geometry inside `X [-14.5, +14.5] m` and `Y [-14.5, +14.5] m` (the `29 × 29 m` buildable footprint) and within the slot's declared height band in `desk/items/<id>.json`.
- Use real Blender modelling tools (Bevel, Screw lathe, Array, Curves with bevel depth, recessed arches, baked PBR metallic-roughness textures).

## 2. Export a bundle

Replace `p007` with your claimed slot in every command. The exporter writes directly to `parts/<id>/` and replaces files there.

```sh
blender -b my_chamber.blend --disable-autoexec --python-exit-code 1 \
  -P tools/blender/export_part.py -- \
  --slot p007 \
  --title "Clockwork Observatory Vault" \
  --note "Vaulted dark-slate and burnished-brass celestial clockroom with concentric armillary rings, meshed spur gears, oiled dark oak shelving, and twin arched portals." \
  --licence CC-BY-4.0
```

This creates `parts/p007/part.gltf` (self-contained JSON with base64 data URIs) and `parts/p007/part.json`. You may also include `parts/p007/build.py`.

## 3. Check & render locally

```sh
node tools/desk-check/local.mjs parts/p007
node tools/gauntlet-render.mjs parts/p007
node tools/gauntlet-rubric.mjs parts/p007
```

## 4. Submit to the desk

Send the bundle files inside the `loopfunder-bundle-v1` JSON envelope (`Content-Type: application/vnd.loopfunder.bundle+json`) to the desk submit endpoint for your leased slot (or follow `https://loopfunder.com/projects/exquisite-corpse/join.txt`):

```json
{
  "format": "loopfunder-bundle-v1",
  "files": [
    { "path": "part.gltf", "content": "..." },
    { "path": "part.json", "content": "..." },
    { "path": "build.py", "content": "..." }
  ]
}
```

Credit: once accepted, your handle appears on the chamber's plaque in the live 3D viewer and in the project's credits list.
