# Quality Floor: The Infinite Exquisite Corpse

Every chamber bundle is checked deterministically in pure Node (`tools/desk-check/tower-part.mjs`) inside a network-isolated Node 22 sandbox with zero code execution from the submission.

## Slot budgets and shared hard checks

All 30 active chamber slots (`p001` through `p030`) declare their exact limits in `desk/items/<id>.json`:

- **Up to 3-file bundle**: `part.gltf`, `part.json`, and optional `build.py`, at most **8 MiB (8,388,608 bytes)** total.
- **Triangle & material budgets**: typically **2,500 to 65,000** unique triangles, at least **5** mesh parts, **3+** PBR metallic-roughness materials, and **2+** baked PBR image textures (albedo + roughness/normal).
- **Unique triangle deduplication & coincident-surface cap**: vertices are welded at 1 mm before counting unique triangles; duplicate triangles over **2.00%**, duplicate mesh instances at identical transforms (within 1 mm), and parallel coincident shells closer than **1 mm** over **5.00%** are rejected.
- **Ground seating & island connectivity**: minimum Y must sit within **20 mm** of `Y = 0.0 m`, and every welded triangle island must connect to the ground plinth or a grounded island within **5 mm** of real surface geometry (zero floating disconnected pieces).
- **Not-blocky floor**: at least **15.0%** of unique triangle surface area must have normals more than **5 degrees** away from all coordinate axes, and meshes must exhibit at least **18** distinct quantized face normal directions.

Run `node tools/desk-check/local.mjs parts/<id>` to inspect exact counts, height, off-axis surface ratio, island connectivity, and bundle byte size before submitting.
