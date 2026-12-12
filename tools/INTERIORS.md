# Rebuilding the first seven rooms

Open a room’s `part.gltf` in Blender or the project viewer to see the finished model. The glTF contains the original scene and the architectural additions. The download and the repository use the same folder layout.

## Check or edit a room

Run these commands from the folder containing `parts/` and `tools/`. Blender 5.3.0 produced the published files. Use the same Blender version for a byte comparison.

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 \
  -P tools/refine_interiors.py -- --check
```

To change one room, edit its named function in `tools/refine_interiors.py`. For example, `room_p007()` controls the additions to p007. Save a copy of the glTF before editing, then rebuild that room.

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 \
  -P tools/refine_interiors.py -- --write p007
```

The default check covers p001 through p007. Either command accepts one or more room IDs. The writer replaces the generated layer, so a second build does not duplicate geometry. It needs the existing `part.gltf`, its `part.json` and any original `build.py`. Leave these files together in `parts/pNNN/`. An original builder alone recreates only the earlier design. The helper reads those scripts for their hashes and never executes them.

## How the source survives

The first embedded buffer holds the accepted scene data. The second, named `Architectural details`, holds new indexed triangles. Linked details share geometry. The helper uses Blender coordinates in metres with Z up, then writes glTF coordinates with Y up. The original positions, textures, material assignments and contributor metadata remain available, including for p007, whose original submission contained no builder.

The file `tools/interiors-manifest.json` identifies each original maker, licence and change. The original file hash refers to the accepted glTF before the additions. The helper verifies the original scene through its canonical JSON hash, the contributor metadata and the supplied builder. If one changes, inspect the difference before rebuilding. The manifest records original bounds in Blender axis order as minimum and maximum pairs.

In p006 the lowest lamp feet originally extended 2 mm below the ground. A recorded 2 mm vertical translation brings the room to ground level without changing its dimensions. The helper reverses that translation when checking the original scene.

Keep each original maker’s credit with the room. The release includes its wording in `catalog.json` and `CREDITS.txt`. The architectural additions by `~loopfunder-team` use the same CC-BY-4.0 licence as these rooms. When sharing a modified piece, describe your changes too.

## Repository checks

The repository includes a separate geometry test and a release archive test. Both run offline with Node 22.12 or newer. The geometry test reads the exported triangles, checks grounding and room dimensions, and tests camera clearances.

```sh
node --test test/interiors.test.mjs test/interiors-release.test.mjs
node tools/desk-check/local.mjs parts/p007
```
