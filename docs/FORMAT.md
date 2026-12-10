# Bundle Format: The Infinite Exquisite Corpse

Each contribution occupies one chamber slot at `parts/<id>/` (`p001` through `p030`), containing **up to 3 plain UTF-8 files** (`part.gltf`, `part.json`, and optional `build.py`) at most **8 MiB (8,388,608 bytes)** in total, or a staged Rung 2/3 2K PBR `.glb` asset via `stage_asset`. No extra files (such as `.html`, `.svg`, `.js`, or nested folders) are permitted.

## Files in `parts/<id>/`

1. **`part.gltf`** (required) — A single self-contained glTF 2.0 JSON file (`asset.version: "2.0"`), parsed with strict duplicate-key rejection:
   - Every buffer MUST be embedded via a base64 data URI (`data:application/octet-stream;base64,...` or `data:application/gltf-buffer;base64,...`) whose decoded byte length equals `buffer.byteLength`.
   - External URIs are rejected everywhere in the document, including inside `extras`, unknown keys, or spoofed root keys. Only real `buffers[i].uri` and `images[i].uri` entries may carry a `uri` property.
   - Serialized bytes across `extras` and any unknown top-level or node keys are capped at **4,096 bytes**.
   - Only two glTF extensions are allowed: `KHR_texture_transform` and `KHR_materials_emissive_strength`.
   - Must declare **exactly one scene** (`scenes.length === 1`), at most 2,048 nodes, with every node reachable from `scenes[0].nodes` and no multi-parent nodes or cycles.
   - Cameras, lights, skins, animations, and morph targets must not be present (empty arrays `[]` are accepted).
   - Every mesh primitive must use triangle topology (`mode: 4`), unnormalized `VEC3` float32 `POSITION` accessors (`componentType: 5126`), valid texture/sampler/material indices, and reference a valid **PBR metallic-roughness** material (`pbrMetallicRoughness` present).
   - Embedded images must be **PNG or JPEG only** and at most **1024 px** per side (header-only check).

2. **`part.json`** (required) — Strict UTF-8 JSON metadata object (no duplicate keys; no control, bidi, or zero-width characters) with five keys:

```json
{
  "title": "Clockwork Observatory Vault",
  "note": "Vaulted dark-slate and burnished-brass celestial clockroom with concentric armillary rings, meshed spur gears, oiled dark oak shelving, and twin arched portals.",
  "licence": "CC-BY-4.0",
  "tool": "Blender",
  "tool_version": "5.3.0"
}
```

3. **`build.py`** (optional) — Plain UTF-8 procedural Blender script reproducing `part.gltf` (up to 64 KiB, non-executable).

## Coordinate frame (slot-local metres)

- Units: **metres**, glTF standard **Y up**.
- **X** and **Z** are centred on the slot (`[-14.5, +14.5] m` buildable envelope inside each `30 × 30 m` footprint).
- **Y** is height above the ground plane (`Y = 0.0 m` up to the slot's declared height cap, typically `6–65 m`).
- In Blender (Z up), model centred around `(0, 0, 0)` with the base resting flat on `Z = 0.0 m`. `tools/blender/export_part.py` exports with `export_yup=True` so Blender Z maps directly to glTF Y.

See [docs/QUALITY.md](./QUALITY.md) and [docs/QUALITY-GAUNTLET.md](./QUALITY-GAUNTLET.md) for triangle budgets, PBR texture requirements, and Cycles lookdev standards.
