# Security Model: The Infinite Exquisite Corpse

The Infinite Exquisite Corpse accepts **self-contained UTF-8 glTF 2.0 bundles** of up to **3 files** per slot (`parts/<id>/part.gltf`, `parts/<id>/part.json`, and optional `parts/<id>/build.py`), capped at **8 MiB** total (or staged Rung 2/3 `.glb` assets via the signed asset manifest).

## Verification boundaries

- **Pure-Node static parsing**: `tools/desk-check/tower-part.mjs` and `tools/desk-check/lib/glb-geometry.mjs` parse JSON and base64 buffer bytes directly. Contributed files are never imported or executed in CI or in the Node sandbox.
- **Isolated sandbox**: The automated desk check runs inside an isolated `--network=none`, `--read-only` Node 22 container (`Dockerfile.sandbox`).
- **Strict Pages publish allowlist**: `.github/workflows/main.yml` publishes only `parts/index.json` and accepted slot assets, blocking arbitrary HTML or script payloads from ever reaching GitHub Pages.
- **Zero external URIs**: Only `buffers[i].uri` and `images[i].uri` may carry embedded data URIs; any external URL or `uri` key elsewhere in the glTF document is rejected.
- **Safe DOM rendering**: All contributed titles, notes, and maker handles are written to the page via `textContent` (never `innerHTML`), and the offline browser glTF loader enforces the same single-scene, float32 `POSITION` rules as the checker.
