# Rebuild The Infinite Exquisite Corpse in Blender

Extract the whole ZIP and work from its top folder. Use Blender 5.3.0 for the examples. Review Python source before running it. The commands use local files and write previews to separate paths. Choose an unused output name if you have run a command before.

The runner exports the new chambers p008 through p010. Each of the first seven rooms stores the earlier model in its first glTF buffer and the additions in the second. Keep the supplied glTF beside its metadata and any earlier builder, including for p007, which was supplied as glTF alone.

## Build p008

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --threads 2 \
  --python-exit-code 1 -P tools/build_part.py -- parts/p008 --out p008-preview.gltf
```

## Check the original seven rooms and their architectural details

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --threads 2 \
  --python-exit-code 1 -P tools/refine_interiors.py -- --check
```

Use [the room instructions](tools/INTERIORS.md) to edit and replace the details layer. Running an earlier builder alone recreates just the earlier design.

The local scene runner adapts the [Loopfunder infinite-citadel exporter](https://github.com/loopfunder/infinite-citadel/blob/main/tools/build_part.py) under Apache 2.0. It uses this project’s example slot and requires no second checkout.

The [source inventory](tools/blender-sources.json) lists the shared inputs. Keep the original metadata and the maker credits in CREDITS.txt and catalog.json. Preserve the licence and identify your changes when sharing a modified model.
